"""Run trader-timemachine on each opening-range breakout and record what really happened after it.

usage: python batch_tm.py <repo> <orb watchlist.json> <out.json> [market=us] [limit=999]
Each plan: entry at the breakout bar's close, stop at the range middle, target 1R.
"""
import json
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import datetime

repo, wl_path, out_path = sys.argv[1:4]
market = sys.argv[4] if len(sys.argv) > 4 else "us"
limit = int(sys.argv[5]) if len(sys.argv) > 5 else 999
suffix = {"asx": ".AX", "nse": ".NS", "uk": ".L"}.get(market, "")  # eu tickers carry their own suffix
tm = repo + "/trader-timemachine/timemachine.py"
wl = json.load(open(wl_path, encoding="utf-8"))
date = wl["as_of"][:10]


def yahoo(sym):
    return sym.replace(".", "-") if market == "us" else sym + suffix


def after_entry(sym, entry_bar, stop, target):
    """-> (outcome, R, last close) for the bars after the entry bar on `date`."""
    url = "https://query2.finance.yahoo.com/v8/finance/chart/%s?range=5d&interval=5m" % urllib.parse.quote(
        yahoo(sym), safe=".-^=")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    d = json.load(urllib.request.urlopen(req, timeout=20))["chart"]["result"][0]
    off = d["meta"].get("gmtoffset") or 0
    q = d["indicators"]["quote"][0]
    idx = [i for i, ts in enumerate(d["timestamp"])
           if datetime.datetime.fromtimestamp(ts + off, datetime.timezone.utc).date().isoformat() == date]
    last = None
    for i in idx[entry_bar + 1:]:
        hi, lo, cl = q["high"][i], q["low"][i], q["close"][i]
        if hi is None:
            continue
        if lo <= stop:  # a bar that touches both counts as the stop, like the Time Machine
            return "stop", -1.0, None
        if hi >= target:
            return "target", 1.0, None
        last = cl
    if last is None:
        return "n/a", 0.0, None
    entry = (stop + target) / 2  # 1R target: the entry sits halfway between stop and target
    return "open", round((last - entry) / (target - entry), 2), last


rows = []
for h in wl["hits"][:limit]:
    sym, entry = h["symbol"], h["price"]
    stop = round((h["or_high"] + h["or_low"]) / 2, 2)
    risk = round(entry - stop, 2)
    if risk <= 0:
        continue
    target = round(entry + risk, 2)
    args = [sys.executable, tm, "run", "--symbol", sym, "--side", "buy", "--date", date,
            "--entry", str(entry), "--stop", str(stop), "--target", str(target),
            "--entry-time", h["at"], "--setup", "orb", "--seed", "19", "--json", "--market", market]
    p = subprocess.run(args, capture_output=True, text=True, timeout=180)
    row = {"symbol": sym, "entry": entry, "at": h["at"], "stop": stop, "target": target,
           "risk": risk, "risk_pct": round(risk / entry * 100, 2), "pct_over": h.get("pct_over")}
    if p.returncode != 0:
        row["error"] = (p.stderr or p.stdout).strip()[:200]
    else:
        o = json.loads(p.stdout)
        mc, hs = o["mc"], o["history"]
        row.update({"p_target": mc["p_target"], "p_stop": mc["p_stop"], "mc_avg_R": mc["avg_R"],
                    "hist_sessions": hs["sessions"], "hist_fired": hs["triggered"],
                    "hist_target": hs["target"], "hist_stop": hs["stop"], "hist_close": hs["close"],
                    "hist_avg_R": hs["avg_R"], "verdict": o.get("verdict")})
    try:
        row["today"], row["today_R"], row["today_last"] = after_entry(sym, h["bar_index"], stop, target)
    except Exception:  # noqa: BLE001 - the outcome is a bonus, the replay still counts
        row["today"] = "n/a"
    rows.append(row)
    time.sleep(0.3)

json.dump({"date": date, "market": market, "rows": rows}, open(out_path, "w", encoding="utf-8"), indent=1)
print("wrote", len(rows), "replays for", market, date)
