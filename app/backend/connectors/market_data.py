from __future__ import annotations

import sqlite3
import time
from typing import Optional

import httpx


async def fetch_nbp_rate(client: httpx.AsyncClient, currency: str = "EUR") -> Optional[float]:
    code = currency.strip().lower()
    if code == "pln":
        return 1.0
    try:
        r = await client.get(
            f"https://api.nbp.pl/api/exchangerates/rates/a/{code}/?format=json",
            headers={"User-Agent": "Mozilla/5.0"},
        )
        if r.status_code == 200:
            data = r.json()
            rates = data.get("rates") or []
            if rates and rates[0].get("mid"):
                return float(rates[0]["mid"])
    except Exception:
        return None
    return None


async def fetch_yahoo_quote(client: httpx.AsyncClient, yahoo_symbol: str) -> Optional[tuple[float, str]]:
    try:
        r = await client.get(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{yahoo_symbol}?interval=1d&range=5d",
            headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"},
        )
        if r.status_code == 200:
            data = r.json()
            result = (data.get("chart") or {}).get("result") or []
            if result:
                meta = result[0].get("meta") or {}
                price = meta.get("regularMarketPrice") or meta.get("chartPreviousClose")
                cur = str(meta.get("currency") or "EUR").upper()
                if price is not None:
                    return float(price), cur
    except Exception:
        return None
    return None


async def refresh_all_market_quotes(conn: sqlite3.Connection) -> dict:
    """Refresh live Yahoo Finance quotes for all held ETF symbols and NBP FX rates."""
    symbols = [
        (r["yahoo_symbol"], r["currency"])
        for r in conn.execute("SELECT DISTINCT yahoo_symbol, currency FROM etf_lots").fetchall()
    ]
    currencies = {c.upper() for _, c in symbols if c.upper() != "PLN"}
    currencies.add("EUR")

    updated: dict[str, dict] = {}
    errors: list[str] = []
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")

    async with httpx.AsyncClient(timeout=12.0) as client:
        for cur in sorted(currencies):
            rate = await fetch_nbp_rate(client, cur)
            if rate is not None:
                sym = f"{cur}PLN"
                conn.execute(
                    """
                    INSERT INTO market_quotes (symbol, price, currency, source, updated_at)
                    VALUES (?, ?, 'PLN', 'NBP', ?)
                    ON CONFLICT(symbol) DO UPDATE SET
                        price = excluded.price,
                        source = excluded.source,
                        updated_at = excluded.updated_at
                    """,
                    (sym, round(rate, 4), now_str),
                )
                updated[sym] = {"price": round(rate, 4), "currency": "PLN", "source": "NBP"}
            else:
                errors.append(f"NBP {cur}/PLN")

        for ysym, default_cur in symbols:
            res = await fetch_yahoo_quote(client, ysym)
            if res is not None:
                price, cur = res
                conn.execute(
                    """
                    INSERT INTO market_quotes (symbol, price, currency, source, updated_at)
                    VALUES (?, ?, ?, 'Yahoo Finance', ?)
                    ON CONFLICT(symbol) DO UPDATE SET
                        price = excluded.price,
                        currency = excluded.currency,
                        source = excluded.source,
                        updated_at = excluded.updated_at
                    """,
                    (ysym, round(price, 4), cur or default_cur, now_str),
                )
                updated[ysym] = {"price": round(price, 4), "currency": cur or default_cur, "source": "Yahoo Finance"}
            else:
                errors.append(f"Yahoo {ysym}")

    return {"updated": updated, "errors": errors, "updated_at": now_str}


def load_quotes_map(conn: sqlite3.Connection) -> dict[str, dict]:
    rows = conn.execute("SELECT * FROM market_quotes").fetchall()
    return {r["symbol"]: dict(r) for r in rows}
