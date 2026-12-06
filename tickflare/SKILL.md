---
name: tickflare
description: >-
  Tickflare, the dashboard. Builds and refreshes one page that shows the whole
  pack's work across the US, the ASX, NSE India, the UK and the EU: a "stocks to watch"
  shortlist with price lines, every opening-range breakout from the last
  session with the Time Machine's odds and what really happened, the
  60-version backtest tested twice, whether a breakout beat a plain buy, the
  last 4 days of market news, and 15 years of history for each index and
  watchlist stock. One command (refresh.py) runs the scanner, the Time
  Machine, the backtest, the headlines and the long view for all five
  markets and writes the data files; the page is a Claude artifact built from
  the Data artifact type, and can also be self-hosted as a private website
  (site/, Oracle Cloud Always Free). It can be refreshed every weekday by a scheduled
  task on the user's computer. Use when the user says "Tickflare", "dashboard",
  "show me the dashboard", "refresh the dashboard", "update the numbers",
  "what should I watch tomorrow", "stocks to watch", "shortlist", "did the
  strategy work", "market news", "15 years", "long-term history", or
  "schedule the dashboard", "host it", "my own website", "Oracle".
argument-hint: "[refresh | publish | schedule] [--markets us,asx,nse,uk,eu]"
---

# Tickflare

The dashboard is the pack on one page. It answers three questions for each
market, in this order: what is worth watching at the next open, how did the
last session's breakouts really go, and has the breakout rule held up at all.
It is research, not a signal service. It never places an order and never
tells anyone to buy.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/refresh.py"                         # all five markets, about 40 minutes
python3 "${CLAUDE_SKILL_DIR}/refresh.py" --markets nse           # one market
python3 "${CLAUDE_SKILL_DIR}/refresh.py" --skip-backtest         # keep the last backtest, about 8 minutes
python3 "${CLAUDE_SKILL_DIR}/refresh.py" --tm-limit 20 --bars 150   # lighter run
```

Run it after the markets close. It always replays each market's last
completed session, so 8:30 AM Sydney (after the US close) covers all five.

## What it reads and writes

| file | what |
| --- | --- |
| `trader-scanner/scan.py` | universe, daily setups, and the opening-range scan replayed at one hour after the open (US 10:30, ASX 11:00, NSE 10:15, UK 9:00, EU 10:00, local time) |
| `trader-timemachine/timemachine.py` | 10,000 replays (seed 19) of each breakout, up to `--tm-limit` per market |
| Yahoo chart and spark API | 60 days of 5-minute bars for the `--bars` most traded stocks per market, 3 months of daily closes for the shortlist; free and unofficial |
| Yahoo headline RSS | the last 4 days of headlines for each market's index (S&P 500, S&P/ASX 200, Nifty 50, FTSE 100, Euro Stoxx 50) and each watchlist stock, tagged with trader-news's topic rules (`headlines.py`) |
| Yahoo chart API, `range=15y` | 15 years of adjusted daily closes per index and watchlist stock (`history.py`) |
| `trader/tickflare/*.json` | the seven data files the page reads: `setups`, `markets`, `backtest`, `drift`, `shortlist`, `news`, `history`, each `{rows, meta}` |
| `trader/tickflare/refresh.json` | when it ran, which markets refreshed and which failed |
| `trader/tickflare/work/` | scratch: scans, replays and bars; safe to delete |

The helpers each run on their own too: `batch_tm.py` (Time Machine on a scan's
breakouts), `fetch_bars.py`, `backtest.py` (the 60 versions: 2 stops x 5
targets x 3 entry deadlines x all stocks or past winners), `drift_check.py`,
`build_data.py`, `shortlist.py`, `headlines.py <shortlist.json> <news.json> [hours]`
and `history.py <shortlist.json> <history.json> [years]`. A failure in the
headlines or the history is reported in `refresh.json` and the rest still builds.

## The page

`page/index.html` is the dashboard's page and `page/datasets.json` names its
seven data sources. The page runs inside a Claude artifact made from the
**Data** artifact type, which draws charts from datasets and shows where every
number came from.

**Publish it the first time:**

1. Run `refresh.py`.
2. Create the artifact from the **Data** artifact type (the artifact tools'
   `guide` with intent "other" names it), titled "Tickflare".
3. Upload each of the seven JSON files with `upload_asset`, one file per
   call, from a folder the session can read (the repo's `trader/tickflare/`).
   Each upload returns a `/_blob/<id>` URL.
4. In one `db_write`, write:
   `dash/meta` = `{"title": "Tickflare", "lang": "en"}`;
   one `datasets/<id>` per entry in `page/datasets.json` =
   `{title, description, source: {kind: "file", url: "/_blob/<id>", name: <file>, format: "json"},
   updated: {at: <ISO time>, by: "Claude"}, fixed: true}`;
   and `files/index.html` = `{"text": <contents of page/index.html>}`.
5. Read `data/users/me/check` and `runs` to see that the page passed.

**Refresh it:** run `refresh.py`, upload the seven files again, then merge
into each `datasets/<id>` the new `source.url` and `updated.at` (`db_get`
first and pass its `version` as `ifVersion`). Delete the old asset ids
afterwards with `delete_asset`. The page does not change.

**Change the page:** edit `page/index.html` here first, then apply the same
edit to the live `files/index.html` (`db_str_replace` for a small change, a
`db_write` set of `{"text": ...}` for a rewrite). The repo copy and the live
page stay the same.

**On a schedule:** run it as a scheduled task on the user's own computer
(Claude desktop app, "Tickflare daily refresh", 8:30 AM Sydney Tuesday to
Saturday). A cloud scheduled task cannot do it: the cloud environment's
network blocks nasdaqtrader.com, asx.com.au, nseindia.com, wikipedia.org and Yahoo unless
the user adds them to its allowed hosts. A desktop task runs only while the
app is open and the computer is awake; a missed run starts at the next launch.

**On a phone or as an app:** the artifact is the app. It opens in the Claude
mobile app and in any browser where the user is signed in to Claude, and it
can be installed from Claude as a desktop app. It stays private to the owner
until they share it.

**As a private website of your own:** `site/` turns the same page into a
standalone site. `site/build_site.py <data_dir> <out_dir>` wraps `page/index.html`
with `dash.js`, a small stand-in for the artifact runtime, and copies the seven
data files. `site/setup_server.sh <domain>` sets up an Ubuntu server:
- nginx behind a login; the site answers 401 until the owner sets a password;
- ports 80 and 443 open, plus 2 GB of swap;
- a weekday 22:30 UTC refresh cron that runs refresh.py, then build_site.py.

`site/SERVER.md` has every step for Oracle Cloud's Always Free tier ($0): the VM, the public IP, the
network rules, a free DuckDNS name, the password and Let's Encrypt HTTPS. The
owner types the password and the certbot email themselves; never script them,
and never ask for them in chat. The private SSH key never leaves the owner's PC.
Without a domain yet, the owner opens it through an SSH tunnel
(`ssh -i ~/.ssh/tickflare_oracle -N -L 8080:localhost:80 ubuntu@<ip>`, then
http://localhost:8080): nginx lets requests from the server itself in without the password.

## Steps

1. Ask which markets, unless the user said. Run `refresh.py` in the
   background: it takes minutes and prints each step.
2. Read `trader/tickflare/refresh.json`. Say which markets failed and why.
3. Publish or refresh the artifact as above, then give the user the link.
4. Tell the user, in plain words: the shortlist's top names per market, how
   many breakouts hit the target, and whether each market's rule held up.
   Say once that the shortlist is a list of charts to watch, not stocks to buy.

## How to read it

- **The look** is a private bank's evening research note: an ink ground,
  ivory type, one gold accent, hairline rules, Cormorant Garamond for names
  and figures, Inter for text, and market clocks with each market's trading
  hours that say whether it is open by the clock (weekday hours; exchange
  holidays are not known, so a holiday still shows OPEN). The theme is the
  second `<style>` block in `page/index.html`; restyle there.

- **Stocks to watch** ranks the daily scan's momentum setups by a fixed score
  out of 8 (in `shortlist.py`). In a market whose rule failed the test, each
  card says so in place of a plan.
- **Breakouts** are scored with the plan the reel uses: stop at the range
  middle, target 1R. The result is what the next bars did.
- **60 versions** are picked on the older data and judged on the newest 20
  sessions. A version that wins on both, many times over, is the only kind of
  evidence here. One session of breakouts proves nothing.
- **Breakout vs plain buy** says how much of a win was just the market rising.
- **Costs** in the backtest, a round trip: US 0.05%, ASX, NSE and EU 0.1%,
  UK 0.6%. Every UK share purchase pays 0.5% stamp duty even when sold the
  same day, which is hard for any day-trading rule to beat.
- **News** is what the publishers wrote, newest first. A headline is a reason
  to look, never a reason to trade.
- **15 years** shows each index's yearly growth, its worst fall, each
  calendar year's return, and the "20-day high edge": after each fresh
  20-day closing high, the next 20 sessions' average return minus any day's.
  Near zero or below means the setup added nothing in that history.

## Rules

- Every number on the page comes from the files `refresh.py` wrote. Never type
  numbers into the page.
- Never call the shortlist a buy list, never round a failed test up, and never
  hide a market that failed.
- Never tune the rule until it passes. Trying more versions and keeping the
  one that won is how a lucky fit is made. A new version is fair only if it
  is fixed first, then judged on data it never saw, and every version tried
  is counted on the page.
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
