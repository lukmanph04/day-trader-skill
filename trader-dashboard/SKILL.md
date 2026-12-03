---
name: trader-dashboard
description: >-
  Day Trader Dashboard. Builds and refreshes one page that shows the whole
  pack's work across the US, the ASX and NSE India: a "stocks to watch"
  shortlist with price lines, every opening-range breakout from the last
  session with the Time Machine's odds and what really happened, the
  60-version backtest tested twice, and whether a breakout beat a plain buy.
  One command (refresh.py) runs the scanner, the Time Machine and the backtest
  for all three markets and writes the data files; the page is a Claude
  artifact built from the Data artifact type. It can be refreshed on a
  schedule by a cloud scheduled task. Use when the user says "dashboard",
  "show me the dashboard", "refresh the dashboard", "update the numbers",
  "what should I watch tomorrow", "stocks to watch", "shortlist", "did the
  strategy work", or "schedule the dashboard".
argument-hint: "[refresh | publish | schedule] [--markets us,asx,nse]"
---

# trader-dashboard

The dashboard is the pack on one page. It answers three questions for each
market, in this order: what is worth watching at the next open, how did the
last session's breakouts really go, and has the breakout rule held up at all.
It is research, not a signal service. It never places an order and never
tells anyone to buy.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/refresh.py"                         # all three markets, about 25 minutes
python3 "${CLAUDE_SKILL_DIR}/refresh.py" --markets nse           # one market
python3 "${CLAUDE_SKILL_DIR}/refresh.py" --skip-backtest         # keep the last backtest, about 8 minutes
python3 "${CLAUDE_SKILL_DIR}/refresh.py" --tm-limit 20 --bars 150   # lighter run
```

Run it after the markets close. It always replays each market's last
completed session, so 8:30 AM Sydney (after the US close) covers all three.

## What it reads and writes

| file | what |
| --- | --- |
| `trader-scanner/scan.py` | universe, daily setups, and the opening-range scan replayed at one hour after the open (US 10:30, ASX 11:00, NSE 10:15, local time) |
| `trader-timemachine/timemachine.py` | 10,000 replays (seed 19) of each breakout, up to `--tm-limit` per market |
| Yahoo chart and spark API | 60 days of 5-minute bars for the `--bars` most traded stocks per market, 3 months of daily closes for the shortlist; free and unofficial |
| `trader/dashboard/*.json` | the five data files the page reads: `setups`, `markets`, `backtest`, `drift`, `shortlist`, each `{rows, meta}` with the code that made it in `meta` |
| `trader/dashboard/refresh.json` | when it ran, which markets refreshed and which failed |
| `trader/dashboard/work/` | scratch: scans, replays and bars; safe to delete |

The helpers each run on their own too: `batch_tm.py` (Time Machine on a scan's
breakouts), `fetch_bars.py`, `backtest.py` (the 60 versions: 2 stops x 5
targets x 3 entry deadlines x all stocks or past winners), `drift_check.py`,
`build_data.py` and `shortlist.py`.

## The page

`page/index.html` is the dashboard's page and `page/datasets.json` names its
five data sources. The page runs inside a Claude artifact made from the
**Data** artifact type, which draws charts from datasets and shows where every
number came from.

**Publish it the first time:**

1. Run `refresh.py`.
2. Create the artifact: the Artifact tool's quickstart with intent "other"
   names the Data type; publish with its `type_url`, a title
   ("Day Trader Dashboard") and `auto_open: "after_first_write"`.
3. Upload each of the five JSON files to the artifact as an asset
   (`asset: true`). Each upload returns a `/_blob/<id>` URL.
4. In one `ArtifactData` batch, write:
   `dash/meta` = `{"title": "Day Trader Dashboard", "lang": "en"}`;
   one `datasets/<id>` per entry in `page/datasets.json` =
   `{title, description, source: {kind: "file", url: "/_blob/<id>", name: <file>, format: "json"},
   updated: {at: <ISO time>, by: "Claude"}, fixed: true}`;
   and `files/index.html` = `{"text": <contents of page/index.html>}`.
5. Read `data/users/me/check` and `runs` to see that the page passed.

**Refresh it:** run `refresh.py`, upload the five files again, then `update`
each `datasets/<id>` with the new `source.url` and `updated.at` (read each
document first and pass its `version`). Delete the old asset ids afterwards.
The page does not change.

**On a schedule:** a cloud scheduled task (`/schedule`) can do the refresh
every weekday. The cloud agent starts from this repo on GitHub, so commit and
push first. Its prompt names the artifact URL and these steps.

## Steps

1. Ask which markets, unless the user said. Run `refresh.py` in the
   background: it takes minutes and prints each step.
2. Read `trader/dashboard/refresh.json`. Say which markets failed and why.
3. Publish or refresh the artifact as above, then give the user the link.
4. Tell the user, in plain words: the shortlist's top names per market, how
   many breakouts hit the target, and whether each market's rule held up.
   Say once that the shortlist is a list of charts to watch, not stocks to buy.

## How to read it

- **Stocks to watch** ranks the daily scan's momentum setups by a fixed score
  out of 8 (in `shortlist.py`). In a market whose rule failed the test, each
  card says so in place of a plan.
- **Breakouts** are scored with the plan the reel uses: stop at the range
  middle, target 1R. The result is what the next bars did.
- **60 versions** are picked on the older data and judged on the newest 20
  sessions. A version that wins on both, many times over, is the only kind of
  evidence here. One session of breakouts proves nothing.
- **Breakout vs plain buy** says how much of a win was just the market rising.

## Rules

- Every number on the page comes from the files `refresh.py` wrote. Never type
  numbers into the page.
- Never call the shortlist a buy list, never round a failed test up, and never
  hide a market that failed.
- Free Yahoo data is unofficial, delayed and can be wrong. The ASX and NSE
  have no full holiday list here: a closed day shows no breakouts.

## What it never does

It never places an order, never sizes a position, and never shares the
artifact. Publishing makes a private artifact; sharing is the user's choice.

## Safety

- Education and tooling, not financial advice. A strong chart or a passed test is not a recommendation.
- Paper trading by default (`"paper": true`). Going live is the user's own decision, in their own config.
- Nothing in this pack places an order except trader-broker, and only when all three hold: trader-risk
  passed that exact order today, the user typed an explicit yes for that one order in the chat, and the
  user clicked Allow once on Claude's own card because the order tool is set to "Needs approval"
  (Customize > Connectors > tool permissions). Never set an order tool to "Always allow".
- No options, margin, short selling or leverage unless the config allows it and the user confirms.
