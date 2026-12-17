"""Tests for the scripted steps: receipt text parsing, product fill-in, web pick, compare, bundle/import.

Run: python3 tests/test_fast.py
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
os.environ["GROCERY_HOME"] = tempfile.mkdtemp(prefix="gs-fast-")

import db  # noqa: E402
import receipt  # noqa: E402
import receipt_text  # noqa: E402
import report  # noqa: E402
import web  # noqa: E402

TEXT = """MAPLE NOFRILLS
1000 BAY ST TORONTO
21-GROCERY
05565363214 DARE CRACKERS HMRJ 2.25
Member Pricing -0.25
(2)06038314162 NN SCO POTATO CR HMRJ
2 @ $2.00 4.00
22-DAIRY
06112010233 ARMS CHED OLD MRJ 4.99
In-Store Offers 2000 Pts
27-PRODUCE
4011 BANANA MRJ
0.715 kg @ $1.52/kg 1.09
31-MEATS
2150960 FR MEAT COUNTER Q 6.53
36-OTHER
05870316435 PC L BAG DB HDL 0.25
SUBTOTAL 18.86
H=HST 13% 2.50 @ 13.000% 0.33
TOTAL 19.19
VISA ************1234 19.19
DateTime: 26/12/05 17:36:04
"""

ROWS = """chunks:1
old cheddar|Armstrong Old Cheddar Cheese, 400 g|5.47|6.97|
old cheddar|Black Diamond Old Cheddar 400 g|4.97||
butter|Kraft Smooth Peanut Butter 1 kg|5.97||
butter|Lactantia Salted Butter 454 g|6.47||
crackers|-
"""


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        check.failed = True


check.failed = False


def main():
    con = db.connect()

    # --- parse ---
    r, unparsed = receipt_text.parse(TEXT, store="Maple No Frills")
    L = {l["raw_name"]: l for l in r["lines"]}
    check(r["date"] == "2026-12-05", "YY/MM/DD date read")
    check(r["store"]["banner"] == "nofrills", "banner from store name")
    check(len(r["lines"]) == 6, f"6 item lines ({len(r['lines'])})")
    check(L["DARE CRACKERS"]["discount"] == -0.25, "member pricing becomes a discount")
    p = L["NN SCO POTATO CR"]
    check((p["qty"], p["unit_price"], p["line_total"]) == (2, 2.0, 4.0), "multi-buy line")
    b = L["BANANA"]
    check((b["unit"], b["qty"], b["unit_price"], b["line_total"]) == ("kg", 0.715, 1.52, 1.09), "weighed line")
    check(r["points_earned"] == 2000, "points summed")
    check((r["subtotal"], r["tax"], r["total"]) == (18.86, 0.33, 19.19), "subtotal, tax, total")
    check(not unparsed, f"nothing unparsed {unparsed}")
    errors, warnings, flags = receipt.validate(r)
    check(not errors and not warnings and not flags, f"totals check passes {warnings} {flags}")
    check(not any("1234" in json.dumps(l) for l in r["lines"]), "no card data in lines")

    # --- fill: nothing known yet, then compact products ---
    need = receipt_text.fill(con, r)
    check(len(need) == 4 and not any("MEAT COUNTER" in n or "BAG" in n for n in need),
          f"asks only for the 4 real items ({len(need)})")
    products = {"05565363214": ["Dare crackers", "Dare", "crackers"],
                "NN SCO POTATO CR": ["No Name scalloped potatoes", "No Name", "scalloped potatoes", "", "unit"],
                "06112010233": ["Armstrong old cheddar 400 g", "Armstrong", "old cheddar", "400 g", "kg"],
                "4011": ["Bananas", None, "bananas", None, "kg"]}
    need = receipt_text.fill(con, r, products=products)
    check(not need, "compact product lists fill every line")
    check(L["ARMS CHED OLD"]["product"]["size_unit"] == "g" and L["ARMS CHED OLD"]["product"]["size_value"] == 400,
          "size '400 g' expanded")
    res = receipt.ingest(con, r)
    check(res["ok"] and res["products_linked"] == 4, f"ingests ({res})")

    # --- second receipt: everything comes from the database ---
    r2, _ = receipt_text.parse(TEXT.replace("26/12/05", "26/12/09"), store="Maple No Frills")
    need = receipt_text.fill(con, r2)
    check(not need and sum(1 for l in r2["lines"] if l.get("product")) == 4, "known items filled from the database")
    receipt.ingest(con, r2)

    # --- web pick ---
    picked, unclear, missing = web.pick(con, ROWS, "walmart")
    by = {p["item"]: p for p in picked}
    check(by.get("old cheddar", {}).get("match") == "same" and by["old cheddar"]["price"] == 5.47,
          "same brand and size is 'same'")
    check(by["old cheddar"].get("regular_price") == 6.97, "regular price kept")
    check("butter" not in by or "Peanut" not in by["butter"]["name"], "peanut butter is not butter")
    check(any(m["item"] == "crackers" for m in missing), "no result is reported, not guessed")
    js, n = web.snippet([{"item": "old cheddar", "search": "Armstrong old cheddar", "brand": "Armstrong",
                          "banner": "walmart"}], "walmart")
    check(n == 1 and "Armstrong old cheddar" in js and js.startswith("await"), "snippet embeds the searches")

    # --- compare ---
    import gs
    gs.add_many(con, picked + [{"item": "scalloped potatoes", "banner": "walmart", "price": 1.50,
                                "name": "No Name Scalloped Potatoes", "match": "same"}])
    c = report.compare(con, "latest", today="2026-12-10")
    items = {x["item"]: x for x in c["cheaper_elsewhere"]}
    sp = items.get("No Name scalloped potatoes")
    check(sp and sp["save"] == 1.0, f"saving per line x qty ({sp})")
    check("Armstrong old cheddar 400 g" not in items, "No Frills cheaper on cheddar: not listed")
    check("Bananas" in c["no_other_price"], "items with no price elsewhere listed")
    md = report.to_markdown(c)
    check("Possible saving" in md, "markdown report")

    # --- bundle / import ---
    tmp = Path(tempfile.mkdtemp())
    (tmp / "r.json").write_text(json.dumps(r2))
    (tmp / "p.json").write_text(json.dumps(picked))
    env = dict(os.environ, GROCERY_HOME=tempfile.mkdtemp(prefix="gs-import-"))
    run = lambda *a: subprocess.run([sys.executable, str(SCRIPTS / "gs.py"), *a], capture_output=True, text=True,
                                    env=env, check=True).stdout
    run("bundle", str(tmp / "b.txt"), "--b64", "--receipts", str(tmp / "r.json"), "--prices", str(tmp / "p.json"))
    out = json.loads(run("import", str(tmp / "b.txt")))
    check(out["receipts_added"] == 1 and out["prices_saved"] == len(picked), f"b64 bundle imports ({out})")
    out = json.loads(run("import", str(tmp / "b.txt")))
    check(out["already_stored"] == 1, "importing twice skips the receipt")

    print("\nALL PASSED" if not check.failed else "\nSOME TESTS FAILED")
    sys.exit(1 if check.failed else 0)


if __name__ == "__main__":
    main()
