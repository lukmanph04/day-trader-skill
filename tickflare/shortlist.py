"""Rank the daily scanner's setups into a short watchlist per market, with 3-month price lines.

usage: python shortlist.py <work_dir> <out.json> [markets=us,asx,nse,uk,eu] [per_market=6]
Reads <work>/<market>/daily.json (trader-scanner daily) and <work>/trader/universe*.txt for names.
Score (higher is better), all from the daily closes:
  +2 20-day closing-high breakout, +2 bull flag, +1 reclaimed the 20-day average
  +1 close above the 50-day average, +1 20-day average above the 50-day average
  +1 RSI between 55 and 68 (strong, not stretched)
  -1 up more than 12 % in the last 5 sessions (extended), -1 RSI over 72
Only momentum setups with RSI 50 to 75 qualify. Ties go to the bigger daily turnover.
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

run, out = sys.argv[1], sys.argv[2]
wanted = (sys.argv[3] if len(sys.argv) > 3 else "us,asx,nse,uk,eu").split(",")
per = int(sys.argv[4]) if len(sys.argv) > 4 else 6
CODE = open(__file__, encoding="utf-8").read()
MK = {"us": ("US", "", "$", "trader/universe.txt", "us/daily.json"),
      "asx": ("ASX", ".AX", "A$", "trader/universe-asx.txt", "asx/daily.json"),
      "nse": ("NSE India", ".NS", "Rs ", "trader/universe-nse.txt", "nse/daily.json"),
      "uk": ("UK", ".L", "GBp ", "trader/universe-uk.txt", "uk/daily.json"),
      "eu": ("EU", "", "EUR ", "trader/universe-eu.txt", "eu/daily.json")}
LABEL = {"breakout_20d": "20-day high", "bull_flag": "Bull flag", "reclaim_ma20": "Back above 20-day avg"}
MOMENTUM = set(LABEL)


def names(path):
    d = {}
    for line in open(os.path.join(run, path), encoding="utf-8"):
        if "|" in line and not line.startswith("#"):
            s, n = line.rstrip("\n").split("|", 1)
            n = re.split(r" - | Class [A-Z]\b| Common Stock| Ordinary Shares| American Depositary| \(New\)", n)[0]
            d[s.strip()] = re.sub(r",? (Inc\.?|Corp\.?|Corporation|Ltd\.?|Limited|Plc|N\.V\.|S\.A\.)$", "", re.sub(r" \(New\)$", "", n.strip()))
    return d


def spark(symbols):
    res = {}
    for i in range(0, len(symbols), 20):
        chunk = symbols[i:i + 20]
        url = ("https://query1.finance.yahoo.com/v7/finance/spark?symbols=%s&range=3mo&interval=1d"
               % ",".join(urllib.parse.quote(s, safe=".-^=") for s in chunk))
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        for r in json.load(urllib.request.urlopen(req, timeout=30))["spark"]["result"]:
            resp = (r.get("response") or [{}])[0]
            closes = [c for c in (resp.get("indicators", {}).get("quote", [{}])[0].get("close") or []) if c]
            res[r["symbol"]] = closes
        time.sleep(0.3)
    return res


def avg(xs):
    return sum(xs) / len(xs)


rows = []
for key, (label, suffix, cur, uni, wl_path) in MK.items():
    if key not in wanted or not os.path.exists(os.path.join(run, wl_path)):
        continue
    wl = json.load(open(os.path.join(run, wl_path), encoding="utf-8"))
    nm = names(uni)
    last = wl["as_of"][:10]
    cands = [h for h in wl["hits"] if MOMENTUM & set(h["setups"]) and 50 <= (h.get("rsi") or 0) <= 75
             and h.get("close_date") == last]  # skip stocks that did not trade on the last session
    px = spark([h["symbol"].replace(".", "-") + suffix if key == "us" else h["symbol"] + suffix for h in cands])
    scored = []
    for h in cands:
        ysym = h["symbol"].replace(".", "-") if key == "us" else h["symbol"] + suffix
        c = px.get(ysym) or []
        # the scan's close is the last full session; drop a newer, still-forming bar
        if c and abs(c[-1] - h["price"]) / h["price"] > 0.0005 and len(c) > 1 and abs(c[-2] - h["price"]) / h["price"] < 0.0005:
            c = c[:-1]
        if len(c) < 50:
            continue
        ma20, ma50 = avg(c[-20:]), avg(c[-50:])
        r5, r20 = c[-1] / c[-6] - 1, c[-1] / c[-21] - 1
        rsi = h["rsi"]
        s = sum({"breakout_20d": 2, "bull_flag": 2, "reclaim_ma20": 1}.get(t, 0) for t in h["setups"])
        s += (c[-1] > ma50) + (ma20 > ma50) + (55 <= rsi <= 68) - (r5 > 0.12) - (rsi > 72)
        scored.append({
            "market": label, "symbol": h["symbol"], "name": nm.get(h["symbol"], ""), "currency": cur,
            "price": round(c[-1], 2), "close_date": h["close_date"],
            "setups": " + ".join(LABEL.get(t, t) for t in h["setups"] if t in LABEL),
            "rsi": rsi, "ret_5d": round(r5 * 100, 2), "ret_20d": round(r20 * 100, 2),
            "above_ma50": c[-1] > ma50, "trend_up": ma20 > ma50, "score": int(s),
            "turnover": round(c[-1] * (h.get("volume") or 0)),
            "spark": ",".join("%.4g" % v for v in c[-60:]),
        })
    scored.sort(key=lambda r: (-r["score"], -r["turnover"]))
    for i, r in enumerate(scored[:per]):
        r["rank"] = i + 1
        r["candidates"] = len(scored)
        rows.append(r)
    print(label, len(cands), "candidates,", len(scored), "with prices; top:", [r["symbol"] for r in scored[:per]])

with open(out, "w", encoding="utf-8") as f:
    json.dump({"rows": rows, "meta": [
        {"label": "build_shortlist.py", "value": CODE, "type": "code", "lang": "python"},
        {"label": "Input", "value": "trader/daily-us.json, trader/daily-asx.json, trader/daily-nse.json, Yahoo spark 3mo daily closes"}]},
        f, indent=0)
