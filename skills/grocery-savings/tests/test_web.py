"""Offline test of website prices: todo list, bulk save, use in plan. Run: python3 tests/test_web.py"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
GS = str(HERE.parent / "scripts" / "gs.py")
env = dict(os.environ, GROCERY_HOME=tempfile.mkdtemp(prefix="gs-web-"))
failed = False


def run(*args):
    return subprocess.run([sys.executable, GS, *args], env=env, capture_output=True, text=True, check=True).stdout


def check(cond, msg):
    global failed
    print(("PASS " if cond else "FAIL ") + msg)
    failed |= not cond


run("receipt", "add", str(HERE / "sample_receipt_nofrills.json"))
sys.path.insert(0, str(HERE.parent / "scripts"))
os.environ["GROCERY_HOME"] = env["GROCERY_HOME"]
import db  # noqa: E402
con = db.connect()
for b, km in (("walmart", 3.0), ("metro", 2.0), ("foodbasics", 1.5)):
    con.execute("INSERT INTO stores(banner, name, km_from_home) VALUES (?, ?, ?)", (b, b, km))
con.execute("UPDATE stores SET km_from_home=0.8 WHERE banner='nofrills'")
con.commit()

lst = Path(env["GROCERY_HOME"]) / "list.txt"
lst.write_text("4 x old cheddar\nbutter\n")
todo = json.loads(run("web", "todo", "--list", str(lst), "--json"))
check(len(todo) == 8, f"2 items x 4 chains with sites = 8 lookups ({len(todo)})")
check(all(t["url"].startswith("https://") for t in todo), "each lookup has a search URL")

# Prices as read on the sites on 2026-12-06 (No Frills, Walmart, Metro, Food Basics).
web = [
    {"item": "old cheddar", "banner": "nofrills", "name": "Armstrong Old Cheddar Cheese 400 g", "price": 4.99,
     "regular_price": 6.00, "size_value": 400, "size_unit": "g", "match": "same"},
    {"item": "old cheddar", "banner": "walmart", "name": "Armstrong Old Cheddar Cheese 400 g", "price": 7.96,
     "size_value": 400, "size_unit": "g", "match": "same"},
    {"item": "old cheddar", "banner": "metro", "name": "Selection Old Cheddar Cheese 400 g", "price": 5.99,
     "size_value": 400, "size_unit": "g", "match": "similar"},
    {"item": "old cheddar", "banner": "foodbasics", "name": "Black Diamond Old Orange Cheddar 400 g", "price": 4.49,
     "regular_price": 7.99, "size_value": 400, "size_unit": "g", "match": "similar"},
]
f = Path(env["GROCERY_HOME"]) / "web.json"
f.write_text(json.dumps(web))
out = run("prices", "add-many", str(f))
check("saved 4" in out, "4 website prices saved")
todo2 = json.loads(run("web", "todo", "--list", str(lst), "--json"))
check(len(todo2) == 4, f"fresh prices drop off the todo list ({len(todo2)} left, butter only)")
run("settings", "set", "use_price_match", "false")
run("settings", "set", "min_saving_per_extra_stop", "0.5")
plan = run("plan", str(lst))
print(plan)
check("Food Basics" in plan and "similar item" in plan, "similar cheaper item at another chain is used and labelled")
sys.exit(1 if failed else 0)
