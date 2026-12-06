"""Tickflare's long view: up to 15 years of daily closes for each market's index and each watchlist stock.

usage: python history.py <shortlist.json> <out.json> [years=15]

For every symbol (Yahoo chart JSON, adjusted closes, range=<years>y, interval=1d) it works out:
  years of data, yearly growth (CAGR), the worst fall from a high (max drawdown), how far the last
  close is below the 15-year high, how many calendar years ended up, and the return of each year.
And it tests the scanner's main setup over the whole history: on every day the close made a new
20-day closing high, what did the next 20 sessions return, against the average 20-session return
of any day. A setup that does no better than any day has no edge in that stock's history.
Writes {rows, meta}; one row per symbol. Past returns do not predict future ones.
"""
import datetime as _dt
import json
import sys
import time
import urllib.parse
import urllib.request

CHART = "https://query1.finance.yahoo.com/v8/finance/chart/%s?range=%dy&interval=1d&events=div,split"
INDEX = {"US": ("^GSPC", "S&P 500"), "ASX": ("^AXJO", "S&P/ASX 200"), "NSE India": ("^NSEI", "Nifty 50"),
         "UK": ("^FTSE", "FTSE 100"), "EU": ("^STOXX50E", "Euro Stoxx 50")}
SUFFIX = {"US": "", "ASX": ".AX", "NSE India": ".NS", "UK": ".L", "EU": ""}
HOLD = 20


def ysym(market, symbol):
    return symbol.replace(".", "-") if market == "US" else symbol + SUFFIX[market]


def closes(sym, years):
    url = CHART % (urllib.parse.quote(sym, safe=".-^="), years)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    res = json.load(urllib.request.urlopen(req, timeout=60))["chart"]["result"][0]
    ind = res["indicators"]
    adj = (ind.get("adjclose") or [{}])[0].get("adjclose") or ind["quote"][0]["close"]
    off = (res.get("meta") or {}).get("gmtoffset") or 0
    out = []
    for t, c in zip(res.get("timestamp") or [], adj):
        if c:
            out.append((_dt.datetime.fromtimestamp(t + off, _dt.timezone.utc).date(), float(c)))
    return out


def stats(series):
    days = [d for d, _ in series]
    px = [c for _, c in series]
    span = (days[-1] - days[0]).days / 365.25
    peak, mdd = px[0], 0.0
    for c in px:
        peak = max(peak, c)
        mdd = min(mdd, c / peak - 1)
    year_end = {}
    for d, c in series:
        year_end[d.year] = c
    years = sorted(year_end)
    yearly = []
    for y in years[1:]:
        yearly.append((y, year_end[y] / year_end[y - 1] - 1 if y - 1 in year_end else None))
    full = [(y, r) for y, r in yearly if r is not None and y < days[-1].year]
    fwd_all, fwd_bo = [], []
    for i in range(21, len(px) - HOLD):
        r = px[i + HOLD] / px[i] - 1
        fwd_all.append(r)
        if px[i] > max(px[i - 20:i]) and not px[i - 1] > max(px[i - 21:i - 1]):  # a fresh 20-day closing high
            fwd_bo.append(r)
    avg = lambda xs: sum(xs) / len(xs) if xs else None  # noqa: E731
    pct = lambda x: None if x is None else round(x * 100, 2)  # noqa: E731
    return {
        "first": days[0].isoformat(), "last": days[-1].isoformat(), "years": round(span, 1),
        "cagr": pct((px[-1] / px[0]) ** (1 / span) - 1 if span > 0.5 else None),
        "max_dd": pct(mdd), "from_high": pct(px[-1] / max(px) - 1),
        "up_years": sum(1 for _, r in full if r > 0), "full_years": len(full),
        "best_year": max(full, key=lambda x: x[1])[0] if full else None,
        "best_ret": pct(max((r for _, r in full), default=None)),
        "worst_year": min(full, key=lambda x: x[1])[0] if full else None,
        "worst_ret": pct(min((r for _, r in full), default=None)),
        "yearly": ",".join("%d:%.1f" % (y, r * 100) for y, r in yearly if r is not None),
        "bo_n": len(fwd_bo), "bo_avg20": pct(avg(fwd_bo)),
        "bo_win20": pct(sum(1 for r in fwd_bo if r > 0) / len(fwd_bo) if fwd_bo else None),
        "all_avg20": pct(avg(fwd_all)),
        "bo_edge20": pct(avg(fwd_bo) - avg(fwd_all) if fwd_bo and fwd_all else None),
    }


def main(argv):
    src, out = argv[1], argv[2]
    years = int(argv[3]) if len(argv) > 3 else 15
    watch = json.load(open(src, encoding="utf-8"))["rows"]
    targets = [(mk, name, sym, "market") for mk, (sym, name) in INDEX.items() if any(r["market"] == mk for r in watch)]
    targets += [(r["market"], r["symbol"], ysym(r["market"], r["symbol"]), "stock") for r in watch]
    rows, failed = [], []
    for mk, shown, sym, scope in targets:
        try:
            series = closes(sym, years)
            if len(series) < 260:
                raise ValueError("only %d days of history" % len(series))
            row = {"market": mk, "symbol": shown, "scope": scope}
            row.update(stats(series))
            rows.append(row)
        except (OSError, ValueError, KeyError, IndexError, TypeError, ZeroDivisionError) as exc:
            failed.append("%s: %s" % (sym, exc))
        time.sleep(0.3)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump({"rows": rows, "meta": [
            {"label": "Source", "value": "Yahoo Finance chart JSON, adjusted daily closes, up to %d years" % years},
            {"label": "Setup test", "value": "Fresh 20-day closing high; return over the next %d sessions vs any day" % HOLD},
            {"label": "Not fetched", "value": "; ".join(failed) or "none"}]}, fh, indent=0)
    print("Wrote %d histories to %s (%d failed)" % (len(rows), out, len(failed)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
