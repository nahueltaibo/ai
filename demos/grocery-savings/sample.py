"""Builds the demo's sample database and prints the real gs.py output the slides show.

Run: python demos/grocery-savings/sample.py   (store names and prices are made up)
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

GS = Path(__file__).resolve().parents[2] / "skills" / "grocery-savings" / "scripts" / "gs.py"
HOME = Path(tempfile.mkdtemp(prefix="gs-demo-"))
os.environ["GROCERY_HOME"] = str(HOME)

RECEIPT = """GREENWAY FOODS
22-DAIRY
06700000101 GW MILK 2% 2L MRJ 5.79
06700000102 GW LG EGGS 12 MRJ 4.49
06700000103 LACT BUTTER 454G MRJ 6.99
21-GROCERY
06700000104 GW QUICK OATS 1KG MRJ 3.99
08000070035 LAV QUAL ROSSA 1KG MRJ 24.99
(2)07680828073 BAR SPAGHETTI MRJ
2 @ $2.99 5.98
27-PRODUCE
4011 BANANAS MRJ
1.200 kg @ $1.74/kg 2.09
SUBTOTAL 54.32
TOTAL 54.32
DateTime: {date} 18:02:11
"""
PRODUCTS = {
    "06700000101": ["Greenway 2% milk 2 L", "Greenway", "milk 2%", "2 L", "L"],
    "06700000102": ["Greenway large eggs 12", "Greenway", "eggs", "12 ct", "unit"],
    "06700000103": ["Lactantia butter 454 g", "Lactantia", "butter", "454 g", "kg"],
    "06700000104": ["Greenway quick oats 1 kg", "Greenway", "oats", "1 kg", "kg"],
    "08000070035": ["Lavazza Qualita Rossa 1 kg", "Lavazza", "coffee beans", "1 kg", "kg"],
    "07680828073": ["Barilla spaghetti 900 g", "Barilla", "spaghetti", "900 g", "kg"],
    "4011": ["Bananas", None, "bananas", None, "kg"],
}
WEB = [  # what the store sites showed
    ("thrifty", "milk 2%", "Thrifty 2% Milk 2 L", 4.99, None, 2, "L", "similar"),
    ("thrifty", "eggs", "Thrifty Large Eggs 12", 3.79, None, 12, "ct", "similar"),
    ("thrifty", "butter", "Lactantia Butter 454 g", 5.49, 6.99, 454, "g", "same"),
    ("thrifty", "oats", "Thrifty Rolled Oats 1 kg", 2.99, None, 1, "kg", "similar"),
    ("thrifty", "spaghetti", "Barilla Spaghetti 900 g", 2.49, 2.99, 900, "g", "same"),
    ("harvest", "coffee beans", "Lavazza Qualita Rossa 1 kg", 17.99, 24.99, 1, "kg", "same"),
    ("harvest", "milk 2%", "Harvest Organic 2% Milk 2 L", 7.49, None, 2, "L", "similar"),
]


def gs(*args):
    return subprocess.run([sys.executable, str(GS), *args], capture_output=True, text=True, check=True,
                          encoding="utf-8").stdout


gs("init")
for k, v in (("home_lat", "43.65"), ("home_lon", "-79.40"), ("home_address", "sample"),
             ("payment_methods", "greenway-card")):
    gs("settings", "set", k, v)
(HOME / "p.json").write_text(json.dumps(PRODUCTS))
for d in ("26/12/03", "26/12/10"):
    (HOME / "r.txt").write_text(RECEIPT.replace("{date}", d))
    gs("receipt", "add", str(HOME / "r.txt"), "--store", "Greenway Foods", "--banner", "greenway",
       "--products", str(HOME / "p.json"))

sys.path.insert(0, str(GS.parent))
import db  # noqa: E402
con = db.connect()
con.execute("UPDATE stores SET km_from_home=0.6")
con.execute("INSERT INTO stores(banner, name, km_from_home) VALUES ('thrifty', 'Thrifty', 1.8)")
con.execute("INSERT INTO stores(banner, name, km_from_home) VALUES ('harvest', 'Harvest Market', 3.2)")
con.commit()
rows = [{"item": i, "banner": b, "name": n, "price": p, "size_value": v, "size_unit": u, "match": m,
         **({"regular_price": r} if r else {})} for b, i, n, p, r, v, u, m in WEB]
(HOME / "web.json").write_text(json.dumps(rows))
gs("prices", "add-many", str(HOME / "web.json"))
gs("promos", "add", "greenway", "10% off Wednesdays", "--pct", "10", "--days", "wed", "--payment", "greenway-card")

# A flyer deal on butter, as `prices refresh` would save it.
con.execute("INSERT INTO prices(group_id, banner, item_name, price, unit_price, compare_unit, kind, source, note, "
            "valid_to, status) SELECT id, 'harvest', 'Lactantia Butter 454 g', 4.49, 9.89, 'kg', 'sale', 'flipp', "
            "'match 0.95', '2026-12-23', 'ok' FROM product_groups WHERE name='butter'")
con.execute("INSERT INTO price_history(group_id, banner, item_name, price, unit_price, compare_unit, source, seen_on, "
            "valid_to) SELECT id, 'harvest', 'Lactantia Butter 454 g', 4.49, 9.89, 'kg', 'flipp', '2026-12-17', "
            "'2026-12-23' FROM product_groups WHERE name='butter'")
con.commit()

(HOME / "list.txt").write_text("2 x milk\neggs\noats\ncoffee beans\n1.5 kg bananas\n2 x spaghetti\nbutter\n")
print("=== compare\n" + gs("compare"))
print("=== plan\n" + gs("plan", str(HOME / "list.txt"), "--day", "wed"))
print("=== deals\n" + gs("deals", "check", "--no-refresh"))
