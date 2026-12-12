"""Pick the cheapest store, or split of stores, for a grocery list. Pure Python, no installs."""
import argparse
import csv
import json
import sys
from datetime import date, datetime
from itertools import combinations
from pathlib import Path

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def read_csv(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return [{k.strip(): (v or "").strip() for k, v in row.items()} for row in csv.DictReader(f)]


def num(value, default=None):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def parse_list(spec, items):
    if not spec:
        return {i: num(row["default_qty"], 1) for i, row in items.items()}
    wanted = {}
    for part in spec.split(","):
        item_id, _, qty = part.strip().partition(":")
        if item_id not in items:
            raise SystemExit(f"Unknown item_id: {item_id}")
        wanted[item_id] = num(qty, 1)
    return wanted


def best_prices(prices, items, stale_days, today):
    """Latest price per product, normalized to the item's size; cheapest product per (store, item)."""
    latest = {}
    for row in prices:
        item = items.get(row["item_id"])
        price = num(row["price"])
        if not item or price is None:
            continue
        product_key = row["ean"] or row["product"].lower()
        key = (row["store_id"], row["item_id"], product_key)
        if key not in latest or row["date"] >= latest[key]["date"]:
            latest[key] = row

    best = {}
    for (store, item_id, _), row in latest.items():
        item = items[item_id]
        pack, want = num(row["pack_qty"]), num(item["qty"])
        unit_cost = num(row["price"]) / pack * want if pack and want else num(row["price"])
        age = (today - date.fromisoformat(row["date"])).days
        cand = {"cost": unit_cost, "product": row["product"], "promo": row["promo"],
                "date": row["date"], "stale": age > stale_days}
        if (store, item_id) not in best or unit_cost < best[(store, item_id)]["cost"]:
            best[(store, item_id)] = cand
    return best


def promo_discount(store, subtotal, promos, day, payments, today):
    best, label = 0.0, ""
    for p in promos:
        if p["store_id"] != store:
            continue
        if p["valid_until"] and date.fromisoformat(p["valid_until"]) < today:
            continue
        if p["days"] and day not in [d.strip().lower() for d in p["days"].split(",")]:
            continue
        if p["payment"] and p["payment"].lower() not in payments:
            continue
        off = subtotal * num(p["pct"], 0) / 100
        cap = num(p["cap"])
        off = min(off, cap) if cap is not None else off
        if off > best:
            best, label = off, f'{p["description"]} ({p["payment"] or "any payment"})'
    return best, label


def evaluate(subset, wanted, best, stores, promos, day, payments, today, default_trip):
    lists = {s: [] for s in subset}
    lacking = []
    for item_id, qty in wanted.items():
        options = [(best[(s, item_id)]["cost"], s) for s in subset if (s, item_id) in best]
        if not options:
            lacking.append(item_id)
            continue
        _, store = min(options)
        lists[store].append((item_id, qty, best[(store, item_id)]))
    lists = {s: rows for s, rows in lists.items() if rows}
    goods = discount = trips = 0.0
    promo_used = {}
    for store, rows in lists.items():
        subtotal = sum(qty * p["cost"] for _, qty, p in rows)
        off, label = promo_discount(store, subtotal, promos, day, payments, today)
        goods += subtotal
        discount += off
        if label:
            promo_used[store] = (label, off)
        trips += num(stores[store]["trip_cost"], default_trip)
    return {"stores": list(lists), "lists": lists, "goods": goods, "discount": discount,
            "trips": trips, "total": goods - discount + trips, "lacking": lacking, "promos": promo_used}


def money(value, currency):
    return f"{currency} {value:,.2f}".strip()


def print_plan(n, plan, items, currency):
    names = " + ".join(plan["stores"])
    print(f"\n### Plan {n}: {names} — {money(plan['total'], currency)}")
    print(f"Goods {money(plan['goods'], currency)}, promos -{money(plan['discount'], currency)}, "
          f"trips {money(plan['trips'], currency)}")
    for store, rows in plan["lists"].items():
        print(f"\n**{store}**")
        if store in plan["promos"]:
            label, off = plan["promos"][store]
            print(f"  promo: {label}, -{money(off, currency)}")
        for item_id, qty, p in rows:
            flags = [f for f in (p["promo"], "STALE " + p["date"] if p["stale"] else "") if f]
            extra = f" [{'; '.join(flags)}]" if flags else ""
            print(f"  - {qty:g} x {items[item_id]['name']}: {p['product']} @ "
                  f"{money(p['cost'], currency)}{extra}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", required=True)
    ap.add_argument("--list", default="")
    ap.add_argument("--day", default=DAYS[date.today().weekday()])
    ap.add_argument("--pay", default="")
    ap.add_argument("--max-stores", type=int, default=3)
    ap.add_argument("--top", type=int, default=3)
    ap.add_argument("--today", default=date.today().isoformat(), help="for testing")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    data = Path(args.data)
    settings = json.loads((data / "settings.json").read_text(encoding="utf-8"))
    currency = settings.get("currency", "")
    today = datetime.fromisoformat(args.today).date()
    stores = {r["store_id"]: r for r in read_csv(data / "stores.csv")}
    items = {r["item_id"]: r for r in read_csv(data / "items.csv")}
    promos = read_csv(data / "promos.csv")
    payments = {p.strip().lower() for p in args.pay.split(",") if p.strip()}
    day = args.day.lower()[:3]
    default_trip = num(settings.get("default_trip_cost"), 0)

    wanted = parse_list(args.list, items)
    best = best_prices(read_csv(data / "prices.csv"), items, settings.get("stale_days", 14), today)
    best = {k: v for k, v in best.items() if k[0] in stores}

    missing = [i for i in wanted if not any((s, i) in best for s in stores)]
    wanted = {i: q for i, q in wanted.items() if i not in missing}
    if not wanted:
        raise SystemExit("No prices for any item on the list.")

    run = lambda subset: evaluate(subset, wanted, best, stores, promos, day, payments, today, default_trip)

    print(f"## Single store ({day}, {len(wanted)} items priced)")
    singles = sorted((run((s,)) for s in stores), key=lambda p: (len(p["lacking"]), p["total"]))
    for p in singles:
        gap = f", lacks {len(p['lacking'])}: {', '.join(p['lacking'])}" if p["lacking"] else ""
        print(f"- {p['stores'][0] if p['stores'] else '?'}: {money(p['total'], currency)}{gap}")

    plans = [run(sub) for k in range(1, min(args.max_stores, len(stores)) + 1)
             for sub in combinations(stores, k)]
    complete = sorted((p for p in plans if not p["lacking"]), key=lambda p: p["total"])
    # Drop plans that collapse to the same store set (a store got no items).
    seen, ranked = set(), []
    for p in complete:
        key = tuple(sorted(p["stores"]))
        if key not in seen:
            seen.add(key)
            ranked.append(p)

    print("\n## Best plans")
    if not ranked:
        print(f"No combination of up to {args.max_stores} stores covers every item. Raise --max-stores.")
    for n, plan in enumerate(ranked[: args.top], 1):
        print_plan(n, plan, items, currency)

    if missing:
        print("\n## Missing (no price anywhere)")
        for i in missing:
            print(f"- {items[i]['name']} ({i})")


if __name__ == "__main__":
    main()
