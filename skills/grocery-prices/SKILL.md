---
name: grocery-prices
description: Use when the user wants to track grocery prices, log a supermarket receipt, look up what their usual items cost at different stores, find the cheapest store, or get shopping lists split by store. Keeps a local price history in CSVs and runs a deterministic optimizer that weighs price against the cost of an extra trip.
---

# Grocery Prices

Tracks prices for the things the user usually buys, then answers "where should I shop?" Two answers matter: the cheapest single store, and the cheapest split across stores once each extra trip has a cost.

Claude does the fuzzy work: reading receipts, finding prices on store sites, deciding if two products match. `plan.py` does the math, so results stay repeatable.

## Where things live

- **Skill folder:** `plan.py` and `templates/` sit next to this SKILL.md. Set `SKILL` to the folder this SKILL.md was loaded from (Claude Code plugin: `${CLAUDE_PLUGIN_ROOT}/skills/grocery-prices`).
- **Data folder:** read it with `git config --global grocery-prices.data`. If that's empty, use `~/grocery-prices` and save it with `git config --global grocery-prices.data ~/grocery-prices`. If the user asks for another folder, save that instead. Keep data out of the skill folder so a skill update never touches it.

On first use, if the data folder doesn't exist, copy `templates/` there yourself and run setup. `plan.py` needs Python 3.9+ and nothing else. If Python is missing, tell the user and offer to install it; never ask them to set anything up by hand.

## Data files

All CSVs are UTF-8 with a header row. Keep IDs short, lowercase, with no spaces (`nofrills-dufferin`, `milk-2l`).

- **`settings.json`** — `country`, `city`, `currency`, `stale_days` (default 14), `default_trip_cost`.
- **`stores.csv`** — `store_id, name, chain, branch, website, trip_cost`. A blank `trip_cost` uses the default.
- **`items.csv`** — the user's usual items: `item_id, name, match, ean, category, qty, unit, default_qty, notes`.
  - `match` is `exact` (only that barcode) or `any_brand` (anything in the category within the size in `notes`).
  - `qty` + `unit` is the size the user wants, like `2` + `l`. Prices get normalized to it.
  - `default_qty` is how many they usually buy per trip.
- **`prices.csv`** — append-only history: `date, store_id, item_id, product, brand, ean, pack_qty, unit, price, promo, source, url`.
  - `pack_qty` is in the item's unit (a 1.5 l jug for a `l` item is `1.5`).
  - `price` is the shelf price for one pack, before store-wide promos.
  - Put per-item deals in `promo` (`2 for $7`, `buy 2 save $3`) and enter `price` as the effective per-pack price when the user will buy enough to get the deal.
  - `source` is `receipt`, `web` or `manual`.
- **`promos.csv`** — store-wide deals: `store_id, description, days, payment, pct, cap, valid_until`.
  - `days` is a comma list like `wed,sat` or blank for every day.
  - `payment` is a card or wallet name, or blank for any.
  - `pct` is 0–100. `cap` is the max discount per purchase, blank for no cap.

## Workflows

### Setup

Ask for country, city, currency, the stores they use (chain + branch), and roughly what an extra store trip is worth to them in money. Fill `settings.json` and `stores.csv`. Then build `items.csv` from a receipt, a typed list, or both.

Ask before treating an item as `any_brand`. Brand loyalty changes results more than anything else.

### Log a receipt

The user sends a photo or PDF, or a receipt arrives by email.

1. Read the store, date and line items.
2. Match each line to an `item_id`. Ask about lines you can't match confidently. Offer to add new recurring items to `items.csv`, but skip one-off purchases.
3. Append rows to `prices.csv` with `source=receipt`. Receipt abbreviations are cryptic, so put your best reading of the product name in `product`.
4. Note any line-level discounts on the receipt in `promo`.

### Refresh prices from store sites

For each store with a `website`, search every item and append the matching products with `source=web` and the product `url`. Use the built-in browser, or Claude in Chrome if the site needs the user's login or location.

- Many chains load search results from a JSON endpoint behind the search box. Find it in the network requests and prefer it over clicking through pages. It's faster and often gives you barcodes.
- Pick the branch or delivery zone that matches `stores.csv` first, since prices vary by branch.
- For `exact` items, search by EAN first, then by name.
- For `any_brand` items, record the 2–3 cheapest products that fit the size in `notes`.
- Online prices can differ from the shelf price. If the site shows an "online only" price, record the shelf price, or skip the product.

Also check each store's promotions page and update `promos.csv`.

### Compare and build lists

```bash
python "$SKILL/plan.py" --data "$(git config --global grocery-prices.data)"
```

On Windows, run it from Git Bash, or in PowerShell use `python "$SKILL\plan.py" --data (git config --global grocery-prices.data)`.

Options:

- `--list milk-2l:2,eggs-12` — this trip's items and quantities. Leave it off to use every item at its `default_qty`.
- `--day wed` — which promos apply. Defaults to today.
- `--pay pc-mastercard,scene-visa` — which payment methods the user has, so card promos count.
- `--max-stores 2` — cap how many stores one trip can include.
- `--top 3` — how many plans to show.

The output gives the cheapest single store, then the best plans with per-store lists, missing items and stale prices. Show the user the shopping lists, not the raw output.

The optimizer assigns items to stores on shelf price, then applies store-wide promos. A big store-wide promo can make a different split slightly better, so mention it when a promo is in play.

## When prices are thin

If an item has no price at a store, the optimizer leaves that store out for it. If an item has no price anywhere, it's listed as missing. Prices older than `stale_days` still count but get flagged. Offer a refresh when many prices are stale.
