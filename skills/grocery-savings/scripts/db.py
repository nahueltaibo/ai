"""SQLite storage for the grocery-savings skill.

The database lives in GROCERY_HOME (default ~/Grocery) as grocery.db.
"""
import json
import os
import sqlite3
from pathlib import Path

DEFAULT_SETTINGS = {
    # Two-letter country code, used for address lookups and the flyer search locale.
    "country": "ca",
    # Where "home" is. Set with: gs.py settings set home_address "..."
    "home_address": "",
    "home_lat": "",
    "home_lon": "",
    # Store search radius around home, and around stores you already use (km).
    "radius_home_km": "5",
    "radius_store_km": "2",
    # Cost of an extra stop = 2 x distance from home x cost_per_km (+ time).
    "cost_per_km": "0.35",
    "minutes_per_km": "2",
    "time_value_per_hour": "0",
    # An extra store is only recommended if it saves at least this much.
    "min_saving_per_extra_stop": "5",
    "max_stores": "3",
    # Prices older than this (days) are treated as stale.
    "stale_after_days": "14",
    # Postal code used for flyer searches (derived from home if empty).
    "postal_code": "",
    # Chains considered when discovering stores (comma-separated banner keys).
    "chains": "nofrills,foodbasics,freshco,walmart,metro,loblaws,superstore,sobeys,costco",
    # Store id of the store you go to anyway (0 trip cost). Empty = most visited.
    "home_store_id": "",
    # Let No Frills match competitors' flyer prices (ask at checkout, identical item only).
    "use_price_match": "true",
    # Payment methods you carry (comma-separated), so card-only store promos count in plans.
    "payment_methods": "",
    # --- Deal alerts (gs.py deals check) ---
    # An item is "usual" once it shows up on this many different receipts.
    "usual_min_receipts": "2",
    # Alert only when a flyer price is at least this far below your usual price (0.20 = 20%).
    "deal_min_discount": "0.20",
    # With fewer than this many past prices, require deal_min_discount_thin instead.
    "deal_min_history": "3",
    "deal_min_discount_thin": "0.30",
    # Never more than this many deals in one email; the biggest discounts win.
    "deal_max_per_email": "5",
    # Email delivery (SMTP). The password is read from the env var named here, or ~/Grocery/.smtp_password.
    "alert_email": "",
    "smtp_host": "smtp.gmail.com",
    "smtp_port": "465",
    "smtp_user": "",
    "smtp_password_env": "GROCERY_SMTP_PASSWORD",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS stores (
  id INTEGER PRIMARY KEY,
  banner TEXT NOT NULL,
  name TEXT,
  address TEXT,
  lat REAL, lon REAL,
  chain_store_id TEXT,
  km_from_home REAL,
  source TEXT,
  osm_id TEXT UNIQUE,
  created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS product_groups (
  id INTEGER PRIMARY KEY,
  name TEXT UNIQUE NOT NULL,
  search TEXT,                 -- words used to search flyers (defaults to name)
  exclude TEXT,                -- comma-separated words that mean "not this" (e.g. peanut)
  category TEXT,
  compare_unit TEXT,           -- kg, L or unit
  brand_rule TEXT DEFAULT 'any', -- any | store_brand_ok | only:<brand>[,<brand>]
  typical_qty REAL             -- typical amount bought, in compare_unit
);
CREATE TABLE IF NOT EXISTS products (
  id INTEGER PRIMARY KEY,
  upc TEXT,
  plu TEXT,
  brand TEXT,
  name TEXT NOT NULL,
  size_value REAL,
  size_unit TEXT,
  group_id INTEGER REFERENCES product_groups(id),
  UNIQUE(upc), UNIQUE(name, brand, size_value, size_unit)
);
CREATE TABLE IF NOT EXISTS aliases (
  banner TEXT, raw_name TEXT, product_id INTEGER REFERENCES products(id),
  PRIMARY KEY (banner, raw_name)
);
CREATE TABLE IF NOT EXISTS receipts (
  id INTEGER PRIMARY KEY,
  store_id INTEGER REFERENCES stores(id),
  date TEXT,
  subtotal REAL, tax REAL, total REAL,
  points_earned INTEGER,
  photo_path TEXT,
  source_json TEXT,
  UNIQUE(store_id, date, total)
);
CREATE TABLE IF NOT EXISTS receipt_lines (
  id INTEGER PRIMARY KEY,
  receipt_id INTEGER REFERENCES receipts(id),
  department TEXT,
  code TEXT,
  raw_name TEXT,
  qty REAL, unit TEXT, unit_price REAL,
  line_total REAL, discount REAL DEFAULT 0,
  product_id INTEGER REFERENCES products(id),
  flagged TEXT
);
CREATE TABLE IF NOT EXISTS prices (
  id INTEGER PRIMARY KEY,
  product_id INTEGER REFERENCES products(id),
  group_id INTEGER REFERENCES product_groups(id),
  store_id INTEGER REFERENCES stores(id),
  banner TEXT,
  item_name TEXT,
  price REAL,             -- package price (or price for 1 compare unit if sold by weight)
  unit_price REAL,        -- price per compare unit, when known
  compare_unit TEXT,
  kind TEXT,              -- regular | sale | member | receipt
  source TEXT,            -- receipt | flipp | web | manual
  note TEXT,
  status TEXT DEFAULT 'ok',   -- ok | pending (needs review) | rejected
  seen_at TEXT DEFAULT (datetime('now')),
  valid_to TEXT
);
CREATE INDEX IF NOT EXISTS prices_group ON prices(group_id);
-- Every price ever seen (receipts and flyers), kept for averages. Never pruned.
CREATE TABLE IF NOT EXISTS price_history (
  id INTEGER PRIMARY KEY,
  group_id INTEGER REFERENCES product_groups(id),
  banner TEXT, item_name TEXT,
  price REAL, unit_price REAL, compare_unit TEXT,
  source TEXT, seen_on TEXT, valid_to TEXT,
  UNIQUE(group_id, banner, item_name, source, seen_on, price)
);
CREATE TABLE IF NOT EXISTS alerts_sent (
  group_id INTEGER, banner TEXT, item_name TEXT, price REAL, valid_to TEXT,
  sent_at TEXT DEFAULT (datetime('now')),
  PRIMARY KEY (group_id, banner, item_name, price, valid_to)
);
CREATE INDEX IF NOT EXISTS prices_store ON prices(store_id);
-- Store-wide deals, e.g. 10% off on Wednesdays with a given card. Applied per store in plans.
CREATE TABLE IF NOT EXISTS store_promos (
  id INTEGER PRIMARY KEY,
  banner TEXT NOT NULL,
  description TEXT,
  days TEXT,              -- comma list like wed,sat; empty = every day
  payment TEXT,           -- card or wallet name; empty = any payment
  pct REAL NOT NULL,      -- 0-100
  cap REAL,               -- max discount per purchase; empty = no cap
  valid_until TEXT
);
"""


def home_dir() -> Path:
    d = Path(os.environ.get("GROCERY_HOME", Path.home() / "Grocery")).expanduser()
    d.mkdir(parents=True, exist_ok=True)
    return d


def connect(path=None) -> sqlite3.Connection:
    path = path or home_dir() / "grocery.db"
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    for k, v in DEFAULT_SETTINGS.items():
        con.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (k, v))
    con.commit()
    return con


def get_settings(con) -> dict:
    return {r["key"]: r["value"] for r in con.execute("SELECT key, value FROM settings")}


def setting(con, key, cast=str):
    row = con.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    val = row["value"] if row else DEFAULT_SETTINGS.get(key, "")
    if val in ("", None):
        return None if cast is not str else ""
    return cast(val)


def set_setting(con, key, value):
    if key not in DEFAULT_SETTINGS:
        raise KeyError(f"Unknown setting '{key}'. Known: {', '.join(DEFAULT_SETTINGS)}")
    con.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", (key, str(value)))
    con.commit()


def get_or_create_group(con, name, category=None, compare_unit=None):
    name = name.strip().lower()
    row = con.execute("SELECT * FROM product_groups WHERE name = ?", (name,)).fetchone()
    if row:
        if compare_unit and not row["compare_unit"]:
            con.execute("UPDATE product_groups SET compare_unit=? WHERE id=?", (compare_unit, row["id"]))
        return row["id"]
    cur = con.execute(
        "INSERT INTO product_groups(name, category, compare_unit) VALUES (?, ?, ?)",
        (name, category, compare_unit),
    )
    return cur.lastrowid


def get_or_create_product(con, *, name, brand=None, upc=None, plu=None, size_value=None,
                          size_unit=None, group_id=None):
    if upc:
        row = con.execute("SELECT id FROM products WHERE upc = ?", (upc,)).fetchone()
        if row:
            return row["id"]
    row = con.execute(
        "SELECT id FROM products WHERE name = ? AND IFNULL(brand,'') = IFNULL(?, '') "
        "AND IFNULL(size_value,-1) = IFNULL(?, -1) AND IFNULL(size_unit,'') = IFNULL(?, '')",
        (name, brand, size_value, size_unit),
    ).fetchone()
    if row:
        return row["id"]
    cur = con.execute(
        "INSERT INTO products(upc, plu, brand, name, size_value, size_unit, group_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (upc, plu, brand, name, size_value, size_unit, group_id),
    )
    return cur.lastrowid


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2, default=str)
