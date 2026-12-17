#!/usr/bin/env python3
"""grocery-savings command line. Run `python3 gs.py -h` for commands.

Data lives in $GROCERY_HOME (default ~/Grocery): grocery.db, cache/, receipts/.
"""
import argparse
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import db  # noqa: E402
import plan as planner  # noqa: E402
import receipt  # noqa: E402
import stores  # noqa: E402
from banners import banner_key, banner_name  # noqa: E402
from match import best_group  # noqa: E402
from sources import flipp  # noqa: E402
import deals  # noqa: E402
import receipt_text  # noqa: E402
import report  # noqa: E402
import web  # noqa: E402


def cmd_init(con, a):
    print(f"Database ready at {db.home_dir() / 'grocery.db'}")
    cmd_settings_show(con, a)


def cmd_settings_show(con, a):
    for k, v in db.get_settings(con).items():
        print(f"{k:28} {v}")


def cmd_settings_set(con, a):
    db.set_setting(con, a.key, a.value)
    if a.key == "home_address":  # re-geocode next time
        db.set_setting(con, "home_lat", "")
        db.set_setting(con, "home_lon", "")
        typed = stores.postal_in(a.value)
        if typed:                    # the geocoder may return a neighbouring postal code
            db.set_setting(con, "postal_code", typed)
    print(f"{a.key} = {a.value}")


def _load_receipts(a, con):
    """Receipt JSON, or receipt text (copied as printed) parsed here. Fills known products."""
    raw = Path(a.file).read_text(encoding="utf-8")
    if raw.lstrip()[:1] in "{[":
        data = json.loads(raw)
        receipts, unparsed = (data if isinstance(data, list) else [data]), []
    else:
        r, unparsed = receipt_text.parse(raw, store=a.store, banner=a.banner)
        if a.address:
            r["store"]["address"] = a.address
        receipts = [r]
    products = json.loads(Path(a.products).read_text(encoding="utf-8")) if getattr(a, "products", None) else None
    needs = [receipt_text.fill(con, r, known_paths=a.known, products=products) for r in receipts]
    return receipts, needs, unparsed


def cmd_receipt_parse(con, a):
    receipts, needs, unparsed = _load_receipts(a, con)
    r, need = receipts[0], needs[0]
    errors, warnings, flags = receipt.validate(r)
    out = a.out or str(Path(a.file).with_suffix(".json"))
    Path(out).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    summ = receipt_text.summary(r, unparsed, need, errors + warnings,
                                {r["lines"][i]["raw_name"]: f for i, f in flags.items()})
    summ["saved_to"] = out
    print(db.dumps(summ))


def cmd_receipt_add(con, a):
    receipts, needs, unparsed = _load_receipts(a, con)
    if unparsed:
        print(db.dumps({"unparsed_lines": unparsed}))
    for r, need in zip(receipts, needs):
        if need and not a.force:
            print(db.dumps({"ok": False, "error": "describe these items first (--products), or add --force to store "
                                                  "them without a product", "need_product": need}))
            continue
        res = receipt.ingest(con, r, photo_path=a.photo)
        print(db.dumps(res))


def cmd_receipt_list(con, a):
    for r in con.execute("SELECT r.id, r.date, r.total, s.banner, s.address, "
                         "(SELECT COUNT(*) FROM receipt_lines l WHERE l.receipt_id=r.id) n "
                         "FROM receipts r JOIN stores s ON s.id=r.store_id ORDER BY r.date DESC"):
        print(f"#{r['id']}  {r['date']}  {banner_name(r['banner'])}, {r['address']}  ${r['total']}  {r['n']} lines")


def cmd_aliases(con, a):
    """Known short receipt names (only those matching the given words, if any)."""
    rows = con.execute("SELECT a.banner, a.raw_name, p.brand, p.name, p.size_value, p.size_unit, g.name grp "
                       "FROM aliases a JOIN products p ON p.id=a.product_id "
                       "LEFT JOIN product_groups g ON g.id=p.group_id ORDER BY a.raw_name").fetchall()
    if a.names:
        want = [n.upper() for n in a.names]
        rows = [r for r in rows if any(w in r["raw_name"].upper() for w in want)]
    print(db.dumps([dict(r) for r in rows]))


def cmd_stores_find(con, a):
    try:
        found = stores.find(con, near=a.near)
    except (OSError, ValueError) as e:      # URLError, HTTPError and timeouts are OSErrors
        raise SystemExit(f"Store search failed ({e}). OpenStreetMap is often busy: try again in a few minutes, "
                         "or add stores by hand: gs.py stores add <banner> --address \"<address>\"")
    print(f"{len(found)} stores found ({a.near}):")
    for s in found:
        print(f"  [{s['id']}] {s['banner_name']:26} {s['km_from_home'] if s['km_from_home'] is not None else '?':>5} km  "
              f"{s['address'] or s['name']}{'  (new)' if s['new'] else ''}")


def cmd_stores_list(con, a):
    for s in con.execute("SELECT s.*, (SELECT COUNT(*) FROM receipts r WHERE r.store_id=s.id) v FROM stores s "
                         "ORDER BY km_from_home IS NULL, km_from_home"):
        km = f"{s['km_from_home']:.1f} km" if s["km_from_home"] is not None else "? km"
        print(f"  [{s['id']}] {banner_name(s['banner']):26} {km:>8}  {s['address'] or s['name'] or ''}"
              f"{'  receipts: ' + str(s['v']) if s['v'] else ''}")


def cmd_stores_add(con, a):
    banner = banner_key(a.banner) or a.banner.lower()
    lat = lon = None
    if a.address:
        try:
            lat, lon, _ = stores.geocode(a.address, db.setting(con, "country") or "ca")
        except Exception as e:
            print(f"(could not geocode: {e})")
    km = None
    if lat is not None and db.setting(con, "home_address"):
        try:
            home = stores.ensure_home(con)
            km = round(stores.haversine_km(home[0], home[1], lat, lon), 2)
        except Exception as e:
            print(f"(could not locate home: {e})")
    cur = con.execute("INSERT INTO stores(banner, name, address, lat, lon, km_from_home, source) "
                      "VALUES (?,?,?,?,?,?, 'manual')", (banner, a.name or banner_name(banner), a.address, lat, lon, km))
    con.commit()
    print(f"added store {cur.lastrowid}" + (f", {km:.1f} km from home" if km is not None else ""))


def _groups_to_refresh(con, a, extra_names=()):
    if a.all:
        rows = con.execute("SELECT * FROM product_groups").fetchall()
    else:
        # Groups bought at least `min_buys` times, plus anything named.
        rows = con.execute(
            "SELECT g.*, COUNT(*) n FROM product_groups g JOIN products p ON p.group_id=g.id "
            "JOIN receipt_lines l ON l.product_id=p.id GROUP BY g.id HAVING n >= ?", (a.min_buys,)).fetchall()
    groups = {r["id"]: dict(r) for r in rows}
    for n in extra_names:
        gid, _, _ = best_group(con, n)
        if not gid:
            gid = db.get_or_create_group(con, n)
            con.commit()
        groups[gid] = dict(con.execute("SELECT * FROM product_groups WHERE id=?", (gid,)).fetchone())
    return list(groups.values())


def _postal(con):
    pc = db.setting(con, "postal_code")
    if not pc:
        stores.ensure_home(con)
        pc = db.setting(con, "postal_code")
    if not pc:
        raise SystemExit("Set a postal code: gs.py settings set postal_code M5S1A1")
    return pc


def cmd_prices_refresh(con, a):
    min_receipts = db.setting(con, "usual_min_receipts", int) or 2
    if not a.all and not a.items and con.execute("SELECT COUNT(*) FROM receipts").fetchone()[0] < min_receipts:
        a.all = True                 # nothing is bought twice yet: search everything from the first receipts
    groups = _groups_to_refresh(con, a, a.items or [])
    print(f"Searching flyers for {len(groups)} items near {_postal(con)} ...")
    res = flipp.refresh(con, groups, _postal(con))
    print(db.dumps(res))


def cmd_prices_add(con, a):
    """Record a price seen on a website or in store (manual or Claude-in-Chrome lookups)."""
    gid, gname, _ = best_group(con, a.item)
    if not gid:
        gid = db.get_or_create_group(con, a.item, compare_unit=a.unit)
        gname = a.item
    st = con.execute("SELECT * FROM stores WHERE id=?", (a.store,)).fetchone()
    if not st:
        raise SystemExit(f"No store {a.store}. See: gs.py stores list")
    unit_price = round(a.price / a.size, 4) if a.size else None
    con.execute("INSERT INTO prices(group_id, store_id, banner, item_name, price, unit_price, compare_unit, kind, "
                "source, note, valid_to) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (gid, st["id"], st["banner"], a.name or a.item, a.price, unit_price, a.unit, a.kind, a.source,
                 a.note, a.valid_to))
    con.commit()
    print(f"saved: {gname} at {banner_name(st['banner'])} ${a.price}")


def cmd_prices_show(con, a):
    gid, gname, sc = best_group(con, a.item)
    if not gid:
        raise SystemExit(f"'{a.item}' is not a known item")
    print(f"{gname} (match {sc:.2f})")
    for r in con.execute("SELECT p.*, s.address FROM prices p LEFT JOIN stores s ON s.id=p.store_id "
                         "WHERE p.group_id=? ORDER BY unit_price IS NULL, unit_price, price", (gid,)):
        up = f"${r['unit_price']:.2f}/{r['compare_unit']}" if r["unit_price"] else ""
        print(f"  {banner_name(r['banner']):24} ${r['price']:<7.2f} {up:14} {r['source']:8} "
              f"{(r['valid_to'] or r['seen_at'] or '')[:10]}  {r['item_name'] or ''}  {r['note'] or ''}")


def cmd_prices_review(con, a):
    """Flyer matches that need a yes/no (Claude decides, asking the user only if unsure)."""
    rows = con.execute("SELECT p.id, g.name grp, p.banner, p.item_name, p.price, p.note FROM prices p "
                       "JOIN product_groups g ON g.id=p.group_id WHERE p.status='pending' ORDER BY g.name").fetchall()
    if not rows:
        print("Nothing to review.")
    for r in rows:
        print(f"  [{r['id']}] {r['grp']:24} <- {banner_name(r['banner'])}: {r['item_name']}  ${r['price']:.2f}  ({r['note']})")


def cmd_prices_mark(con, a):
    status = "ok" if a.sub == "accept" else "rejected"
    con.executemany("UPDATE prices SET status=? WHERE id=?", [(status, i) for i in a.ids])
    if status == "ok":
        con.execute(f"INSERT OR IGNORE INTO price_history(group_id, banner, item_name, price, unit_price, compare_unit, "
                    f"source, seen_on, valid_to) SELECT group_id, banner, item_name, price, unit_price, compare_unit, "
                    f"source, date(seen_at), valid_to FROM prices WHERE id IN ({','.join('?' * len(a.ids))})", a.ids)
    con.commit()
    print(f"{len(a.ids)} marked {status}")


def cmd_groups(con, a):
    if a.set:
        gid, gname, _ = best_group(con, a.set[0])
        if not gid:
            raise SystemExit(f"unknown item {a.set[0]}")
        field, value = a.set[1], a.set[2]
        if field not in ("search", "exclude", "brand_rule", "compare_unit", "typical_qty", "name"):
            raise SystemExit("field must be search, exclude, brand_rule, compare_unit, typical_qty or name")
        con.execute(f"UPDATE product_groups SET {field}=? WHERE id=?", (value, gid))
        con.commit()
        print(f"{gname}: {field} = {value}")
        return
    for g in con.execute("SELECT g.*, (SELECT COUNT(*) FROM receipt_lines l JOIN products p ON p.id=l.product_id "
                         "WHERE p.group_id=g.id) buys FROM product_groups g ORDER BY buys DESC, name"):
        extra = ", ".join(f"{k}={g[k]}" for k in ("search", "exclude", "brand_rule") if g[k] and g[k] != "any")
        print(f"  {g['name']:28} {g['compare_unit'] or '':5} bought {g['buys']}x  {extra}")


def cmd_usual(con, a):
    rows = deals.usual_groups(con)
    print(f"{len(rows)} items you usually buy (on {db.setting(con, 'usual_min_receipts')}+ receipts):")
    for g in rows:
        usual, basis, n = deals.baseline(con, g["id"], g["compare_unit"])
        u = f"/{g['compare_unit']}" if basis == "unit" else ""
        up = f"usual ${usual:.2f}{u} ({n} prices)" if usual else "no price yet"
        print(f"  {g['name']:28} {g['receipts']} receipts, last {g['last_bought']}  {up}")


def cmd_deals_check(con, a):
    pc = None if a.no_refresh else _postal(con)
    rep = deals.check(con, refresh=not a.no_refresh, email=a.email, today=a.today, postal_code=pc)
    if a.json:
        print(db.dumps(rep))
        return
    print(f"[{rep['ran_at']}] {rep['usual_items']} usual items checked; {len(rep['deals'])} deal(s); {rep['email']}")
    if rep.get("refresh", {}).get("errors"):
        print("  flyer errors: " + "; ".join(rep["refresh"]["errors"][:3]))
    if rep.get("body"):
        print("Subject: " + rep["subject"])
        print(rep["body"])


def cmd_deals_test_email(con, a):
    deals.send_email(con, "Grocery deals: test", "Test email from the grocery-savings skill. Alerts will look like this.")
    print("sent")


WEB_SITES = {
    "nofrills": "https://www.nofrills.ca/en/search?search-bar={q}",
    "loblaws": "https://www.loblaws.ca/en/search?search-bar={q}",
    "superstore": "https://www.realcanadiansuperstore.ca/en/search?search-bar={q}",
    "walmart": "https://www.walmart.ca/en/search?q={q}",
    "metro": "https://www.metro.ca/en/online-grocery/search?filter={q}",
    "foodbasics": "https://www.foodbasics.ca/search?filter={q}",
}



def web_todo(con, a):
    """Which item x chain pairs need a fresh website price, with the search words and URL."""
    import urllib.parse
    stale = db.setting(con, "stale_after_days", int) or 14
    if getattr(a, "list", None):
        names = [planner.parse_line(l)[0] for l in Path(a.list).read_text(encoding="utf-8").splitlines() if l.strip()]
        groups = []
        for n in names:
            gid, _, _ = best_group(con, n)
            if not gid:
                gid = db.get_or_create_group(con, n)
                con.commit()
            groups.append(dict(con.execute("SELECT * FROM product_groups WHERE id=?", (gid,)).fetchone()))
    else:
        groups = deals.usual_groups(con)
    banners = sorted(b for b in deals.nearby_banners(con) if b in WEB_SITES)
    if getattr(a, "banner", None):
        banners = [b for b in banners if b == a.banner] or [a.banner]
    todo = []
    for g in groups:
        known = con.execute("SELECT brand, name, size_value, size_unit FROM products WHERE group_id=? "
                            "ORDER BY id DESC LIMIT 1", (g["id"],)).fetchone()
        q, brand = web.query_for(g, dict(known) if known else None)
        for b in banners:
            fresh = con.execute(
                "SELECT 1 FROM prices WHERE group_id=? AND banner=? AND source='web' AND IFNULL(status,'ok')='ok' "
                "AND seen_at >= datetime('now', ?)", (g["id"], b, f"-{stale} days")).fetchone()
            if fresh and not getattr(a, "force", False):
                continue
            todo.append({"item": g["name"], "banner": b, "chain": banner_name(b), "search": q, "brand": brand,
                         "url": WEB_SITES[b].format(q=urllib.parse.quote(q)),
                         "you_usually_buy": (f"{known['brand'] or ''} {known['name']}".strip() if known else None),
                         "compare_unit": g.get("compare_unit")})
    return todo, groups, banners


def cmd_web_todo(con, a):
    todo, groups, banners = web_todo(con, a)
    if a.json:
        print(db.dumps(todo))
        return
    print(f"{len(todo)} lookups ({len(groups)} items x {len(banners)} chains with online prices: {', '.join(banners)})")
    for b in banners:
        n = sum(1 for t in todo if t["banner"] == b)
        if n:
            print(f"  {banner_name(b):12} {n:3} items  ->  gs.py web snippet {b}" if b in web.METHOD else
                  f"  {banner_name(b):12} {n:3} items (open pages)")


def cmd_web_snippet(con, a):
    todo, _, _ = web_todo(con, a)
    js, n = web.snippet(todo, a.banner)
    if a.out:
        Path(a.out).write_text(js, encoding="utf-8")
    else:
        print(js)
    print(f"{n} searches for {banner_name(a.banner)}. Open {web.ORIGINS[a.banner]} in a tab, run this with "
          f"javascript_tool, then read window.__gsc[1], [2]... and save all rows to a file for `web pick`.",
          file=sys.stderr)


def cmd_web_pick(con, a):
    rows = Path(a.rows).read_text(encoding="utf-8")
    picked, unclear, missing = web.pick(con, rows, a.banner, WEB_SITES.get(a.banner))
    saved = 0 if a.dry_run else add_many(con, picked)
    print(db.dumps({"saved": saved, "picked": [f"{p['item']}: {p['name']} ${p['price']} ({p['match']})" for p in picked],
                    "unclear": unclear, "not_found": missing}))


def cmd_prices_add_many(con, a):
    print(f"saved {add_many(con, json.loads(Path(a.json).read_text(encoding="utf-8")))} website prices")


def add_many(con, rows):
    """Save prices read from store websites. JSON list of:
    {"item": "old cheddar", "banner": "walmart", "name": "Armstrong Old Cheddar 400 g", "price": 7.96,
     "regular_price": 7.96, "size_value": 400, "size_unit": "g", "match": "same"|"similar", "url": "..."}
    "item" is the group (what you'd accept); "match" says whether it's the same product you buy or a
    similar one. Omit items not found; never guess a price."""
    from units import to_base
    saved = 0
    for r in rows:
        gid, gname, _ = best_group(con, r["item"], min_score=0.9)
        if not gid:
            gid = db.get_or_create_group(con, r["item"]); gname = r["item"]
        g = con.execute("SELECT * FROM product_groups WHERE id=?", (gid,)).fetchone()
        banner = banner_key(r.get("banner", "")) or r.get("banner")
        val, cu = to_base(r.get("size_value"), r.get("size_unit"))
        if r.get("per_kg"):
            val, cu = 1.0, "kg"
        price = float(r["price"])
        unit_price = round(price / val, 4) if val else None
        if not cu:
            cu = g["compare_unit"] or "unit"
        if g["compare_unit"] and cu != g["compare_unit"] and g["compare_unit"] != "unit":
            unit_price = None  # sizes not comparable (e.g. per item vs per kg)
        kind = "sale" if r.get("regular_price") and float(r["regular_price"]) > price else "regular"
        note = "; ".join(x for x in [r.get("match") and f"{r['match']} item",
                                     kind == "sale" and f"regular ${float(r['regular_price']):.2f}",
                                     r.get("note"), r.get("url")] if x)
        con.execute("DELETE FROM prices WHERE group_id=? AND banner=? AND source='web' AND item_name=?",
                    (gid, banner, r.get("name")))
        con.execute("INSERT INTO prices(group_id, banner, store_id, item_name, price, unit_price, compare_unit, kind, "
                    "source, note, valid_to) VALUES (?,?,?,?,?,?,?,?, 'web', ?, ?)",
                    (gid, banner, r.get("store_id"), r.get("name"), price, unit_price, cu, kind, note,
                     r.get("valid_to")))
        reg = float(r.get("regular_price") or price)
        con.execute("INSERT OR IGNORE INTO price_history(group_id, banner, item_name, price, unit_price, compare_unit, "
                    "source, seen_on) VALUES (?,?,?,?,?,?, 'web', date('now'))",
                    (gid, banner, r.get("name"), reg, round(reg / val, 4) if val else None, cu))
        saved += 1
    con.commit()
    return saved


def cmd_plan(con, a):
    lines = Path(a.list).read_text(encoding="utf-8").splitlines() if a.list != "-" else sys.stdin.read().splitlines()
    if a.refresh:
        names = [planner.parse_line(l)[0] for l in lines if l.strip()]
        groups = _groups_to_refresh(con, argparse.Namespace(all=False, min_buys=10**9), names)
        print(f"Refreshing flyer prices for {len(groups)} list items ...", file=sys.stderr)
        res = flipp.refresh(con, groups, _postal(con))
        if res["errors"]:
            print("flyer errors: " + "; ".join(res["errors"][:3]), file=sys.stderr)
    p = planner.make_plan(con, lines, today=a.today or date.today().isoformat(), day=a.day, payments=a.pay,
                          top=a.top)
    print(db.dumps(p) if a.json else planner.to_markdown(p))


def cmd_promos_add(con, a):
    banner = banner_key(a.banner) or a.banner.lower()
    cur = con.execute("INSERT INTO store_promos(banner, description, days, payment, pct, cap, valid_until) "
                      "VALUES (?,?,?,?,?,?,?)", (banner, a.description, a.days, a.payment, a.pct, a.cap, a.until))
    con.commit()
    print(f"promo {cur.lastrowid}: {banner_name(banner)}, {a.description}")


def cmd_promos_list(con, a):
    rows = con.execute("SELECT * FROM store_promos ORDER BY banner").fetchall()
    if not rows:
        print("No store-wide promos.")
    for p in rows:
        cap = f", max ${p['cap']:.2f}" if p["cap"] is not None else ""
        print(f"  [{p['id']}] {banner_name(p['banner']):24} {p['pct']:g}%{cap}  days: {p['days'] or 'any'}  "
              f"pay: {p['payment'] or 'any'}  until: {p['valid_until'] or '-'}  {p['description'] or ''}")


def cmd_promos_remove(con, a):
    con.executemany("DELETE FROM store_promos WHERE id=?", [(i,) for i in a.ids])
    con.commit()
    print(f"{len(a.ids)} removed")


def cmd_compare(con, a):
    c = report.compare(con, a.receipt, today=a.today)
    print(db.dumps(c) if a.json else report.to_markdown(c))


def cmd_bundle(con, a):
    """One compact file with receipts and website prices, to import on another computer in one step."""
    import base64
    import gzip
    b = {"v": 1, "receipts": [], "prices": []}
    for f in a.receipts or []:
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        b["receipts"] += d if isinstance(d, list) else [d]
    for f in a.prices or []:
        b["prices"] += json.loads(Path(f).read_text(encoding="utf-8"))
    text = json.dumps(b, ensure_ascii=False, separators=(",", ":"))
    if a.b64:
        text = base64.b64encode(gzip.compress(text.encode(), mtime=0)).decode()
    Path(a.out).write_text(text, encoding="utf-8")
    print(f"{a.out}: {len(b['receipts'])} receipts, {len(b['prices'])} prices, {len(text):,} characters")


def cmd_import(con, a):
    import base64
    import gzip
    raw = (sys.stdin.read() if a.file == "-" else Path(a.file).read_text(encoding="utf-8")).strip()
    if not raw.startswith("{"):
        raw = gzip.decompress(base64.b64decode("".join(raw.split()))).decode()
    b = json.loads(raw)
    added, dup, failed = 0, 0, []
    for r in b.get("receipts", []):
        res = receipt.ingest(con, r)
        if res["ok"]:
            added += 1
            if res["warnings"]:
                failed.append({"date": r.get("date"), "warnings": res["warnings"]})
        elif "already stored" in " ".join(res["errors"]):
            dup += 1
        else:
            failed.append({"date": r.get("date"), "errors": res["errors"]})
    prices = add_many(con, b.get("prices", []))
    print(db.dumps({"receipts_added": added, "already_stored": dup, "prices_saved": prices, "problems": failed}))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init").set_defaults(f=cmd_init)

    s = sub.add_parser("settings").add_subparsers(dest="sub", required=True)
    s.add_parser("show").set_defaults(f=cmd_settings_show)
    x = s.add_parser("set"); x.add_argument("key"); x.add_argument("value"); x.set_defaults(f=cmd_settings_set)

    r = sub.add_parser("receipt").add_subparsers(dest="sub", required=True)
    for name, fn in (("parse", cmd_receipt_parse), ("add", cmd_receipt_add)):
        x = r.add_parser(name, help="receipt text as printed (.txt) or receipt JSON")
        x.add_argument("file"); x.add_argument("--store", help="store name as printed, e.g. Maple No Frills")
        x.add_argument("--banner"); x.add_argument("--address")
        x.add_argument("--products", help='JSON {code or raw name: [name, brand, group, size, compare_unit] | "skip"}')
        x.add_argument("--known", nargs="*", help="past receipt JSON files or folders to reuse product names from")
        if name == "parse":
            x.add_argument("--out", help="where to write the receipt JSON (default: next to the text file)")
        else:
            x.add_argument("--photo"); x.add_argument("--force", action="store_true")
        x.set_defaults(f=fn)
    r.add_parser("list").set_defaults(f=cmd_receipt_list)
    x = r.add_parser("aliases"); x.add_argument("names", nargs="*"); x.set_defaults(f=cmd_aliases)

    st = sub.add_parser("stores").add_subparsers(dest="sub", required=True)
    x = st.add_parser("find"); x.add_argument("--near", choices=["home", "stores", "both"], default="both")
    x.set_defaults(f=cmd_stores_find)
    st.add_parser("list").set_defaults(f=cmd_stores_list)
    x = st.add_parser("add"); x.add_argument("banner"); x.add_argument("--address"); x.add_argument("--name")
    x.set_defaults(f=cmd_stores_add)

    p = sub.add_parser("prices").add_subparsers(dest="sub", required=True)
    x = p.add_parser("refresh"); x.add_argument("items", nargs="*"); x.add_argument("--all", action="store_true")
    x.add_argument("--min-buys", type=int, default=2); x.set_defaults(f=cmd_prices_refresh)
    x = p.add_parser("add"); x.add_argument("item"); x.add_argument("price", type=float)
    x.add_argument("--store", type=int, required=True); x.add_argument("--size", type=float)
    x.add_argument("--unit", choices=["kg", "L", "unit"]); x.add_argument("--name")
    x.add_argument("--kind", default="regular", choices=["regular", "sale", "member"])
    x.add_argument("--source", default="web"); x.add_argument("--note"); x.add_argument("--valid-to")
    x.set_defaults(f=cmd_prices_add)
    x = p.add_parser("show"); x.add_argument("item"); x.set_defaults(f=cmd_prices_show)

    p.add_parser("review").set_defaults(f=cmd_prices_review)
    x = p.add_parser("add-many", help="save prices read from store websites (JSON list)")
    x.add_argument("json"); x.set_defaults(f=cmd_prices_add_many)
    w = sub.add_parser("web").add_subparsers(dest="sub", required=True)
    x = w.add_parser("todo", help="item x chain website lookups that are missing or stale")
    x.add_argument("--list", help="shopping list file (default: your usual items)")
    x.add_argument("--force", action="store_true"); x.add_argument("--json", action="store_true")
    x.set_defaults(f=cmd_web_todo)
    x = w.add_parser("snippet", help="JavaScript that reads all searches for one site in one browser call")
    x.add_argument("banner", choices=sorted(web.METHOD)); x.add_argument("--list"); x.add_argument("--force", action="store_true")
    x.add_argument("--out"); x.set_defaults(f=cmd_web_snippet)
    x = w.add_parser("pick", help="choose same/similar products from snippet rows and save their prices")
    x.add_argument("rows"); x.add_argument("--banner", required=True); x.add_argument("--dry-run", action="store_true")
    x.set_defaults(f=cmd_web_pick)
    for n in ("accept", "reject"):
        x = p.add_parser(n); x.add_argument("ids", nargs="+", type=int); x.set_defaults(f=cmd_prices_mark)

    x = sub.add_parser("groups", help="list item groups, or --set <item> <field> <value>")
    x.add_argument("--set", nargs=3, metavar=("ITEM", "FIELD", "VALUE")); x.set_defaults(f=cmd_groups)

    sub.add_parser("usual", help="items you usually buy and their usual price").set_defaults(f=cmd_usual)
    d = sub.add_parser("deals").add_subparsers(dest="sub", required=True)
    x = d.add_parser("check"); x.add_argument("--email", action="store_true"); x.add_argument("--json", action="store_true")
    x.add_argument("--no-refresh", action="store_true"); x.add_argument("--today"); x.set_defaults(f=cmd_deals_check)
    d.add_parser("test-email").set_defaults(f=cmd_deals_test_email)

    x = sub.add_parser("plan"); x.add_argument("list", help="text file, one item per line, or - for stdin")
    x.add_argument("--refresh", action="store_true", help="search flyers for the list items first")
    x.add_argument("--json", action="store_true"); x.add_argument("--today")
    x.add_argument("--day", help="mon..sun, for day-specific promos (default: today)")
    x.add_argument("--pay", help="payment methods you'll use, comma-separated (default: payment_methods setting)")
    x.add_argument("--top", type=int, default=1, help="plans to show: the best plus other options")
    x.set_defaults(f=cmd_plan)

    pr = sub.add_parser("promos", help="store-wide deals, e.g. 10%% off Wednesdays with a card").add_subparsers(
        dest="sub", required=True)
    x = pr.add_parser("add"); x.add_argument("banner"); x.add_argument("description")
    x.add_argument("--pct", type=float, required=True); x.add_argument("--days", help="e.g. wed,sat")
    x.add_argument("--payment", help="card or wallet name; omit for any payment")
    x.add_argument("--cap", type=float, help="max discount per purchase"); x.add_argument("--until", help="YYYY-MM-DD")
    x.set_defaults(f=cmd_promos_add)
    pr.add_parser("list").set_defaults(f=cmd_promos_list)
    x = pr.add_parser("remove"); x.add_argument("ids", nargs="+", type=int); x.set_defaults(f=cmd_promos_remove)

    x = sub.add_parser("compare", help="savings report: was anything on a receipt cheaper elsewhere?")
    x.add_argument("--receipt", default="latest"); x.add_argument("--json", action="store_true"); x.add_argument("--today")
    x.set_defaults(f=cmd_compare)
    x = sub.add_parser("bundle", help="pack receipts + website prices into one file for `import`")
    x.add_argument("out"); x.add_argument("--receipts", nargs="*"); x.add_argument("--prices", nargs="*")
    x.add_argument("--b64", action="store_true", help="gzip + base64 (shorter to paste)"); x.set_defaults(f=cmd_bundle)
    x = sub.add_parser("import", help="load a bundle (JSON or --b64 text; - for stdin)")
    x.add_argument("file"); x.set_defaults(f=cmd_import)

    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    con = db.connect()
    a.f(con, a)


if __name__ == "__main__":
    main()
