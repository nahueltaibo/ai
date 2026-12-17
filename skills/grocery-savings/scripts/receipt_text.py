"""Turn a receipt copied as plain text into receipt JSON, and fill in products already known.

Claude copies the receipt lines exactly as printed (no interpretation) into a text file; this
module does the rest: multi-buys, weighed items, member discounts, points, the date and totals.
Lines it can't read are returned so Claude can look at just those.

Known products are filled from the database (by UPC/PLU, then by receipt name) and from past
receipt JSON files (--known), so Claude only describes items it has never seen.
"""
import json
import re
from pathlib import Path

import db
from banners import banner_key
from receipt import normalize_code

MONEY = r"-?\$?\d{1,4}\.\d\d"
DEPT = re.compile(r"^\s*(\d{2})-([A-Z][A-Z &/]+?)\s*$")
# (2)06038314162 NN SCO POTATO CR HMRJ 4.00   |  4011 BANANAS   |  2150960 FR MEAT COUNTER Q 6.53
ITEM = re.compile(r"^\s*(?:\((\d+)\)\s*)?(\d{4,14})\s+(.+?)\s*(?:\s(" + MONEY + r"))?\s*$")
TAX_FLAG = re.compile(r"\s+(H?MRJ|H?RJ|H?MR|[HGPT]{1,2}|Q)$")
MULTI = re.compile(r"^\s*(\d+)\s*@\s*(?:(\d+)\s*/\s*)?\$?(\d+\.\d\d)(?:\s*ea\.?)?\s+(" + MONEY + r")\s*$", re.I)
WEIGHED = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(kg|lb)\s*@\s*\$?(\d+\.\d\d)\s*/\s*(?:kg|lb)\s+(" + MONEY + r")\s*$", re.I)
# "Member Pricing -0.25"  |  "ARCP: ($15.80) -3.16" (original price in brackets)
DISCOUNT = re.compile(r"^\s*([A-Za-z][A-Za-z .'/&]+?):?\s+(?:\(\$?\d+\.\d\d\)\s+)?(-\$?\d+\.\d\d|\$?\d+\.\d\d-)\s*$")
POINTS = re.compile(r"(\d[\d,]*)\s*pts\b", re.I)
SUBTOTAL = re.compile(r"^\s*SUB\s*-?\s*TOTAL\s+\$?(\d+\.\d\d)", re.I)
TAX = re.compile(r"^\s*(?:[A-Z]\s*=\s*)?(?:HST|GST|PST|QST|TAX)\b.*?\$?(\d+\.\d\d)\s*$", re.I)
TOTAL = re.compile(r"^\s*TOTAL\s+\$?(\d+\.\d\d)", re.I)
DATE_YMD = re.compile(r"(\d{2})/(\d{2})/(\d{2})\s+\d{2}:\d{2}")        # Loblaw: YY/MM/DD hh:mm
DATE_ISO = re.compile(r"(20\d{2})[-/](\d{2})[-/](\d{2})")
DATE_MDY = re.compile(r"\b(\d{2})/(\d{2})/(20\d{2})\b")                 # Walmart: MM/DD/YYYY
# Lines that are not items and carry nothing we need.
IGNORE = re.compile(r"\b(VISA|MASTERCARD|DEBIT|INTERAC|AMEX|CARD|AUTH|REF|APPROVED|CHANGE|CASH|"
                    r"TRANS|ACCOUNT|ACCT|THANK|SIGNATURE|CUSTOMER COPY|ITEMS?\s+SOLD|BALANCE|"
                    r"STORE|TEL|PHONE|HST\s*#|GST\s*#|REG|CASHIER|DateTime|www\.|TOTAL SAVINGS)", re.I)
NON_COMPARABLE = re.compile(r"(DEPOSIT|DEP\b|ENVIRO|BAG|ECO FEE|MEAT COUNTER|DELI COUNTER|BAKERY COUNTER)", re.I)


def _money(s):
    s = s.replace("$", "")
    neg = s.endswith("-") or s.startswith("-")
    v = float(s.strip("-"))
    return -v if neg else v


def parse(text, store=None, banner=None):
    """Return (receipt dict, unparsed lines)."""
    lines = [l.rstrip() for l in text.splitlines()]
    head = " ".join(lines[:8])
    banner = banner or banner_key(store or "") or banner_key(head) or None
    r = {"store": {"name": store or (lines[0].strip() if lines else "")}, "lines": []}
    if banner:
        r["store"]["banner"] = banner
    dept, unparsed, points = None, [], 0
    last = None
    for n, raw in enumerate(lines):
        s = raw.strip()
        if not s or (n == 0 and not store):
            continue
        m = DATE_YMD.search(s)
        if m and "date" not in r:
            r["date"] = f"20{m.group(1)}-{m.group(2)}-{m.group(3)}"
            continue
        m = DATE_ISO.search(s) or None
        if m and "date" not in r:
            r["date"] = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
            continue
        m = DATE_MDY.search(s)
        if m and "date" not in r:
            r["date"] = f"{m.group(3)}-{m.group(1)}-{m.group(2)}"
            continue
        m = DEPT.match(s)
        if m:
            dept = m.group(2).strip()
            last = None
            continue
        m = SUBTOTAL.match(s)
        if m:
            r["subtotal"] = float(m.group(1)); last = None
            continue
        m = TOTAL.match(s)
        if m:
            r["total"] = float(m.group(1)); last = None
            continue
        m = TAX.match(s)
        if m:
            r["tax"] = round(r.get("tax", 0) + float(m.group(1)), 2); last = None
            continue
        m = POINTS.search(s)
        if m:
            points += int(m.group(1).replace(",", ""))
            continue
        m = MULTI.match(s)
        if m and last is not None:
            qty = int(m.group(1))
            per = float(m.group(3)) / int(m.group(2) or 1)
            last.update(qty=qty, unit_price=round(per, 2), line_total=_money(m.group(4)))
            continue
        m = WEIGHED.match(s)
        if m and last is not None:
            w, u, p = float(m.group(1)), m.group(2).lower(), float(m.group(3))
            if u == "lb":
                w, p = round(w * 0.45359237, 3), round(p / 0.45359237, 2)
            last.update(qty=w, unit="kg", unit_price=p, line_total=_money(m.group(4)))
            continue
        m = DISCOUNT.match(s)
        if m and last is not None and not IGNORE.search(s):
            last["discount"] = round(last.get("discount", 0) - abs(_money(m.group(2))), 2)
            continue
        m = ITEM.match(s)
        if m:
            name = m.group(3)
            flag = TAX_FLAG.search(name)
            if flag:
                name = name[:flag.start()]
            ln = {"code": m.group(2), "raw_name": name.strip(), "qty": int(m.group(1) or 1), "unit": "each"}
            if dept:
                ln["department"] = dept
            if m.group(4):
                ln["line_total"] = _money(m.group(4))
                ln["unit_price"] = round(ln["line_total"] / ln["qty"], 2)
            r["lines"].append(ln)
            last = ln
            continue
        if not IGNORE.search(s) and re.search(r"\d\.\d\d", s):
            unparsed.append(s)       # only lines with an amount can matter for the totals
    if points:
        r["points_earned"] = points
    # An "item" with no price is a header line (e.g. "1000 BAY ST") or a misread: report, don't keep.
    kept, seen_item = [], False
    for ln in r["lines"]:
        if ln.get("line_total") is None:
            if seen_item or ln.get("department"):
                unparsed.append(f"no price: {ln['code']} {ln['raw_name']}")
            continue
        seen_item = True
        kept.append(ln)
    r["lines"] = kept
    return r, unparsed


# ---------- filling in products ----------

def _known_from_files(paths):
    """{('code', code) or ('name', raw_name): product} from past receipt JSON files."""
    known = {}
    for p in paths or []:
        p = Path(p)
        files = sorted(p.glob("*.json")) if p.is_dir() else [p]
        for f in files:
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            for r in data if isinstance(data, list) else [data]:
                if not isinstance(r, dict):
                    continue
                for ln in r.get("lines", []) or []:
                    prod = ln.get("product")
                    if not prod or not prod.get("name"):
                        continue
                    _, code = normalize_code(ln.get("code"))
                    if code:
                        known[("code", code)] = prod
                    if ln.get("raw_name"):
                        known[("name", ln["raw_name"])] = prod
    return known


def _from_db(con, banner, code, raw_name):
    kind, c = normalize_code(code)
    row = None
    if kind in ("upc", "plu"):
        row = con.execute(f"SELECT p.*, g.name grp, g.compare_unit cu FROM products p "
                          f"LEFT JOIN product_groups g ON g.id=p.group_id WHERE p.{kind}=?", (c,)).fetchone()
    if not row and raw_name:
        row = con.execute("SELECT p.*, g.name grp, g.compare_unit cu FROM aliases a JOIN products p ON p.id=a.product_id "
                          "LEFT JOIN product_groups g ON g.id=p.group_id WHERE a.raw_name=? AND "
                          "(a.banner=? OR ? IS NULL)", (raw_name, banner, banner)).fetchone()
    if not row:
        return None
    prod = {"name": row["name"], "group": row["grp"] or row["name"]}
    for k_db, k in (("brand", "brand"), ("size_value", "size_value"), ("size_unit", "size_unit"), ("cu", "compare_unit")):
        if row[k_db] is not None:
            prod[k] = row[k_db]
    return prod


def expand_product(v):
    """Products can be given compactly: [name, brand, group, size, compare_unit] ("400 g" for size)."""
    if v in (None, "skip", "-", False):
        return None
    if isinstance(v, dict):
        return v
    v = list(v) + [None] * 5
    name, brand, group, size, cu = v[:5]
    prod = {"name": name, "group": group or name}
    if brand:
        prod["brand"] = brand
    if size:
        m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*([A-Za-z]+)\s*$", str(size))
        if m:
            unit = m.group(2)
            unit = "L" if unit.lower() == "l" else unit.lower()
            prod["size_value"], prod["size_unit"] = float(m.group(1)), unit
    if cu:
        prod["compare_unit"] = cu
    return prod


def fill(con, r, known_paths=None, products=None):
    """Fill product for each line from: given products (by code or raw name), the DB, past receipts.
    Returns the list of lines still needing a product."""
    known = _known_from_files(known_paths)
    products = products or {}
    banner = r["store"].get("banner")
    need = []
    for i, ln in enumerate(r["lines"]):
        if ln.get("product"):
            continue
        if NON_COMPARABLE.search(ln.get("raw_name", "")) or ln.get("line_total") == 0:
            continue                     # deposits, bags, counter items, $0 lines: no product on purpose
        for key in (ln.get("code"), ln.get("raw_name"), str(i)):
            if key in products:
                p = expand_product(products[key])
                if p:
                    ln["product"] = p
                break
        else:
            _, c = normalize_code(ln.get("code"))
            p = (_from_db(con, banner, ln.get("code"), None) if con else None) or known.get(("code", c)) \
                or (_from_db(con, banner, None, ln.get("raw_name")) if con else None) \
                or known.get(("name", ln.get("raw_name")))
            if p:
                ln["product"] = dict(p)
            elif ln.get("code") and any(n.startswith(f"{ln['code']} ") for n in need):
                continue             # same product again (two packs of chicken): describe it once
            else:
                price = ln.get("unit_price")
                need.append(f"{ln.get('code') or i} {ln.get('raw_name')} "
                            f"({'$%.2f' % price if price is not None else '?'}{'/kg' if ln.get('unit') == 'kg' else ''}"
                            f"{', ' + ln['department'] if ln.get('department') else ''})")
    return need


def summary(r, unparsed, need, warnings, flags):
    lines = r["lines"]
    return {"store": r["store"].get("name"), "banner": r["store"].get("banner"), "date": r.get("date"),
            "subtotal": r.get("subtotal"), "total": r.get("total"), "lines": len(lines),
            "auto_filled": sum(1 for l in lines if l.get("product")),
            "need_product": need, "unparsed_lines": unparsed,
            "missing_price": [l["raw_name"] for l in lines if l.get("line_total") is None],
            "warnings": warnings, "flagged": flags}
