from __future__ import annotations

import re
import sqlite3
from typing import Optional


def clean_merchant_name(description: str) -> str:
    text = re.sub(r"\s+", " ", description).strip()
    # Strip trailing country/city noise for cleaner grouping while preserving store identifiers
    text = re.sub(r"\s+(POL|IRL|DEU|NLD|GBR|FRA|LUX|USA)$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^JMP S\.A\.\s+", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^PayPro SA \*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^PRO\*PLATNOSC\s+", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^PeP\*", "", text, flags=re.IGNORECASE)
    return text.strip() or description.strip()


def load_rules(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """
        SELECT r.id, r.pattern, r.match_type, r.category_id, r.priority
        FROM category_rules r
        ORDER BY r.priority DESC, r.id ASC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def get_fallback_category_id(conn: sqlite3.Connection) -> Optional[int]:
    row = conn.execute("SELECT id FROM categories WHERE name = 'Inne'").fetchone()
    return row["id"] if row else None


def match_category(
    description: str,
    tx_type: str,
    rules: list[dict],
    fallback_id: Optional[int],
) -> Optional[int]:
    haystack = f"{tx_type} {description}"
    haystack_low = haystack.lower()
    for rule in rules:
        pattern = rule["pattern"]
        if rule["match_type"] == "regex":
            try:
                if re.search(pattern, haystack, flags=re.IGNORECASE):
                    return rule["category_id"]
            except re.error:
                continue
        else:
            if pattern.lower() in haystack_low:
                return rule["category_id"]
    return fallback_id


def recategorize_all(conn: sqlite3.Connection, include_locked: bool = False) -> int:
    rules = load_rules(conn)
    fallback_id = get_fallback_category_id(conn)
    sql = "SELECT id, description, tx_type, category_id, category_locked FROM transactions"
    if not include_locked:
        sql += " WHERE category_locked = 0"
    rows = conn.execute(sql).fetchall()
    updated = 0
    for row in rows:
        new_cat = match_category(row["description"], row["tx_type"], rules, fallback_id)
        if new_cat != row["category_id"]:
            conn.execute(
                "UPDATE transactions SET category_id = ? WHERE id = ?",
                (new_cat, row["id"]),
            )
            updated += 1
    return updated
