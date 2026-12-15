from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import tempfile
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from connectors import biedronka as biedronka_conn
from connectors import lidl_plus as lidl_conn
from connectors import market_data
from database import APP_DIR, BUDGET_DATA_DIR, db_session, init_db
from parsers.budget_csv import import_budget_csv
from parsers.categorizer import recategorize_all
from parsers.etf_csv import import_etf_csv, is_etf_csv, resolve_yahoo_symbol
from parsers.pekao_pdf import import_pekao_pdf
from parsers.receipts import (
    parse_biedronka_json,
    parse_lidl_ticket_json,
    parse_polish_receipt_pdf,
    rematch_all_receipts,
    save_receipt,
)
from services import reports as reports_svc

app = FastAPI(title="Budżet Domowy — Personal Finance & Receipts", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def scan_budget_folder() -> dict:
    """Scan BUDGET_DATA_DIR for Pekao PDFs, budget CSV, and receipt files."""
    results = {"pdfs": [], "csvs": [], "receipts": [], "errors": []}
    with db_session() as conn:
        for pdf_path in sorted(BUDGET_DATA_DIR.glob("*.pdf")):
            try:
                head = subprocess.check_output(
                    ["pdftotext", "-f", "1", "-l", "1", str(pdf_path), "-"]
                ).decode("utf-8", errors="replace")
                if "Bank Pekao" in head or "Wyciąg z rachunku karty" in head:
                    results["pdfs"].append(import_pekao_pdf(conn, pdf_path))
                else:
                    parsed = parse_polish_receipt_pdf(pdf_path)
                    results["receipts"].append(save_receipt(conn, parsed, raw_source="pdf_import"))
            except Exception as exc:
                results["errors"].append(f"{pdf_path.name}: {exc}")

        for csv_path in sorted(BUDGET_DATA_DIR.glob("*.csv")):
            try:
                if is_etf_csv(csv_path):
                    results["csvs"].append(import_etf_csv(conn, csv_path))
                else:
                    results["csvs"].append(import_budget_csv(conn, csv_path))
            except Exception as exc:
                results["errors"].append(f"{csv_path.name}: {exc}")

        # Optional subfolder paragony/ for dropped receipts
        paragony_dir = BUDGET_DATA_DIR / "paragony"
        if paragony_dir.exists():
            for fp in sorted(paragony_dir.iterdir()):
                if not fp.is_file():
                    continue
                try:
                    if fp.suffix.lower() == ".pdf":
                        parsed = parse_polish_receipt_pdf(fp)
                        results["receipts"].append(save_receipt(conn, parsed, raw_source="pdf_import"))
                    elif fp.suffix.lower() == ".json":
                        data = json.loads(fp.read_text(encoding="utf-8"))
                        items_list = data if isinstance(data, list) else [data]
                        for item in items_list:
                            parsed = _detect_and_parse_receipt_json(item)
                            results["receipts"].append(
                                save_receipt(conn, parsed, raw_source="json_import", raw_payload=item)
                            )
                except Exception as exc:
                    results["errors"].append(f"paragony/{fp.name}: {exc}")

        rematch_all_receipts(conn)
    return results


def _detect_and_parse_receipt_json(data: dict, store_hint: Optional[str] = None) -> dict:
    if store_hint == "lidl":
        return parse_lidl_ticket_json(data)
    if store_hint == "biedronka":
        return parse_biedronka_json(data)
    raw_str = json.dumps(data).lower()
    if "itemsline" in raw_str or "lidl" in raw_str or "ticketid" in raw_str:
        return parse_lidl_ticket_json(data)
    return parse_biedronka_json(data)


logger = logging.getLogger("budget")

auto_sync_state: dict[str, Any] = {
    "enabled": os.environ.get("AUTO_SYNC_ENABLED", "true").lower() in ("1", "true", "yes"),
    "hour": int(os.environ.get("AUTO_SYNC_HOUR", "7")),
    "keepalive_minutes": int(os.environ.get("BIEDRONKA_KEEPALIVE_MINUTES", "25")),
    "last_run": None,
    "next_run": None,
    "last_result": None,
}
_auto_sync_task: Optional[asyncio.Task] = None
_keepalive_task: Optional[asyncio.Task] = None


async def run_auto_sync_once() -> dict:
    """Run one background sync pass for Lidl Plus & Moja Biedronka (non-fatal if either isn't connected)."""
    res: dict[str, Any] = {
        "ran_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "lidl": None,
        "biedronka": None,
    }
    year_start = f"{datetime.now().year}-01-01"
    with db_session() as conn:
        l_st = lidl_conn.get_status(conn)
        if l_st.get("connected"):
            try:
                res["lidl"] = await lidl_conn.sync_receipts(conn, max_pages=5, since_date=year_start)
            except Exception as exc:
                res["lidl"] = {"error": str(exc)}
        else:
            res["lidl"] = {"skipped": "not_connected"}

    with db_session() as conn:
        b_st = biedronka_conn.get_status(conn)
        if b_st.get("connected"):
            try:
                res["biedronka"] = await biedronka_conn.sync_receipts(
                    conn, begin_date=year_start, max_pages=6
                )
            except Exception as exc:
                res["biedronka"] = {"error": str(exc)}
        else:
            res["biedronka"] = {"skipped": "not_connected"}

    with db_session() as conn:
        try:
            res["market_quotes"] = await market_data.refresh_all_market_quotes(conn)
        except Exception as exc:
            res["market_quotes"] = {"error": str(exc)}

    auto_sync_state["last_run"] = res["ran_at"]
    auto_sync_state["last_result"] = res
    logger.info("Auto-sync finished: %s", res)
    return res


async def _auto_sync_loop() -> None:
    while True:
        now = datetime.now()
        target_hour = max(0, min(23, int(auto_sync_state["hour"])))
        next_run = now.replace(hour=target_hour, minute=15, second=0, microsecond=0)
        if next_run <= now:
            next_run += timedelta(days=1)
        auto_sync_state["next_run"] = next_run.strftime("%Y-%m-%d %H:%M:%S")
        wait_seconds = max(30.0, (next_run - now).total_seconds())
        try:
            await asyncio.sleep(wait_seconds)
            await run_auto_sync_once()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Auto-sync loop error: %s", exc)
            await asyncio.sleep(300)


async def _biedronka_keepalive_loop() -> None:
    interval_sec = max(300, int(auto_sync_state["keepalive_minutes"]) * 60)
    # Wait briefly on startup then ping immediately to check session health
    await asyncio.sleep(10)
    while True:
        try:
            with db_session() as conn:
                res = await biedronka_conn.keepalive_ping(conn)
            logger.info("Biedronka keep-alive: %s", res)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Biedronka keep-alive error: %s", exc)
        try:
            await asyncio.sleep(interval_sec)
        except asyncio.CancelledError:
            break


@app.on_event("startup")
async def on_startup() -> None:
    global _auto_sync_task, _keepalive_task
    init_db()
    with db_session() as conn:
        tx_count = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
        b_count = conn.execute("SELECT COUNT(*) FROM budget_entries").fetchone()[0]
        etf_count = conn.execute("SELECT COUNT(*) FROM etf_lots").fetchone()[0]
    if tx_count == 0 or b_count == 0 or etf_count == 0:
        scan_budget_folder()
    with db_session() as conn:
        if conn.execute("SELECT COUNT(*) FROM etf_lots").fetchone()[0] > 0:
            try:
                await market_data.refresh_all_market_quotes(conn)
            except Exception:
                pass
    if auto_sync_state["enabled"]:
        _auto_sync_task = asyncio.create_task(_auto_sync_loop())
        _keepalive_task = asyncio.create_task(_biedronka_keepalive_loop())


@app.on_event("shutdown")
async def on_shutdown() -> None:
    if _auto_sync_task and not _auto_sync_task.done():
        _auto_sync_task.cancel()
    if _keepalive_task and not _keepalive_task.done():
        _keepalive_task.cancel()


# ---------------------------------------------------------------------------
# Pydantic Models
# ---------------------------------------------------------------------------


class TransactionUpdate(BaseModel):
    category_id: Optional[int] = None
    notes: Optional[str] = None
    create_rule_pattern: Optional[str] = None


class CategoryCreate(BaseModel):
    name: str
    color: str = "#64748b"
    icon: str = "tag"
    monthly_budget: Optional[float] = None
    is_transfer: bool = False
    is_income: bool = False


class CategoryUpdate(BaseModel):
    name: Optional[str] = None
    color: Optional[str] = None
    icon: Optional[str] = None
    monthly_budget: Optional[float] = None
    is_transfer: Optional[bool] = None


class RuleCreate(BaseModel):
    pattern: str
    match_type: str = "contains"
    category_id: int
    priority: int = 80


class BudgetEntryUpsert(BaseModel):
    year: int
    month: int
    item_name: str
    group_type: str = "fixed"
    amount: float
    linked_category_id: Optional[int] = None
    notes: str = ""


class IncomeCreate(BaseModel):
    date: str
    source_name: str
    amount: float
    category: str = "Wynagrodzenie"
    notes: str = ""


class InvestmentCreate(BaseModel):
    name: str
    asset_type: str = "ETF"
    ticker: str = ""
    currency: str = "PLN"
    invested_amount: float = 0.0
    current_value: float = 0.0
    notes: str = ""


class InvestmentUpdate(BaseModel):
    name: Optional[str] = None
    asset_type: Optional[str] = None
    ticker: Optional[str] = None
    invested_amount: Optional[float] = None
    current_value: Optional[float] = None
    notes: Optional[str] = None


class ContributionCreate(BaseModel):
    date: str
    amount: float
    value_after: Optional[float] = None
    notes: str = ""


class EtfLotCreate(BaseModel):
    purchase_date: str
    date_label: Optional[str] = None
    portfolio: str = "IKE"
    ticker: str = "WEBN"
    currency: str = "EUR"
    units: float
    buy_price: float
    notes: str = ""


class ReportAiSummaryUpdate(BaseModel):
    ai_summary: str
    ai_source: str = "agent"


class GeminiConfigUpdate(BaseModel):
    api_key: Optional[str] = None
    model: Optional[str] = None


class LidlPkceStart(BaseModel):
    country: str = "PL"


class LidlPkceComplete(BaseModel):
    callback_url: str


class LidlManualToken(BaseModel):
    refresh_token: Optional[str] = None
    access_token: Optional[str] = None
    country: str = "PL"


class BiedronkaSessionConfig(BaseModel):
    bearer_token: Optional[str] = None
    cookie: Optional[str] = None
    receipts_url: Optional[str] = None


class BiedronkaFillRequest(BaseModel):
    username: str = ""
    password: str = ""
    remember: bool = False


class BiedronkaTypeRequest(BaseModel):
    text: str


class ManualReceiptItem(BaseModel):
    name: str
    quantity: float = 1.0
    unit: str = "szt"
    unit_price: float
    total_price: float
    discount: float = 0.0


class ManualReceiptCreate(BaseModel):
    store: str
    store_name: Optional[str] = None
    receipt_date: str
    total_amount: float
    total_discount: float = 0.0
    items: list[ManualReceiptItem] = []


# ---------------------------------------------------------------------------
# Dashboard & Analytics
# ---------------------------------------------------------------------------


def _compute_etf_portfolio(conn: Any) -> dict:
    quotes = market_data.load_quotes_map(conn)
    fx_eur = (quotes.get("EURPLN") or {}).get("price", 4.45)

    rows = conn.execute(
        "SELECT * FROM etf_lots ORDER BY purchase_date DESC, id DESC"
    ).fetchall()

    lots = []
    by_portfolio: dict[str, dict] = {}
    tot_cost_eur = 0.0
    tot_val_eur = 0.0
    tot_cost_pln = 0.0
    tot_val_pln = 0.0
    tot_units = 0.0

    for r in rows:
        cur = (r["currency"] or "EUR").upper()
        fx = 1.0 if cur == "PLN" else (quotes.get(f"{cur}PLN") or {}).get("price", fx_eur)
        q_entry = quotes.get(r["yahoo_symbol"])
        cur_price = q_entry["price"] if q_entry else r["buy_price"]

        units = float(r["units"])
        buy_p = float(r["buy_price"])
        cost_cur = round(units * buy_p, 2)
        val_cur = round(units * cur_price, 2)
        profit_cur = round(val_cur - cost_cur, 2)
        profit_pct = round((profit_cur / cost_cur) * 100, 2) if cost_cur > 0 else 0.0
        cost_pln = round(cost_cur * fx, 2)
        val_pln = round(val_cur * fx, 2)
        profit_pln = round(profit_cur * fx, 2)

        lots.append(
            {
                "id": r["id"],
                "purchase_date": r["purchase_date"],
                "date_label": r["date_label"],
                "portfolio": r["portfolio"],
                "ticker": r["ticker"],
                "yahoo_symbol": r["yahoo_symbol"],
                "currency": cur,
                "units": units,
                "buy_price": buy_p,
                "current_price": round(cur_price, 4),
                "fx_rate": round(fx, 4),
                "cost_cur": cost_cur,
                "value_cur": val_cur,
                "profit_cur": profit_cur,
                "profit_pct": profit_pct,
                "cost_pln": cost_pln,
                "value_pln": val_pln,
                "profit_pln": profit_pln,
                "notes": r["notes"] or "",
            }
        )

        pf = r["portfolio"]
        if pf not in by_portfolio:
            by_portfolio[pf] = {
                "portfolio": pf,
                "tickers": set(),
                "lots_count": 0,
                "units": 0.0,
                "cost_cur": 0.0,
                "value_cur": 0.0,
                "cost_pln": 0.0,
                "value_pln": 0.0,
                "currency": cur,
            }
        p_agg = by_portfolio[pf]
        p_agg["tickers"].add(r["ticker"])
        p_agg["lots_count"] += 1
        p_agg["units"] = round(p_agg["units"] + units, 4)
        p_agg["cost_cur"] = round(p_agg["cost_cur"] + cost_cur, 2)
        p_agg["value_cur"] = round(p_agg["value_cur"] + val_cur, 2)
        p_agg["cost_pln"] = round(p_agg["cost_pln"] + cost_pln, 2)
        p_agg["value_pln"] = round(p_agg["value_pln"] + val_pln, 2)

        tot_units = round(tot_units + units, 4)
        tot_cost_eur = round(tot_cost_eur + cost_cur, 2)
        tot_val_eur = round(tot_val_eur + val_cur, 2)
        tot_cost_pln = round(tot_cost_pln + cost_pln, 2)
        tot_val_pln = round(tot_val_pln + val_pln, 2)

    portfolios = []
    for pf_key in sorted(by_portfolio.keys()):
        p = by_portfolio[pf_key]
        prof_cur = round(p["value_cur"] - p["cost_cur"], 2)
        prof_pln = round(p["value_pln"] - p["cost_pln"], 2)
        prof_pct = round((prof_cur / p["cost_cur"]) * 100, 2) if p["cost_cur"] > 0 else 0.0
        avg_buy = round(p["cost_cur"] / p["units"], 4) if p["units"] > 0 else 0.0
        portfolios.append(
            {
                "portfolio": p["portfolio"],
                "tickers": sorted(p["tickers"]),
                "lots_count": p["lots_count"],
                "units": p["units"],
                "avg_buy_price": avg_buy,
                "currency": p["currency"],
                "cost_cur": p["cost_cur"],
                "value_cur": p["value_cur"],
                "profit_cur": prof_cur,
                "profit_pct": prof_pct,
                "cost_pln": p["cost_pln"],
                "value_pln": p["value_pln"],
                "profit_pln": prof_pln,
            }
        )

    tot_prof_eur = round(tot_val_eur - tot_cost_eur, 2)
    tot_prof_pln = round(tot_val_pln - tot_cost_pln, 2)
    tot_prof_pct = round((tot_prof_eur / tot_cost_eur) * 100, 2) if tot_cost_eur > 0 else 0.0

    return {
        "lots": lots,
        "portfolios": portfolios,
        "quotes": quotes,
        "summary": {
            "total_units": tot_units,
            "total_cost_eur": tot_cost_eur,
            "total_value_eur": tot_val_eur,
            "total_profit_eur": tot_prof_eur,
            "total_cost_pln": tot_cost_pln,
            "total_value_pln": tot_val_pln,
            "total_profit_pln": tot_prof_pln,
            "total_profit_pct": tot_prof_pct,
            "fx_eur_pln": fx_eur,
        },
    }


@app.get("/api/dashboard")
def get_dashboard(
    month: str = Query("latest", description="YYYY-MM, 'latest', or 'all'"),
    exclude_transfers: bool = Query(True),
) -> dict:
    with db_session() as conn:
        months_rows = conn.execute(
            """
            SELECT DISTINCT substr(tx_date, 1, 7) AS ym
            FROM transactions
            WHERE section = 'D'
            ORDER BY ym ASC
            """
        ).fetchall()
        available_months = [r["ym"] for r in months_rows]

        selected_month = month
        if month == "latest":
            selected_month = available_months[-1] if available_months else datetime.now().strftime("%Y-%m")

        transfer_filter = "AND COALESCE(c.is_transfer, 0) = 0" if exclude_transfers else ""
        date_filter = ""
        params: list[Any] = []
        if selected_month != "all":
            date_filter = "AND substr(t.tx_date, 1, 7) = ?"
            params.append(selected_month)

        # Spending summary
        tx_rows = conn.execute(
            f"""
            SELECT t.id, t.tx_date, t.tx_type, t.description, t.merchant_clean, t.amount,
                   c.id AS cat_id, COALESCE(c.name, 'Inne') AS cat_name,
                   COALESCE(c.color, '#94a3b8') AS cat_color,
                   c.monthly_budget, COALESCE(c.is_transfer, 0) AS is_transfer,
                   COALESCE(c.is_income, 0) AS is_income
            FROM transactions t
            LEFT JOIN categories c ON c.id = t.category_id
            WHERE t.section = 'D' {date_filter}
            """,
            params,
        ).fetchall()

        total_spent = 0.0
        total_cashback = 0.0
        revolut_total = 0.0
        revolut_fees = 0.0
        lidl_total = 0.0
        lidl_count = 0
        biedronka_total = 0.0
        biedronka_count = 0

        cat_agg: dict[str, dict] = {}
        merchant_agg: dict[str, dict] = {}

        for r in tx_rows:
            amt = r["amount"]
            desc_up = r["description"].upper()
            if "REVOLUT" in desc_up:
                revolut_total += amt
            if "PROWIZJA" in r["tx_type"].upper() or "PROWIZJA" in desc_up:
                revolut_fees += amt
            if "LIDL" in desc_up and amt > 0:
                lidl_total += amt
                lidl_count += 1
            if "BIEDRONKA" in desc_up and amt > 0:
                biedronka_total += amt
                biedronka_count += 1

            if exclude_transfers and r["is_transfer"]:
                continue

            if amt < 0:
                total_cashback += abs(amt)
            else:
                total_spent += amt

            cname = r["cat_name"]
            if cname not in cat_agg:
                cat_agg[cname] = {
                    "category_id": r["cat_id"],
                    "name": cname,
                    "color": r["cat_color"],
                    "monthly_budget": r["monthly_budget"],
                    "amount": 0.0,
                    "count": 0,
                    "is_transfer": bool(r["is_transfer"]),
                }
            cat_agg[cname]["amount"] = round(cat_agg[cname]["amount"] + amt, 2)
            cat_agg[cname]["count"] += 1

            if amt > 0:
                mname = r["merchant_clean"]
                if mname not in merchant_agg:
                    merchant_agg[mname] = {"merchant": mname, "amount": 0.0, "count": 0, "category": cname}
                merchant_agg[mname]["amount"] = round(merchant_agg[mname]["amount"] + amt, 2)
                merchant_agg[mname]["count"] += 1

        categories_breakdown = sorted(
            [v for v in cat_agg.values() if v["amount"] > 0],
            key=lambda x: x["amount"],
            reverse=True,
        )
        top_merchants = sorted(merchant_agg.values(), key=lambda x: x["amount"], reverse=True)[:10]

        # Planned budget & installments for selected month
        planned_total = 0.0
        installments_month = 0.0
        fixed_month = 0.0
        utilities_month = 0.0
        if selected_month != "all" and "-" in selected_month:
            yr, mo = map(int, selected_month.split("-"))
            b_rows = conn.execute(
                "SELECT group_type, SUM(amount) AS s FROM budget_entries WHERE year=? AND month=? GROUP BY group_type",
                (yr, mo),
            ).fetchall()
            for br in b_rows:
                val = round(br["s"] or 0.0, 2)
                planned_total += val
                if br["group_type"] == "installment":
                    installments_month = val
                elif br["group_type"] == "fixed":
                    fixed_month = val
                elif br["group_type"] == "utility":
                    utilities_month = val
            income_month = conn.execute(
                "SELECT COALESCE(SUM(amount), 0) FROM incomes WHERE year=? AND month=?",
                (yr, mo),
            ).fetchone()[0]
        else:
            income_month = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM incomes").fetchone()[0]

        # Monthly trend across available card months
        monthly_trend = []
        for ym in available_months:
            yr, mo = map(int, ym.split("-"))
            card_spend = conn.execute(
                f"""
                SELECT COALESCE(SUM(CASE WHEN t.amount > 0 THEN t.amount ELSE 0 END), 0)
                FROM transactions t
                LEFT JOIN categories c ON c.id = t.category_id
                WHERE t.section = 'D' AND substr(t.tx_date, 1, 7) = ? {transfer_filter}
                """,
                (ym,),
            ).fetchone()[0]
            csv_plan = conn.execute(
                "SELECT COALESCE(SUM(amount), 0) FROM budget_entries WHERE year=? AND month=?",
                (yr, mo),
            ).fetchone()[0]
            csv_raty = conn.execute(
                "SELECT COALESCE(SUM(amount), 0) FROM budget_entries WHERE year=? AND month=? AND group_type='installment'",
                (yr, mo),
            ).fetchone()[0]
            inc = conn.execute(
                "SELECT COALESCE(SUM(amount), 0) FROM incomes WHERE year=? AND month=?",
                (yr, mo),
            ).fetchone()[0]
            monthly_trend.append(
                {
                    "month": ym,
                    "card_spending": round(card_spend, 2),
                    "planned_budget": round(csv_plan, 2),
                    "installments": round(csv_raty, 2),
                    "income": round(inc, 2),
                }
            )

        # Receipts stats
        receipts_total_count = conn.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]
        receipts_matched_count = conn.execute(
            "SELECT COUNT(*) FROM receipts WHERE matched_transaction_id IS NOT NULL"
        ).fetchone()[0]

        # Investments summary (manual investments + IKE/IKZE ETF portfolio in PLN)
        inv_row = conn.execute(
            "SELECT COALESCE(SUM(invested_amount), 0) AS inv, COALESCE(SUM(current_value), 0) AS val FROM investments"
        ).fetchone()
        etf_data = _compute_etf_portfolio(conn)
        total_inv_invested = round(inv_row["inv"] + etf_data["summary"]["total_cost_pln"], 2)
        total_inv_value = round(inv_row["val"] + etf_data["summary"]["total_value_pln"], 2)

        # Smart alerts
        alerts = []
        if revolut_fees > 0:
            alerts.append(
                {
                    "type": "warning",
                    "title": f"Prowizje od doładowań (DT): {revolut_fees:.2f} zł",
                    "detail": f"Karta Pekao naliczyła prowizje (zwykle przy doładowaniach Revolut: {revolut_total:.2f} zł). Przelew ze zwykłego konta zamiast karty kredytowej pozwoli uniknąć tej opłaty.",
                }
            )
        if (lidl_count + biedronka_count) > 0 and receipts_matched_count < (lidl_count + biedronka_count):
            alerts.append(
                {
                    "type": "info",
                    "title": f"Wizyty w Lidlu ({lidl_count}) i Biedronce ({biedronka_count}) w wybranym okresie",
                    "detail": f"Łącznie {lidl_total + biedronka_total:.2f} zł. Połącz konto Lidl Plus lub wgraj e-paragony z moja.biedronka.pl w zakładce Paragony, aby rozbić je na pojedyncze produkty.",
                }
            )

        return {
            "selected_month": selected_month,
            "available_months": available_months,
            "exclude_transfers": exclude_transfers,
            "kpis": {
                "card_spending": round(total_spent, 2),
                "cashback_and_refunds": round(total_cashback, 2),
                "net_card_spending": round(total_spent - total_cashback, 2),
                "planned_csv_total": round(planned_total, 2),
                "installments_month": round(installments_month, 2),
                "fixed_bills_month": round(fixed_month, 2),
                "utilities_month": round(utilities_month, 2),
                "income_month": round(income_month, 2),
                "revolut_total": round(revolut_total, 2),
                "revolut_fees": round(revolut_fees, 2),
                "lidl_total": round(lidl_total, 2),
                "lidl_count": lidl_count,
                "biedronka_total": round(biedronka_total, 2),
                "biedronka_count": biedronka_count,
                "receipts_count": receipts_total_count,
                "receipts_matched": receipts_matched_count,
                "investments_invested": total_inv_invested,
                "investments_value": total_inv_value,
            },
            "categories_breakdown": categories_breakdown,
            "top_merchants": top_merchants,
            "monthly_trend": monthly_trend,
            "alerts": alerts,
        }


# ---------------------------------------------------------------------------
# Transactions & Statements
# ---------------------------------------------------------------------------


@app.get("/api/statements")
def list_statements() -> list[dict]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM statements ORDER BY period_end DESC, filename DESC"
        ).fetchall()
        return [dict(r) for r in rows]


@app.get("/api/transactions")
def list_transactions(
    month: Optional[str] = None,
    statement_id: Optional[int] = None,
    category_id: Optional[int] = None,
    search: Optional[str] = None,
    section: str = "D",
    exclude_transfers: bool = False,
    store_filter: Optional[str] = None,
    sort_by: str = "date_desc",
    limit: int = 500,
    offset: int = 0,
) -> dict:
    with db_session() as conn:
        where = ["1=1"]
        params: list[Any] = []
        if section != "all":
            where.append("t.section = ?")
            params.append(section)
        if month and month != "all":
            where.append("substr(t.tx_date, 1, 7) = ?")
            params.append(month)
        if statement_id:
            where.append("t.statement_id = ?")
            params.append(statement_id)
        if category_id:
            where.append("t.category_id = ?")
            params.append(category_id)
        if exclude_transfers:
            where.append("COALESCE(c.is_transfer, 0) = 0")
        if search:
            where.append("(LOWER(t.description) LIKE ? OR LOWER(t.merchant_clean) LIKE ? OR LOWER(t.notes) LIKE ?)")
            q = f"%{search.lower()}%"
            params.extend([q, q, q])
        if store_filter == "lidl":
            where.append("UPPER(t.description) LIKE '%LIDL%'")
        elif store_filter == "biedronka":
            where.append("UPPER(t.description) LIKE '%BIEDRONKA%'")
        elif store_filter == "grocery_chains":
            where.append("(UPPER(t.description) LIKE '%LIDL%' OR UPPER(t.description) LIKE '%BIEDRONKA%')")

        where_sql = " AND ".join(where)

        total_count = conn.execute(
            f"""
            SELECT COUNT(*) FROM transactions t
            LEFT JOIN categories c ON c.id = t.category_id
            WHERE {where_sql}
            """,
            params,
        ).fetchone()[0]

        total_sum = conn.execute(
            f"""
            SELECT COALESCE(SUM(t.amount), 0) FROM transactions t
            LEFT JOIN categories c ON c.id = t.category_id
            WHERE {where_sql}
            """,
            params,
        ).fetchone()[0]

        order_sql = {
            "date_desc": "t.tx_date DESC, t.id DESC",
            "date_asc": "t.tx_date ASC, t.id ASC",
            "amount_asc": "t.amount ASC, t.tx_date DESC, t.id DESC",
            "amount_desc": "t.amount DESC, t.tx_date DESC, t.id DESC",
        }.get(sort_by, "t.tx_date DESC, t.id DESC")

        rows = conn.execute(
            f"""
            SELECT t.*, c.name AS category_name, c.color AS category_color,
                   COALESCE(c.is_transfer, 0) AS is_transfer,
                   s.filename AS statement_filename,
                   r.id AS receipt_id, r.store AS receipt_store,
                   (SELECT COUNT(*) FROM receipt_items ri WHERE ri.receipt_id = r.id) AS receipt_items_count
            FROM transactions t
            LEFT JOIN categories c ON c.id = t.category_id
            LEFT JOIN statements s ON s.id = t.statement_id
            LEFT JOIN receipts r ON r.matched_transaction_id = t.id
            WHERE {where_sql}
            ORDER BY {order_sql}
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        ).fetchall()

        return {
            "total_count": total_count,
            "total_sum": round(total_sum, 2),
            "items": [dict(r) for r in rows],
        }


@app.patch("/api/transactions/{tx_id}")
def update_transaction(tx_id: int, body: TransactionUpdate) -> dict:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Transakcja nie znaleziona")

        if body.category_id is not None:
            conn.execute(
                "UPDATE transactions SET category_id = ?, category_locked = 1 WHERE id = ?",
                (body.category_id, tx_id),
            )
        if body.notes is not None:
            conn.execute("UPDATE transactions SET notes = ? WHERE id = ?", (body.notes, tx_id))

        rule_applied = 0
        if body.create_rule_pattern and body.category_id is not None:
            conn.execute(
                """
                INSERT INTO category_rules (pattern, match_type, category_id, priority)
                VALUES (?, 'contains', ?, 92)
                """,
                (body.create_rule_pattern.strip(), body.category_id),
            )
            rule_applied = recategorize_all(conn, include_locked=False)

        updated = conn.execute(
            """
            SELECT t.*, c.name AS category_name, c.color AS category_color
            FROM transactions t
            LEFT JOIN categories c ON c.id = t.category_id
            WHERE t.id = ?
            """,
            (tx_id,),
        ).fetchone()
        return {"transaction": dict(updated), "recategorized_count": rule_applied}


# ---------------------------------------------------------------------------
# Budget, Bills & Installments (CSV)
# ---------------------------------------------------------------------------


@app.get("/api/budget")
def get_budget_matrix(year: Optional[int] = None) -> dict:
    with db_session() as conn:
        years = [
            r["year"]
            for r in conn.execute("SELECT DISTINCT year FROM budget_entries ORDER BY year ASC").fetchall()
        ]
        selected_year = year if year is not None else (2026 if 2026 in years else (years[-1] if years else datetime.now().year))

        rows = conn.execute(
            """
            SELECT b.*, c.name AS linked_category_name, c.color AS linked_category_color
            FROM budget_entries b
            LEFT JOIN categories c ON c.id = b.linked_category_id
            WHERE b.year = ?
            ORDER BY b.group_type, b.item_name, b.month
            """,
            (selected_year,),
        ).fetchall()

        items_map: dict[str, dict] = {}
        monthly_totals = {m: 0.0 for m in range(1, 13)}
        group_monthly: dict[str, dict[int, float]] = {
            g: {m: 0.0 for m in range(1, 13)} for g in ("fixed", "utility", "installment", "variable")
        }

        for r in rows:
            key = r["item_name"]
            if key not in items_map:
                items_map[key] = {
                    "item_name": r["item_name"],
                    "group_type": r["group_type"],
                    "linked_category_id": r["linked_category_id"],
                    "linked_category_name": r["linked_category_name"],
                    "months": {},
                    "year_total": 0.0,
                }
            m = r["month"]
            amt = round(r["amount"], 2)
            items_map[key]["months"][str(m)] = amt
            items_map[key]["year_total"] = round(items_map[key]["year_total"] + amt, 2)
            monthly_totals[m] = round(monthly_totals[m] + amt, 2)
            g = r["group_type"]
            if g in group_monthly:
                group_monthly[g][m] = round(group_monthly[g][m] + amt, 2)

        group_order = {"fixed": 1, "installment": 2, "utility": 3, "variable": 4}
        items = sorted(items_map.values(), key=lambda x: (group_order.get(x["group_type"], 9), x["item_name"].lower()))

        return {
            "year": selected_year,
            "available_years": years,
            "items": items,
            "monthly_totals": {str(k): v for k, v in monthly_totals.items()},
            "group_monthly": {g: {str(k): v for k, v in vmap.items()} for g, vmap in group_monthly.items()},
            "year_grand_total": round(sum(monthly_totals.values()), 2),
        }


@app.post("/api/budget/entry")
def upsert_budget_entry(body: BudgetEntryUpsert) -> dict:
    with db_session() as conn:
        if body.amount < 0:
            conn.execute(
                "DELETE FROM budget_entries WHERE year=? AND month=? AND item_name=?",
                (body.year, body.month, body.item_name.strip()),
            )
            return {"status": "deleted"}
        conn.execute(
            """
            INSERT INTO budget_entries (year, month, item_name, group_type, amount, linked_category_id, source, notes)
            VALUES (?, ?, ?, ?, ?, ?, 'manual', ?)
            ON CONFLICT(year, month, item_name) DO UPDATE SET
                group_type = excluded.group_type,
                amount = excluded.amount,
                linked_category_id = COALESCE(excluded.linked_category_id, budget_entries.linked_category_id),
                notes = excluded.notes
            """,
            (
                body.year,
                body.month,
                body.item_name.strip(),
                body.group_type,
                round(body.amount, 2),
                body.linked_category_id,
                body.notes,
            ),
        )
        return {"status": "saved"}


@app.get("/api/budget/installments")
def get_installments_schedule(ref_month: Optional[str] = None) -> dict:
    """Compute active & future installment schedules across all years (2025-2028)."""
    now_ym = ref_month or datetime.now().strftime("%Y-%m")
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT year, month, item_name, amount
            FROM budget_entries
            WHERE group_type = 'installment' AND amount > 0
            ORDER BY item_name, year, month
            """
        ).fetchall()

    by_item: dict[str, list[tuple[str, float]]] = defaultdict(list)
    timeline: dict[str, float] = defaultdict(float)
    for r in rows:
        ym = f"{r['year']:04d}-{r['month']:02d}"
        by_item[r["item_name"]].append((ym, float(r["amount"])))
        timeline[ym] = round(timeline[ym] + float(r["amount"]), 2)

    schedules = []
    total_remaining_all = 0.0
    current_month_total = 0.0
    for name, entries in sorted(by_item.items()):
        entries.sort(key=lambda x: x[0])
        paid = [e for e in entries if e[0] <= now_ym]
        remaining = [e for e in entries if e[0] > now_ym]
        rem_sum = round(sum(e[1] for e in remaining), 2)
        paid_sum = round(sum(e[1] for e in paid), 2)
        tot_sum = round(paid_sum + rem_sum, 2)
        cur_amt = next((e[1] for e in entries if e[0] == now_ym), 0.0)
        total_remaining_all += rem_sum
        current_month_total += cur_amt
        schedules.append(
            {
                "item_name": name,
                "start_month": entries[0][0],
                "end_month": entries[-1][0],
                "total_months": len(entries),
                "paid_months": len(paid),
                "remaining_months": len(remaining),
                "current_month_amount": round(cur_amt, 2),
                "paid_amount": paid_sum,
                "remaining_amount": rem_sum,
                "total_amount": tot_sum,
                "progress_pct": round((paid_sum / tot_sum * 100), 1) if tot_sum > 0 else 100.0,
                "active": len(remaining) > 0 or cur_amt > 0,
            }
        )

    timeline_list = [{"month": k, "total": v} for k, v in sorted(timeline.items())]
    return {
        "ref_month": now_ym,
        "current_month_total": round(current_month_total, 2),
        "total_remaining": round(total_remaining_all, 2),
        "schedules": schedules,
        "timeline": timeline_list,
    }


@app.get("/api/budget/plan-vs-actual")
def get_plan_vs_actual(month: str = Query("2026-11")) -> dict:
    """Compare planned CSV budget items & category limits against actual card spending for a given YYYY-MM."""
    yr, mo = map(int, month.split("-"))
    with db_session() as conn:
        # Planned from CSV grouped by linked category
        csv_rows = conn.execute(
            """
            SELECT COALESCE(c.name, b.item_name) AS label,
                   b.linked_category_id AS category_id,
                   COALESCE(c.color, '#64748b') AS color,
                   SUM(b.amount) AS planned_csv,
                   GROUP_CONCAT(b.item_name, ', ') AS csv_items
            FROM budget_entries b
            LEFT JOIN categories c ON c.id = b.linked_category_id
            WHERE b.year = ? AND b.month = ? AND b.group_type != 'installment'
            GROUP BY COALESCE(c.name, b.item_name)
            """,
            (yr, mo),
        ).fetchall()

        # Actual card spending by category for that month
        actual_rows = conn.execute(
            """
            SELECT c.id AS category_id, c.name, c.color, c.monthly_budget,
                   COALESCE(SUM(CASE WHEN t.amount > 0 THEN t.amount ELSE 0 END), 0) AS actual
            FROM categories c
            LEFT JOIN transactions t
              ON t.category_id = c.id AND t.section = 'D' AND substr(t.tx_date, 1, 7) = ?
            WHERE c.is_transfer = 0 AND c.is_income = 0
            GROUP BY c.id
            ORDER BY c.sort_order ASC
            """,
            (month,),
        ).fetchall()

        csv_by_cat = {r["category_id"]: dict(r) for r in csv_rows if r["category_id"] is not None}

        comparisons = []
        for ar in actual_rows:
            cid = ar["category_id"]
            csv_info = csv_by_cat.get(cid)
            planned = round(csv_info["planned_csv"], 2) if csv_info else (ar["monthly_budget"] or 0.0)
            actual = round(ar["actual"], 2)
            if planned == 0 and actual == 0:
                continue
            comparisons.append(
                {
                    "category_id": cid,
                    "category_name": ar["name"],
                    "color": ar["color"],
                    "planned": planned,
                    "planned_source": f"CSV ({csv_info['csv_items']})" if csv_info else "Limit kategorii",
                    "actual": actual,
                    "diff": round(planned - actual, 2),
                    "usage_pct": round((actual / planned * 100), 1) if planned > 0 else None,
                }
            )
        return {"month": month, "items": comparisons}


# ---------------------------------------------------------------------------
# Categories & Auto-Categorization Rules
# ---------------------------------------------------------------------------


@app.get("/api/categories")
def list_categories() -> list[dict]:
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT c.*,
                   (SELECT COUNT(*) FROM transactions t WHERE t.category_id = c.id AND t.section = 'D') AS tx_count,
                   (SELECT COUNT(*) FROM category_rules r WHERE r.category_id = c.id) AS rules_count
            FROM categories c
            ORDER BY c.sort_order ASC, c.name ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]


@app.post("/api/categories")
def create_category(body: CategoryCreate) -> dict:
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO categories (name, color, icon, monthly_budget, is_transfer, is_income)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (body.name.strip(), body.color, body.icon, body.monthly_budget, int(body.is_transfer), int(body.is_income)),
        )
        row = conn.execute("SELECT * FROM categories WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)


@app.patch("/api/categories/{cat_id}")
def update_category(cat_id: int, body: CategoryUpdate) -> dict:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM categories WHERE id = ?", (cat_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Kategoria nie znaleziona")
        fields = []
        vals: list[Any] = []
        for col in ("name", "color", "icon", "monthly_budget"):
            v = getattr(body, col)
            if v is not None:
                fields.append(f"{col} = ?")
                vals.append(v)
        if body.is_transfer is not None:
            fields.append("is_transfer = ?")
            vals.append(int(body.is_transfer))
        if fields:
            vals.append(cat_id)
            conn.execute(f"UPDATE categories SET {', '.join(fields)} WHERE id = ?", vals)
        updated = conn.execute("SELECT * FROM categories WHERE id = ?", (cat_id,)).fetchone()
        return dict(updated)


@app.get("/api/rules")
def list_rules() -> list[dict]:
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT r.*, c.name AS category_name, c.color AS category_color
            FROM category_rules r
            JOIN categories c ON c.id = r.category_id
            ORDER BY r.priority DESC, r.id ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]


@app.post("/api/rules")
def create_rule(body: RuleCreate) -> dict:
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO category_rules (pattern, match_type, category_id, priority)
            VALUES (?, ?, ?, ?)
            """,
            (body.pattern.strip(), body.match_type, body.category_id, body.priority),
        )
        updated = recategorize_all(conn, include_locked=False)
        row = conn.execute(
            """
            SELECT r.*, c.name AS category_name, c.color AS category_color
            FROM category_rules r
            JOIN categories c ON c.id = r.category_id
            WHERE r.id = ?
            """,
            (cur.lastrowid,),
        ).fetchone()
        return {"rule": dict(row), "recategorized_count": updated}


@app.delete("/api/rules/{rule_id}")
def delete_rule(rule_id: int) -> dict:
    with db_session() as conn:
        conn.execute("DELETE FROM category_rules WHERE id = ?", (rule_id,))
        return {"deleted": True}


@app.post("/api/rules/recategorize")
def trigger_recategorize(include_locked: bool = False) -> dict:
    with db_session() as conn:
        count = recategorize_all(conn, include_locked=include_locked)
        return {"updated": count}


# ---------------------------------------------------------------------------
# Receipts (Lidl & Biedronka) + Product & Price Analytics
# ---------------------------------------------------------------------------


@app.get("/api/receipts")
def list_receipts(store: Optional[str] = None) -> dict:
    with db_session() as conn:
        where = "WHERE r.store = ?" if store and store != "all" else ""
        params = [store] if store and store != "all" else []
        rows = conn.execute(
            f"""
            SELECT r.*, t.tx_date AS tx_date, t.description AS tx_description, t.amount AS tx_amount,
                   (SELECT COUNT(*) FROM receipt_items ri WHERE ri.receipt_id = r.id) AS items_count
            FROM receipts r
            LEFT JOIN transactions t ON t.id = r.matched_transaction_id
            {where}
            ORDER BY r.receipt_date DESC, r.id DESC
            """,
            params,
        ).fetchall()

        # Also return recent unmatched Lidl & Biedronka card transactions so user sees what's waiting
        unmatched = conn.execute(
            """
            SELECT t.id, t.tx_date, t.description, t.merchant_clean, t.amount,
                   CASE WHEN UPPER(t.description) LIKE '%LIDL%' THEN 'lidl' ELSE 'biedronka' END AS store
            FROM transactions t
            LEFT JOIN receipts r ON r.matched_transaction_id = t.id
            WHERE t.section = 'D' AND r.id IS NULL AND t.amount > 0
              AND (UPPER(t.description) LIKE '%LIDL%' OR UPPER(t.description) LIKE '%BIEDRONKA%')
            ORDER BY t.tx_date DESC
            LIMIT 60
            """
        ).fetchall()

        return {
            "receipts": [dict(r) for r in rows],
            "unmatched_card_visits": [dict(u) for u in unmatched],
        }


@app.get("/api/receipts/dashboard")
def receipts_dashboard(
    year: str = Query("2026", description="YYYY or 'all'"),
    month: str = Query("all", description="YYYY-MM or 'all'"),
    store: str = Query("all", description="all | lidl | biedronka"),
    category: Optional[str] = None,
    search: Optional[str] = None,
    product: Optional[str] = None,
    sort_by: str = Query("total_spent", description="total_spent | buy_count | avg_unit_price | total_discount"),
) -> dict:
    with db_session() as conn:
        years = [
            r["yr"]
            for r in conn.execute(
                "SELECT DISTINCT substr(receipt_date, 1, 4) AS yr FROM receipts ORDER BY yr DESC"
            ).fetchall()
        ]
        if year != "all" and years and year not in years:
            year = years[0]

        rec_where = ["1=1"]
        rec_params: list[Any] = []
        if month != "all":
            rec_where.append("substr(r.receipt_date, 1, 7) = ?")
            rec_params.append(month)
        elif year != "all":
            rec_where.append("substr(r.receipt_date, 1, 4) = ?")
            rec_params.append(year)
        if store != "all":
            rec_where.append("r.store = ?")
            rec_params.append(store)
        rec_where_sql = " AND ".join(rec_where)

        kpi_rows = conn.execute(
            f"""
            SELECT r.store,
                   COUNT(*) AS receipts_count,
                   ROUND(COALESCE(SUM(r.total_amount), 0), 2) AS total_amount,
                   ROUND(COALESCE(SUM(r.total_discount), 0), 2) AS total_discount,
                   SUM(CASE WHEN r.matched_transaction_id IS NOT NULL THEN 1 ELSE 0 END) AS matched_count
            FROM receipts r
            WHERE {rec_where_sql}
            GROUP BY r.store
            """,
            rec_params,
        ).fetchall()

        store_kpis = {r["store"]: dict(r) for r in kpi_rows}
        lidl_k = store_kpis.get("lidl", {"receipts_count": 0, "total_amount": 0.0, "total_discount": 0.0, "matched_count": 0})
        bied_k = store_kpis.get("biedronka", {"receipts_count": 0, "total_amount": 0.0, "total_discount": 0.0, "matched_count": 0})
        tot_amt = round(sum(r["total_amount"] for r in kpi_rows), 2)
        tot_disc = round(sum(r["total_discount"] for r in kpi_rows), 2)
        tot_cnt = sum(r["receipts_count"] for r in kpi_rows)
        tot_matched = sum(r["matched_count"] for r in kpi_rows)

        item_stats = conn.execute(
            f"""
            SELECT COUNT(*) AS lines_count,
                   COUNT(DISTINCT ri.normalized_name) AS unique_products
            FROM receipt_items ri
            JOIN receipts r ON r.id = ri.receipt_id
            WHERE {rec_where_sql}
            """,
            rec_params,
        ).fetchone()

        m_where = ["1=1"]
        m_params: list[Any] = []
        if year != "all":
            m_where.append("substr(r.receipt_date, 1, 4) = ?")
            m_params.append(year)
        elif month != "all":
            m_where.append("substr(r.receipt_date, 1, 4) = ?")
            m_params.append(month[:4])
        m_where_sql = " AND ".join(m_where)

        monthly_rows = conn.execute(
            f"""
            SELECT substr(r.receipt_date, 1, 7) AS ym,
                   r.store,
                   COUNT(*) AS cnt,
                   ROUND(COALESCE(SUM(r.total_amount), 0), 2) AS spent,
                   ROUND(COALESCE(SUM(r.total_discount), 0), 2) AS discount
            FROM receipts r
            WHERE {m_where_sql}
            GROUP BY ym, r.store
            ORDER BY ym ASC
            """,
            m_params,
        ).fetchall()

        monthly_map: dict[str, dict] = {}
        if year != "all":
            for m_num in range(1, 13):
                ym = f"{year}-{m_num:02d}"
                monthly_map[ym] = {
                    "month": ym,
                    "lidl": 0.0,
                    "biedronka": 0.0,
                    "other": 0.0,
                    "total": 0.0,
                    "lidl_count": 0,
                    "biedronka_count": 0,
                    "discount": 0.0,
                }
        for mr in monthly_rows:
            ym = mr["ym"]
            if ym not in monthly_map:
                monthly_map[ym] = {
                    "month": ym,
                    "lidl": 0.0,
                    "biedronka": 0.0,
                    "other": 0.0,
                    "total": 0.0,
                    "lidl_count": 0,
                    "biedronka_count": 0,
                    "discount": 0.0,
                }
            st = mr["store"] if mr["store"] in ("lidl", "biedronka") else "other"
            monthly_map[ym][st] = round(monthly_map[ym][st] + mr["spent"], 2)
            monthly_map[ym]["total"] = round(monthly_map[ym]["total"] + mr["spent"], 2)
            monthly_map[ym]["discount"] = round(monthly_map[ym]["discount"] + mr["discount"], 2)
            if st == "lidl":
                monthly_map[ym]["lidl_count"] += mr["cnt"]
            elif st == "biedronka":
                monthly_map[ym]["biedronka_count"] += mr["cnt"]
        monthly_series = [monthly_map[k] for k in sorted(monthly_map.keys())]

        cat_rows = conn.execute(
            f"""
            SELECT ri.product_category AS category,
                   ROUND(SUM(ri.total_price), 2) AS total_spent,
                   ROUND(SUM(ri.discount), 2) AS total_discount,
                   COUNT(*) AS items_count,
                   COUNT(DISTINCT ri.normalized_name) AS unique_products
            FROM receipt_items ri
            JOIN receipts r ON r.id = ri.receipt_id
            WHERE {rec_where_sql}
            GROUP BY ri.product_category
            ORDER BY total_spent DESC
            """,
            rec_params,
        ).fetchall()

        prod_where = [rec_where_sql]
        prod_params = list(rec_params)
        if category and category != "all":
            prod_where.append("ri.product_category = ?")
            prod_params.append(category)
        if search and search.strip():
            prod_where.append("(LOWER(ri.name) LIKE ? OR LOWER(ri.normalized_name) LIKE ?)")
            q = f"%{search.strip().lower()}%"
            prod_params.extend([q, q])
        prod_where_sql = " AND ".join(prod_where)

        order_col = {
            "total_spent": "total_spent DESC",
            "buy_count": "buy_count DESC, total_spent DESC",
            "avg_unit_price": "avg_unit_price DESC",
            "total_discount": "total_discount DESC, total_spent DESC",
        }.get(sort_by, "total_spent DESC")

        product_rows = conn.execute(
            f"""
            SELECT ri.normalized_name,
                   MIN(ri.name) AS display_name,
                   ri.product_category,
                   GROUP_CONCAT(DISTINCT r.store) AS stores,
                   COUNT(*) AS buy_count,
                   ROUND(SUM(ri.quantity), 2) AS total_qty,
                   MIN(ri.unit) AS unit,
                   ROUND(SUM(ri.total_price), 2) AS total_spent,
                   ROUND(SUM(ri.discount), 2) AS total_discount,
                   ROUND(AVG(ri.unit_price), 2) AS avg_unit_price,
                   ROUND(MIN(ri.unit_price), 2) AS min_unit_price,
                   ROUND(MAX(ri.unit_price), 2) AS max_unit_price,
                   MAX(r.receipt_date) AS last_bought
            FROM receipt_items ri
            JOIN receipts r ON r.id = ri.receipt_id
            WHERE {prod_where_sql}
            GROUP BY ri.normalized_name
            ORDER BY {order_col}
            LIMIT 250
            """,
            prod_params,
        ).fetchall()

        product_detail = None
        selected_prod = product.strip().lower() if product else (product_rows[0]["normalized_name"] if product_rows else None)
        if selected_prod:
            ph_rows = conn.execute(
                f"""
                SELECT r.receipt_date AS date, substr(r.receipt_date, 1, 7) AS ym,
                       r.store, r.store_name, ri.name, ri.quantity, ri.unit,
                       ri.unit_price, ri.total_price, ri.discount
                FROM receipt_items ri
                JOIN receipts r ON r.id = ri.receipt_id
                WHERE {m_where_sql} AND ri.normalized_name = ?
                ORDER BY r.receipt_date ASC, r.id ASC
                """,
                [*m_params, selected_prod],
            ).fetchall()

            prod_monthly: dict[str, dict] = {}
            if year != "all":
                for m_num in range(1, 13):
                    ym = f"{year}-{m_num:02d}"
                    prod_monthly[ym] = {"month": ym, "spent": 0.0, "qty": 0.0, "count": 0}
            for pr in ph_rows:
                ym = pr["ym"]
                if ym not in prod_monthly:
                    prod_monthly[ym] = {"month": ym, "spent": 0.0, "qty": 0.0, "count": 0}
                prod_monthly[ym]["spent"] = round(prod_monthly[ym]["spent"] + pr["total_price"], 2)
                prod_monthly[ym]["qty"] = round(prod_monthly[ym]["qty"] + pr["quantity"], 2)
                prod_monthly[ym]["count"] += 1

            product_detail = {
                "normalized_name": selected_prod,
                "display_name": ph_rows[0]["name"] if ph_rows else selected_prod,
                "purchases_count": len(ph_rows),
                "total_spent": round(sum(r["total_price"] for r in ph_rows), 2),
                "total_discount": round(sum(r["discount"] for r in ph_rows), 2),
                "history": [dict(r) for r in ph_rows],
                "monthly": [prod_monthly[k] for k in sorted(prod_monthly.keys())],
            }

        return {
            "year": year,
            "month": month,
            "store": store,
            "available_years": years,
            "kpis": {
                "total_spent": tot_amt,
                "total_discount": tot_disc,
                "receipts_count": tot_cnt,
                "avg_basket": round(tot_amt / tot_cnt, 2) if tot_cnt > 0 else 0.0,
                "matched_count": tot_matched,
                "lidl_spent": lidl_k["total_amount"],
                "lidl_count": lidl_k["receipts_count"],
                "lidl_discount": lidl_k["total_discount"],
                "lidl_avg": round(lidl_k["total_amount"] / lidl_k["receipts_count"], 2) if lidl_k["receipts_count"] > 0 else 0.0,
                "biedronka_spent": bied_k["total_amount"],
                "biedronka_count": bied_k["receipts_count"],
                "biedronka_discount": bied_k["total_discount"],
                "biedronka_avg": round(bied_k["total_amount"] / bied_k["receipts_count"], 2) if bied_k["receipts_count"] > 0 else 0.0,
                "items_lines": item_stats["lines_count"],
                "unique_products": item_stats["unique_products"],
            },
            "monthly_series": monthly_series,
            "by_category": [dict(r) for r in cat_rows],
            "products": [dict(r) for r in product_rows],
            "product_detail": product_detail,
        }


@app.get("/api/receipts/{receipt_id}")
def get_receipt_detail(receipt_id: int) -> dict:
    with db_session() as conn:
        rec = conn.execute(
            """
            SELECT r.*, t.tx_date AS tx_date, t.description AS tx_description, t.amount AS tx_amount
            FROM receipts r
            LEFT JOIN transactions t ON t.id = r.matched_transaction_id
            WHERE r.id = ?
            """,
            (receipt_id,),
        ).fetchone()
        if not rec:
            raise HTTPException(status_code=404, detail="Paragon nie znaleziony")
        items = conn.execute(
            "SELECT * FROM receipt_items WHERE receipt_id = ? ORDER BY id ASC", (receipt_id,)
        ).fetchall()
        return {"receipt": dict(rec), "items": [dict(i) for i in items]}


@app.delete("/api/receipts/{receipt_id}")
def delete_receipt(receipt_id: int) -> dict:
    with db_session() as conn:
        conn.execute("DELETE FROM receipts WHERE id = ?", (receipt_id,))
        return {"deleted": True}


@app.post("/api/receipts/manual")
def create_manual_receipt(body: ManualReceiptCreate) -> dict:
    from parsers.receipts import classify_product, normalize_product_name

    parsed = {
        "store": body.store,
        "external_id": f"{body.store}:manual:{body.receipt_date}:{body.total_amount:.2f}:{int(datetime.now().timestamp())}",
        "store_name": body.store_name or ("Lidl" if body.store == "lidl" else "Biedronka"),
        "receipt_date": body.receipt_date,
        "receipt_time": None,
        "total_amount": round(body.total_amount, 2),
        "total_discount": round(body.total_discount, 2),
        "payment_method": "Karta",
        "items": [
            {
                "name": it.name.strip(),
                "normalized_name": normalize_product_name(it.name),
                "quantity": it.quantity,
                "unit": it.unit,
                "unit_price": round(it.unit_price, 2),
                "total_price": round(it.total_price, 2),
                "discount": round(it.discount, 2),
                "product_category": classify_product(it.name),
            }
            for it in body.items
        ],
    }
    with db_session() as conn:
        return save_receipt(conn, parsed, raw_source="manual")


@app.post("/api/receipts/rematch")
def rematch_receipts_endpoint() -> dict:
    with db_session() as conn:
        matched = rematch_all_receipts(conn)
        return {"newly_matched": matched}


@app.get("/api/receipts/analytics/summary")
def receipts_analytics(product_query: Optional[str] = None) -> dict:
    with db_session() as conn:
        by_category = conn.execute(
            """
            SELECT ri.product_category AS category,
                   ROUND(SUM(ri.total_price), 2) AS total_spent,
                   ROUND(SUM(ri.discount), 2) AS total_discount,
                   COUNT(*) AS items_count
            FROM receipt_items ri
            GROUP BY ri.product_category
            ORDER BY total_spent DESC
            """
        ).fetchall()

        top_products = conn.execute(
            """
            SELECT ri.normalized_name,
                   MIN(ri.name) AS display_name,
                   ri.product_category,
                   COUNT(*) AS buy_count,
                   ROUND(SUM(ri.quantity), 2) AS total_qty,
                   ROUND(SUM(ri.total_price), 2) AS total_spent,
                   ROUND(AVG(ri.unit_price), 2) AS avg_unit_price,
                   ROUND(MIN(ri.unit_price), 2) AS min_unit_price,
                   ROUND(MAX(ri.unit_price), 2) AS max_unit_price
            FROM receipt_items ri
            GROUP BY ri.normalized_name
            ORDER BY total_spent DESC
            LIMIT 40
            """
        ).fetchall()

        store_totals = conn.execute(
            """
            SELECT store, COUNT(*) AS receipts_count,
                   ROUND(SUM(total_amount), 2) AS total_amount,
                   ROUND(SUM(total_discount), 2) AS total_discount
            FROM receipts
            GROUP BY store
            """
        ).fetchall()

        price_history = []
        if product_query:
            ph_rows = conn.execute(
                """
                SELECT r.receipt_date AS date, r.store, r.store_name,
                       ri.name, ri.unit_price, ri.quantity, ri.unit, ri.total_price, ri.discount
                FROM receipt_items ri
                JOIN receipts r ON r.id = ri.receipt_id
                WHERE ri.normalized_name = ? OR LOWER(ri.name) LIKE ?
                ORDER BY r.receipt_date ASC
                """,
                (product_query.lower().strip(), f"%{product_query.lower().strip()}%"),
            ).fetchall()
            price_history = [dict(r) for r in ph_rows]

        return {
            "by_category": [dict(r) for r in by_category],
            "top_products": [dict(r) for r in top_products],
            "store_totals": [dict(r) for r in store_totals],
            "price_history": price_history,
        }


# ---------------------------------------------------------------------------
# Direct Local Connectors (Lidl Plus & Moja Biedronka)
# ---------------------------------------------------------------------------


@app.get("/api/connectors/status")
def connectors_status() -> dict:
    with db_session() as conn:
        return {
            "lidl": lidl_conn.get_status(conn),
            "biedronka": biedronka_conn.get_status(conn),
            "auto_sync": auto_sync_state,
        }


@app.post("/api/connectors/auto-sync/run")
async def trigger_auto_sync_now() -> dict:
    return await run_auto_sync_once()


@app.post("/api/connectors/lidl/pkce/start")
def lidl_pkce_start(body: LidlPkceStart) -> dict:
    with db_session() as conn:
        return lidl_conn.start_pkce_auth(conn, country=body.country)


@app.post("/api/connectors/lidl/pkce/complete")
async def lidl_pkce_complete(body: LidlPkceComplete) -> dict:
    with db_session() as conn:
        try:
            return await lidl_conn.complete_pkce_auth(conn, body.callback_url)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/connectors/lidl/token")
def lidl_save_token(body: LidlManualToken) -> dict:
    with db_session() as conn:
        return lidl_conn.save_manual_token(
            conn,
            refresh_token=body.refresh_token,
            access_token=body.access_token,
            country=body.country,
        )


@app.post("/api/connectors/lidl/sync")
async def lidl_sync(max_pages: int = 20, since_date: Optional[str] = "2026-01-01") -> dict:
    with db_session() as conn:
        try:
            return await lidl_conn.sync_receipts(conn, max_pages=max_pages, since_date=since_date)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/connectors/lidl")
def lidl_disconnect() -> dict:
    with db_session() as conn:
        lidl_conn.disconnect(conn)
        return {"disconnected": True}


@app.post("/api/connectors/biedronka/session")
def biedronka_save_session(body: BiedronkaSessionConfig) -> dict:
    with db_session() as conn:
        return biedronka_conn.save_session_config(
            conn,
            bearer_token=body.bearer_token,
            cookie=body.cookie,
            receipts_url=body.receipts_url,
        )


@app.post("/api/connectors/biedronka/browser/start")
async def biedronka_browser_start() -> dict:
    try:
        return await biedronka_conn.launch_browser_login()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/connectors/biedronka/browser/scan")
async def biedronka_browser_scan() -> dict:
    try:
        return await biedronka_conn.trigger_browser_scan()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/connectors/biedronka/browser/fill")
async def biedronka_browser_fill(body: BiedronkaFillRequest) -> dict:
    with db_session() as conn:
        return await biedronka_conn.fill_browser_credentials(
            conn,
            username=body.username,
            password=body.password,
            remember=body.remember,
        )


@app.post("/api/connectors/biedronka/browser/type")
async def biedronka_browser_type(body: BiedronkaTypeRequest) -> dict:
    try:
        return await biedronka_conn.type_browser_text(body.text)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/connectors/biedronka/credentials")
def biedronka_clear_credentials() -> dict:
    with db_session() as conn:
        return biedronka_conn.clear_credentials(conn)


@app.post("/api/connectors/biedronka/browser/stop")
async def biedronka_browser_stop() -> dict:
    return await biedronka_conn.close_browser_login()


@app.post("/api/connectors/biedronka/keepalive")
async def biedronka_keepalive_now() -> dict:
    with db_session() as conn:
        return await biedronka_conn.keepalive_ping(conn)


@app.post("/api/connectors/biedronka/sync")
async def biedronka_sync(
    begin_date: Optional[str] = "2026-01-01",
    end_date: Optional[str] = None,
    max_pages: int = 20,
) -> dict:
    with db_session() as conn:
        try:
            return await biedronka_conn.sync_receipts(
                conn, begin_date=begin_date, end_date=end_date, max_pages=max_pages
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/connectors/biedronka")
def biedronka_disconnect() -> dict:
    with db_session() as conn:
        biedronka_conn.disconnect(conn)
        return {"disconnected": True}


# ---------------------------------------------------------------------------
# Incomes & Investments
# ---------------------------------------------------------------------------


@app.get("/api/incomes")
def list_incomes() -> list[dict]:
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM incomes ORDER BY date DESC, id DESC").fetchall()
        return [dict(r) for r in rows]


@app.post("/api/incomes")
def create_income(body: IncomeCreate) -> dict:
    yr, mo = map(int, body.date.split("-")[:2])
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO incomes (date, year, month, source_name, amount, category, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (body.date, yr, mo, body.source_name.strip(), round(body.amount, 2), body.category, body.notes),
        )
        row = conn.execute("SELECT * FROM incomes WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)


@app.delete("/api/incomes/{inc_id}")
def delete_income(inc_id: int) -> dict:
    with db_session() as conn:
        conn.execute("DELETE FROM incomes WHERE id = ?", (inc_id,))
        return {"deleted": True}


@app.get("/api/investments")
def list_investments() -> dict:
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM investments ORDER BY current_value DESC, name ASC").fetchall()
        items = []
        total_invested = 0.0
        total_value = 0.0
        by_type: dict[str, float] = defaultdict(float)

        for r in rows:
            d = dict(r)
            contribs = conn.execute(
                "SELECT * FROM investment_contributions WHERE investment_id = ? ORDER BY date DESC",
                (r["id"],),
            ).fetchall()
            d["contributions"] = [dict(c) for c in contribs]
            d["profit_pln"] = round(d["current_value"] - d["invested_amount"], 2)
            d["profit_pct"] = (
                round((d["profit_pln"] / d["invested_amount"]) * 100, 2)
                if d["invested_amount"] > 0
                else 0.0
            )
            total_invested += d["invested_amount"]
            total_value += d["current_value"]
            by_type[d["asset_type"]] = round(by_type[d["asset_type"]] + d["current_value"], 2)
            items.append(d)

        etf_data = _compute_etf_portfolio(conn)
        for p in etf_data["portfolios"]:
            total_invested += p["cost_pln"]
            total_value += p["value_pln"]
            by_type[f"ETF ({p['portfolio']})"] = round(by_type[f"ETF ({p['portfolio']})"] + p["value_pln"], 2)

        return {
            "items": items,
            "etf": etf_data,
            "summary": {
                "total_invested": round(total_invested, 2),
                "total_value": round(total_value, 2),
                "total_profit_pln": round(total_value - total_invested, 2),
                "total_profit_pct": (
                    round(((total_value - total_invested) / total_invested) * 100, 2)
                    if total_invested > 0
                    else 0.0
                ),
                "allocation": [{"asset_type": k, "value": v} for k, v in sorted(by_type.items(), key=lambda x: x[1], reverse=True)],
            },
        }


@app.get("/api/investments/etf")
def get_etf_portfolio() -> dict:
    with db_session() as conn:
        return _compute_etf_portfolio(conn)


@app.post("/api/investments/etf/lots")
def add_etf_lot(body: EtfLotCreate) -> dict:
    ys = resolve_yahoo_symbol(body.ticker)
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO etf_lots (
                purchase_date, date_label, portfolio, ticker, yahoo_symbol,
                currency, units, buy_price, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                body.purchase_date,
                body.date_label or body.purchase_date,
                body.portfolio.strip().upper(),
                body.ticker.strip().upper(),
                ys,
                body.currency.strip().upper(),
                body.units,
                body.buy_price,
                body.notes,
            ),
        )
        return {"id": cur.lastrowid, "status": "created"}


@app.delete("/api/investments/etf/lots/{lot_id}")
def delete_etf_lot(lot_id: int) -> dict:
    with db_session() as conn:
        conn.execute("DELETE FROM etf_lots WHERE id = ?", (lot_id,))
        return {"deleted": True}


@app.post("/api/investments/etf/refresh-quotes")
async def refresh_etf_quotes() -> dict:
    with db_session() as conn:
        res = await market_data.refresh_all_market_quotes(conn)
        return {"refresh": res, "etf": _compute_etf_portfolio(conn)}


@app.post("/api/investments")
def create_investment(body: InvestmentCreate) -> dict:
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO investments (name, asset_type, ticker, currency, invested_amount, current_value, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                body.name.strip(),
                body.asset_type,
                body.ticker.strip(),
                body.currency,
                round(body.invested_amount, 2),
                round(body.current_value, 2),
                body.notes,
            ),
        )
        row = conn.execute("SELECT * FROM investments WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)


@app.patch("/api/investments/{inv_id}")
def update_investment(inv_id: int, body: InvestmentUpdate) -> dict:
    with db_session() as conn:
        fields = []
        vals: list[Any] = []
        for col in ("name", "asset_type", "ticker", "invested_amount", "current_value", "notes"):
            v = getattr(body, col)
            if v is not None:
                fields.append(f"{col} = ?")
                vals.append(round(v, 2) if isinstance(v, float) else v)
        if fields:
            fields.append("updated_at = datetime('now')")
            vals.append(inv_id)
            conn.execute(f"UPDATE investments SET {', '.join(fields)} WHERE id = ?", vals)
        row = conn.execute("SELECT * FROM investments WHERE id = ?", (inv_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Inwestycja nie znaleziona")
        return dict(row)


@app.post("/api/investments/{inv_id}/contributions")
def add_contribution(inv_id: int, body: ContributionCreate) -> dict:
    with db_session() as conn:
        inv = conn.execute("SELECT * FROM investments WHERE id = ?", (inv_id,)).fetchone()
        if not inv:
            raise HTTPException(status_code=404, detail="Inwestycja nie znaleziona")
        conn.execute(
            """
            INSERT INTO investment_contributions (investment_id, date, amount, value_after, notes)
            VALUES (?, ?, ?, ?, ?)
            """,
            (inv_id, body.date, round(body.amount, 2), body.value_after, body.notes),
        )
        new_invested = round(inv["invested_amount"] + body.amount, 2)
        new_value = round(body.value_after, 2) if body.value_after is not None else round(inv["current_value"] + body.amount, 2)
        conn.execute(
            "UPDATE investments SET invested_amount = ?, current_value = ?, updated_at = datetime('now') WHERE id = ?",
            (new_invested, new_value, inv_id),
        )
        return {"invested_amount": new_invested, "current_value": new_value}


@app.delete("/api/investments/{inv_id}")
def delete_investment(inv_id: int) -> dict:
    with db_session() as conn:
        conn.execute("DELETE FROM investments WHERE id = ?", (inv_id,))
        return {"deleted": True}


# ---------------------------------------------------------------------------
# Monthly Summary Reports (Deterministic + Optional Gemini AI / Agent)
# ---------------------------------------------------------------------------


@app.get("/api/reports")
def list_monthly_reports() -> dict:
    with db_session() as conn:
        saved_rows = conn.execute(
            "SELECT month, metrics_json, ai_summary, ai_source, generated_at, updated_at FROM monthly_reports ORDER BY month DESC"
        ).fetchall()
        saved_map = {}
        saved_list = []
        for r in saved_rows:
            m = json.loads(r["metrics_json"])
            summary_item = {
                "month": r["month"],
                "month_label": m.get("month_label") or reports_svc.month_label_pl(r["month"]),
                "card_spent": (m.get("card") or {}).get("spent", 0.0),
                "card_diff_pct": (m.get("card") or {}).get("spent_diff_pct"),
                "groceries_spent": (m.get("groceries") or {}).get("total_spent", 0.0),
                "groceries_discount": (m.get("groceries") or {}).get("total_discount", 0.0),
                "has_ai_summary": bool((r["ai_summary"] or "").strip()),
                "ai_source": r["ai_source"],
                "updated_at": r["updated_at"],
            }
            saved_map[r["month"]] = summary_item
            saved_list.append(summary_item)

        # Collect all months present in either card transactions or receipts
        months_rows = conn.execute(
            """
            SELECT DISTINCT ym FROM (
                SELECT substr(tx_date, 1, 7) AS ym FROM transactions WHERE section = 'D'
                UNION
                SELECT substr(receipt_date, 1, 7) AS ym FROM receipts
            ) WHERE ym IS NOT NULL AND length(ym) = 7
            ORDER BY ym DESC
            """
        ).fetchall()
        available_months = [r["ym"] for r in months_rows]

        gcfg = reports_svc.get_gemini_config(conn)
        gcfg.pop("_api_key", None)

        return {
            "reports": saved_list,
            "available_months": available_months,
            "gemini": gcfg,
        }


@app.post("/api/reports/gemini-config")
def set_gemini_config(body: GeminiConfigUpdate) -> dict:
    with db_session() as conn:
        return reports_svc.save_gemini_config(conn, api_key=body.api_key, model=body.model)


@app.delete("/api/reports/gemini-config")
def del_gemini_config() -> dict:
    with db_session() as conn:
        return reports_svc.clear_gemini_config(conn)


@app.get("/api/reports/{month}")
def get_monthly_report(month: str) -> dict:
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM monthly_reports WHERE month = ?", (month,)
        ).fetchone()
        if not row:
            # Return live preview without saving yet
            metrics = reports_svc.build_monthly_metrics(conn, month)
            return {
                "month": month,
                "saved": False,
                "metrics": metrics,
                "ai_summary": "",
                "ai_source": "none",
                "updated_at": None,
            }
        return {
            "month": row["month"],
            "saved": True,
            "metrics": json.loads(row["metrics_json"]),
            "ai_summary": row["ai_summary"] or "",
            "ai_source": row["ai_source"],
            "generated_at": row["generated_at"],
            "updated_at": row["updated_at"],
        }


@app.post("/api/reports/{month}/generate")
async def generate_monthly_report(
    month: str,
    use_ai: bool = Query(True),
) -> dict:
    with db_session() as conn:
        return await reports_svc.generate_and_save_report(conn, month, use_ai=use_ai)


@app.post("/api/reports/{month}/ai-summary")
def update_report_ai_summary(month: str, body: ReportAiSummaryUpdate) -> dict:
    with db_session() as conn:
        row = conn.execute("SELECT month FROM monthly_reports WHERE month = ?", (month,)).fetchone()
        if not row:
            metrics = reports_svc.build_monthly_metrics(conn, month)
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            conn.execute(
                """
                INSERT INTO monthly_reports (month, metrics_json, ai_summary, ai_source, generated_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (month, json.dumps(metrics, ensure_ascii=False), body.ai_summary.strip(), body.ai_source, now_str, now_str),
            )
        else:
            conn.execute(
                """
                UPDATE monthly_reports
                SET ai_summary = ?, ai_source = ?, updated_at = datetime('now')
                WHERE month = ?
                """,
                (body.ai_summary.strip(), body.ai_source, month),
            )
        return {"month": month, "ai_source": body.ai_source, "saved": True}


@app.get("/api/reports/{month}/markdown")
def export_monthly_report_markdown(month: str) -> PlainTextResponse:
    with db_session() as conn:
        row = conn.execute("SELECT metrics_json, ai_summary FROM monthly_reports WHERE month = ?", (month,)).fetchone()
        if row:
            metrics = json.loads(row["metrics_json"])
            ai_summary = row["ai_summary"] or ""
        else:
            metrics = reports_svc.build_monthly_metrics(conn, month)
            ai_summary = ""
        md = reports_svc.render_report_markdown(metrics, ai_summary)
        return PlainTextResponse(
            content=md,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="raport-{month}.md"'},
        )


# ---------------------------------------------------------------------------
# Universal File Upload & Folder Scan
# ---------------------------------------------------------------------------


@app.post("/api/import/scan-folder")
async def api_scan_folder() -> dict:
    res = scan_budget_folder()
    # Auto-generate monthly report for any newly imported Pekao PDF statement
    generated_reports = []
    for pdf_res in res.get("pdfs") or []:
        if (pdf_res.get("inserted") or 0) > 0 and pdf_res.get("period_start"):
            ym = str(pdf_res["period_start"])[:7]
            with db_session() as conn:
                await reports_svc.generate_and_save_report(conn, ym, use_ai=True)
            generated_reports.append(ym)
    res["reports_generated"] = generated_reports
    return res


@app.post("/api/import/upload")
async def upload_files(
    files: list[UploadFile] = File(...),
    store_hint: Optional[str] = Query(None),
) -> dict:
    summary: dict[str, Any] = {
        "pdfs": [],
        "csvs": [],
        "receipts": [],
        "reports_generated": [],
        "errors": [],
    }
    months_to_report: list[str] = []

    with db_session() as conn:
        for uf in files:
            fname = uf.filename or "plik"
            suffix = Path(fname).suffix.lower()
            content = await uf.read()
            try:
                if suffix == ".csv":
                    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as tf:
                        tf.write(content)
                        tmp_path = Path(tf.name)
                    try:
                        dest = BUDGET_DATA_DIR / fname
                        dest.write_bytes(content)
                        if is_etf_csv(tmp_path):
                            res = import_etf_csv(conn, tmp_path)
                        else:
                            res = import_budget_csv(conn, tmp_path)
                        res["filename"] = fname
                        summary["csvs"].append(res)
                    finally:
                        tmp_path.unlink(missing_ok=True)

                elif suffix == ".pdf":
                    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
                        tf.write(content)
                        tmp_path = Path(tf.name)
                    try:
                        head = subprocess.check_output(
                            ["pdftotext", "-f", "1", "-l", "1", str(tmp_path), "-"]
                        ).decode("utf-8", errors="replace")
                        if "Bank Pekao" in head or "Wyciąg z rachunku karty" in head:
                            # Persist copy to BUDGET_DATA_DIR if not already there
                            dest = BUDGET_DATA_DIR / fname
                            if not dest.exists():
                                dest.write_bytes(content)
                            res = import_pekao_pdf(conn, tmp_path, filename_override=fname)
                            summary["pdfs"].append(res)
                            if res.get("period_start"):
                                ym = str(res["period_start"])[:7]
                                if ym not in months_to_report:
                                    months_to_report.append(ym)
                        else:
                            parsed = parse_polish_receipt_pdf(tmp_path, store_hint=store_hint)
                            res = save_receipt(conn, parsed, raw_source="pdf_import")
                            res["filename"] = fname
                            summary["receipts"].append(res)
                    finally:
                        tmp_path.unlink(missing_ok=True)

                elif suffix == ".json":
                    data = json.loads(content.decode("utf-8"))
                    records = data if isinstance(data, list) else [data]
                    for rec in records:
                        if not isinstance(rec, dict):
                            continue
                        parsed = _detect_and_parse_receipt_json(rec, store_hint=store_hint)
                        res = save_receipt(conn, parsed, raw_source="json_import", raw_payload=rec)
                        res["filename"] = fname
                        summary["receipts"].append(res)
                else:
                    summary["errors"].append(f"{fname}: nieobsługiwane rozszerzenie ({suffix})")
            except Exception as exc:
                summary["errors"].append(f"{fname}: {exc}")

        rematch_all_receipts(conn)

    # Automatically generate monthly report(s) for newly uploaded Bank Pekao statement(s)
    for ym in months_to_report:
        try:
            with db_session() as conn:
                rep = await reports_svc.generate_and_save_report(conn, ym, use_ai=True)
            summary["reports_generated"].append(
                {"month": ym, "ai_source": rep.get("ai_source"), "ai_error": rep.get("ai_error")}
            )
        except Exception as exc:
            summary["errors"].append(f"Raport {ym}: {exc}")

    return summary


# ---------------------------------------------------------------------------
# Serve Built Frontend (SPA)
# ---------------------------------------------------------------------------

FRONTEND_DIST = APP_DIR / "frontend" / "dist"
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str) -> FileResponse:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Endpoint nie istnieje")
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(FRONTEND_DIST / "index.html"))
