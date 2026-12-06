"""Tickflare's daily news: Yahoo Finance headlines for each market and each stock on the watchlist.

usage: python headlines.py <shortlist.json> <out.json> [hours=96] [per_symbol=4]

Reads the watchlist rows (market, symbol) that shortlist.py wrote, fetches the Yahoo Finance
headline RSS for each market's index (S&P 500, S&P/ASX 200, Nifty 50, FTSE 100, Euro Stoxx 50) and each watchlist stock,
keeps stories from the last <hours>, drops repeats and tags each one (earnings, analyst, deal...)
with trader-news's keyword rules. Writes {rows, meta}; one row per story.
Headlines are what the publishers wrote: research input, not advice.
"""
import datetime as _dt
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "trader-news"))
from news import KEYWORDS, NewsError, parse_rss  # noqa: E402  (trader-news, standard library only)

RSS = "https://feeds.finance.yahoo.com/rss/2.0/headline?s=%s&region=%s&lang=en-US"
INDEX = {"US": ("^GSPC", "S&P 500", "US"), "ASX": ("^AXJO", "S&P/ASX 200", "AU"),
         "NSE India": ("^NSEI", "Nifty 50", "IN"),
         "UK": ("^FTSE", "FTSE 100", "GB"), "EU": ("^STOXX50E", "Euro Stoxx 50", "DE")}
SUFFIX = {"US": "", "ASX": ".AX", "NSE India": ".NS", "UK": ".L", "EU": ""}


def ysym(market, symbol):
    return symbol.replace(".", "-") if market == "US" else symbol + SUFFIX[market]


def fetch(sym, region):
    url = RSS % (urllib.parse.quote(sym, safe=".-^="), region)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=30).read()


def main(argv):
    src, out = argv[1], argv[2]
    hours = float(argv[3]) if len(argv) > 3 else 96  # 4 days: a Monday-morning run still shows Friday's news
    per = int(argv[4]) if len(argv) > 4 else 4
    watch = json.load(open(src, encoding="utf-8"))["rows"]
    now = _dt.datetime.now(_dt.timezone.utc)
    since = now - _dt.timedelta(hours=hours)
    targets = []  # (market, symbol shown, yahoo symbol, region, is_index)
    for mk, (sym, name, region) in INDEX.items():
        if any(r["market"] == mk for r in watch):
            targets.append((mk, name, sym, region, True))
    for r in watch:
        targets.append((r["market"], r["symbol"], ysym(r["market"], r["symbol"]), INDEX[r["market"]][2], False))
    rows, seen, failed = [], set(), []
    for mk, shown, sym, region, is_index in targets:
        try:
            items = parse_rss(fetch(sym, region), sym)
        except (NewsError, OSError, ValueError) as exc:
            failed.append("%s: %s" % (sym, exc))
            continue
        kept = 0
        for it in sorted(items, key=lambda i: i["time"] or since, reverse=True):
            if not it["title"] or not it["time"] or it["time"] < since:
                continue
            key = re.sub(r"\W+", " ", it["title"].lower()).strip()
            if key in seen:
                continue
            seen.add(key)
            hay = "%s %s" % (it["title"], it.get("summary") or "")
            rows.append({
                "market": mk, "symbol": shown, "scope": "market" if is_index else "stock",
                "title": it["title"].strip(), "link": it["link"],
                "published": it["time"].strftime("%Y-%m-%dT%H:%M:%SZ"),
                "tags": ", ".join(label for label, rx in KEYWORDS if re.search(rx, hay, re.I)),
            })
            kept += 1
            if kept >= (per * 2 if is_index else per):
                break
        time.sleep(0.25)
    rows.sort(key=lambda r: r["published"], reverse=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump({"rows": rows, "meta": [
            {"label": "Source", "value": "Yahoo Finance headline RSS, last %g hours, fetched %s"
             % (hours, now.strftime("%Y-%m-%d %H:%M UTC"))},
            {"label": "Not fetched", "value": "; ".join(failed) or "none"}]}, fh, indent=0)
    print("Wrote %d headlines to %s (%d feeds failed)" % (len(rows), out, len(failed)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
