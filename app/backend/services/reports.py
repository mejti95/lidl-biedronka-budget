from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime
from typing import Any, Optional

import httpx

MONTHS_PL = {
    1: "Styczeń", 2: "Luty", 3: "Marzec", 4: "Kwiecień",
    5: "Maj", 6: "Czerwiec", 7: "Lipiec", 8: "Sierpień",
    9: "Wrzesień", 10: "Październik", 11: "Listopad", 12: "Grudzień",
}


def prev_month_str(ym: str) -> str:
    yr, mo = map(int, ym.split("-"))
    if mo == 1:
        return f"{yr - 1:04d}-12"
    return f"{yr:04d}-{mo - 1:02d}"


def month_label_pl(ym: str) -> str:
    yr, mo = map(int, ym.split("-"))
    return f"{MONTHS_PL.get(mo, str(mo))} {yr}"


def _pct_delta(cur: float, prev: float) -> Optional[float]:
    if prev <= 0:
        return None
    return round(((cur - prev) / prev) * 100.0, 1)


def get_gemini_config(conn: sqlite3.Connection) -> dict:
    row = conn.execute(
        "SELECT config_json FROM connector_configs WHERE provider = 'gemini'"
    ).fetchone()
    cfg = {}
    if row:
        try:
            cfg = json.loads(row["config_json"])
        except Exception:
            cfg = {}
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    api_key = str(cfg.get("api_key") or env_key).strip()
    model = str(cfg.get("model") or os.environ.get("GEMINI_MODEL") or "gemini-2.5-flash").strip()
    return {
        "configured": bool(api_key),
        "source": "db" if cfg.get("api_key") else ("env" if env_key else "none"),
        "model": model,
        "_api_key": api_key,
    }


def save_gemini_config(conn: sqlite3.Connection, api_key: Optional[str], model: Optional[str]) -> dict:
    row = conn.execute(
        "SELECT config_json FROM connector_configs WHERE provider = 'gemini'"
    ).fetchone()
    cfg = json.loads(row["config_json"]) if row else {}
    if api_key is not None and api_key.strip():
        cfg["api_key"] = api_key.strip()
    if model is not None and model.strip():
        cfg["model"] = model.strip()
    conn.execute(
        """
        INSERT INTO connector_configs (provider, config_json, updated_at)
        VALUES ('gemini', ?, datetime('now'))
        ON CONFLICT(provider) DO UPDATE SET
            config_json = excluded.config_json,
            updated_at = datetime('now')
        """,
        (json.dumps(cfg, ensure_ascii=False),),
    )
    out = get_gemini_config(conn)
    out.pop("_api_key", None)
    return out


def clear_gemini_config(conn: sqlite3.Connection) -> dict:
    conn.execute("DELETE FROM connector_configs WHERE provider = 'gemini'")
    out = get_gemini_config(conn)
    out.pop("_api_key", None)
    return out


def build_monthly_metrics(conn: sqlite3.Connection, ym: str) -> dict:
    """Compute a comprehensive deterministic financial & grocery report snapshot for YYYY-MM."""
    yr, mo = map(int, ym.split("-"))
    prev_ym = prev_month_str(ym)

    def _card_summary(target_ym: str) -> dict:
        rows = conn.execute(
            """
            SELECT t.id, t.tx_date, t.tx_type, t.description, t.merchant_clean, t.amount,
                   COALESCE(c.name, 'Inne') AS cat_name,
                   COALESCE(c.color, '#94a3b8') AS cat_color,
                   c.monthly_budget,
                   COALESCE(c.is_transfer, 0) AS is_transfer
            FROM transactions t
            LEFT JOIN categories c ON c.id = t.category_id
            WHERE t.section = 'D' AND substr(t.tx_date, 1, 7) = ?
            """,
            (target_ym,),
        ).fetchall()
        spent = 0.0
        cashback = 0.0
        revolut = 0.0
        dt_fees = 0.0
        tx_count = 0
        cats: dict[str, dict] = {}
        non_transfer_txs = []
        for r in rows:
            amt = float(r["amount"])
            desc_up = r["description"].upper()
            if "REVOLUT" in desc_up:
                revolut += amt
            if "PROWIZJA" in r["tx_type"].upper() or "PROWIZJA" in desc_up:
                dt_fees += amt
            if r["is_transfer"]:
                continue
            tx_count += 1
            if amt < 0:
                cashback += abs(amt)
            else:
                spent += amt
                non_transfer_txs.append(dict(r))
            cname = r["cat_name"]
            if cname not in cats:
                cats[cname] = {
                    "name": cname,
                    "color": r["cat_color"],
                    "monthly_budget": r["monthly_budget"],
                    "amount": 0.0,
                    "count": 0,
                }
            cats[cname]["amount"] = round(cats[cname]["amount"] + amt, 2)
            cats[cname]["count"] += 1

        top_txs = sorted(non_transfer_txs, key=lambda x: x["amount"], reverse=True)[:8]
        return {
            "spent": round(spent, 2),
            "cashback": round(cashback, 2),
            "net_spent": round(spent - cashback, 2),
            "tx_count": tx_count,
            "revolut": round(revolut, 2),
            "dt_fees": round(dt_fees, 2),
            "cats": cats,
            "top_txs": [
                {
                    "date": x["tx_date"],
                    "merchant": x["merchant_clean"],
                    "category": x["cat_name"],
                    "amount": round(x["amount"], 2),
                }
                for x in top_txs
            ],
        }

    cur_card = _card_summary(ym)
    prev_card = _card_summary(prev_ym)

    # Category MoM comparison
    all_cat_names = set(cur_card["cats"].keys()) | set(prev_card["cats"].keys())
    categories_mom = []
    for cname in all_cat_names:
        c_now = cur_card["cats"].get(cname)
        c_prev = prev_card["cats"].get(cname)
        amt_now = c_now["amount"] if c_now else 0.0
        amt_prev = c_prev["amount"] if c_prev else 0.0
        if amt_now <= 0 and amt_prev <= 0:
            continue
        budget = (c_now or c_prev)["monthly_budget"]
        categories_mom.append(
            {
                "name": cname,
                "color": (c_now or c_prev)["color"],
                "current": round(amt_now, 2),
                "previous": round(amt_prev, 2),
                "diff_pln": round(amt_now - amt_prev, 2),
                "diff_pct": _pct_delta(amt_now, amt_prev),
                "count": c_now["count"] if c_now else 0,
                "budget": budget,
                "over_budget": bool(budget and budget > 0 and amt_now > budget),
            }
        )
    categories_mom.sort(key=lambda x: x["current"], reverse=True)

    # Planned budget & installments (CSV)
    b_rows = conn.execute(
        "SELECT group_type, item_name, amount FROM budget_entries WHERE year=? AND month=?",
        (yr, mo),
    ).fetchall()
    budget_groups = {"fixed": 0.0, "installment": 0.0, "utility": 0.0, "variable": 0.0}
    installments_active = []
    for br in b_rows:
        g = br["group_type"]
        if g in budget_groups:
            budget_groups[g] = round(budget_groups[g] + br["amount"], 2)
        if g == "installment" and br["amount"] > 0:
            installments_active.append({"name": br["item_name"], "amount": round(br["amount"], 2)})
    csv_total = round(sum(budget_groups.values()), 2)

    # Incomes for the month
    income_total = round(
        conn.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM incomes WHERE year=? AND month=?",
            (yr, mo),
        ).fetchone()[0],
        2,
    )

    # Receipts (Lidl & Biedronka) for this month and previous month
    def _receipts_summary(target_ym: str) -> dict:
        rows = conn.execute(
            """
            SELECT store, COUNT(*) AS cnt,
                   ROUND(COALESCE(SUM(total_amount), 0), 2) AS spent,
                   ROUND(COALESCE(SUM(total_discount), 0), 2) AS discount
            FROM receipts
            WHERE substr(receipt_date, 1, 7) = ?
            GROUP BY store
            """,
            (target_ym,),
        ).fetchall()
        by_s = {r["store"]: dict(r) for r in rows}
        lidl = by_s.get("lidl", {"cnt": 0, "spent": 0.0, "discount": 0.0})
        bied = by_s.get("biedronka", {"cnt": 0, "spent": 0.0, "discount": 0.0})
        tot_s = round(sum(r["spent"] for r in rows), 2)
        tot_d = round(sum(r["discount"] for r in rows), 2)
        tot_c = sum(r["cnt"] for r in rows)
        return {
            "total_spent": tot_s,
            "total_discount": tot_d,
            "receipts_count": tot_c,
            "avg_basket": round(tot_s / tot_c, 2) if tot_c else 0.0,
            "lidl_spent": lidl["spent"],
            "lidl_count": lidl["cnt"],
            "lidl_discount": lidl["discount"],
            "biedronka_spent": bied["spent"],
            "biedronka_count": bied["cnt"],
            "biedronka_discount": bied["discount"],
        }

    cur_rec = _receipts_summary(ym)
    prev_rec = _receipts_summary(prev_ym)

    food_cats = [
        dict(r)
        for r in conn.execute(
            """
            SELECT ri.product_category AS category,
                   ROUND(SUM(ri.total_price), 2) AS spent,
                   ROUND(SUM(ri.discount), 2) AS discount,
                   COUNT(*) AS items_count
            FROM receipt_items ri
            JOIN receipts r ON r.id = ri.receipt_id
            WHERE substr(r.receipt_date, 1, 7) = ?
            GROUP BY ri.product_category
            ORDER BY spent DESC
            """,
            (ym,),
        ).fetchall()
    ]

    top_products = [
        dict(r)
        for r in conn.execute(
            """
            SELECT ri.normalized_name, MIN(ri.name) AS display_name,
                   ri.product_category, COUNT(*) AS buy_count,
                   ROUND(SUM(ri.total_price), 2) AS spent,
                   ROUND(AVG(ri.unit_price), 2) AS avg_price
            FROM receipt_items ri
            JOIN receipts r ON r.id = ri.receipt_id
            WHERE substr(r.receipt_date, 1, 7) = ?
            GROUP BY ri.normalized_name
            ORDER BY spent DESC
            LIMIT 10
            """,
            (ym,),
        ).fetchall()
    ]

    # Price movers: products bought this month compared with earlier months of the same year
    price_movers = [
        dict(r)
        for r in conn.execute(
            """
            WITH cur_p AS (
                SELECT ri.normalized_name, MIN(ri.name) AS display_name,
                       AVG(ri.unit_price) AS cur_avg, COUNT(*) AS cur_cnt
                FROM receipt_items ri
                JOIN receipts r ON r.id = ri.receipt_id
                WHERE substr(r.receipt_date, 1, 7) = ? AND ri.unit_price > 0
                GROUP BY ri.normalized_name
            ),
            earlier_p AS (
                SELECT ri.normalized_name,
                       AVG(ri.unit_price) AS prev_avg, COUNT(*) AS prev_cnt
                FROM receipt_items ri
                JOIN receipts r ON r.id = ri.receipt_id
                WHERE substr(r.receipt_date, 1, 7) < ? AND substr(r.receipt_date, 1, 4) = ? AND ri.unit_price > 0
                GROUP BY ri.normalized_name
                HAVING prev_cnt >= 2
            )
            SELECT c.display_name,
                   ROUND(e.prev_avg, 2) AS earlier_avg,
                   ROUND(c.cur_avg, 2) AS month_avg,
                   ROUND(((c.cur_avg - e.prev_avg) / e.prev_avg) * 100.0, 1) AS change_pct
            FROM cur_p c
            JOIN earlier_p e ON e.normalized_name = c.normalized_name
            WHERE ABS(((c.cur_avg - e.prev_avg) / e.prev_avg) * 100.0) >= 8.0
            ORDER BY ABS(change_pct) DESC
            LIMIT 8
            """,
            (ym, ym, str(yr)),
        ).fetchall()
    ]

    # ETF purchases made during this month
    etf_month_rows = conn.execute(
        """
        SELECT portfolio, ticker, units, buy_price, currency
        FROM etf_lots
        WHERE substr(purchase_date, 1, 7) = ?
        """,
        (ym,),
    ).fetchall()
    etf_bought_units = round(sum(float(r["units"]) for r in etf_month_rows), 4)
    etf_bought_eur = round(sum(float(r["units"]) * float(r["buy_price"]) for r in etf_month_rows), 2)

    # Deterministic highlights & anomalies (works 100% offline even without AI)
    highlights: list[dict] = []
    spend_delta = _pct_delta(cur_card["spent"], prev_card["spent"])
    if spend_delta is not None:
        if spend_delta > 12:
            highlights.append(
                {
                    "level": "warning",
                    "title": f"Wydatki z karty wzrosły o +{spend_delta}% m/m",
                    "detail": f"{cur_card['spent']:.2f} zł wobec {prev_card['spent']:.2f} zł w {month_label_pl(prev_ym)} (+{cur_card['spent'] - prev_card['spent']:.2f} zł).",
                }
            )
        elif spend_delta < -8:
            highlights.append(
                {
                    "level": "good",
                    "title": f"Spadek wydatków z karty o {spend_delta}% m/m",
                    "detail": f"Wydałeś o {prev_card['spent'] - cur_card['spent']:.2f} zł mniej niż w {month_label_pl(prev_ym)}.",
                }
            )
    if cur_card["dt_fees"] > 0:
        highlights.append(
            {
                "level": "warning",
                "title": f"Prowizje DT za doładowania: {cur_card['dt_fees']:.2f} zł",
                "detail": f"W tym miesiącu karta Pekao naliczyła {cur_card['dt_fees']:.2f} zł prowizji (przy doładowaniach Revolut {cur_card['revolut']:.2f} zł).",
            }
        )
    over_cats = [c for c in categories_mom if c["over_budget"]]
    if over_cats:
        names = ", ".join(f"{c['name']} ({c['current']:.0f}/{c['budget']:.0f} zł)" for c in over_cats[:3])
        highlights.append(
            {
                "level": "warning",
                "title": f"Przekroczony limit w {len(over_cats)} kategoriach",
                "detail": names,
            }
        )
    if cur_rec["total_discount"] > 0:
        highlights.append(
            {
                "level": "good",
                "title": f"Rabaty w Lidl Plus i Biedronce: {cur_rec['total_discount']:.2f} zł",
                "detail": f"Lidl: {cur_rec['lidl_discount']:.2f} zł ({cur_rec['lidl_count']} wizyt) · Biedronka: {cur_rec['biedronka_discount']:.2f} zł ({cur_rec['biedronka_count']} wizyt).",
            }
        )
    if etf_bought_units > 0:
        highlights.append(
            {
                "level": "good",
                "title": f"Dokupiono {etf_bought_units:g} szt. ETF ({etf_bought_eur:.2f} €)",
                "detail": "Konsekwentne wpłaty na IKE / IKZE w tym miesiącu.",
            }
        )

    return {
        "month": ym,
        "month_label": month_label_pl(ym),
        "prev_month": prev_ym,
        "prev_month_label": month_label_pl(prev_ym),
        "card": {
            "spent": cur_card["spent"],
            "prev_spent": prev_card["spent"],
            "spent_diff_pln": round(cur_card["spent"] - prev_card["spent"], 2),
            "spent_diff_pct": spend_delta,
            "cashback": cur_card["cashback"],
            "net_spent": cur_card["net_spent"],
            "tx_count": cur_card["tx_count"],
            "revolut": cur_card["revolut"],
            "dt_fees": cur_card["dt_fees"],
            "top_transactions": cur_card["top_txs"],
        },
        "categories_mom": categories_mom,
        "budget": {
            "csv_total": csv_total,
            "fixed": budget_groups["fixed"],
            "installments": budget_groups["installment"],
            "utilities": budget_groups["utility"],
            "variable": budget_groups["variable"],
            "active_installments": installments_active,
        },
        "income_total": income_total,
        "groceries": {
            **cur_rec,
            "prev_total_spent": prev_rec["total_spent"],
            "diff_pct": _pct_delta(cur_rec["total_spent"], prev_rec["total_spent"]),
            "by_category": food_cats,
            "top_products": top_products,
            "price_movers": price_movers,
        },
        "etf_month": {
            "units_bought": etf_bought_units,
            "cost_eur": etf_bought_eur,
            "lots": [dict(r) for r in etf_month_rows],
        },
        "highlights": highlights,
    }


async def generate_gemini_commentary(metrics: dict, api_key: str, model: str = "gemini-2.5-flash") -> str:
    """Generate a concise, practical Polish financial commentary via Gemini API using ONLY anonymized aggregate stats."""
    compact_payload = {
        "miesiac": metrics["month_label"],
        "poprzedni_miesiac": metrics["prev_month_label"],
        "karta": {
            "wydatki_pln": metrics["card"]["spent"],
            "poprzedni_pln": metrics["card"]["prev_spent"],
            "zmiana_pct": metrics["card"]["spent_diff_pct"],
            "zwroty_cashback_pln": metrics["card"]["cashback"],
            "prowizje_dt_revolut_pln": metrics["card"]["dt_fees"],
            "top_wydatki": metrics["card"]["top_transactions"][:5],
        },
        "kategorie_top6": [
            {
                "kategoria": c["name"],
                "kwota": c["current"],
                "poprzedni": c["previous"],
                "zmiana_pct": c["diff_pct"],
                "limit": c["budget"],
            }
            for c in metrics["categories_mom"][:6]
        ],
        "budzet_csv": {
            "raty_pln": metrics["budget"]["installments"],
            "rachunki_stale_pln": metrics["budget"]["fixed"],
            "media_pln": metrics["budget"]["utilities"],
        },
        "zakupy_lidl_biedronka": {
            "lacznie_pln": metrics["groceries"]["total_spent"],
            "zmiana_pct": metrics["groceries"]["diff_pct"],
            "rabaty_pln": metrics["groceries"]["total_discount"],
            "lidl_pln": metrics["groceries"]["lidl_spent"],
            "biedronka_pln": metrics["groceries"]["biedronka_spent"],
            "top_kategorie_spozywcze": metrics["groceries"]["by_category"][:5],
            "zmiany_cen_produktow": metrics["groceries"]["price_movers"][:5],
        },
        "inwestycje_etf_miesiac": metrics["etf_month"],
    }

    prompt = (
        "Jesteś osobistym doradcą finansowym użytkownika. Na podstawie poniższych zagregowanych danych "
        "za zakończony miesiąc napisz konkretny, rzeczowy raport po polsku w formacie Markdown (ok. 180–260 słów).\n"
        "Struktura:\n"
        "1. **Ocena miesiąca** (2–3 zdania podsumowania vs poprzedni miesiąc).\n"
        "2. **Co poszło dobrze** (2–3 punkty z konkretnymi kwotami).\n"
        "3. **Na co zwrócić uwagę i gdzie można oszczędzić** (2–3 konkretne, praktyczne punkty z liczbami).\n"
        "Nie wymyślaj danych spoza JSON-a, pisz bezpośrednio i bez lania wody.\n\n"
        f"DANE JSON:\n{json.dumps(compact_payload, ensure_ascii=False)}"
    )

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    async with httpx.AsyncClient(timeout=30.0) as client:
        r = await client.post(
            url,
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.4, "maxOutputTokens": 900},
            },
        )
        if r.status_code != 200:
            raise ValueError(f"Gemini API HTTP {r.status_code}: {r.text[:250]}")
        data = r.json()
        candidates = data.get("candidates") or []
        parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
        text = "".join(str(p.get("text") or "") for p in parts).strip()
        if not text:
            raise ValueError("Gemini API zwróciło pustą odpowiedź.")
        return text


def render_report_markdown(metrics: dict, ai_summary: str = "") -> str:
    lines = [
        f"# Raport miesięczny: {metrics['month_label']}",
        "",
        "## Podsumowanie",
        f"- **Wydatki z karty (bez transferów):** {metrics['card']['spent']:.2f} zł "
        f"(vs {metrics['card']['prev_spent']:.2f} zł w {metrics['prev_month_label']}, "
        f"{metrics['card']['spent_diff_pct'] if metrics['card']['spent_diff_pct'] is not None else 'brak danych'}%)",
        f"- **Cashback i zwroty:** -{metrics['card']['cashback']:.2f} zł",
        f"- **Rachunki stałe i raty (CSV):** {metrics['budget']['csv_total']:.2f} zł "
        f"(w tym raty: {metrics['budget']['installments']:.2f} zł)",
        f"- **Zakupy Lidl & Biedronka (paragony):** {metrics['groceries']['total_spent']:.2f} zł "
        f"({metrics['groceries']['receipts_count']} wizyt, rabaty: {metrics['groceries']['total_discount']:.2f} zł)",
        f"- **Zakupy ETF w miesiącu:** {metrics['etf_month']['units_bought']:g} szt. ({metrics['etf_month']['cost_eur']:.2f} €)",
        "",
    ]
    if ai_summary:
        lines.extend(["## Komentarz i rekomendacje", ai_summary, ""])
    if metrics["highlights"]:
        lines.append("## Kluczowe obserwacje")
        for h in metrics["highlights"]:
            lines.append(f"- **{h['title']}** — {h['detail']}")
        lines.append("")
    lines.append("## Kategorie wydatków (vs poprzedni miesiąc)")
    for c in metrics["categories_mom"]:
        pct = f"{c['diff_pct']:+.1f}%" if c["diff_pct"] is not None else "—"
        lines.append(f"- **{c['name']}**: {c['current']:.2f} zł (poprzednio {c['previous']:.2f} zł, {pct})")
    lines.append("")
    if metrics["card"]["top_transactions"]:
        lines.append("## Największe pojedyncze wydatki")
        for t in metrics["card"]["top_transactions"]:
            lines.append(f"- `{t['date']}` **{t['merchant']}** ({t['category']}): {t['amount']:.2f} zł")
    return "\n".join(lines)


async def generate_and_save_report(
    conn: sqlite3.Connection,
    ym: str,
    use_ai: bool = True,
    preserve_agent_summary: bool = False,
) -> dict:
    metrics = build_monthly_metrics(conn, ym)
    existing = conn.execute(
        "SELECT ai_summary, ai_source FROM monthly_reports WHERE month = ?", (ym,)
    ).fetchone()

    ai_summary = existing["ai_summary"] if existing else ""
    ai_source = existing["ai_source"] if existing else "none"
    ai_error = None

    if use_ai and not (preserve_agent_summary and ai_source == "agent" and ai_summary):
        gcfg = get_gemini_config(conn)
        if gcfg["configured"]:
            try:
                ai_summary = await generate_gemini_commentary(metrics, gcfg["_api_key"], gcfg["model"])
                ai_source = "gemini"
            except Exception as exc:
                ai_error = str(exc)

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        """
        INSERT INTO monthly_reports (month, metrics_json, ai_summary, ai_source, generated_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(month) DO UPDATE SET
            metrics_json = excluded.metrics_json,
            ai_summary = excluded.ai_summary,
            ai_source = excluded.ai_source,
            updated_at = excluded.updated_at
        """,
        (ym, json.dumps(metrics, ensure_ascii=False), ai_summary, ai_source, now_str, now_str),
    )
    return {
        "month": ym,
        "metrics": metrics,
        "ai_summary": ai_summary,
        "ai_source": ai_source,
        "ai_error": ai_error,
        "updated_at": now_str,
    }
