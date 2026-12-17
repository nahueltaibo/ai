# Setup, settings and email alerts

## First run

1. `gs.py init` creates the database and prints the settings.
2. Ask for the home address once (street + city is enough):
   `gs.py settings set home_address "<street>, Toronto, ON"`. If they'd rather not, use the store on
   their receipts as the centre (`gs.py stores find --near stores`).
3. Defaults (change with `gs.py settings set <key> <value>`; tell the user which apply):
   - `radius_home_km` 5, `radius_store_km` 2: how far to look for stores.
   - `min_saving_per_extra_stop` 5: an extra store must save at least $5 beyond its trip cost.
   - `cost_per_km` 0.35, `minutes_per_km` 2, `time_value_per_hour` 0: trip cost is
     2 x distance from home x $/km (+ time if they value it).
   - `max_stores` 3, `stale_after_days` 14, `use_price_match` true (No Frills ad-match).
   - `home_store_id`: the store they go to anyway (no trip cost). Empty = most visited.
   - `country` ca: two-letter code for address lookups and the flyer locale. Chains outside Canada
     need entries in `scripts/banners.py` first.
   - `payment_methods`: cards they carry, comma-separated, so card-only promos count in plans.

## Store-wide promos

Deals on the whole purchase, like 10% off Wednesdays with a store card, go in with
`gs.py promos add <banner> "<description>" --pct 10 --days wed --payment <card>`. Add `--cap` for a
maximum discount and `--until` for an end date. `gs.py promos list` and `promos remove <id>` manage
them. Check the store's promotions page when refreshing prices.

## Stores

`gs.py stores find --near both` (or `home` / `stores`) searches OpenStreetMap for the chains in the
`chains` setting. It retries when the server is busy; if it still fails, try later or add stores by hand. `gs.py stores list` shows ids and distances. Add one OSM missed with
`gs.py stores add <banner> --address "<address>"`. Refresh monthly.

## Flyers

`gs.py prices refresh` searches this week's flyers (Flipp, by postal code) for items bought 2+ times
(every item until there are `usual_min_receipts` receipts);
`gs.py prices refresh "<item>" ...` for specific items; `--all` for every group. Then
`gs.py prices review` lists unclear matches: `gs.py prices accept <id> ...` / `reject <id> ...`
(rejections are remembered). If a group keeps catching the wrong food:
`gs.py groups --set "<item>" exclude "peanut,almond"` or `... search "coca-cola zero"`.

## Deal alert rules (`gs.py deals check`)

- `gs.py usual` lists items bought on 2+ receipts (`usual_min_receipts`) with their usual price:
  median of every price seen (receipts, flyers, website regular prices), per kg/L when sizes are known.
- A deal must be at least `deal_min_discount` (20%) below usual, or `deal_min_discount_thin` (30%)
  with fewer than `deal_min_history` (3) past prices; at a chain with a store nearby; from a
  confident flyer match (0.75+); not emailed before. One email per run, at most
  `deal_max_per_email` (5) items. No deals = no email. `--email` sends; without it it's a dry run.
- Too many emails: raise `deal_min_discount` (e.g. 0.30) or lower `deal_max_per_email`.

## Email setup (once, on the user's computer)

`gs.py settings set alert_email <address>` and `smtp_user` (defaults to alert_email). For Gmail,
create an app password (Google Account > Security > App passwords) and save it in
`~/Grocery/.smtp_password` with `chmod 600`, or in the env var named by `smtp_password_env`.
Never put the password in chat or in the database. Test with `gs.py deals test-email`.

## Daily schedule

`scripts/install_daily.sh 08:30` adds a cron job running `deals check --email` daily, logging to
`~/Grocery/deals.log`; `--remove` removes it. It must run on the user's computer: flyer sites are not
reachable from Claude's cloud sandbox. The daily job reads flyers only.
