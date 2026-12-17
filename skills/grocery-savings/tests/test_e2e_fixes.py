"""Regression tests for problems found running the skill end to end on a real No Frills receipt.

Run: python3 tests/test_e2e_fixes.py
"""
import argparse
import io
import os
import sys
import tempfile
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
os.environ["GROCERY_HOME"] = tempfile.mkdtemp(prefix="gs-e2e-")

import db  # noqa: E402
import gs  # noqa: E402
import match  # noqa: E402
import net  # noqa: E402
import plan  # noqa: E402
import receipt  # noqa: E402
import receipt_text  # noqa: E402
import report  # noqa: E402
import stores  # noqa: E402
from sources import flipp  # noqa: E402

TODAY = "2026-12-16"


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        check.failed = True


check.failed = False


def receipt_json(store_name, lines, date="2026-12-13"):
    total = round(sum(l["line_total"] + l.get("discount", 0) for l in lines), 2)
    return {"store": {"name": store_name, "banner": "nofrills"}, "date": date, "subtotal": total,
            "tax": 0, "total": total, "lines": lines}


def line(code, raw, price, product, unit="each", qty=1):
    return {"code": code, "raw_name": raw, "qty": qty, "unit": unit, "unit_price": price,
            "line_total": round(price * qty, 2), "product": product}


def main():
    con = db.connect()
    db.set_setting(con, "home_address", "test")
    db.set_setting(con, "home_lat", 43.7391)
    db.set_setting(con, "home_lon", -79.5627)

    # 7. ARCP lines carry the original price in brackets; "Total Savings" is not an item.
    text = ("MIKE'S NO FRILLS\n31-MEATS\n2308400 PC FF CHKN THIGH MRJ 15.80\nARCP: ($15.80) -3.16\n"
            "2192470 CKN BREAST MRJ 12.23\n2192470 CKN BREAST MRJ 13.30\nSUBTOTAL 38.17\nTOTAL 38.17\n"
            "Total Savings 3.16\n2026/12/13 Sophia M. 259 04 3770 19:01\n")
    r, unparsed = receipt_text.parse(text, store="Mike's No Frills")
    check(r["lines"][0].get("discount") == -3.16, "ARCP line read as a discount on the item above")
    check(not unparsed, f"no unparsed lines (got {unparsed})")
    # 8. Two packs of the same product are described once.
    need = receipt_text.fill(con, r)
    check(sum(1 for n in need if n.startswith("2192470 ")) == 1, "repeated code listed once in need_product")

    # Data: one receipt at Mike's No Frills (no address) and nearby stores of other chains.
    milk = {"name": "Homogenized milk 4 L", "group": "milk", "size_value": 4, "size_unit": "L", "compare_unit": "L"}
    coke = {"name": "Coca-Cola Zero 24 x 355 ml", "brand": "Coca-Cola", "group": "coke zero",
            "size_value": 24, "size_unit": "ct", "compare_unit": "unit"}
    cheese = {"name": "Philadelphia cream cheese 250 g", "brand": "Philadelphia", "group": "cream cheese",
              "size_value": 250, "size_unit": "g", "compare_unit": "unit"}
    nuts = {"name": "Walnuts", "group": "walnuts", "compare_unit": "kg"}
    lemons = {"name": "Lemons", "group": "lemons", "compare_unit": "unit"}
    res = receipt.ingest(con, receipt_json("Mike's No Frills", [
        line("06680000004", "HOMO 4LI", 7.44, milk), line("06700010749", "COCA-COLA ZERO", 15.00, coke),
        line("06810089606", "KRFT PHIL CC PL", 9.00, cheese), line("4943", "WALNUTS", 6.59, nuts, "kg", 0.25),
        dict(line("4053", "LEMON", 0.99, lemons, qty=4), department="PRODUCE")]))
    check(res["ok"], "receipt ingests")
    for sid, (banner, km) in enumerate([("nofrills", 2.1), ("foodbasics", 1.5), ("walmart", 2.9)], start=100):
        con.execute("INSERT INTO stores(id, banner, name, address, lat, lon, km_from_home, source) "
                    "VALUES (?,?,?,?,0,0,?, 'manual')", (sid, banner, banner, f"{sid} Test St", km))
    con.commit()
    gid = lambda n: con.execute("SELECT id FROM product_groups WHERE name=?", (n,)).fetchone()[0]
    group = lambda n: dict(con.execute("SELECT * FROM product_groups WHERE name=?", (n,)).fetchone())

    # 1. Another food that mentions the item is not auto-accepted.
    check(match.group_score(con, group("milk"), "DIVYA PEANUT CHIKKI OR PARLIAMENT MILK RUSK") < 0.62,
          "'milk rusk' is not matched to milk")
    check(match.group_score(con, group("milk"), "Neilson 2% milk 4 L") >= 0.62, "a real milk still matches")
    check(match.group_score(con, group("cream cheese"), "Philadelphia Cream Cheese 250 g") >= 0.62,
          "cream cheese still matches")

    # 1. Ad-match only for the identical item: brand you buy, size you buy, not another chain's store brand.
    check(not plan.admatch_ok(con, gid("cream cheese"), "SELECTION CREAM CHEESE"), "store brand is not ad-matched")
    check(not plan.admatch_ok(con, gid("coke zero"), "Coca-Cola, Diet Coke or Fanta mini cans Pop"),
          "branded flyer line with no size is not ad-matched")
    check(not plan.admatch_ok(con, gid("coke zero"), "Coca-Cola Zero 12 x 355 mL"), "different size is not ad-matched")
    check(plan.admatch_ok(con, gid("coke zero"), "Coca-Cola Zero Sugar 24 x 355 mL"), "same brand and size is ad-matched")
    check(plan.admatch_ok(con, gid("lemons"), "LEMONS"), "unbranded produce is ad-matched")

    # 2. "$2.99lb $6.59/kg": the price is per lb.
    it = flipp.parse_item({"name": "JUMBO HARTLEY WALNUTS", "merchant_name": "Fortinos", "current_price": 2.99,
                           "post_price_text": "lb $6.59/kg"})
    check(abs(it["unit_price"] - 6.59) < 0.01, f"'lb $6.59/kg' read as $6.59/kg (got {it['unit_price']})")
    it = flipp.parse_item({"name": "Red peppers", "merchant_name": "Metro", "current_price": 3.99,
                           "post_price_text": "/lb"})
    check(abs(it["unit_price"] - 8.80) < 0.01, "'/lb' still converted to kg")

    # 6. Savings report ignores chains with no store nearby.
    for banner, name, price in [("fortinos", "LARGE LEMONS", 0.10), ("walmart", "LEMONS", 0.50)]:
        con.execute("INSERT INTO prices(group_id, banner, item_name, price, compare_unit, kind, source, status, "
                    "valid_to) VALUES (?,?,?,?, 'unit', 'sale', 'flipp', 'ok', '2026-12-31')",
                    (gid("lemons"), banner, name, price))
    con.commit()
    c = report.compare(con, today=TODAY)
    where = {x["item"]: x["where"] for x in c["cheaper_elsewhere"]}
    check(where.get("Lemons") == "Walmart", f"lemons cheaper at a nearby chain, not Fortinos (got {where})")

    # 5. No split across two stores of one chain; 'Next best' never names the chain already chosen.
    con.execute("INSERT INTO prices(store_id, group_id, banner, item_name, price, compare_unit, kind, source, "
                "status, seen_at) VALUES (100, ?, 'nofrills', 'Walnuts', 5.00, 'kg', 'regular', 'web', 'ok', ?)",
                (gid("walnuts"), TODAY))
    con.commit()
    p = plan.make_plan(con, ["lemons", "walnuts", "milk"], today=TODAY, top=5)
    combos = [p["stores"]] + [[{"store": s} for s in a["stores"]] for a in p["alternatives"]]
    check(all(len({s["store"]["banner"] for s in cb}) == len(cb) for cb in combos), "no plan visits one chain twice")
    alts = [k for s in p["stores"] for x in s["items"] for k in x["alternatives"]
            if k == plan.banner_name(s["store"]["banner"])]
    check(not alts, f"'Next best' never names the store's own chain (got {alts})")

    # 1. A flyer line for another format of the item ("mini cans") waits for review.
    real_search = flipp.search
    flipp.search = lambda q, pc: [{"name": "Coca-Cola, Diet Coke, Coca-Cola Zero Sugar or Fanta mini cans Pop",
                                   "merchant_name": "Walmart", "current_price": 3.97, "valid_to": "2026-12-31"}]
    try:
        flipp.refresh(con, [group("coke zero")], "M9V2W4", today=TODAY)
    finally:
        flipp.search = real_search
    st = con.execute("SELECT status FROM prices WHERE item_name LIKE '%mini cans%'").fetchone()
    check(st and st[0] == "pending", f"'mini cans' flyer line waits for review (got {st and st[0]})")

    # 3. Busy servers are retried; a failed store search ends with a hint, not a traceback.
    calls = []

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=None):
        calls.append(1)
        if len(calls) < 3:
            raise urllib.error.HTTPError(req.full_url, 502, "Bad Gateway", {}, None)
        return Resp(b'{"elements": []}')

    real = net.urllib.request.urlopen
    net.urllib.request.urlopen = fake_urlopen
    try:
        out = net.get_json("https://example.test/x", cache_hours=0, backoff=0)
    finally:
        net.urllib.request.urlopen = real
    check(out == {"elements": []} and len(calls) == 3, "502 is retried until it succeeds")

    def boom(*a, **k):
        raise TimeoutError("The read operation timed out")
    real_find, stores.find = stores.find, boom
    try:
        gs.cmd_stores_find(con, argparse.Namespace(near="home"))
        msg = ""
    except SystemExit as e:
        msg = str(e)
    finally:
        stores.find = real_find
    check("stores add" in msg, "store search failure suggests adding stores by hand")

    # 4. stores add saves the distance from home.
    real_geo, stores.geocode = stores.geocode, lambda addr, country="ca": (43.7412, -79.5889, "")
    try:
        with redirect_stdout(io.StringIO()):
            gs.cmd_stores_add(con, argparse.Namespace(banner="metro", address="1 Test Rd", name=None))
    finally:
        stores.geocode = real_geo
    km = con.execute("SELECT km_from_home FROM stores WHERE banner='metro'").fetchone()[0]
    check(km is not None and 2.0 < km < 2.4, f"stores add saves km from home (got {km})")

    # 8. Postal code typed in the address wins over the geocoder's guess.
    check(stores.postal_in("29 Barkwin Dr, Toronto, ON M9V 2W4") == "M9V2W4", "postal code read from the address")
    with redirect_stdout(io.StringIO()):
        gs.cmd_settings_set(con, argparse.Namespace(key="home_address", value="1 Test St, Toronto, ON M5S 1A1"))
    check(db.setting(con, "postal_code") == "M5S1A1", "settings set home_address saves its postal code")

    # 9. With fewer receipts than usual_min_receipts, prices refresh searches every item.
    seen = {}
    real_refresh = flipp.refresh
    flipp.refresh = lambda con, groups, pc, **k: seen.update(n=len(groups)) or {"saved": 0, "pending_review": 0,
                                                                                "errors": []}
    try:
        with redirect_stdout(io.StringIO()):
            gs.cmd_prices_refresh(con, argparse.Namespace(items=[], all=False, min_buys=2))
    finally:
        flipp.refresh = real_refresh
    n_groups = con.execute("SELECT COUNT(*) FROM product_groups").fetchone()[0]
    check(seen.get("n") == n_groups, f"first receipt: refresh searches all {n_groups} items (got {seen.get('n')})")

    print("\nALL PASSED" if not check.failed else "\nSOME TESTS FAILED")
    sys.exit(1 if check.failed else 0)


if __name__ == "__main__":
    main()
