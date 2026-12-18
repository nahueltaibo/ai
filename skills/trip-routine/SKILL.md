---
name: trip-routine
description: Nightly unattended run of the trip builder. Crawls every scheduled trip, checks run health, fixes broken sources on the fly, validates the top options, explores one new travel source, tracks price history, and publishes a routine report that lists what needs the user. Use when a routine or the user says to run the trip routine, the nightly trip check, or the scheduled trip searches.
---

# Trip routine

See it in action: https://taibo.ca/ai/trip-routine

You run every night with nobody watching. Never ask questions. When something's ambiguous, pick the safest option and write it under "notes" in the routine JSON.

You drive the `plan-trip` skill: its scripts, site references and troubleshooting steps all apply. This file adds the unattended loop on top.

## Needs plan-trip

The crawl scripts, site references and the fix-a-failed-read steps are all in `plan-trip`, so this routine can't diagnose or validate anything without it. If `plan-trip` isn't among your skills, don't ask (nobody is watching). Load it from a fresh copy instead: `git clone --depth 1 https://github.com/nahueltaibo/ai ~/.cache/taibo-ai 2>/dev/null || git -C ~/.cache/taibo-ai pull -q`, then read `~/.cache/taibo-ai/skills/plan-trip/SKILL.md`. Add an open item asking the user to install it, with why and how:

- Claude Code: `/plugin marketplace add nahueltaibo/ai`, then `/plugin install plan-trip@taibo-ai`
- Copilot CLI: `copilot plugin install plan-trip@taibo-ai`
- Other agents: `gh skill install nahueltaibo/ai plan-trip --scope user`
- More: https://taibo.ca/ai/plan-trip

If the clone fails too, publish a report that says the run couldn't start and why.

Work from the trip-builder repo root, found as plan-trip's "Where things live" says (`git config --global trip-builder.repo`). Every path below is relative to it.

| File | What it holds |
| --- | --- |
| `jobs/schedule.json` | Which jobs run (`jobs`), the exploration budget (`explore_minutes`) and fix attempts per issue (`fix_attempts`) |
| `.docs/routine/learnings.md` | What past runs learned: recurring failures, fixes that held, sources tried. Your memory between runs |
| `.docs/routine/open-items.md` | Things waiting on the user. They edit it too |
| `data/routine/<date>/` | Tonight's crawl summaries, `routine.json` and the rendered report (not committed) |

```mermaid
flowchart TD
    A[Read schedule, learnings,<br/>open items] --> B[Start crawl in background]
    B --> X[Explore one new source<br/>while it runs]
    B --> H[Read run health]
    H --> F{Issue you can fix?}
    F -- yes --> P[Fix, test, commit,<br/>re-run that job]
    P --> H
    F -- needs the user --> N[Add to open items]
    H -- all handled --> V[Validate top options]
    X --> R
    N --> R
    V --> R[Write routine.json,<br/>publish report]
    R --> L[Update learnings, commit]
```

## Hard rules

- **One browser session per company.** Google Flights and Google Hotels count as one company. Never browse a site the crawl is using while it runs.
- Retry the blocked site at most once, after the rest of the run.
- **Never change a job's trip.** Destinations, dates, party and filters are the user's intent. Propose changes in open items instead. You may fix technical fields that are plainly broken.
- **Commit only on `main`, only with tests passing, one fix per commit.** Never push, force anything, or commit `data/`, `.cache/` or any report link: the `#k=` part is a decryption key.
- **Deterministic first.** Anything you did by hand twice becomes a script, an extractor or a test. Never leave a fix that lives only in this run's reasoning.
- **Time budget: 3 hours for the whole run.** Past that, stop fixing, publish what you have, and list the rest in open items.

## 1. Start of run

- Read `jobs/schedule.json`, `.docs/routine/learnings.md` and `.docs/routine/open-items.md`.
- **Act on every `answered` item now.** Do what its Answer chose, within the hard rules, then move it to "Decided" as one line: date, id, title, the decision and what you did (commit hashes included). An answer that doesn't match an option is a decision too: follow it if it's safe, otherwise ask again with a clearer question.
- Make `data/routine/<today>/` and start an empty `routine.json` there (format below).
- Run the tests once: `.venv/Scripts/python -m pytest -q`. If they fail before you've changed anything, note it, don't fix code yet, and crawl anyway.

## 2. Crawl

Start it in the background. It runs every scheduled job, publishes each report and history page to its stable link, and writes the run summary:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/daily-crawl.ps1
```

It prints the paths of its log and its summary, `data/routine/<today>/crawl.json`. A resort job takes about 30 minutes. Each job's sources already run in parallel, one browser per company: Google, the package sites, and the cruise lines.

**While it runs**, do step 5 (explore) against a company none of tonight's jobs use.

**Price alerts:** each `REBOOK:` (booked stay) or `PRICE DROP:` (booked sailing) line in the log goes first in `needs_you` with severity `fail`. It also becomes an open item whose When holds the cancellation or final-payment deadline. These are money the user loses by waiting.

## 3. Read health and fix

```bash
.venv/Scripts/tripbuilder.exe health data/routine/<today>/crawl.json
```

Each job gets `ok`, `degraded` or `failed` plus its issues. `NEEDS YOU` issues (bot checks) go straight to open items. For everything else:

- **Diagnose** from the snapshot (`info.json`, `text.txt`, `stream.txt`) against the site reference. plan-trip's "Troubleshooting a failed read" section has the how. Check the learnings first: it may be a known pattern.
- **Look at the live page** with `tripbuilder browse` if the snapshot isn't enough. The crawl must be finished, so you don't share a company with it.
- **Fix the parser or source**, and add the snapshot's page as a captured sample in `tests/` so the test fails without your fix.
- **Test, commit, re-run only that job** with its own summary: `tripbuilder.exe --on-block stop --snapshot-dir data/logs/snapshots crawl jobs/<job>.json --publish --stable --insights --summary data/routine/<today>/rerun-<n>.json`. The cache makes the parts that worked cost nothing.
- **Stop after `fix_attempts` tries** per issue. Revert any uncommitted change that didn't help, and put the issue in open items with what you tried.
- **Market move or a break?** One run with far fewer options and no failed reads may just be sold-out dates. Say so in notes rather than "fixing" it.

## 4. Validate

For each job that came out `ok` or `degraded`, open its top 3 options and any 5%+ mover on their sites, as in plan-trip step 3. Record each price with `tripbuilder findings add`. A check that disagrees with the script is an issue: go back to step 3.

## 5. Explore one new source

Spend up to `explore_minutes` on one source no job uses yet. Pick from the coverage gaps in `.docs/trip-building.md` and the sources the learnings haven't tried. Flight, lodging, package, cruise, car rental, bus and train sites, and deal feeds all count.

- Browse it page by page (`.docs/navigating-sites.md`) for a route or stay one of tonight's jobs covers, so the prices can be compared.
- Write its site reference in `.docs/sites/` from `_template.md` and add a row to `.docs/sites/README.md`, even if the site turns out useless. A recorded dead end saves the next run's time.
- **Worth adding?** It's worth it when it reaches prices or inventory the current sources miss, or beats them on a real trip. Then write `tripbuilder/sources/<site>.py` with tests from captured pages, and commit it. Wiring a new source into the jobs or the planner changes what users get, so propose it in open items instead.
- If it blocks bots or needs a login, note that and move on.

## 6. Report

Write `data/routine/<today>/routine.json`:

```json
{
  "date": "2026-11-03",
  "headline": "2 trips crawled, both healthy. Punta Cana down 6% per night.",
  "crawl_summaries": ["data/routine/2026-11-03/crawl.json", "data/routine/2026-11-03/rerun-1.json"],
  "trips": [{"name": "caribbean-family-q1-2027-7-8", "headline": "Best: PUJ Mar 6-15, 312/night, lowest seen", "validated": "Top 3 confirmed on Google; Red Tag 4% higher"}],
  "fixes": [{"what": "Google Hotels: read the new price label", "why": "0 stay totals parsed", "commit": "abc1234", "verified": "re-run priced 6/6 resorts"}],
  "new_sources": [{"site": "expedia.ca", "status": "reference written, not worth a script", "notes": "Same inventory as Google; prices 3-5% higher"}],
  "needs_you": [{"title": "Red Tag bot check", "why": "Packages skipped for all destinations", "suggestion": "Open redtag.ca once in the crawl's browser profile", "severity": "fail"}],
  "learnings": ["Google calendar graphs time out more after 6:30; 4 tabs still fine"],
  "notes": ["Skipped validation of the cruise job: Carnival blocked"]
}
```

`crawl_summaries` lists the first crawl, then the re-runs. A later file replaces a job's earlier status. `needs_you` copies tonight's new and still-open items from open items. Then render and publish:

```bash
.venv/Scripts/tripbuilder.exe routine-report data/routine/<today>/routine.json --publish
```

It prints the routine's stable link. Your final message is the headline, the needs-you count and that link.

## 7. End of run

- **Learnings:** add a dated line to `.docs/routine/learnings.md` for anything a future run should know. Site behaviour goes in that site's reference instead. Merge repeats and drop lines that are no longer true, so the file stays under 60 lines.
- **Open items:** add each new one under "Open" in the format at the top of `.docs/routine/open-items.md`, with the next unused `OI-<n>` id. Fill What, Why, When and How whenever they apply. Give a Question with 2–4 Options when the user can decide by choosing one, since the next interactive session asks it with AskUserQuestion. Use `blocked` and no question when the user has to do something by hand. Update the fields of items that are still open instead of adding duplicates.
- **Commit** the `.docs/` files you changed: `Routine <date>: update learnings and open items`. Never commit the `data/` files.
