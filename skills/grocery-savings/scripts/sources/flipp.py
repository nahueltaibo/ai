"""Weekly flyer prices from Flipp, searched by postal code.

Unofficial interface used by the Flipp web app. Personal, low-volume use only: one search per
product group per week, cached. If it stops working, the planner falls back to receipt prices.
"""
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from banners import banner_key  # noqa: E402
from net import get_json  # noqa: E402
from units import parse_size, per_kg_from_text  # noqa: E402

SEARCH = "https://backflipp.wishabi.com/flipp/items/search"
LOCALE = "en-ca"  # set from the country setting by refresh()


def search(query, postal_code):
    data = get_json(SEARCH, {"locale": LOCALE, "postal_code": postal_code, "q": query},
                    min_interval=1.5, cache_hours=12)
    return data.get("items", []) if isinstance(data, dict) else []


def parse_item(it):
    """Normalize one Flipp item. Returns None if it has no usable price."""
    name = it.get("name") or ""
    merchant = it.get("merchant_name") or it.get("merchant") or ""
    price = it.get("current_price")
    pre = (it.get("pre_price_text") or "").strip()
    post = (it.get("post_price_text") or "").strip()
    story = it.get("sale_story") or ""
    if price in (None, ""):
        m = re.search(r"\$\s*(\d+(?:\.\d+)?)", f"{pre} {story}")
        if not m:
            return None
        price = m.group(1)
    price = float(price)
    note = None
    m = re.match(r"^(\d+)\s*(/|for)", pre, re.I)
    if m and int(m.group(1)) > 1:       # "2/$5" -> 2.50 each
        n = int(m.group(1))
        note = f"{n} for ${price:.2f}"
        price = price / n
    by_weight = False
    pkg_text = f"{post} {story}"
    per_kg = None
    lead = re.match(r"^/?\s*(lbs?|kg|100\s*g)\b", post, re.I)   # the unit the price itself is in
    if lead:
        unit = lead.group(1).lower().replace(" ", "")
        by_weight = True
        per_kg = price if unit == "kg" else price * 10 if unit == "100g" else round(price / 0.45359237, 2)
    elif re.search(r"/\s*(lb|kg)\b", post, re.I):
        # "ea. $6.59/kg": the per-kg figure carries its own number; "/kg" alone means the price is per kg
        by_weight = True
        per_kg = per_kg_from_text(post) or (price if re.search(r"/\s*kg", post, re.I)
                                            else round(price / 0.45359237, 2))
    else:
        per_kg = per_kg_from_text(pkg_text)
    size_val, size_unit = parse_size(f"{name} {it.get('description') or ''} {story}")
    if by_weight:
        note = note or f"${price:.2f}{post}"
        price = per_kg
        unit_price, cu = per_kg, "kg"
    elif size_val:
        unit_price, cu = round(price / size_val, 4), size_unit
    else:
        unit_price, cu = None, None
    return {
        "name": name, "merchant": merchant, "banner": banner_key(merchant),
        "price": round(price, 2), "unit_price": unit_price, "compare_unit": cu,
        "size_value": size_val, "size_unit": size_unit, "by_weight": by_weight,
        "note": note or (story[:80] if story else None),
        "valid_from": (it.get("valid_from") or "")[:10], "valid_to": (it.get("valid_to") or "")[:10],
    }


def refresh(con, groups, postal_code, min_score=0.62, review_score=0.3, today=None):
    """Search each group and save matching items from known banners as sale prices.

    Score >= min_score: used right away. Between review_score and min_score: saved as 'pending'
    for Claude to accept or reject (gs.py prices review). Lower: ignored.
    """
    from match import brand_allowed, group_score
    from web import _adds_form
    import db
    global LOCALE
    LOCALE = f"en-{db.setting(con, 'country') or 'ca'}"
    today = today or date.today().isoformat()
    con.execute("DELETE FROM prices WHERE source='flipp' AND valid_to < ?", (today,))
    saved, pending, errors = 0, 0, []
    for g in groups:
        try:
            items = search(g["search"] or g["name"], postal_code)
        except Exception as e:
            errors.append(f"{g['name']}: {e}")
            continue
        names = [g["name"]] + [p["name"] for p in con.execute("SELECT name FROM products WHERE group_id=?", (g["id"],))]
        rejected = {r[0] for r in con.execute(
            "SELECT item_name FROM prices WHERE source='flipp' AND group_id=? AND status='rejected'", (g["id"],))}
        con.execute("DELETE FROM prices WHERE source='flipp' AND group_id=? AND status != 'rejected'", (g["id"],))
        for raw in items:
            it = parse_item(raw)
            if not it or not it["banner"]:
                continue
            if it["name"] in rejected:
                continue
            s = group_score(con, g, it["name"])
            if s < review_score or not brand_allowed(g.get("brand_rule"), None, it["name"]):
                continue
            status = "ok" if s >= min_score else "pending"
            if status == "ok" and _adds_form(names, it["name"]):
                status = "pending"       # "mini cans", "frozen", "juice": another format of the item
            if g.get("compare_unit") and it["compare_unit"] and it["compare_unit"] != g["compare_unit"]:
                continue
            con.execute(
                "INSERT INTO prices(group_id, banner, item_name, price, unit_price, compare_unit, kind, source, "
                "note, valid_to, status) VALUES (?, ?, ?, ?, ?, ?, 'sale', 'flipp', ?, ?, ?)",
                (g["id"], it["banner"], it["name"], it["price"], it["unit_price"],
                 it["compare_unit"] or g.get("compare_unit"),
                 f"match {s:.2f}" + (f"; {it['note']}" if it["note"] else ""), it["valid_to"] or None, status),
            )
            if status == "ok":
                con.execute(
                    "INSERT OR IGNORE INTO price_history(group_id, banner, item_name, price, unit_price, "
                    "compare_unit, source, seen_on, valid_to) VALUES (?,?,?,?,?,?, 'flipp', ?, ?)",
                    (g["id"], it["banner"], it["name"], it["price"], it["unit_price"],
                     it["compare_unit"] or g.get("compare_unit"), it["valid_from"] or today, it["valid_to"] or None))
            saved += status == "ok"
            pending += status == "pending"
    con.commit()
    return {"saved": saved, "pending_review": pending, "errors": errors}
