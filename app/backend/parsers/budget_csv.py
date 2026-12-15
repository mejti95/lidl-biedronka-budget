from __future__ import annotations

import csv
import re
import sqlite3
from pathlib import Path
from typing import Optional

MONTH_NAMES_PL = {
    "styczeń": 1,
    "luty": 2,
    "marzec": 3,
    "kwiecień": 4,
    "maj": 5,
    "czerwiec": 6,
    "lipiec": 7,
    "sierpień": 8,
    "wrzesień": 9,
    "październik": 10,
    "listopad": 11,
    "grudzień": 12,
}

UTILITY_KEYWORDS = ("prąd", "gaz", "woda", "paliwo")
INSTALLMENT_KEYWORDS = ("rata", "raty")
VARIABLE_KEYWORDS = ("zakupy",)

ITEM_TO_CATEGORY_NAME = {
    "zakupy": "Zakupy spożywcze",
    "paliwo": "Auto i Paliwo",
    "streaming": "Streaming i Subskrypcje",
    "prąd": "Rachunki i Media",
    "gaz": "Rachunki i Media",
    "woda": "Rachunki i Media",
    "internet": "Rachunki i Media",
    "abonament telefony": "Rachunki i Media",
    "szambo": "Rachunki i Media",
    "opłaty wspólnota": "Rachunki i Media",
}


def _parse_pl_float(val: str) -> Optional[float]:
    s = val.strip().replace("\xa0", "").replace(" ", "").replace("zł", "").replace(",", ".")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _classify_item(name: str) -> str:
    low = name.strip().lower()
    if any(low.startswith(k) or f" {k}" in low for k in INSTALLMENT_KEYWORDS):
        return "installment"
    if any(k in low for k in UTILITY_KEYWORDS):
        return "utility"
    if any(k in low for k in VARIABLE_KEYWORDS):
        return "variable"
    return "fixed"


def import_budget_csv(conn: sqlite3.Connection, csv_path: Path) -> dict:
    cat_map = {
        row["name"]: row["id"]
        for row in conn.execute("SELECT id, name FROM categories").fetchall()
    }

    current_year: Optional[int] = None
    upserted = 0
    years_seen: set[int] = set()
    items_seen: set[str] = set()

    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        for row in reader:
            if not row or all(not c.strip() for c in row):
                continue

            first = row[0].strip()

            # Year header row e.g. "2024,styczeń,luty,..."
            if re.fullmatch(r"20\d{2}", first):
                current_year = int(first)
                years_seen.add(current_year)
                continue

            if current_year is None:
                continue

            # Skip summary rows ("Suma:" or empty first cell with totals)
            if not first or first.lower().startswith("suma"):
                continue

            item_name = first
            group_type = _classify_item(item_name)
            linked_cat_name = ITEM_TO_CATEGORY_NAME.get(item_name.lower())
            linked_cat_id = cat_map.get(linked_cat_name) if linked_cat_name else None

            # Columns 1..N represent months starting from Jan of current_year.
            # Notice in the user's 2026 section, installment rows extend past col 12 into 2027/2028!
            for col_idx in range(1, len(row)):
                val = _parse_pl_float(row[col_idx])
                if val is None:
                    continue
                if val == 0.0 and group_type != "utility":
                    continue

                month_offset = col_idx - 1  # 0 = Jan of current_year
                target_year = current_year + (month_offset // 12)
                target_month = (month_offset % 12) + 1

                years_seen.add(target_year)
                items_seen.add(item_name)

                conn.execute(
                    """
                    INSERT INTO budget_entries (
                        year, month, item_name, group_type, amount, linked_category_id, source
                    ) VALUES (?, ?, ?, ?, ?, ?, 'csv')
                    ON CONFLICT(year, month, item_name) DO UPDATE SET
                        group_type = excluded.group_type,
                        amount = excluded.amount,
                        linked_category_id = COALESCE(budget_entries.linked_category_id, excluded.linked_category_id)
                    """,
                    (
                        target_year,
                        target_month,
                        item_name,
                        group_type,
                        round(val, 2),
                        linked_cat_id,
                    ),
                )
                upserted += 1

    return {
        "filename": csv_path.name,
        "entries_upserted": upserted,
        "years": sorted(years_seen),
        "unique_items": len(items_seen),
    }
