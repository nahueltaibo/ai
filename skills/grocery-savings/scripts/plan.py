"""Split a shopping list across nearby stores: cheapest set of stores including trip cost."""
import itertools
import re
import statistics
from datetime import date, datetime, timedelta

import db
from banners import BANNERS, banner_name
from match import STORE_BRANDS, best_group
from units import parse_size, to_base
from web import _count

_QTY = re.compile(r"^\s*(?:(\d+(?:\.\d+)?)\s*(kg|g|lb|lbs|l|ml)\b|(\d+)\s*x\b|x\s*(\d+)\b|(\d+)\s+)", re.I)


def parse_line(line):
    """'2 kg bananas' -> ('bananas', 2.0, 'kg'); '3 x yogurt' -> ('yogurt', 3, 'count')."""
    text = line.strip().lstrip("-*•[] ").strip()
    m = _QTY.match(text)
    if not m:
        m2 = re.search(r"\s+x\s*(\d+)\s*$", text, re.I)
        if m2:
            return text[:m2.start()].strip(), float(m2.group(1)), "count"
        return text, 1.0, "count"
    rest = text[m.end():].strip()
    if m.group(1):
        val, base = to_base(float(m.group(1)), m.group(2))
        return rest, val, base
    n = m.group(3) or m.group(4) or m.group(5)
    return rest, float(n), "count"


DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def active_promos(con, today, day, payments):
    """Store-wide promos that apply on this day with these payment methods, by banner."""
    out = {}
    for p in con.execute("SELECT * FROM store_promos WHERE IFNULL(valid_until,'')='' OR valid_until >= ?", (today,)):
        days = [d.strip().lower()[:3] for d in (p["days"] or "").split(",") if d.strip()]
        if days and day not in days:
            continue
        if p["payment"] and p["payment"].strip().lower() not in payments:
            continue
        out.setdefault(p["banner"], []).append(dict(p))
    return out


def promo_discount(promos, subtotal):
    best, label = 0.0, None
    for p in promos:
        off = subtotal * (p["pct"] or 0) / 100
        if p["cap"] is not None:
            off = min(off, p["cap"])
        if off > best:
            best, label = off, (p["description"] or f"{p['pct']:g}% off") + (f" ({p['payment']})" if p["payment"] else "")
    return round(best, 2), label


def nearby_stores(con):
    radius = db.setting(con, "radius_home_km", float) or 5
    rows = con.execute(
        "SELECT s.*, (SELECT COUNT(*) FROM receipts r WHERE r.store_id=s.id) AS visits FROM stores s "
        "WHERE s.km_from_home IS NULL OR s.km_from_home <= ? OR EXISTS "
        "(SELECT 1 FROM receipts r WHERE r.store_id=s.id)", (radius,)).fetchall()
    return [dict(r) for r in rows]


def base_store_id(con, stores):
    sid = db.setting(con, "home_store_id", int)
    if sid:
        return sid
    visited = [s for s in stores if s["visits"]]
    if visited:
        return max(visited, key=lambda s: s["visits"])["id"]
    with_km = [s for s in stores if s["km_from_home"] is not None]
    return min(with_km, key=lambda s: s["km_from_home"])["id"] if with_km else None


def trip_cost(con, store, base_id):
    if store["id"] == base_id or store["km_from_home"] is None:
        return 0.0
    km = 2 * store["km_from_home"]  # there and back from home; conservative
    per_km = db.setting(con, "cost_per_km", float) or 0
    minutes = km * (db.setting(con, "minutes_per_km", float) or 0)
    per_hour = db.setting(con, "time_value_per_hour", float) or 0
    return round(km * per_km + minutes / 60 * per_hour, 2)


def admatch_ok(con, group_id, item_name):
    """Ad-match needs the identical item: a brand you buy in this group, at a size you buy.

    Unbranded groups (produce, meat) only need the flyer line not to be another chain's store brand.
    """
    text = f" {(item_name or '').lower()} "
    if any(f" {b} " in text for b in STORE_BRANDS):
        return False
    prods = con.execute("SELECT brand, size_value, size_unit FROM products WHERE group_id=?", (group_id,)).fetchall()
    brands = {(p["brand"] or "").strip().lower() for p in prods} - {""}
    if brands and not any(f" {b} " in text or b in text for b in brands):
        return False
    flyer = {parse_size(item_name or "")}
    n = _count(item_name)
    if n:
        flyer.add((float(n), "unit"))    # "24 x 355 mL" is also 24 cans
    flyer.discard((None, None))
    sizes = {to_base(p["size_value"], p["size_unit"]) for p in prods if p["size_value"]}
    if sizes and not flyer and brands:
        return False                     # a packaged item whose flyer size is unknown can't be shown identical
    if flyer and sizes and not any(u == fu and v and abs(v - fv) / v < 0.05 for v, u in sizes for fv, fu in flyer):
        return False
    return True


def candidates(con, group_id, stores, today):
    """Best known price option for this group at each store: {store_id: [options]}."""
    stale = db.setting(con, "stale_after_days", int) or 14
    cutoff = (datetime.fromisoformat(today) - timedelta(days=stale)).date().isoformat()
    rows = con.execute(
        "SELECT * FROM prices WHERE group_id=? AND IFNULL(status,'ok')='ok' AND (valid_to IS NULL OR valid_to >= ?) "
        "ORDER BY seen_at DESC", (group_id, today)).fetchall()
    use_pm = (db.setting(con, "use_price_match") or "true").lower() == "true"
    out = {}
    for s in stores:
        opts = []
        latest_receipt = None
        for r in rows:
            r = dict(r)
            mine = r["store_id"] == s["id"] or (r["store_id"] is None and r["banner"] == s["banner"])
            if r["source"] == "receipt":
                if r["store_id"] == s["id"] and latest_receipt is None:
                    latest_receipt = r
                continue
            if r["source"] != "flipp" and (r["seen_at"] or "")[:10] < cutoff:
                continue
            if mine:
                opts.append(r)
            elif use_pm and r["source"] == "flipp" and BANNERS.get(s["banner"], {}).get("price_match") \
                    and r["banner"] != s["banner"] and any(x["banner"] == r["banner"] for x in stores) \
                    and admatch_ok(con, group_id, r["item_name"]):
                opts.append({**r, "price_match": banner_name(r["banner"])})
        if latest_receipt:
            latest_receipt["receipt_date"] = latest_receipt["seen_at"][:10]
            latest_receipt["stale"] = latest_receipt["seen_at"][:10] < cutoff
            opts.append(latest_receipt)
        if opts:
            out[s["id"]] = opts
    return out


def typical_qty(con, group_id, compare_unit):
    sizes = []
    for p in con.execute("SELECT size_value, size_unit FROM products WHERE group_id=?", (group_id,)):
        v, u = to_base(p["size_value"], p["size_unit"])
        if v and u == compare_unit:
            sizes.append(v)
    if sizes:
        return statistics.median(sizes)
    for r in con.execute("SELECT qty FROM receipt_lines rl JOIN products p ON p.id=rl.product_id "
                         "WHERE p.group_id=? AND rl.unit='kg'", (group_id,)):
        sizes.append(r["qty"])
    return statistics.median(sizes) if sizes else 1.0


def cost_options(con, item, opts_by_store):
    """Comparable cost per store for this list item.

    need = the amount wanted in the group's compare unit: the list quantity when it was given
    in kg/L, else the typical package size you buy x count. An option with a unit price costs
    unit_price x need; a package price costs price x count. When the list gives a weight, package
    prices of unknown size are skipped (they can't be compared).
    """
    cu = item["compare_unit"]
    count = item["qty"] if item["qty_unit"] == "count" else 1
    explicit = item["qty_unit"] in ("kg", "L")
    need = item["qty"] if explicit else typical_qty(con, item["group_id"], cu) * count
    best, item["receipt_cost"] = {}, {}
    for sid, opts in opts_by_store.items():
        scored = []
        for o in opts:
            if o.get("unit_price") and o.get("compare_unit") == cu and cu in ("kg", "L"):
                c = o["unit_price"] * need
            elif not explicit and o.get("price") and o.get("compare_unit") != "kg" or \
                    (not explicit and o.get("price") and o.get("source") == "receipt"):
                c = o["price"] * count
            else:
                continue
            scored.append((round(c, 2), o))
            if o.get("source") == "receipt":
                item["receipt_cost"][sid] = round(c, 2)
        if scored:
            best[sid] = min(scored, key=lambda x: x[0])
    basis = f"{need:g} {cu}" if cu in ("kg", "L") else None
    return best, basis


def _alternatives(smap, costs, sid):
    """Cheapest cost per other chain, so 'Next best' never names the chain the item is already bought at."""
    out = {}
    for s, v in costs.items():
        b = smap[s]["banner"]
        if b == smap[sid]["banner"]:
            continue
        name = banner_name(b)
        out[name] = min(out.get(name, v[0]), v[0])
    return out


def make_plan(con, lines, today=None, day=None, payments=None, top=3):
    """day: mon..sun (default: today's weekday). payments: card names you carry (default: setting)."""
    today = today or date.today().isoformat()
    day = (day or DAYS[date.fromisoformat(today).weekday()]).lower()[:3]
    if payments is None:
        payments = db.setting(con, "payment_methods") or ""
    if isinstance(payments, str):
        payments = payments.split(",")
    payments = {p.strip().lower() for p in payments if p.strip()}
    promos = active_promos(con, today, day, payments)
    stores = nearby_stores(con)
    if not stores:
        raise SystemExit("No stores yet. Add a receipt or run: gs.py stores find")
    base_id = base_store_id(con, stores)
    smap = {s["id"]: s for s in stores}
    items, unknown = [], []
    for line in lines:
        if not line.strip():
            continue
        text, qty, qunit = parse_line(line)
        gid, gname, sc = best_group(con, text)
        if not gid:
            unknown.append(text)
            continue
        g = con.execute("SELECT * FROM product_groups WHERE id=?", (gid,)).fetchone()
        item = {"text": text, "group_id": gid, "group": gname, "qty": qty, "qty_unit": qunit,
                "compare_unit": g["compare_unit"]}
        opts = candidates(con, gid, stores, today)
        if not opts:
            item["costs"] = {}
            item["basis"] = None
        else:
            item["costs"], item["basis"] = cost_options(con, item, opts)
        items.append(item)

    priced = [it for it in items if it["costs"]]
    store_ids = sorted({sid for it in priced for sid in it["costs"]})
    max_stores = db.setting(con, "max_stores", int) or 3
    hurdle = db.setting(con, "min_saving_per_extra_stop", float) or 0
    trips = {sid: trip_cost(con, smap[sid], base_id) for sid in store_ids}

    def evaluate(combo):
        total, assign = 0.0, {}
        for it in priced:
            avail = [(it["costs"][sid][0], sid) for sid in combo if sid in it["costs"]]
            if avail:
                c, sid = min(avail)
                assign[it["text"]] = sid
                total += c
            else:  # not priced in this set: assume the worst known cost, flagged
                total += max(v[0] for v in it["costs"].values()) * 1.1  # prefer sets that cover it
                assign[it["text"]] = None
        subs = {}
        for it in priced:
            sid = assign[it["text"]]
            if sid is not None:
                subs[sid] = subs.get(sid, 0) + it["costs"][sid][0]
        disc = {sid: promo_discount(promos.get(smap[sid]["banner"], []), sub) for sid, sub in subs.items()}
        total -= sum(d[0] for d in disc.values())
        trip = sum(trips[s] for s in combo)
        extra = sum(1 for s in combo if s != base_id and trips[s] > 0)
        return total, trip, total + trip + hurdle * extra, assign, disc

    results = []
    for k in range(1, min(max_stores, len(store_ids)) + 1):
        for combo in itertools.combinations(store_ids, k):
            if len({smap[s]["banner"] for s in combo}) < k:
                continue                 # two stores of one chain carry the same prices: one trip is enough
            total, trip, score, assign, disc = evaluate(combo)
            results.append((score, total, trip, combo, assign, disc))
    if not results:
        return {"stores": [], "items": items, "unknown": unknown, "base_store": smap.get(base_id)}
    results.sort(key=lambda r: r[0])
    score, total, trip, combo, assign, disc = results[0]
    # Next-best plans, one per distinct set of stores actually used.
    used = lambda a: tuple(sorted({s for s in a.values() if s is not None}))
    lacks = lambda a: sum(1 for s in a.values() if s is None)
    seen, alternatives = {used(assign)}, []
    for r in results[1:]:
        if len(alternatives) >= top - 1:
            break
        u = used(r[4])
        if not u or u in seen or lacks(r[4]) > lacks(assign):  # totals with gaps hold a guessed cost
            continue
        seen.add(u)
        alternatives.append({"stores": [smap[s] for s in u], "total": round(r[1] + r[2], 2)})
    # One-stop comparison: the base store alone (or the best single store).
    singles = [r for r in results if len(r[3]) == 1]
    base_only = next((r for r in singles if r[3][0] == base_id), singles[0] if singles else results[0])

    # What the same list cost at your usual store, at the prices you last paid there.
    last_paid, plan_same = 0.0, 0.0
    for it in priced:
        rc = it.get("receipt_cost") or {}
        paid = rc.get(base_id, next(iter(rc.values()), None))
        if paid is not None and assign.get(it["text"]) is not None:
            last_paid += paid
            plan_same += it["costs"][assign[it["text"]]][0]
    # Cheapest it could be with no stops limit (lower bound), for context.
    by_store = {sid: [] for sid in combo}
    no_price_here = []
    for it in priced:
        sid = assign.get(it["text"])
        if sid is None:
            no_price_here.append(it)
            continue
        cost, opt = it["costs"][sid]
        by_store[sid].append({"item": it["text"], "matched": it["group"], "cost": cost, "basis": it["basis"],
                              "option": opt, "alternatives": _alternatives(smap, it["costs"], sid)})
    return {
        "today": today,
        "day": day,
        "base_store": smap.get(base_id),
        "stores": [{"store": smap[sid], "trip_cost": trips[sid], "items": by_store[sid],
                    "subtotal": round(sum(x["cost"] for x in by_store[sid]), 2),
                    "promo": disc.get(sid, (0, None))} for sid in combo],
        "promo_discount": round(sum(d[0] for d in disc.values()), 2),
        "min_saving_per_extra_stop": hurdle,
        "alternatives": alternatives,
        "total_items": round(total, 2), "total_trip": round(trip, 2),
        "one_stop": {"store": smap[base_only[3][0]], "total": round(base_only[1] + base_only[2], 2)},
        "saving_vs_one_stop": round((base_only[1] + base_only[2]) - (total + trip), 2),
        "last_paid_total": round(last_paid, 2),
        "plan_cost_same_items": round(plan_same, 2),
        "no_price_in_chosen_stores": [it["text"] for it in no_price_here],
        "no_price_anywhere": [it["text"] for it in items if not it["costs"]],
        "unknown_items": unknown,
    }


def _src(opt):
    if opt.get("price_match"):
        return f"ad-match {opt['price_match']} flyer (identical item only)"
    if opt["source"] == "receipt":
        return f"you paid, {opt['receipt_date']}" + (" (old)" if opt.get("stale") else "")
    if opt["source"] == "flipp":
        return f"flyer to {opt['valid_to']}" if opt.get("valid_to") else "flyer"
    if opt["source"] == "web":
        sim = " (similar item)" if "similar item" in (opt.get("note") or "") else ""
        return f"{banner_name(opt['banner'])} site, {str(opt.get('seen_at', ''))[:10]}{sim}"
    return f"{opt['source']} {str(opt.get('seen_at', ''))[:10]}"


def to_markdown(p):
    out = []
    if not p["stores"]:
        out.append("No prices found for any list item yet. Run `gs.py prices refresh` first.")
    for s in p["stores"]:
        st = s["store"]
        name = f"{banner_name(st['banner'])}" + (f", {st['address']}" if st.get("address") else "")
        trip = "on your usual trip" if s["trip_cost"] == 0 else f"trip about ${s['trip_cost']:.2f}"
        out.append(f"### {name} ({trip})\n")
        out.append("| Item | Est. cost | Price source | Next best |")
        out.append("| --- | --- | --- | --- |")
        for x in sorted(s["items"], key=lambda x: x["item"]):
            alt = min(x["alternatives"].items(), key=lambda kv: kv[1]) if x["alternatives"] else None
            alt_s = f"{alt[0]} ${alt[1]:.2f}" if alt else "only option"
            label = x["item"] + (f" ({x['basis']})" if x["basis"] else "")
            if x["option"].get("item_name") and x["option"]["source"] in ("flipp", "web"):
                label += f": {x['option']['item_name']}"
            out.append(f"| {label} | ${x['cost']:.2f} | {_src(x['option'])} | {alt_s} |")
        off, label = s.get("promo") or (0, None)
        promo = f", {label} -${off:.2f}" if off else ""
        out.append(f"\nSubtotal ${s['subtotal']:.2f}{promo}\n")
    if p["stores"]:
        out.append(f"**Total ${p['total_items'] + p['total_trip']:.2f}** (items ${p['total_items']:.2f} "
                   f"+ trips ${p['total_trip']:.2f}). One stop at "
                   f"{banner_name(p['one_stop']['store']['banner'])}: ${p['one_stop']['total']:.2f}. "
                   f"Saving vs one stop: ${p['saving_vs_one_stop']:.2f}.")
        if p.get("promo_discount"):
            out.append(f"Store-wide promos for {p['day']} save ${p['promo_discount']:.2f}; they're counted in the total. "
                       f"Items go to the store with the lowest shelf price, so a big promo could make another split slightly better.")
        if p.get("alternatives"):
            best = p["total_items"] + p["total_trip"]
            out.append("Other options: " + "; ".join(
                " + ".join(banner_name(st["banner"]) for st in a["stores"]) + f" ${a['total']:.2f}"
                + (f" (saves under your ${p['min_saving_per_extra_stop']:g} minimum per extra stop)"
                   if a["total"] < best else "")
                for a in p["alternatives"]) + ".")
        if p.get("last_paid_total"):
            out.append(f"Items you have bought before cost ${p['last_paid_total']:.2f} at the prices you last paid; "
                       f"this plan gets them for ${p['plan_cost_same_items']:.2f}.")
        if any(x["option"].get("price_match") for s in p["stores"] for x in s["items"]):
            out.append("Ad-match lines: show the competitor's flyer at checkout; it only works for the identical "
                       "item and size. If refused, buy it at the store named in 'Next best'.")
    for key, label in (("no_price_in_chosen_stores", "No price at these stores (buy wherever)"),
                       ("no_price_anywhere", "No price data yet"),
                       ("unknown_items", "Not recognised (never bought before)")):
        if p.get(key):
            out.append(f"\n{label}: " + ", ".join(p[key]))
    return "\n".join(out)
