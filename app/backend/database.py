from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

APP_DIR = Path(__file__).resolve().parent.parent
BUDGET_DATA_DIR = Path(os.environ.get("BUDGET_DATA_DIR", str(APP_DIR.parent)))
DB_PATH = Path(os.environ.get("BUDGET_DB_PATH", str(APP_DIR / "budget.db")))


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def db_session() -> Iterator[sqlite3.Connection]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS statements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT NOT NULL UNIQUE,
    period_start TEXT,
    period_end TEXT,
    payment_due TEXT,
    card_number TEXT,
    credit_limit REAL,
    opening_balance REAL,
    credits_total REAL,
    debits_total REAL,
    closing_balance REAL,
    parsed_sum REAL,
    tx_count INTEGER DEFAULT 0,
    imported_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    color TEXT NOT NULL DEFAULT '#64748b',
    icon TEXT NOT NULL DEFAULT 'tag',
    monthly_budget REAL,
    is_transfer INTEGER NOT NULL DEFAULT 0,
    is_income INTEGER NOT NULL DEFAULT 0,
    sort_order INTEGER NOT NULL DEFAULT 100
);

CREATE TABLE IF NOT EXISTS category_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pattern TEXT NOT NULL,
    match_type TEXT NOT NULL DEFAULT 'contains',
    category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    priority INTEGER NOT NULL DEFAULT 50,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    statement_id INTEGER REFERENCES statements(id) ON DELETE CASCADE,
    section TEXT NOT NULL DEFAULT 'D',
    tx_date TEXT NOT NULL,
    booking_date TEXT,
    tx_type TEXT NOT NULL DEFAULT 'ZAKUP',
    description TEXT NOT NULL,
    merchant_clean TEXT NOT NULL,
    amount REAL NOT NULL,
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    category_locked INTEGER NOT NULL DEFAULT 0,
    notes TEXT DEFAULT '',
    dedup_hash TEXT NOT NULL UNIQUE
);

CREATE INDEX IF NOT EXISTS idx_tx_date ON transactions(tx_date);
CREATE INDEX IF NOT EXISTS idx_tx_category ON transactions(category_id);
CREATE INDEX IF NOT EXISTS idx_tx_section ON transactions(section);

CREATE TABLE IF NOT EXISTS budget_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    year INTEGER NOT NULL,
    month INTEGER NOT NULL,
    item_name TEXT NOT NULL,
    group_type TEXT NOT NULL DEFAULT 'fixed',
    amount REAL NOT NULL,
    linked_category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    source TEXT NOT NULL DEFAULT 'csv',
    notes TEXT DEFAULT '',
    UNIQUE(year, month, item_name)
);

CREATE INDEX IF NOT EXISTS idx_budget_ym ON budget_entries(year, month);

CREATE TABLE IF NOT EXISTS receipts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    store TEXT NOT NULL,
    external_id TEXT UNIQUE,
    store_name TEXT,
    receipt_date TEXT NOT NULL,
    receipt_time TEXT,
    total_amount REAL NOT NULL,
    total_discount REAL NOT NULL DEFAULT 0,
    payment_method TEXT,
    matched_transaction_id INTEGER REFERENCES transactions(id) ON DELETE SET NULL,
    raw_source TEXT NOT NULL DEFAULT 'manual',
    raw_json TEXT,
    imported_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_receipts_date ON receipts(receipt_date);
CREATE INDEX IF NOT EXISTS idx_receipts_store ON receipts(store);
CREATE INDEX IF NOT EXISTS idx_receipts_tx ON receipts(matched_transaction_id);

CREATE TABLE IF NOT EXISTS receipt_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    receipt_id INTEGER NOT NULL REFERENCES receipts(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    normalized_name TEXT NOT NULL,
    quantity REAL NOT NULL DEFAULT 1,
    unit TEXT NOT NULL DEFAULT 'szt',
    unit_price REAL NOT NULL,
    total_price REAL NOT NULL,
    discount REAL NOT NULL DEFAULT 0,
    product_category TEXT NOT NULL DEFAULT 'Inne'
);

CREATE INDEX IF NOT EXISTS idx_ri_receipt ON receipt_items(receipt_id);
CREATE INDEX IF NOT EXISTS idx_ri_norm ON receipt_items(normalized_name);
CREATE INDEX IF NOT EXISTS idx_ri_cat ON receipt_items(product_category);

CREATE TABLE IF NOT EXISTS incomes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    year INTEGER NOT NULL,
    month INTEGER NOT NULL,
    source_name TEXT NOT NULL,
    amount REAL NOT NULL,
    category TEXT NOT NULL DEFAULT 'Wynagrodzenie',
    notes TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS investments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    asset_type TEXT NOT NULL DEFAULT 'ETF',
    ticker TEXT DEFAULT '',
    currency TEXT NOT NULL DEFAULT 'PLN',
    invested_amount REAL NOT NULL DEFAULT 0,
    current_value REAL NOT NULL DEFAULT 0,
    notes TEXT DEFAULT '',
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS investment_contributions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    investment_id INTEGER NOT NULL REFERENCES investments(id) ON DELETE CASCADE,
    date TEXT NOT NULL,
    amount REAL NOT NULL,
    value_after REAL,
    notes TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS connector_configs (
    provider TEXT PRIMARY KEY,
    config_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS etf_lots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    purchase_date TEXT NOT NULL,
    date_label TEXT NOT NULL,
    portfolio TEXT NOT NULL DEFAULT 'IKE',
    ticker TEXT NOT NULL,
    yahoo_symbol TEXT NOT NULL,
    currency TEXT NOT NULL DEFAULT 'EUR',
    units REAL NOT NULL,
    buy_price REAL NOT NULL,
    notes TEXT DEFAULT '',
    dedup_hash TEXT UNIQUE,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_etf_portfolio ON etf_lots(portfolio);
CREATE INDEX IF NOT EXISTS idx_etf_ticker ON etf_lots(ticker);

CREATE TABLE IF NOT EXISTS market_quotes (
    symbol TEXT PRIMARY KEY,
    price REAL NOT NULL,
    currency TEXT NOT NULL DEFAULT 'EUR',
    source TEXT NOT NULL DEFAULT 'manual',
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS monthly_reports (
    month TEXT PRIMARY KEY,
    metrics_json TEXT NOT NULL,
    ai_summary TEXT DEFAULT '',
    ai_source TEXT NOT NULL DEFAULT 'none',
    generated_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);
"""

DEFAULT_CATEGORIES = [
    ("Zakupy spożywcze", "#10b981", "shopping-cart", 3000.0, 0, 0, 10),
    ("Gastronomia", "#f97316", "utensils", 600.0, 0, 0, 20),
    ("Auto i Paliwo", "#3b82f6", "car", 600.0, 0, 0, 30),
    ("Rachunki i Media", "#06b6d4", "zap", 1200.0, 0, 0, 40),
    ("Streaming i Subskrypcje", "#a855f7", "tv", 250.0, 0, 0, 50),
    ("Zakupy online", "#ec4899", "package", 800.0, 0, 0, 60),
    ("Dom i Ogród", "#eab308", "home", 500.0, 0, 0, 70),
    ("Odzież i Obuwie", "#f43f5e", "shirt", 400.0, 0, 0, 80),
    ("Drogeria i Kosmetyki", "#14b8a6", "sparkles", 300.0, 0, 0, 90),
    ("Zdrowie i Apteka", "#ef4444", "heart-pulse", 400.0, 0, 0, 100),
    ("Rozrywka i Podróże", "#8b5cf6", "gamepad-2", 400.0, 0, 0, 110),
    ("Prowizje i Opłaty bankowe", "#dc2626", "alert-triangle", 0.0, 0, 0, 120),
    ("Premie i Zwroty", "#22c55e", "gift", None, 0, 1, 130),
    ("Transfery / Revolut", "#64748b", "arrow-left-right", None, 1, 0, 140),
    ("Spłata karty", "#475569", "credit-card", None, 1, 0, 150),
    ("Inne", "#94a3b8", "tag", None, 0, 0, 999),
]

DEFAULT_RULES = [
    # Transfery i spłaty
    ("Splata karty", "contains", "Spłata karty", 100),
    ("Splata zadluzenia", "contains", "Spłata karty", 100),
    ("Revolut", "contains", "Transfery / Revolut", 95),
    # Prowizje i premie
    ("PROWIZJA", "contains", "Prowizje i Opłaty bankowe", 95),
    ("ZWROT ZA ZAKUPY", "contains", "Premie i Zwroty", 95),
    ("Bonus_ekstramile", "contains", "Premie i Zwroty", 95),
    # Zakupy spożywcze
    ("LIDL", "contains", "Zakupy spożywcze", 90),
    ("BIEDRONKA", "contains", "Zakupy spożywcze", 90),
    ("ALDI", "contains", "Zakupy spożywcze", 90),
    ("KAUFLAND", "contains", "Zakupy spożywcze", 90),
    ("CARREFOUR", "contains", "Zakupy spożywcze", 90),
    ("AUCHAN", "contains", "Zakupy spożywcze", 90),
    ("DINO", "contains", "Zakupy spożywcze", 85),
    ("ZABKA", "contains", "Zakupy spożywcze", 85),
    ("Piekarnia", "contains", "Zakupy spożywcze", 85),
    ("PIEKARNIA", "contains", "Zakupy spożywcze", 85),
    ("WARZYWNIAK", "contains", "Zakupy spożywcze", 85),
    ("Jarzynka", "contains", "Zakupy spożywcze", 85),
    ("KISZECZKA", "contains", "Zakupy spożywcze", 85),
    ("GORACY PIEC", "contains", "Zakupy spożywcze", 85),
    ("STOKROTKA", "contains", "Zakupy spożywcze", 85),
    ("NETTO", "contains", "Zakupy spożywcze", 85),
    # Gastronomia
    ("PHO LOVERS", "contains", "Gastronomia", 85),
    ("McDonalds", "contains", "Gastronomia", 85),
    ("KFC", "contains", "Gastronomia", 85),
    ("pizza", "contains", "Gastronomia", 80),
    ("PIZZA", "contains", "Gastronomia", 80),
    ("DONER", "contains", "Gastronomia", 85),
    ("KEBAB", "contains", "Gastronomia", 85),
    ("AL Passo", "contains", "Gastronomia", 85),
    ("Bistro", "contains", "Gastronomia", 80),
    ("LWI APETYT", "contains", "Gastronomia", 85),
    ("KLUBOKAWIARNIA", "contains", "Gastronomia", 85),
    ("RESTAURACJA", "contains", "Gastronomia", 80),
    ("COFFEE", "contains", "Gastronomia", 80),
    ("STARBUCKS", "contains", "Gastronomia", 85),
    ("COSTA", "contains", "Gastronomia", 80),
    ("WOLT", "contains", "Gastronomia", 85),
    ("PYSZNE", "contains", "Gastronomia", 85),
    ("UBER EATS", "contains", "Gastronomia", 85),
    # Auto i Paliwo
    ("ORLEN", "contains", "Auto i Paliwo", 90),
    ("SHELL", "contains", "Auto i Paliwo", 90),
    ("BP ", "contains", "Auto i Paliwo", 85),
    ("CIRCLE K", "contains", "Auto i Paliwo", 90),
    ("MOYA", "contains", "Auto i Paliwo", 85),
    ("MYJNIA", "contains", "Auto i Paliwo", 85),
    ("Parking", "contains", "Auto i Paliwo", 85),
    ("PARKING", "contains", "Auto i Paliwo", 85),
    ("AUTOSTRADA", "contains", "Auto i Paliwo", 85),
    # Rachunki i Media
    ("E.ON", "contains", "Rachunki i Media", 90),
    ("mpwik", "contains", "Rachunki i Media", 90),
    ("PGNiG", "contains", "Rachunki i Media", 90),
    ("TAURON", "contains", "Rachunki i Media", 90),
    ("PGE", "contains", "Rachunki i Media", 90),
    ("P4 Sp. z o.o.", "contains", "Rachunki i Media", 90),
    ("ORANGE", "contains", "Rachunki i Media", 85),
    ("PLAY", "contains", "Rachunki i Media", 80),
    ("T-MOBILE", "contains", "Rachunki i Media", 85),
    ("VECTRA", "contains", "Rachunki i Media", 85),
    ("UPC", "contains", "Rachunki i Media", 85),
    # Streaming i Subskrypcje
    ("NETFLIX", "contains", "Streaming i Subskrypcje", 90),
    ("YouTubePremium", "contains", "Streaming i Subskrypcje", 90),
    ("SPOTIFY", "contains", "Streaming i Subskrypcje", 90),
    ("APPLE.COM/BILL", "contains", "Streaming i Subskrypcje", 90),
    ("DISNEY", "contains", "Streaming i Subskrypcje", 90),
    ("HBO", "contains", "Streaming i Subskrypcje", 90),
    ("CANAL+", "contains", "Streaming i Subskrypcje", 90),
    ("OPENAI", "contains", "Streaming i Subskrypcje", 90),
    ("GOOGLE ONE", "contains", "Streaming i Subskrypcje", 90),
    # Zakupy online
    ("Allegro", "contains", "Zakupy online", 85),
    ("ALLEGRO", "contains", "Zakupy online", 85),
    ("ALIEXPRESS", "contains", "Zakupy online", 85),
    ("AMAZON", "contains", "Zakupy online", 85),
    ("militaria.pl", "contains", "Zakupy online", 85),
    ("TEMU", "contains", "Zakupy online", 85),
    # Dom i Ogród
    ("IKEA", "contains", "Dom i Ogród", 90),
    ("LEROY MERLIN", "contains", "Dom i Ogród", 90),
    ("CASTORAMA", "contains", "Dom i Ogród", 90),
    ("OBI", "contains", "Dom i Ogród", 85),
    ("Action ", "contains", "Dom i Ogród", 80),
    ("PEPCO", "contains", "Dom i Ogród", 80),
    ("JYSK", "contains", "Dom i Ogród", 85),
    # Odzież i Obuwie
    ("H M ", "contains", "Odzież i Obuwie", 85),
    ("HM PL", "contains", "Odzież i Obuwie", 85),
    ("Zalando", "contains", "Odzież i Obuwie", 90),
    ("SINSAY", "contains", "Odzież i Obuwie", 85),
    ("RESERVED", "contains", "Odzież i Obuwie", 85),
    ("ZARA", "contains", "Odzież i Obuwie", 85),
    ("CCC", "contains", "Odzież i Obuwie", 85),
    ("DECATHLON", "contains", "Odzież i Obuwie", 85),
    ("4F", "contains", "Odzież i Obuwie", 80),
    # Drogeria i Kosmetyki
    ("ROSSMANN", "contains", "Drogeria i Kosmetyki", 90),
    ("HEBE", "contains", "Drogeria i Kosmetyki", 90),
    ("SEPHORA", "contains", "Drogeria i Kosmetyki", 90),
    ("DOUGLAS", "contains", "Drogeria i Kosmetyki", 90),
    # Zdrowie i Apteka
    ("Apteka", "contains", "Zdrowie i Apteka", 90),
    ("APTEKA", "contains", "Zdrowie i Apteka", 90),
    ("LUX MED", "contains", "Zdrowie i Apteka", 90),
    ("MEDICOVER", "contains", "Zdrowie i Apteka", 90),
    ("DIAGNOSTYKA", "contains", "Zdrowie i Apteka", 85),
    # Rozrywka i Podróże
    ("STEAM", "contains", "Rozrywka i Podróże", 90),
    ("DOFUS", "contains", "Rozrywka i Podróże", 90),
    ("ROZBAWIENI", "contains", "Rozrywka i Podróże", 85),
    ("TRIPSOMANIA", "contains", "Rozrywka i Podróże", 85),
    ("CINEMA", "contains", "Rozrywka i Podróże", 85),
    ("MULTIKINO", "contains", "Rozrywka i Podróże", 85),
    ("BOOKING", "contains", "Rozrywka i Podróże", 85),
    ("EMPIK", "contains", "Rozrywka i Podróże", 80),
]


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with db_session() as conn:
        conn.executescript(SCHEMA_SQL)

        existing_cats = conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0]
        if existing_cats == 0:
            for name, color, icon, budget, is_transfer, is_income, sort_order in DEFAULT_CATEGORIES:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO categories (name, color, icon, monthly_budget, is_transfer, is_income, sort_order)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (name, color, icon, budget, is_transfer, is_income, sort_order),
                )

        existing_rules = conn.execute("SELECT COUNT(*) FROM category_rules").fetchone()[0]
        if existing_rules == 0:
            cat_map = {
                row["name"]: row["id"]
                for row in conn.execute("SELECT id, name FROM categories").fetchall()
            }
            for pattern, match_type, cat_name, priority in DEFAULT_RULES:
                cat_id = cat_map.get(cat_name)
                if cat_id is not None:
                    conn.execute(
                        """
                        INSERT INTO category_rules (pattern, match_type, category_id, priority)
                        VALUES (?, ?, ?, ?)
                        """,
                        (pattern, match_type, cat_id, priority),
                    )
