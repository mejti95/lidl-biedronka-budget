from __future__ import annotations

import hashlib
import re
import sqlite3
from pathlib import Path
from typing import Optional

import csv

TICKER_TO_YAHOO = {
    "WEBN": "WEBN.DE",
    "VWCE": "VWCE.DE",
    "IWDA": "IWDA.AS",
    "EUNL": "EUNL.DE",
    "SXR8": "SXR8.DE",
    "CSPX": "CSPX.L",
    "ISAC": "ISAC.L",
    "SPYI": "SPYI.DE",
    "VUAA": "VUAA.DE",
    "EQQQ": "EQQQ.DE",
    "EMIM": "EMIM.AS",
}


def resolve_yahoo_symbol(ticker: str) -> str:
    t = ticker.strip().upper()
    if "." in t:
        return t
    return TICKER_TO_YAHOO.get(t, f"{t}.DE")


def _parse_num(raw: str) -> Optional[float]:
    s = (
        raw.strip()
        .replace("\xa0", "")
        .replace(" ", "")
        .replace("€", "")
        .replace("zł", "")
        .replace("%", "")
        .replace(",", ".")
    )
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _parse_date_label(label: str) -> str:
    s = label.strip()
    # Exact DD.MM.YYYY
    m = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", s)
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    # YYYY-MM-DD
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return s
    # Range like 02.2026-03.2026 -> use end month 2026-03-01 for chronological sorting
    m_rng = re.search(r"(\d{2})\.(\d{4})\s*-\s*(\d{2})\.(\d{4})", s)
    if m_rng:
        return f"{m_rng.group(4)}-{m_rng.group(3)}-01"
    m_my = re.search(r"(\d{2})\.(\d{4})", s)
    if m_my:
        return f"{m_my.group(2)}-{m_my.group(1)}-01"
    return "2026-01-01"


def is_etf_csv(csv_path: Path) -> bool:
    try:
        with open(csv_path, "r", encoding="utf-8-sig") as f:
            head = f.readline().lower()
        return "portfel" in head and "ticker" in head
    except Exception:
        return False


def import_etf_csv(conn: sqlite3.Connection, csv_path: Path) -> dict:
    """
    Parse ETF purchase CSV (supports single table or side-by-side tables like IKE | IKZE in 'Budżet - ETF.csv').
    """
    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))

    if not rows:
        return {"filename": csv_path.name, "inserted": 0, "skipped": 0, "lots_found": 0}

    header = rows[0]
    # Detect every table block starting with "Data" followed by "Portfel", "Ticker"
    blocks: list[dict] = []
    for idx, cell in enumerate(header):
        if cell.strip().lower() == "data":
            nxt = [c.strip().lower() for c in header[idx : idx + 6]]
            if len(nxt) >= 5 and "portfel" in nxt[1] and "ticker" in nxt[2]:
                currency = "EUR"
                if "pln" in nxt[3]:
                    currency = "PLN"
                elif "usd" in nxt[3]:
                    currency = "USD"
                blocks.append({"start": idx, "currency": currency, "raw_lots": []})

    # Also grab fallback price/FX from the CSV if present (e.g. "Cena WEBN (EUR)","€13,21")
    csv_prices: dict[str, float] = {}
    csv_fx_samples: list[float] = []

    for r_idx, row in enumerate(rows[1:], start=2):
        # Scan side metadata cells for "Cena <TICKER>"
        for ci in range(len(row) - 1):
            m_p = re.search(r"cena\s+([A-Z0-9.]+)", row[ci].strip(), flags=re.I)
            if m_p:
                pv = _parse_num(row[ci + 1])
                if pv and pv > 0:
                    csv_prices[m_p.group(1).upper()] = pv

        for b_idx, blk in enumerate(blocks):
            st = blk["start"]
            if len(row) < st + 5:
                continue
            date_lbl = row[st].strip()
            portfolio = row[st + 1].strip().upper()
            ticker = row[st + 2].strip().upper()
            buy_price = _parse_num(row[st + 3])
            units = _parse_num(row[st + 4])
            if not date_lbl or not portfolio or not ticker or buy_price is None or units is None or units <= 0:
                continue
            if date_lbl.lower().startswith("suma") or portfolio.lower().startswith("suma"):
                continue

            # Optional current price & FX inference from CSV columns (st+5 = current EUR, st+6 = profit EUR, st+8 = profit PLN)
            if len(row) > st + 5:
                cur_p = _parse_num(row[st + 5])
                if cur_p and cur_p > 0:
                    csv_prices.setdefault(ticker, cur_p)
            if len(row) > st + 8:
                p_eur = _parse_num(row[st + 6])
                p_pln = _parse_num(row[st + 8])
                if p_eur and p_pln and abs(p_eur) > 1.0:
                    csv_fx_samples.append(p_pln / p_eur)

            blk["raw_lots"].append(
                {
                    "row_num": r_idx,
                    "block_idx": b_idx,
                    "date_label": date_lbl,
                    "purchase_date": _parse_date_label(date_lbl),
                    "portfolio": portfolio,
                    "ticker": ticker,
                    "currency": blk["currency"],
                    "units": units,
                    "buy_price": buy_price,
                }
            )

    # Smart cleanup: in side-by-side tables (e.g. left=IKE, right=IKZE), fix a single typo row
    # if a block is overwhelmingly one portfolio (>= 75% of >= 4 rows) and the other block holds the other portfolio.
    if len(blocks) >= 2:
        for blk in blocks:
            lots = blk["raw_lots"]
            if len(lots) >= 4:
                counts: dict[str, int] = {}
                for l in lots:
                    counts[l["portfolio"]] = counts.get(l["portfolio"], 0) + 1
                dominant, dom_cnt = max(counts.items(), key=lambda kv: kv[1])
                if dom_cnt >= len(lots) - 1 and dom_cnt / len(lots) >= 0.75:
                    for l in lots:
                        if l["portfolio"] != dominant:
                            l["portfolio"] = dominant

    # Seed fallback quotes if market_quotes doesn't have fresher live data
    for ticker, price in csv_prices.items():
        ys = resolve_yahoo_symbol(ticker)
        conn.execute(
            """
            INSERT OR IGNORE INTO market_quotes (symbol, price, currency, source)
            VALUES (?, ?, 'EUR', 'csv_fallback')
            """,
            (ys, round(price, 4)),
        )
    if csv_fx_samples:
        avg_fx = round(sum(csv_fx_samples) / len(csv_fx_samples), 4)
        conn.execute(
            """
            INSERT OR IGNORE INTO market_quotes (symbol, price, currency, source)
            VALUES ('EURPLN', ?, 'PLN', 'csv_fallback')
            """,
            (avg_fx,),
        )

    inserted = 0
    skipped = 0
    total_lots = 0
    for blk in blocks:
        for lot in blk["raw_lots"]:
            total_lots += 1
            ys = resolve_yahoo_symbol(lot["ticker"])
            key = f"{lot['block_idx']}|{lot['date_label']}|{lot['portfolio']}|{lot['ticker']}|{lot['units']:.4f}|{lot['buy_price']:.4f}"
            dhash = hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]
            res = conn.execute(
                """
                INSERT OR IGNORE INTO etf_lots (
                    purchase_date, date_label, portfolio, ticker, yahoo_symbol,
                    currency, units, buy_price, dedup_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    lot["purchase_date"],
                    lot["date_label"],
                    lot["portfolio"],
                    lot["ticker"],
                    ys,
                    lot["currency"],
                    lot["units"],
                    lot["buy_price"],
                    dhash,
                ),
            )
            if res.rowcount > 0:
                inserted += 1
            else:
                skipped += 1

    return {
        "filename": csv_path.name,
        "lots_found": total_lots,
        "inserted": inserted,
        "skipped": skipped,
        "blocks": len(blocks),
    }
