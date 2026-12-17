"""Receipt savings report: for each item on a receipt, was it cheaper anywhere else?

Compares what was paid with every known price for the same item group at other chains (website
shelf prices, this week's flyers, other receipts), per kg / L when sizes are known, else per
package. Replaces the item-by-item comparison Claude used to do by hand.
"""
from datetime import date, datetime, timedelta

import db
from banners import BANNERS, banner_name
from match import score
from plan import nearby_stores
from units import parse_size, to_base
from web import _count

MIN_SAVING = 0.10


def _same_package(ln, paid_unit, o):
    """Compare package prices only when they are clearly the same package.

    Both sizes known and different -> no. One size missing -> only a website price marked 'same item'
    (flyer names like "Coca-Cola 2 L or 12 x 355 mL" are too loose). No sizes -> names must match well.
    """
    if o["compare_unit"] == "kg" and o["unit_price"] == o["price"]:
        return False                                   # a per-kg price, not a package
    if paid_unit and o["unit_price"]:
        return False                                   # both sized: compared per unit above, or not comparable
    ov, _ = parse_size(o["item_name"] or "")
    name_score = score(f"{ln['brand'] or ''} {ln['pname']}", o["item_name"] or "")
    if paid_unit or o["unit_price"] or ov:
        return "same item" in (o["note"] or "") and name_score >= 0.6
    if o["source"] == "flipp" and (ln["department"] or "").upper() != "PRODUCE":
        return False          # unsized flyer packs ("Philadelphia cream cheese") can be any size
    return name_score >= 0.6


def _same_format(ln, o):
    """Per-unit check guard: a 12-can pack is not a 2 L bottle, and 'X or Y' flyer lines must name the item."""
    if o["source"] != "flipp":
        return True
    pc, oc = _count(ln["pname"] or ""), _count(o["item_name"] or "")
    if pc != oc:
        return False
    return score(f"{ln['brand'] or ''} {ln['pname']}", o["item_name"] or "") >= 0.6


def nearby_banners(con):
    """Chains you could shop at: a known store within reach, else the `chains` setting."""
    out = {s["banner"] for s in nearby_stores(con) if s["km_from_home"] is not None}
    return out or {c.strip() for c in (db.setting(con, "chains") or "").split(",") if c.strip()}


def _receipt(con, which):
    if which in (None, "latest"):
        return con.execute("SELECT * FROM receipts ORDER BY date DESC, id DESC LIMIT 1").fetchone()
    return con.execute("SELECT * FROM receipts WHERE id=?", (int(which),)).fetchone()


def compare(con, which="latest", today=None):
    r = _receipt(con, which)
    if not r:
        return None
    today = today or date.today().isoformat()
    stale = db.setting(con, "stale_after_days", int) or 14
    cutoff = (datetime.fromisoformat(today) - timedelta(days=stale)).date().isoformat()
    store = con.execute("SELECT * FROM stores WHERE id=?", (r["store_id"],)).fetchone()
    can_match = BANNERS.get(store["banner"], {}).get("price_match")
    nearby = nearby_banners(con)
    rows, no_data, cheapest_here = [], [], []
    lines = con.execute(
        "SELECT l.*, p.name pname, p.brand, p.size_value, p.size_unit, p.group_id, g.name gname "
        "FROM receipt_lines l JOIN products p ON p.id=l.product_id LEFT JOIN product_groups g ON g.id=p.group_id "
        "WHERE l.receipt_id=?", (r["id"],)).fetchall()
    for ln in lines:
        qty = float(ln["qty"] or 1)
        paid_total = float(ln["line_total"] or 0) + float(ln["discount"] or 0)
        if paid_total <= 0:
            continue
        paid_each = paid_total / qty
        if ln["unit"] == "kg":
            paid_unit, cu, amount = paid_each, "kg", qty          # per kg, qty kg bought
        else:
            v, cu = to_base(ln["size_value"], ln["size_unit"])
            if not v:
                v, cu = parse_size(ln["pname"])
            paid_unit, amount = (paid_each / v, qty * v) if v else (None, None)
        opts = con.execute(
            "SELECT * FROM prices WHERE group_id=? AND IFNULL(status,'ok')='ok' AND banner IS NOT ? "
            "AND (valid_to IS NULL OR valid_to >= ?) AND (source='flipp' OR substr(seen_at,1,10) >= ?)",
            (ln["group_id"], store["banner"], today, cutoff)).fetchall()
        best = None
        for o in opts:
            if o["banner"] not in nearby:
                continue
            similar = "similar" in (o["note"] or "")
            if paid_unit and o["unit_price"] and o["compare_unit"] == cu and cu in ("kg", "L", "unit") \
                    and _same_format(ln, o):
                save = (paid_unit - o["unit_price"]) * amount
                basis = f"${o['unit_price']:.2f}/{cu}"
            elif ln["unit"] != "kg" and o["price"] and _same_package(ln, paid_unit, o):
                save = (paid_each - o["price"]) * qty
                basis = f"${o['price']:.2f}"
            else:
                continue
            cand = {"save": round(save, 2), "banner": o["banner"], "name": o["item_name"], "basis": basis,
                    "source": o["source"], "similar": similar}
            # prefer the same product over a similar one unless the similar one saves clearly more
            key = cand["save"] - (0.5 if similar else 0)
            if best is None or key > best["save"] - (0.5 if best["similar"] else 0):
                best = cand
        item = ln["pname"] or ln["raw_name"]
        if best is None:
            no_data.append(item)
            continue
        if best["save"] < MIN_SAVING:
            cheapest_here.append(item)
            continue
        note = []
        if best["similar"]:
            note.append("similar item")
        if best["source"] == "flipp":
            note.append("flyer" + (", ad-match here" if can_match else ""))
        rows.append({"item": item, "qty": qty if ln["unit"] != "kg" else f"{qty:g} kg", "paid": round(paid_total, 2),
                     "where": banner_name(best["banner"]), "price": best["basis"], "name": best["name"],
                     "save": best["save"], "note": ", ".join(note)})
    rows.sort(key=lambda x: -x["save"])
    return {"receipt_id": r["id"], "date": r["date"], "store": banner_name(store["banner"]),
            "total": r["total"], "items_compared": len(rows) + len(cheapest_here),
            "cheapest_here": len(cheapest_here), "cheaper_elsewhere": rows,
            "possible_saving": round(sum(x["save"] for x in rows), 2),
            "same_item_saving": round(sum(x["save"] for x in rows if "similar" not in x["note"]), 2),
            "no_other_price": no_data}


def to_markdown(c):
    if not c:
        return "No receipts yet."
    out = [f"**{c['store']}, {c['date']}, ${c['total']}**: {c['store']} was cheapest on {c['cheapest_here']} "
           f"of {c['items_compared']} items with prices elsewhere."]
    if c["cheaper_elsewhere"]:
        out += ["", "| Item | Paid | Cheaper at | Price there | Save | Note |", "| --- | --- | --- | --- | --- | --- |"]
        for x in c["cheaper_elsewhere"]:
            out.append(f"| {x['item']} | ${x['paid']:.2f} | {x['where']} | {x['price']} | ${x['save']:.2f} | {x['note']} |")
        out += ["", f"Possible saving: ${c['possible_saving']:.2f} "
                    f"(${c['same_item_saving']:.2f} on identical items)."]
    else:
        out.append("Nothing was cheaper elsewhere.")
    if c["no_other_price"]:
        out.append(f"No price elsewhere yet for {len(c['no_other_price'])} items: "
                   + ", ".join(c["no_other_price"][:12]) + ("..." if len(c["no_other_price"]) > 12 else ""))
        if c["items_compared"] == 0:
            out.append("Next: `gs.py prices refresh` searches this week's flyers for them.")
    return "\n".join(out)
