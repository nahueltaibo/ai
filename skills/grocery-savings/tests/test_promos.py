"""Offline test of store-wide promos and ranked plans. Run: python3 tests/test_promos.py"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
os.environ["GROCERY_HOME"] = tempfile.mkdtemp(prefix="gs-promos-")

import db  # noqa: E402
import gs  # noqa: E402
import plan  # noqa: E402

failed = False


def check(cond, msg):
    global failed
    print(("PASS " if cond else "FAIL ") + msg)
    failed |= not cond


con = db.connect()
for k, v in (("cost_per_km", "0"), ("min_saving_per_extra_stop", "0")):
    db.set_setting(con, k, v)
con.execute("INSERT INTO stores(banner, name, km_from_home) VALUES ('nofrills', 'No Frills', 1.0)")
con.execute("INSERT INTO stores(banner, name, km_from_home) VALUES ('walmart', 'Walmart', 1.5)")
con.commit()
gs.add_many(con, [
    {"item": "old cheddar", "banner": "nofrills", "name": "Armstrong Old Cheddar", "price": 10.00, "match": "same"},
    {"item": "old cheddar", "banner": "walmart", "name": "Armstrong Old Cheddar", "price": 10.50, "match": "same"},
    {"item": "butter", "banner": "nofrills", "name": "Lactantia Butter", "price": 6.00, "match": "same"},
    {"item": "butter", "banner": "walmart", "name": "Lactantia Butter", "price": 5.00, "match": "same"},
])
con.execute("INSERT INTO store_promos(banner, description, days, payment, pct) "
            "VALUES ('walmart', '10% off Wednesdays', 'wed', 'scene', 10)")
con.commit()
lst = ["old cheddar", "butter"]
banners = lambda p: sorted(s["store"]["banner"] for s in p["stores"])
today = "2026-12-16"  # a Wednesday

p = plan.make_plan(con, lst, today=today, day="thu", payments="scene")
check(banners(p) == ["nofrills", "walmart"] and p["promo_discount"] == 0, "Thursday: no promo, split wins")

p = plan.make_plan(con, lst, today=today, payments="scene")
check(p["day"] == "wed", "day defaults to the weekday of today")
check(banners(p) == ["walmart"] and p["promo_discount"] == 1.55, f"Wednesday with the card: Walmart alone ({banners(p)})")
check("10% off Wednesdays (scene) -$1.55" in plan.to_markdown(p), "promo shown on the store's subtotal")

p = plan.make_plan(con, lst, today=today, payments="")
check(banners(p) == ["nofrills", "walmart"], "Wednesday without the card: promo ignored")

db.set_setting(con, "payment_methods", "Scene")
p = plan.make_plan(con, lst, today=today)
check(banners(p) == ["walmart"], "payment_methods setting is the default")

con.execute("UPDATE store_promos SET cap=0.5"); con.commit()
p = plan.make_plan(con, lst, today=today)
check(banners(p) == ["nofrills", "walmart"] and p["promo_discount"] == 0.5, "cap limits the discount")

con.execute("UPDATE store_promos SET cap=NULL, valid_until='2026-12-15'"); con.commit()
p = plan.make_plan(con, lst, today=today)
check(p["promo_discount"] == 0, "expired promo ignored")

p = plan.make_plan(con, lst, today=today, top=3)
alts = [sorted(s["banner"] for s in a["stores"]) for a in p["alternatives"]]
check(len(alts) == 2 and ["nofrills", "walmart"] not in alts, f"two other options, each a different store set ({alts})")
check("Other options:" in plan.to_markdown(p), "other options listed")
check(not plan.make_plan(con, lst, today=today, top=1)["alternatives"], "--top 1 shows only the best plan")

env = dict(os.environ)
run = lambda *a: subprocess.run([sys.executable, str(SCRIPTS / "gs.py"), *a], capture_output=True, text=True,
                                env=env, check=True, encoding="utf-8").stdout
run("promos", "add", "No Frills", "5% off Saturdays", "--pct", "5", "--days", "sat")
out = run("promos", "list")
check("No Frills" in out and "days: sat" in out, "promos add and list from the command line")
pid = [line.split("]")[0].strip(" [") for line in out.splitlines() if "Saturdays" in line][0]
run("promos", "remove", pid)
check("Saturdays" not in run("promos", "list"), "promos remove")
sys.exit(1 if failed else 0)
