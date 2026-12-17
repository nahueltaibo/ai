"""Validate a receipt JSON (written by Claude from a photo) and store it.

The JSON shape is in templates/receipt.schema.json. Payment details are never stored.
"""
import json
import re

import db
from banners import banner_key
from units import to_base

TOLERANCE = 0.05
PAYMENT_KEYS = {"card_number", "card", "auth", "auth_number", "ref", "reference", "account", "payment"}


def upc_check_digit(digits11):
    d = [int(c) for c in digits11]
    s = 3 * sum(d[0::2]) + sum(d[1::2])
    return str((10 - s % 10) % 10)


def normalize_code(code):
    """Return ('upc', 12 digits) / ('plu', 4-5 digits) / ('store', code) / (None, None)."""
    if not code:
        return None, None
    c = re.sub(r"\D", "", str(code))
    if len(c) in (4, 5) and c[0] in "34789":
        return "plu", c
    if len(c) == 11:              # Loblaw receipts print UPC-A without check digit
        return "upc", c + upc_check_digit(c)
    if len(c) == 12:
        return "upc", c
    if len(c) == 13 and c.startswith("0"):
        return "upc", c[1:]
    if len(c) in (8, 13, 14):
        return "upc", c
    return "store", c


def validate(r):
    """Return (errors, warnings, per-line flags)."""
    errors, warnings, flags = [], [], {}
    for k in ("store", "date", "lines"):
        if k not in r:
            errors.append(f"missing '{k}'")
    if errors:
        return errors, warnings, flags
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(r["date"])):
        errors.append("date must be YYYY-MM-DD")
    total_lines = 0.0
    for i, ln in enumerate(r["lines"]):
        lt = ln.get("line_total")
        if lt is None:
            flags[i] = "no line_total"
            continue
        total_lines += float(lt) + float(ln.get("discount") or 0)
        q, up = ln.get("qty"), ln.get("unit_price")
        if q and up and abs(float(q) * float(up) - float(lt)) > TOLERANCE + 0.01 * float(lt):
            flags[i] = f"qty x unit_price = {float(q) * float(up):.2f} but line_total = {lt}"
    sub = r.get("subtotal")
    if sub is not None and abs(total_lines - float(sub)) > TOLERANCE:
        warnings.append(f"lines add up to {total_lines:.2f} but subtotal is {sub}: "
                        f"a line is probably missing or misread")
    if sub is not None and r.get("tax") is not None and r.get("total") is not None:
        if abs(float(sub) + float(r["tax"]) - float(r["total"])) > TOLERANCE:
            warnings.append("subtotal + tax does not equal total")
    for k in PAYMENT_KEYS & set(r):
        warnings.append(f"ignored payment field '{k}'")
    return errors, warnings, flags


def find_or_create_store(con, s):
    banner = s.get("banner") or banner_key(s.get("name", "")) or "other"
    addr = (s.get("address") or "").strip()
    row = con.execute("SELECT id FROM stores WHERE banner = ? AND address = ?", (banner, addr)).fetchone()
    if row:
        return row["id"]
    cur = con.execute(
        "INSERT INTO stores(banner, name, address, lat, lon, source) VALUES (?, ?, ?, ?, ?, 'receipt')",
        (banner, s.get("name"), addr, s.get("lat"), s.get("lon")),
    )
    return cur.lastrowid


def ingest(con, r, photo_path=None):
    errors, warnings, flags = validate(r)
    if errors:
        return {"ok": False, "errors": errors}
    store_id = find_or_create_store(con, r["store"])
    banner = con.execute("SELECT banner FROM stores WHERE id=?", (store_id,)).fetchone()["banner"]
    clean = {k: v for k, v in r.items() if k not in PAYMENT_KEYS}
    try:
        cur = con.execute(
            "INSERT INTO receipts(store_id, date, subtotal, tax, total, points_earned, photo_path, source_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (store_id, r["date"], r.get("subtotal"), r.get("tax"), r.get("total"),
             r.get("points_earned"), photo_path, json.dumps(clean, ensure_ascii=False)),
        )
    except Exception as e:  # sqlite3.IntegrityError
        if "UNIQUE" in str(e):
            return {"ok": False, "errors": ["this receipt is already stored"]}
        raise
    receipt_id = cur.lastrowid
    n_products = 0
    for i, ln in enumerate(r["lines"]):
        kind, code = normalize_code(ln.get("code"))
        p = ln.get("product") or {}
        product_id = None
        if p.get("name"):
            cu = p.get("compare_unit")
            if not cu:
                _, cu = to_base(p.get("size_value"), p.get("size_unit"))
                cu = cu or ("kg" if ln.get("unit") == "kg" else "unit")
            group_id = db.get_or_create_group(con, p.get("group") or p["name"], ln.get("department"), cu)
            product_id = db.get_or_create_product(
                con, name=p["name"], brand=p.get("brand"),
                upc=code if kind == "upc" else None, plu=code if kind == "plu" else None,
                size_value=p.get("size_value"), size_unit=p.get("size_unit"), group_id=group_id)
            con.execute("INSERT OR REPLACE INTO aliases(banner, raw_name, product_id) VALUES (?, ?, ?)",
                        (banner, ln.get("raw_name", ""), product_id))
            n_products += 1
            _record_price(con, product_id, group_id, store_id, banner, ln, p, r["date"])
        con.execute(
            "INSERT INTO receipt_lines(receipt_id, department, code, raw_name, qty, unit, unit_price, "
            "line_total, discount, product_id, flagged) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (receipt_id, ln.get("department"), code, ln.get("raw_name"), ln.get("qty", 1),
             ln.get("unit", "each"), ln.get("unit_price"), ln.get("line_total"),
             ln.get("discount") or 0, product_id, flags.get(i)),
        )
    con.commit()
    return {"ok": True, "receipt_id": receipt_id, "store_id": store_id, "lines": len(r["lines"]),
            "products_linked": n_products, "warnings": warnings,
            "flagged_lines": {r["lines"][i].get("raw_name"): f for i, f in flags.items()}}


def _record_price(con, product_id, group_id, store_id, banner, ln, p, date):
    """A receipt line is a verified store-specific price."""
    qty = float(ln.get("qty") or 1)
    total = float(ln.get("line_total") or 0) + float(ln.get("discount") or 0)
    if total <= 0:
        return
    if ln.get("unit") == "kg":
        price = ln.get("unit_price") or (total / qty if qty else None)
        unit_price, cu = price, "kg"
    else:
        price = ln.get("unit_price") or total / qty
        val, cu = to_base(p.get("size_value"), p.get("size_unit"))
        unit_price = round(price / val, 4) if val else None
        cu = cu or "unit"
    note = "multi-buy" if qty > 1 and ln.get("unit") != "kg" else None
    con.execute(
        "INSERT INTO prices(product_id, group_id, store_id, banner, item_name, price, unit_price, compare_unit, "
        "kind, source, note, seen_at) VALUES (?,?,?,?,?,?,?,?, 'receipt', 'receipt', ?, ?)",
        (product_id, group_id, store_id, banner, p.get("name"), round(price, 2), unit_price, cu, note, date),
    )
    con.execute(
        "INSERT OR IGNORE INTO price_history(group_id, banner, item_name, price, unit_price, compare_unit, source, "
        "seen_on) VALUES (?,?,?,?,?,?, 'receipt', ?)",
        (group_id, banner, p.get("name"), round(price, 2), unit_price, cu, date),
    )
