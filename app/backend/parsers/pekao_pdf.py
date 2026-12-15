from __future__ import annotations

import hashlib
import re
import sqlite3
import subprocess
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .categorizer import clean_merchant_name, get_fallback_category_id, load_rules, match_category

TX_LINE_RE = re.compile(
    r"^\s*(\d{2}/\d{2}/\d{4})\s+(\d{2}/\d{2}/\d{4})\s+(\S+)\s+(.+?)\s+(-?\d+\.\d{2})\s*$"
)
PERIOD_RE = re.compile(r"za okres\s+(\d{2}/\d{2}/\d{4})\s*[–\-]\s*(\d{2}/\d{2}/\d{4})")
DUE_RE = re.compile(r"Termin płatności\s+(\d{2}/\d{2}/\d{4})")
CARD_RE = re.compile(r"Karta Kredytowa[^0-9]*(\d{4}\*+\d{4})")


def _pl_date_to_iso(d: str) -> str:
    dd, mm, yyyy = d.split("/")
    return f"{yyyy}-{mm}-{dd}"


def _extract_amount(text: str, label: str) -> Optional[float]:
    m = re.search(rf"{re.escape(label)}\s+(-?\d[\d\s]*\.\d{{2}})", text)
    if not m:
        return None
    return float(m.group(1).replace(" ", ""))


@dataclass
class ParsedTransaction:
    section: str
    tx_date: str
    booking_date: str
    tx_type: str
    description: str
    merchant_clean: str
    amount: float
    dedup_hash: str


@dataclass
class ParsedStatement:
    filename: str
    period_start: Optional[str]
    period_end: Optional[str]
    payment_due: Optional[str]
    card_number: Optional[str]
    credit_limit: Optional[float]
    opening_balance: Optional[float]
    credits_total: Optional[float]
    debits_total: Optional[float]
    closing_balance: Optional[float]
    pdf_section_d_sum: Optional[float]
    transactions: list[ParsedTransaction]


def parse_pekao_pdf(pdf_path: Path, filename_override: Optional[str] = None) -> ParsedStatement:
    raw = subprocess.check_output(["pdftotext", "-layout", str(pdf_path), "-"]).decode(
        "utf-8", errors="replace"
    )
    filename = filename_override or pdf_path.name

    period_m = PERIOD_RE.search(raw)
    period_start = _pl_date_to_iso(period_m.group(1)) if period_m else None
    period_end = _pl_date_to_iso(period_m.group(2)) if period_m else None

    due_m = DUE_RE.search(raw)
    payment_due = _pl_date_to_iso(due_m.group(1)) if due_m else None

    card_m = CARD_RE.search(raw)
    card_number = card_m.group(1) if card_m else None

    credit_limit = _extract_amount(raw, "Wysokość limitu")
    opening_balance = _extract_amount(raw, "Saldo początkowe")
    credits_total = _extract_amount(raw, "Uznania ogółem")
    debits_total = _extract_amount(raw, "Obciążenia ogółem")
    closing_balance = _extract_amount(raw, "Saldo końcowe")

    section = None
    pdf_section_d_sum: Optional[float] = None
    transactions: list[ParsedTransaction] = []
    occ_counter: dict[tuple, int] = defaultdict(int)

    for line in raw.splitlines():
        if "C. Historia transakcji na rachunku kart" in line:
            section = "C"
            continue
        if "D. Historia transakcji kartami wydanymi do rachunku" in line:
            section = "D"
            continue
        if section == "D" and line.strip().startswith("SUMA"):
            m_sum = re.search(r"(-?\d+\.\d{2})", line)
            if m_sum:
                pdf_section_d_sum = float(m_sum.group(1))
            section = None
            continue
        if section not in ("C", "D"):
            continue

        m = TX_LINE_RE.match(line)
        if not m:
            continue
        tx_date = _pl_date_to_iso(m.group(1))
        booking_date = _pl_date_to_iso(m.group(2))
        tx_type = m.group(3).strip()
        desc = re.sub(r"\s+", " ", m.group(4)).strip()
        amount = float(m.group(5))

        key = (filename, section, tx_date, booking_date, tx_type, desc, f"{amount:.2f}")
        occ = occ_counter[key]
        occ_counter[key] += 1
        dedup_hash = hashlib.sha256(f"{key}|{occ}".encode("utf-8")).hexdigest()[:32]

        transactions.append(
            ParsedTransaction(
                section=section,
                tx_date=tx_date,
                booking_date=booking_date,
                tx_type=tx_type,
                description=desc,
                merchant_clean=clean_merchant_name(desc),
                amount=amount,
                dedup_hash=dedup_hash,
            )
        )

    return ParsedStatement(
        filename=filename,
        period_start=period_start,
        period_end=period_end,
        payment_due=payment_due,
        card_number=card_number,
        credit_limit=credit_limit,
        opening_balance=opening_balance,
        credits_total=credits_total,
        debits_total=debits_total,
        closing_balance=closing_balance,
        pdf_section_d_sum=pdf_section_d_sum,
        transactions=transactions,
    )


def import_pekao_pdf(
    conn: sqlite3.Connection, pdf_path: Path, filename_override: Optional[str] = None
) -> dict:
    parsed = parse_pekao_pdf(pdf_path, filename_override=filename_override)
    sec_d_txs = [t for t in parsed.transactions if t.section == "D"]
    calc_d_sum = round(sum(t.amount for t in sec_d_txs), 2)

    existing = conn.execute(
        "SELECT id FROM statements WHERE filename = ?", (parsed.filename,)
    ).fetchone()

    if existing:
        stmt_id = existing["id"]
        conn.execute(
            """
            UPDATE statements
            SET period_start=?, period_end=?, payment_due=?, card_number=?,
                credit_limit=?, opening_balance=?, credits_total=?, debits_total=?,
                closing_balance=?, parsed_sum=?, tx_count=?, imported_at=datetime('now')
            WHERE id=?
            """,
            (
                parsed.period_start,
                parsed.period_end,
                parsed.payment_due,
                parsed.card_number,
                parsed.credit_limit,
                parsed.opening_balance,
                parsed.credits_total,
                parsed.debits_total,
                parsed.closing_balance,
                calc_d_sum,
                len(parsed.transactions),
                stmt_id,
            ),
        )
    else:
        cur = conn.execute(
            """
            INSERT INTO statements (
                filename, period_start, period_end, payment_due, card_number,
                credit_limit, opening_balance, credits_total, debits_total,
                closing_balance, parsed_sum, tx_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                parsed.filename,
                parsed.period_start,
                parsed.period_end,
                parsed.payment_due,
                parsed.card_number,
                parsed.credit_limit,
                parsed.opening_balance,
                parsed.credits_total,
                parsed.debits_total,
                parsed.closing_balance,
                calc_d_sum,
                len(parsed.transactions),
            ),
        )
        stmt_id = cur.lastrowid

    rules = load_rules(conn)
    fallback_id = get_fallback_category_id(conn)

    inserted = 0
    skipped = 0
    for tx in parsed.transactions:
        cat_id = match_category(tx.description, tx.tx_type, rules, fallback_id)
        res = conn.execute(
            """
            INSERT OR IGNORE INTO transactions (
                statement_id, section, tx_date, booking_date, tx_type,
                description, merchant_clean, amount, category_id, dedup_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                stmt_id,
                tx.section,
                tx.tx_date,
                tx.booking_date,
                tx.tx_type,
                tx.description,
                tx.merchant_clean,
                tx.amount,
                cat_id,
                tx.dedup_hash,
            ),
        )
        if res.rowcount > 0:
            inserted += 1
        else:
            skipped += 1

    checksum_diff = (
        round(calc_d_sum - parsed.pdf_section_d_sum, 2)
        if parsed.pdf_section_d_sum is not None
        else 0.0
    )

    return {
        "filename": parsed.filename,
        "statement_id": stmt_id,
        "period_start": parsed.period_start,
        "period_end": parsed.period_end,
        "transactions_found": len(parsed.transactions),
        "inserted": inserted,
        "skipped": skipped,
        "section_d_sum": calc_d_sum,
        "pdf_sum": parsed.pdf_section_d_sum,
        "checksum_ok": abs(checksum_diff) < 0.01,
    }
