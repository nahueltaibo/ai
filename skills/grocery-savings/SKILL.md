---
name: grocery-savings
description: Use when the user shares grocery receipt photos ("tickets"), asks which nearby stores are cheaper, wants flyer or store prices checked, mentions a store-wide deal (e.g. 10% off Wednesdays with a card), or gives a shopping list and asks where to buy each item. Built for Canadian chains (Toronto area, CAD, PC Optimum); other regions need their chains added.
---

# Grocery savings

See it in action: https://taibo.ca/ai/grocery-savings

Learn what the user buys from their receipts, collect competing prices (flyers + store websites),
and say where things are cheaper. Scripts do the parsing, matching, comparing and formatting:
your job is reading photos, describing new products, and running the browser. Keep chat short.

Data: `$GROCERY_HOME` (default `~/Grocery`), SQLite `grocery.db`. Commands:
`python3 <skill>/scripts/gs.py ...` (Python 3.9+, stdlib only). Set `<skill>` to the folder this
SKILL.md was loaded from (Claude Code plugin: `${CLAUDE_PLUGIN_ROOT}`). First run, stores, flyers,
promos, deal alerts and email: see `reference/setup.md`.

## 1. Add a receipt

1. Copy the receipt **as printed** into a text file, one printed line per line: item lines, the
   `2 @ $2.00 4.00` and `0.715 kg @ $1.52/kg 1.09` lines, `Member Pricing -0.25`, points lines,
   SUBTOTAL, tax, TOTAL and the date line. Don't interpret or expand anything. Skip card/payment
   lines. If text is too small to read, ask for 2 to 3 overlapping photos rather than guessing.
2. `gs.py receipt parse r.txt --store "<store name as printed>" [--known <past receipt JSON dir>]`
   It parses multi-buys, weights, discounts, points, date and totals, fills every product already
   known (by UPC/PLU, then receipt name), and prints only: `need_product` (new items),
   `unparsed_lines`, `warnings` (totals don't add up). Fix misread lines in r.txt and re-run.
3. For `need_product` only, write a products file keyed by code (or receipt name):
   `{"06112010233": ["Armstrong old cheddar 400 g", "Armstrong", "old cheddar", "400 g", "kg"], "62872214134": "skip"}`
   = [name, brand, group, size, compare_unit]. `group` is the plain thing they'd accept instead;
   reuse existing groups (`gs.py groups`). compare_unit: kg for meat/loose produce, L, or unit.
   `"skip"` for things that aren't groceries to compare. Deposits, bags and $0 lines are skipped
   automatically. `gs.py receipt aliases <WORD>` looks up similar short names if unsure.
4. `gs.py receipt add r.txt --store "..." --products p.json [--photo <path>]` (refuses while items
   still need a product; `--force` stores them without one).
5. Tell the user: store, date, total, item count, and only real doubts, in one message.

Chain-specific patterns: `reference/receipt-formats.md`.

## 2. Website shelf prices (batch, one call per site)

1. `gs.py web todo [--list <file>]` shows how many items need a fresh price per chain.
2. For each chain with a snippet (walmart, foodbasics, metro; nofrills/loblaws experimental):
   `gs.py web snippet <banner> --out s.js`. Open the site's home page in a tab (Claude in Chrome
   first, else the desktop browser), run the file's content with `javascript_tool` (one call; it
   fetches every search from inside the page). It returns `chunks:N` and the first chunk; read the
   rest with `window.__gsc[1]`, `[2]`... and save all rows to `rows-<banner>.txt`.
3. `gs.py web pick rows-<banner>.txt --banner <banner>` saves same/similar products automatically and
   lists only `unclear` items (decide: write them to a JSON for `gs.py prices add-many`) and
   `not_found`. `!nodata` rows mean the snippet can't read that site: fall back to opening search
   pages (`reference/sites.md`).
Look only: never add to cart, sign in or change the user's store or account. If a site blocks
access, skip it and say so.

## 3. Savings report for a receipt

`gs.py compare [--receipt <id>|latest]` prints the table of items cheaper elsewhere, the possible
saving (identical items vs similar), how many items the store was cheapest on, and items with no
price elsewhere. Present it as returned; add a sentence only if something stands out.

## 4. Plan a shopping list

Save the list (one item per line: `2 kg bananas`, `4 x old cheddar`, `butter`), then
`gs.py plan <file> --refresh` (skip `--refresh` if prices were refreshed today). Present the result
as returned. Then mention ad-match items at No Frills (identical item and size only), items with
no price data, and prices older than two weeks. Never invent a price.

- `--day wed` picks which day-specific store promos apply (default: today).
- `--pay pc-mastercard,scene-visa` says which cards they'll carry (default: `payment_methods` setting).
- `--top 3` lists the best plan plus other options (default: the best plan only).

Store-wide promos (`gs.py promos add <banner> "<description>" --pct 10 [--days wed] [--payment <card>]
[--cap 20] [--until YYYY-MM-DD]`) are counted per store. Items still go to the lowest shelf price, so
when a promo is in play, say another split could be slightly better.

## 5. Moving data to the user's computer

When the database lives on another machine (e.g. via Remote Control), bundle everything into one
file and import it there in one command:
`gs.py bundle b.txt --b64 --receipts r.json ... --prices p.json ...` then on that machine
`gs.py import b.txt` (or `gs.py import -` with the text on stdin). Duplicates are skipped.

## Rules

- Personal use only: few requests, cached (flyers 12 h, stores 7 days). Respect sites' terms.
- Online prices may differ from the shelf; newer receipt prices win.
- Loyalty: PC Optimum $1 per 1,000 points (Loblaw banners, Shoppers); Scene+ at Sobeys/FreshCo;
  moi at Metro/Food Basics.
- After editing scripts run `tests/test_offline.py`, `test_deals.py`, `test_web.py`, `test_fast.py`,
  `test_promos.py`, `test_e2e_fixes.py`.
