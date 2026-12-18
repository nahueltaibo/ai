---
name: plan-trip
description: Plan a complete trip (when × where × flights × lodging) with the tripbuilder tool, then validate the findings by browsing travel sites page by page. Runs Google Flights and Google Hotels scripts with a stealth browser, filters for the party (adults + children's ages), all-inclusive, stars, ratings and stops, ranks combinations by total cost, cross-checks the top options on other sites (OTAs, package sellers), caches every price seen, and produces an HTML report with links. Also plans cruises: sailings from Royal Caribbean and Carnival priced for the party, plus flights to the port and a hotel the night before, and watches a booked sailing for price drops. Use when the user asks to plan, price or compare a trip, vacation, cruise or getaway ("plan a trip to the Caribbean for 10 days, all inclusive, for the 4 of us"), find the cheapest dates to fly somewhere, check a price on a travel site, refresh an earlier plan, see how tracked prices changed, or set up daily price tracking. Also use when navigating any travel website, so what's learned about it gets recorded.
---

# Plan a trip with tripbuilder

See it in action: https://taibo.ca/ai/plan-trip

You're the trip builder. The scripts do the bulk sweep fast, and you browse to check what they found, fill gaps they can't cover, and teach this skill how each site works. Every price you see goes into one findings store, whoever found it.

```mermaid
flowchart TD
    A[Request] --> T{0. Job already tracked?}
    T -- yes --> R[Analyze its trend,<br/>validate what moved]
    R --> G
    T -- no --> B[1. Trip idea + job file]
    B --> C[2. Scripts: calendar sweep,<br/>flights, hotels, rank]
    C --> D[3. Validate top options<br/>page by page, other sites]
    D --> E{Findings agree?}
    E -- no --> F[Refine filters / job, re-run]
    F --> C
    E -- yes --> G[4. Deliver report + link]
    D --> H[5. Learn: update site references,<br/>extractors, scripts]
```

## Where things live

Everything runs from the **trip-builder repo** (code, jobs, cache, reports and what it learned about each site). Read its path with `git config --global trip-builder.repo`. If that's empty:

- If the current folder has a `pyproject.toml` with `name = "tripbuilder"`, use it.
- Otherwise clone `https://github.com/nahueltaibo/trip-builder` to `~/trip-builder` and set it up as its README says: a `.venv`, `pip install -e .[dev]`, `patchright install chromium`.
- Save the path: `git config --global trip-builder.repo <path>`.

Work from the repo root. Paths below are relative to it. Files that runs update, such as site references, live in the repo, never in this skill's folder: a plugin install is a read-only copy.

**CLI path:** `.venv/Scripts/tripbuilder.exe` on Windows, `.venv/bin/tripbuilder` elsewhere. Commands below write `tripbuilder` for short, so prefix the path. Defaults: prices in **CAD**, departing from the **Toronto area**.

- **Global flags go before the subcommand:** `tripbuilder --offline crawl …`, `tripbuilder --headless crawl …`, `tripbuilder --json findings list`.
- **Always quote URLs.** They contain `&`, which breaks both PowerShell and bash. In PowerShell, use single quotes if the URL has a `$`.

**Read when needed:**
- `.docs/trip-building.md`: what makes a good trip plan. Party rules, all-inclusive traps, booking timing, airports, packages vs DIY, coverage gaps.
- `.docs/navigating-sites.md`: how to browse a site page by page, record findings, and update a site reference.
- `.docs/sites/README.md`: every site browsed so far, its script and what it's good for. Read the reference of each site you're about to touch. Trust its selectors and URL patterns only after a live check.

## 0. Start from what's tracked

Jobs can run daily (see [Daily tracking](#daily-tracking)), so the store may already hold days of results. Check first:

```bash
tripbuilder trend                      # tracked jobs, run counts, last run
tripbuilder trend <job-name>           # each option's total per run, oldest first
tripbuilder --json trend <job-name>    # same, for analysis
tripbuilder insights jobs/<job>.json   # price history: when to travel, when to book, how often prices move
tripbuilder --json insights jobs/<job>.json
```

`insights` reads everything the daily runs stored for the job's party, origins and destinations:

- **`travel_dates`:** cheapest flight price by departure week per destination, now and lowest ever. This answers "when should we go".
- **`booking_curves`:** each tracked trip's flight + resort total by observation day, with `days_out`. This answers "is now a good time to book this trip". The watchlist keeps the job's best trips priced daily.
- **`hotels`:** per resort, how many times its stay total moved 1% or more between days, the average and biggest move.
- **`flights`:** the same for flight calendar prices, per destination.
- **`lead_time`:** price index by days before departure (100 = that date pair's average). It needs weeks of daily runs before it means anything. Say so when quoting it.

If the request matches a tracked job (same destinations, window, party and filters), analyze before you crawl:

- **Read the latest report's "Since the last run" section**, or `changes` in its `.json`. "Best per destination" compares each destination's cheapest option **per night** with last run's, whatever the dates and length. That's the headline, because the shortlist picks different dates every day. The run log prints these as `BEST:` lines, and same-date moves as `CHANGE:`. Moves of 5% or more are real. Smaller ones are noise between page loads.
- **Read the trend:** which options are falling, rising or flat, which are at their lowest seen, and which dropped out (sold out, or a filter now excludes them).
- **Packages track separately.** Their trend keys start with `pkg `, one row per destination: its cheapest qualifying package. Compare them with the DIY rows for the same dates.
- **Check run health:** one run with far fewer options or prices usually means a block or a parser drift, not a market move. The log in `data/logs/daily-*.log` shows `BLOCKED`, skipped searches and a `calendar graphs:` line with how many read in full. Every failed read says why and points to its snapshot (see [Troubleshooting a failed read](#troubleshooting-a-failed-read)).
- **Validate what moved:** open the top 3 and any 5%+ mover (step 3) before telling the user a price changed.
- **Advise on timing:** use the trend, Google's price level and `.docs/trip-building.md` ("When to book and when to go"). "Lowest we've seen in 9 days, price level low" is a buy signal. Don't forecast.

If the trend is a day old or more and the user wants fresh prices, re-run the job (step 2). Each crawl that isn't `--offline` adds a run.

## 1. Turn the request into a trip idea

Pull these out of the request. Use the defaults when something isn't mentioned, and say which defaults you used.

| Field | How to fill it | Default |
|---|---|---|
| `from` | Home airports, all in **one country**: `toronto` (YYZ, YTZ, YHM, YKF), `toronto-wide` (adds YXU), or codes. Add a cross-border airport (e.g. `BUF`) only when the user asks and everyone can enter that country | `toronto` |
| `to` | Region presets and/or `CODE:Area` (Area = where to search lodging) | — (ask if unclear) |
| `earliest` / `latest` | Earliest departure / latest return date | **Ask** if no timeframe is given. Suggest options (e.g. Ontario March Break, summer, Christmas) |
| `nights` | "about 10 days" → `"9-11"`; "a week" → `"6-8"`; exact → single number | — |
| `adults`, `children` | Count the travellers. Children need **ages** (they change flight and resort prices) | Ask for kids' ages if missing |
| `all_inclusive` | `true` if they say all-inclusive / AI | `false` |
| `beach` | `true` for "on the beach" / beachfront. It asks Google for beachfront resorts; listings don't say so reliably, so tell the user to confirm | `false` |
| `min_stars`, `min_rating`, `min_reviews` | "nice", "4-star+", "well reviewed"… For families/AI use 4★, 4.2+, 300+ reviews | 0 / 4.0 / 50 |
| `max_stops` | Families or short trips: `1`. "Nonstop only": `0` | none |
| `avoid_layovers` | `["us"]` for "no US connections", or city words like `["miami"]`. Connecting through the US needs a US visa or ESTA for many passports, so **ask** when you don't know the travellers' documents | none |
| `airport_costs` | Extra cost to use a farther airport (gas, parking), per trip. Always set it: without it Hamilton and Waterloo rank as free | Write `{"YHM": 40, "YKF": 50}` |
| `top_dates` | Cheapest date pairs per destination to verify in detail, taken in turn from each trip length. Set it to at least the number of lengths so each one gets checked | 3 |
| `verify_hotels` | Cheapest qualifying resorts per date pair priced on their own page, for the whole party with taxes. The list price ignores kids | 6 |
| `watch` | Best trips seen so far that every run re-prices, so each keeps a daily booking-time history (about 2 page loads each) | 8 |
| `packages` | `true` for sun and all-inclusive trips from Canada: also prices packages on each destination's best dates | `false` |
| `package_sites` | Package sellers to search, each in its own browser window: `redtag`, `westjet` | both |
| `package_dates`, `verify_packages` | Best date pairs per destination searched for packages, and cheapest Red Tag packages priced at checkout (the same-resort package is always priced). WestJet totals need no checkout | 1, 2 |
| `free_cancellation` | `{"max_premium_pct": 3}` sets the most free cancellation is worth over the cheapest offer. Leave it out to use the break-even from price history | from history |
| `booked_stays` | Hotels booked with free cancellation: `[{"hotel": "Ocean Blue & Sand", "area": "Punta Cana", "checkin": "2027-02-27", "checkout": "2027-03-06", "paid": 5200, "cancel_by": "2027-02-20"}]`. Optional `url`, `seller`, `currency` | none |
| `booked_trips` | Trips already bought, re-priced every run for next year's data, whatever the shortlist picks: `[{"destination": "CUN", "area": "Cancun", "depart": "2027-01-12", "return": "2027-01-20", "hotel": "<name as Google lists it>", "hotel_url": "<Google Hotels link>", "paid": {"flight": 1360, "hotel": 2948}}]` | none |
| `notes` | One-line restatement of the request (shown on the report) | — |

Region presets live in `tripbuilder/regions.py` (`caribbean`, `caribbean-top`, `mexico-beach`). Mix presets with explicit entries, e.g. `["caribbean-top", "AUA:Aruba"]`. Add a preset when a request names a region that's missing. Check `.docs/trip-building.md` for destinations the scripts can't price before you promise anything.

## 2. Run the scripts

Save the idea as `jobs/<short-name>.json`:

```json
{
  "name": "caribbean-family-all-inclusive",
  "notes": "Caribbean all-inclusive, ~10 days, 2 adults + kids 5 and 10, from Toronto",
  "from": "toronto",
  "to": ["caribbean-top"],
  "earliest": "2027-02-01", "latest": "2027-04-30",
  "nights": "9-11",
  "adults": 2, "children": [5, 10],
  "all_inclusive": true, "min_stars": 4, "min_rating": 4.2, "min_reviews": 300,
  "max_stops": 1, "top_dates": 3,
  "airport_costs": {"YHM": 40, "YKF": 50}
}
```

Run it in the background. It takes minutes:

```bash
tripbuilder crawl jobs/<short-name>.json --top 10
```

It prints progress, then three reports: `data/reports/<name>-<timestamp>.html`, `.md` and `.json`. Every flight and hotel the scripts fetch is also saved as a finding. Cache hits don't write findings, so if `tripbuilder findings list` is empty for a search, it was cached before findings existed. Re-run that command with `--max-age 0`.

**Cost:**
- **Calendar pass:** destinations × (months in window ÷ 2) page loads, 4 tabs at a time. Each tab reads up to 4 trip lengths, about 25 s per length. Failed graphs get a second pass, one tab at a time.
- **Detail pass:** 2 Google page loads per date pair (flights, resort list) plus up to `verify_hotels` resort pages. The single-airport price-level check runs only for the options the report shows.
- **Packages** run in their own browser window next to Google, one destination behind. They add 1 page load per destination plus 3 per checked package, mostly hidden behind the detail pass.
- Re-runs inside the cache TTL (6–12 h) take seconds, and `tripbuilder --offline crawl jobs/<short-name>.json` re-ranks from the cache without browsing.

Narrow questions don't need a job:

```bash
tripbuilder calendar toronto PUJ 2027-03-13 2027-03-23 --adults 2 --children 5,10
tripbuilder flights toronto PUJ 2027-03-13 2027-03-23 --adults 2 --children 5,10
tripbuilder hotels "Punta Cana" 2027-03-13 2027-03-23 --adults 2 --children 5,10 --all-inclusive
```

## Group trips

For several families travelling together, add a `families` list instead of `adults`/`children`. Each family gets its own flights (Google caps a search at 9 passengers) and its own room. An option only counts when one resort qualifies for **every** family on the same dates, and options rank by the group total:

```json
"families": [
  {"name": "Your family", "adults": 2, "children": [5, 10]},
  {"name": "Family of 5", "adults": 2, "children": [7, 7, 10]},
  {"name": "Family of 3", "adults": 2, "children": [10], "from": "toronto"}
]
```

- The largest family drives the calendar pass and is searched first. A date pair is dropped as soon as no resort works for it, so dead destinations cost no extra page loads.
- `crawl` writes HTML + JSON: the group total, each family's flights, room and total, per-family links, and the dates that didn't work and why.
- Group jobs skip price history, the watchlist and packages for now.

## Cruises

A cruise job has `"type": "cruise"`. It runs through the same `crawl`, reports, tracking and daily task as a resort job. Design notes: `.docs/cruises/README.md`. Cruise-specific traps are in `.docs/trip-building.md` ("Cruises").

| Field | How to fill it | Default |
|---|---|---|
| `regions` | `caribbean`, `bahamas`, `mexico`, `bermuda`, `alaska`, `canada-new-england`, `europe`, `transatlantic`, `panama-canal`, `hawaii`… | `["caribbean", "bahamas"]` |
| `earliest` / `latest` | First sail date / last day back in port | — |
| `nights` | Cruise length: "a week" → `"6-8"` | `"6-8"` |
| `lines` | `royal-caribbean`, `carnival` | both |
| `embark_ports` | Airport codes or port name fragments: `["MIA", "FLL", "cape liberty"]` | any |
| `cabin` | Acceptable types, cheapest wins: `interior`, `oceanview`, `balcony`, `suite` | all four |
| `drive_ports` | Ports the family drives to, with the round-trip driving + parking cost: `{"cape liberty": 300}`. No flights or hotel for those | none |
| `pre_night` | Price a hotel near the port the night before. Flights always land the day before | `true` |
| `include_gratuities` | Add each line's daily gratuities for every guest | `true` |
| `top_sailings`, `per_port` | Sailings priced in full (about 4 page loads each), at most `per_port` per line and port before the cap | 8, 2 |
| `booked` | Sailings already booked: `[{"line": "carnival", "ship": "Carnival Horizon", "sail_date": "2027-03-07", "cabin": "interior", "paid": 2100, "final_payment": "2026-12-07"}]` | none |

Plus `from`, `adults`, `children`, `max_stops`, `avoid_layovers`, `airport_costs`, `watch` and `notes`, as for resort jobs.

```bash
tripbuilder cruises --regions caribbean --earliest 2027-03-01 --latest 2027-03-31 --nights 6-8 --adults 2 --children 5,10
tripbuilder crawl jobs/caribbean-cruise-march.json
```

- **`cruises`** lists every sailing in the window with the party's cruise price, cheapest per night. It costs about 2 page loads and skips flights and hotels. Use it to scope before writing a job.
- **A `*` price** was scaled from Royal Caribbean's 2-guest price, so it's high for a family. Jobs replace it with the booking flow's price for the party.
- **Booked sailings** are re-priced every run for the same cabin type until `final_payment`. A lower price prints `PRICE DROP: …` and leads the report: tell the user to ask the line or agent for a reprice.
- **Validate** the top options by opening each sailing's link: confirm the cabin type, the party and the total, then record what you read with `findings add` (`"kind": "cruise"`).

## 3. Validate page by page

Scripts read one page of results through parsers that can drift. Before you present anything, check the top options by hand. `.docs/navigating-sites.md` has the how.

- **Open the top 3 options' links** (`tripbuilder browse "<url>" --controls`). Confirm the price, dates, party and the all-inclusive or fare details the report claims.
- **Price the same resort and dates on at least one other site.** For all-inclusive trips, `packages: true` already does it on Red Tag and WestJet Vacations: the report's "Vacation packages" section and each option's package lines. Open the cheapest package's page to confirm it, especially one that beats booking separately. Otherwise use an OTA (`.docs/trip-building.md` lists candidates).
- **Estimated package totals** assume kids cost the share the checked ones did. Treat them as a ranking, not a price.
- **Record each price you read** with `tripbuilder findings add`, then run `tripbuilder findings compare` to see the gaps.
- **Look at what the scripts skip:** page 2, filters they don't set, room types that actually fit the party.

If a check disagrees with the script, believe the page. Fix the job filters and re-run, or note the gap in the site reference and fix the parser.

## 4. Deliver

- **Publish the report** and share the link: `--publish` on `crawl`/`plan`, or `tripbuilder publish data/reports/<file>.html`. It prints `https://nahueltaibo.github.io/reports/r/<id>/#k=<key>`.
  - Give the user the **full link, including `#k=…`**. That fragment is the decryption key. GitHub never sees it.
  - Don't put the key anywhere else: commits, file names, PR text or other repos. Links are logged locally in `data/published.jsonl`.
  - If Pages is slow, the command says so. The link works once Pages deploys, usually under 2 minutes.
- If file sending works in this session, also send the HTML report.
- Flight links open the same search (airports, dates, travellers), not the exact itinerary. The user picks the listed airline and time. Resort links open the hotel's page with dates and party prefilled.
- **Options rank by cost per night**, because a shorter trip always costs less in total. The report's "Cheapest by trip length" table compares same-length trips on their totals. Never call a 7-night trip "cheaper" than a 9-night one on totals alone.
- In chat, summarise the top 3 options (destination, dates, nights, airline + stops, resort + rating, per night, total and per person), what you validated on other sites, and the trade-offs: basic fares, a farther departure airport, US connections, price level, a cheaper package.
- Say plainly that prices are a snapshot and must be confirmed on the booking site.

## Daily tracking

Offer this when the user wants to watch prices before booking.

- **Schedule:** add the job file to `jobs` in `jobs/schedule.json`. A Claude desktop routine runs the `trip-routine` skill nightly (a separate plugin: if it isn't installed, recommend `/plugin install trip-routine@taibo-ai` or `gh skill install nahueltaibo/ai trip-routine --scope user`, since without it nobody checks the scheduled crawls), and that skill runs `scripts/daily-crawl.ps1`, fixes what broke and publishes a routine report.
- **Cruise jobs** go in the same list. Each run also re-prices their watched and booked sailings and logs any `PRICE DROP`.
- **Booked stays** in a resort job get re-priced every run until `cancel_by`, along with the other qualifying resorts for those dates. A `REBOOK` line means one is 3%+ below what was paid.
- **Each run** crawls in a visible window with `--on-block stop`, re-prices the watchlist, publishes each job's report to one stable link (`--publish --stable`), and writes and publishes `<job>-history.html` to a second one (`--insights`). It logs to `data/logs/`.
- **What it stores:** `plan_options` (ranked options per run), `trip_observations` (one row per trip per day), `price_snapshots` (calendar and list prices per day) and `findings` (every price read). All of it lives in `.cache/tripbuilder.sqlite3`, so back that file up if the history matters. It only runs while the user is logged in, and catches up after sleep.
- **Stable links** live in `data/published-slots.json`, one per job name. To get a job's link without waiting for a run, use `tripbuilder publish <report.html> --slot <job-name>`.
- **Dry run:** `scripts/daily-crawl.ps1 -DryRun` re-ranks from the cache, with no browser and no publishing.
- **Renaming a job** starts a new trend and a new link. Keep `name` fixed while tracking.
- **Check it:** `tripbuilder health data/routine/<date>/crawl.json` shows each job's verdict and what failed.

## 5. Learn

Before you finish, spend a minute making the next run faster. Details and the reference format are in `.docs/navigating-sites.md` ("Keep the skill learning"). Commit these changes in the trip-builder repo.

- **New site browsed?** Create `.docs/sites/<slug>.md` from `_template.md` in the same folder, and add a row to `.docs/sites/README.md`.
- **Known site behaved differently?** Fix its reference: URL params, filters, selectors, pitfalls. Update the "Last verified" date.
- **Same manual steps twice?** Turn them into an extractor in `tripbuilder/extractors/`, or a script in `tripbuilder/sources/` with captured samples in `tests/`.
- **Learned something about trip building** (a coverage gap, a pricing trap)? Add it to `.docs/trip-building.md`.

## Etiquette and failure handling

- Automated browsing goes against most travel sites' terms. Keep it personal-scale: don't lower the delays, don't run several crawls at once, prefer cached re-runs.
- **The browser is visible** (one Chrome window per company, one tab per page), because headless gets soft-blocked. Jobs with packages open one more window per package site (Red Tag, WestJet). Tell the user before the first run.
- **Parallel only across companies.** Google Flights and Google Hotels share www.google.com, so they share one window and one pace. Never run two windows against the same company.
- **Bot checks go to the human.** On a bot check the CLI prints `ACTION NEEDED: …` and waits up to 5 minutes for the person at the screen to solve it in that window (`--on-block ask`, the default). When you see `ACTION NEEDED` in a command's output, or before you run anything on a site that's known to challenge, **tell the user right away** that a window needs them. Unattended runs use `--on-block stop`, still in a visible window (see [Daily tracking](#daily-tracking)).
- `BLOCKED` means nobody solved it in time, or no window could open. Tell the user and move on. Partial results are still reported. Note the block in the site reference.
- Zero results everywhere usually means the site changed its page. Run the tests (`.venv/Scripts/python -m pytest -q`, or `.venv/bin/pytest -q`), look at the live page with `tripbuilder browse`, then fix the parser and its reference.

## Troubleshooting a failed read

When a page doesn't give the script what it waited for, the browser saves it before closing the tab: `data/logs/snapshots/<run>/<nnn>-<what>/`.

- **`info.json`:** URL, title, the reason and any part of the snapshot that couldn't be read.
- **`screenshot.jpg`, `page.html`, `text.txt`:** what the page showed. Images are blocked during crawls, so screenshots have gaps.
- **`stream.txt`** (calendar graphs) or **`labels.txt`** (itineraries): the raw data the parser got.
- **What gets saved:** timeouts, error panels, bot checks, empty parses, missing offers and checkout totals. Up to 12 per kind and 100 per run.
- **Where it's set:** `--snapshot-dir` (`none` turns it off). The daily task keeps snapshots 14 days and logs 60, with a time on every log line.

Start from the reason in the log, then compare `stream.txt` or `text.txt` with what the parser expects in the site reference.
