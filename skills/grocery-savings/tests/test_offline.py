"""Offline end-to-end test: receipt -> stores (mocked OSM) -> flyers (mocked Flipp) -> plan.

Run: python3 tests/test_offline.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
os.environ["GROCERY_HOME"] = tempfile.mkdtemp(prefix="gs-test-")

import db  # noqa: E402
import plan  # noqa: E402
import receipt  # noqa: E402
import stores  # noqa: E402
from sources import flipp  # noqa: E402
from units import parse_size  # noqa: E402

HOME = (43.6395, -79.3850)  # downtown Toronto (test value)
FAKE_OSM = [
    {"osm_id": "node/1", "name": "No Frills", "banner": "nofrills", "lat": 43.6432, "lon": -79.3856, "address": "1000 Bay St"},
    {"osm_id": "node/2", "name": "Food Basics", "banner": "foodbasics", "lat": 43.6290, "lon": -79.3900, "address": "College St"},
    {"osm_id": "node/3", "name": "FreshCo", "banner": "freshco", "lat": 43.6450, "lon": -79.4050, "address": "Queen St W"},
    {"osm_id": "node/4", "name": "Walmart Supercentre", "banner": "walmart", "lat": 43.6600, "lon": -79.4200, "address": "Yonge St"},
    {"osm_id": "node/5", "name": "Tim Hortons", "banner": None, "lat": 43.64, "lon": -79.38, "address": ""},
]
FAKE_FLIPP = {
    "old cheddar": [
        {"name": "Black Diamond or Armstrong Cheese 400 g", "merchant_name": "Food Basics", "current_price": 3.99,
         "pre_price_text": "", "post_price_text": "", "valid_from": "2026-12-04", "valid_to": "2026-12-10"},
        {"name": "Armstrong Old Cheddar Cheese 400 g", "merchant_name": "Walmart", "current_price": 4.47,
         "valid_to": "2026-12-10"},
    ],
    "butter": [
        {"name": "Lactantia Butter 454 g", "merchant_name": "FreshCo", "current_price": 4.49, "valid_to": "2026-12-10"},
        {"name": "Peanut Butter 1 kg", "merchant_name": "FreshCo", "current_price": 3.99, "valid_to": "2026-12-10"},
    ],
    "chicken legs": [
        {"name": "Fresh Chicken Legs Back Attached", "merchant_name": "Food Basics", "current_price": 1.49,
         "post_price_text": "/lb", "valid_to": "2026-12-10"},
    ],
    "coke zero": [
        {"name": "Coca-Cola Zero 12 x 355 mL", "merchant_name": "FreshCo", "current_price": 15,
         "pre_price_text": "2/", "valid_to": "2026-12-10"},
    ],
    "bananas": [
        {"name": "Bananas", "merchant_name": "Walmart", "current_price": 0.35, "post_price_text": "/lb",
         "valid_to": "2026-12-10"},
    ],
}


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        check.failed = True


check.failed = False


def main():
    con = db.connect()
    db.set_setting(con, "home_address", "test")
    db.set_setting(con, "home_lat", HOME[0])
    db.set_setting(con, "home_lon", HOME[1])
    db.set_setting(con, "postal_code", "M5S1A1")

    r = json.loads((HERE / "sample_receipt_nofrills.json").read_text())
    res = receipt.ingest(con, r)
    check(res["ok"] and not res["warnings"], f"receipt ingests cleanly ({res['lines']} lines)")
    dup = receipt.ingest(con, r)
    check(not dup["ok"], "same receipt is not stored twice")
    check(receipt.normalize_code("03600029145") == ("upc", "036000291452"), "UPC check digit added")
    check(receipt.normalize_code("4011") == ("plu", "4011"), "PLU recognised")
    bad = dict(r, lines=r["lines"][:-1])
    check(any("missing" in w for w in receipt.validate(bad)[1]), "missing line is caught by totals check")

    con.execute("UPDATE stores SET lat=43.6432, lon=-79.3856 WHERE id=1")
    stores.overpass_supermarkets = lambda lat, lon, radius_km: FAKE_OSM
    found = stores.find(con, near="both")
    check(len(found) == 4, f"4 grocery stores found, coffee shop ignored (got {len(found)})")
    n = con.execute("SELECT COUNT(*) FROM stores").fetchone()[0]
    check(n == 4, f"receipt store merged with OSM store (stores={n})")

    flipp.search = lambda q, pc: FAKE_FLIPP.get(q, [])
    groups = [dict(g) for g in con.execute("SELECT * FROM product_groups")]
    out = flipp.refresh(con, groups, "M5S1A1", today="2026-12-06")
    check(out["saved"] >= 5, f"flyer prices saved ({out['saved']})")
    pb = con.execute("SELECT COUNT(*) FROM prices WHERE item_name LIKE 'Peanut%'").fetchone()[0]
    check(pb == 0, "peanut butter is not matched to butter")
    cz = con.execute("SELECT price FROM prices WHERE source='flipp' AND item_name LIKE 'Coca%'").fetchone()
    check(cz and abs(cz[0] - 7.5) < 0.01, "'2/$15' parsed as $7.50 each")
    ch = con.execute("SELECT unit_price FROM prices WHERE source='flipp' AND item_name LIKE 'Fresh Chicken%'").fetchone()
    check(ch and abs(ch[0] - 3.28) < 0.01, "$1.49/lb parsed as $3.28/kg")
    check(parse_size("12 x 355 mL") == (4.26, "L"), "multi-pack size parsed")

    lst = ["4 x old cheddar", "butter", "1.5 kg chicken legs", "coke zero", "bananas", "lettuce", "dragon fruit"]
    p = plan.make_plan(con, lst, today="2026-12-06")
    print()
    print(plan.to_markdown(p))
    print()
    names = {s["store"]["banner"] for s in p["stores"]}
    check("nofrills" in names, "usual store stays in the plan")
    check("dragon fruit" in p["unknown_items"], "never-bought item is reported, not guessed")
    check(p["saving_vs_one_stop"] >= 0, "plan is never worse than one stop")

    pend = con.execute("SELECT COUNT(*) FROM prices WHERE status='pending'").fetchone()[0]
    check(pend >= 1, f"unclear flyer match held for review ({pend})")
    db.set_setting(con, "use_price_match", "false")
    p3 = plan.make_plan(con, lst, today="2026-12-06")
    print(plan.to_markdown(p3))
    print()
    check(len(p3["stores"]) >= 2, "without ad-match, a second store is worth the trip")
    db.set_setting(con, "min_saving_per_extra_stop", "1000")
    db.set_setting(con, "use_price_match", "false")
    p2 = plan.make_plan(con, lst, today="2026-12-06")
    check(len(p2["stores"]) == 1, "huge minimum saving -> one store only")
    sys.exit(1 if check.failed else 0)


if __name__ == "__main__":
    main()
