"""Offline test of usual-item tracking and deal alerts. Run: python3 tests/test_deals.py"""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
os.environ["GROCERY_HOME"] = tempfile.mkdtemp(prefix="gs-deals-")

import db  # noqa: E402
import deals  # noqa: E402
import receipt  # noqa: E402
from sources import flipp  # noqa: E402

FLYER = {
    "butter": [{"name": "Lactantia Butter 454 g", "merchant_name": "FreshCo", "current_price": 3.49,
                "valid_from": "2026-12-04", "valid_to": "2026-12-10"}],
    "old cheddar": [{"name": "Armstrong Old Cheddar Cheese 400 g", "merchant_name": "No Frills",
                     "current_price": 4.49, "valid_from": "2026-12-04", "valid_to": "2026-12-10"}],
    "coke zero": [{"name": "Coca-Cola Zero 12 x 355 mL", "merchant_name": "No Frills", "current_price": 15,
                   "pre_price_text": "2/", "valid_from": "2026-12-04", "valid_to": "2026-12-10"}],
}
failed = False


def check(cond, msg):
    global failed
    print(("PASS " if cond else "FAIL ") + msg)
    failed |= not cond


con = db.connect()
r1 = json.loads((HERE / "sample_receipt_nofrills.json").read_text())
r2 = dict(r1, date="2026-11-28", total=99.0, subtotal=None, tax=None,
          lines=[l for l in r1["lines"] if (l.get("product") or {}).get("group") in ("butter", "old cheddar", "coke zero")])
receipt.ingest(con, r1)
receipt.ingest(con, r2)
con.execute("INSERT INTO stores(banner, name, km_from_home) VALUES ('freshco', 'FreshCo', 3.1)")
con.commit()

usual = {g["name"] for g in deals.usual_groups(con)}
check(usual == {"butter", "old cheddar", "coke zero"}, f"usual items = bought on 2+ receipts ({sorted(usual)})")

flipp.search = lambda q, pc: FLYER.get(q, [])
sent = []
deals.send_email = lambda con, subject, body: sent.append((subject, body))
db.set_setting(con, "alert_email", "me@example.com")

rep = deals.check(con, email=True, today="2026-12-06", postal_code="M5S1A1")
names = [d["group"] for d in rep["deals"]]
check("butter" in names, "butter 30% below usual -> alert")
check("old cheddar" not in names, "cheddar 10% below usual -> no alert")
check("coke zero" in names, "coke zero 46% below (thin history, 30% bar) -> alert")
check(len(sent) == 1, "one email for all deals")
print("\n" + sent[0][0] + "\n" + sent[0][1] + "\n")

rep2 = deals.check(con, email=True, today="2026-12-07", postal_code="M5S1A1")
check(not rep2["deals"] and len(sent) == 1, "same deals are not emailed twice")

con.execute("DELETE FROM alerts_sent"); con.commit()
db.set_setting(con, "deal_max_per_email", "1")
rep3 = deals.check(con, email=False, today="2026-12-07", postal_code="M5S1A1")
check(len(rep3["deals"]) == 1 and rep3["deals"][0]["group"] == "coke zero", "cap keeps only the biggest discount")

rep4 = deals.check(con, email=False, today="2026-12-11", postal_code="M5S1A1")
check(not rep4["deals"], "expired flyer -> no alert")
sys.exit(1 if failed else 0)
