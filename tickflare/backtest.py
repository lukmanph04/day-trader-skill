"""Opening-range breakout variants: pick on the older sessions, test on the newest.

usage: python backtest.py <bars_dir> <out.json> [test_sessions=20]
Rules match trader-timemachine: 15-min opening range (3 five-minute bars), long entry at the
first 5-min close above the range high, stop/target checked on later bars, a bar that touches
both counts as a stop, anything still open exits at the 3:55 PM bar's close.
"""
import json, os, sys, datetime, itertools
from collections import defaultdict

bars_dir, out_path = sys.argv[1:3]
TEST_N = int(sys.argv[3]) if len(sys.argv) > 3 else 20
COST = float(sys.argv[4]) if len(sys.argv) > 4 else 0.0005  # 0.05 % of price, round trip: spread + slippage on a commission-free broker


MARKET = sys.argv[5] if len(sys.argv) > 5 else "us"


def _utc(*a):
    return datetime.datetime(*a, tzinfo=datetime.timezone.utc).timestamp()


def _sunday(year, month, n):
    """Day of the month of the n-th Sunday."""
    first = datetime.date(year, month, 1)
    return 1 + (6 - first.weekday()) % 7 + 7 * (n - 1)


def ny_offset(ts):
    # US daylight time: 2nd Sunday of March 2 AM to 1st Sunday of November 2 AM (07:00 / 06:00 UTC)
    y = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).year
    return -4 if _utc(y, 3, _sunday(y, 3, 2), 7) <= ts < _utc(y, 11, _sunday(y, 11, 1), 6) else -5


def syd_offset(ts):
    # Sydney: AEDT +11 from the 1st Sunday of October to the 1st Sunday of April; both
    # changes happen at 16:00 UTC on the Saturday before
    y = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).year
    apr = _utc(y, 4, _sunday(y, 4, 1), 16) - 86400
    oct_ = _utc(y, 10, _sunday(y, 10, 1), 16) - 86400
    return 10 if apr <= ts < oct_ else 11


def europe_offset(base):
    # European summer time: +1 from 01:00 UTC on the last Sunday of March to 01:00 UTC on the last Sunday of October
    def off(ts):
        y = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).year
        last = lambda m: max(d for d in range(25, 32) if datetime.date(y, m, d).weekday() == 6)  # noqa: E731
        return base + 1 if _utc(y, 3, last(3), 1) <= ts < _utc(y, 10, last(10), 1) else base
    return off


MARKETS = {  # utc offset fn, open (minutes after local midnight), 5-min bars in the session
    "us": (ny_offset, 570, 78),
    "asx": (syd_offset, 600, 72),
    "nse": (lambda ts: 5.5, 555, 75),
    "uk": (europe_offset(0), 480, 102),   # London 8:00 to 16:30
    "eu": (europe_offset(1), 540, 102),   # CET 9:00 to 17:30
}
OFFSET, OPEN_MIN, NBARS = MARKETS[MARKET]


def sessions_for(path):
    d = json.load(open(path, encoding="utf-8"))["chart"]["result"][0]
    q = d["indicators"]["quote"][0]
    days = defaultdict(dict)
    for i, ts in enumerate(d["timestamp"]):
        o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        if None in (o, h, l, c):
            continue
        t = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc) + datetime.timedelta(hours=OFFSET(ts))
        mins = t.hour * 60 + t.minute - OPEN_MIN
        if mins < 0 or mins >= NBARS * 5 or mins % 5:
            continue
        days[t.date().isoformat()][mins // 5] = (h, l, c)
    out = {}
    for day, slots in days.items():
        if len(slots) >= NBARS - 4 and all(k in slots for k in (0, 1, 2)) and max(slots) >= NBARS - 3:
            out[day] = [slots.get(k) for k in range(NBARS)]
    return out


def trade(bars, stop_rule, target_r, cutoff_slot):
    """One session -> R result or None (no trigger)."""
    orh = max(bars[k][0] for k in range(3))
    orl = min(bars[k][1] for k in range(3))
    for k in range(3, NBARS):
        if bars[k] is None:
            continue
        if k > cutoff_slot:
            return None
        if bars[k][2] > orh:
            entry = bars[k][2]
            stop = (orh + orl) / 2 if stop_rule == "mid" else orl
            risk = entry - stop
            if risk <= 0 or risk / entry < 0.001:  # skip absurdly tight stops
                return None
            target = entry + target_r * risk if target_r else None
            cost_r = COST * entry / risk
            last = entry
            for j in range(k + 1, NBARS):
                b = bars[j]
                if b is None:
                    continue
                if b[1] <= stop:
                    return -1.0 - cost_r
                if target and b[0] >= target:
                    return target_r - cost_r
                last = b[2]
            return (last - entry) / risk - cost_r
    return None


data = {}
for f in os.listdir(bars_dir):
    s = sessions_for(os.path.join(bars_dir, f))
    if s:
        data[f[:-5]] = s
all_days = sorted({d for s in data.values() for d in s})
# drop half days: keep days with at least 70 % of a typical day's stocks (the median day). Against
# the whole list, a market whose smaller stocks often miss a 5-minute bar, like the FTSE 250, would
# keep no day at all; a half day still falls far below the median.
cnt = defaultdict(int)
for s in data.values():
    for d in s:
        cnt[d] += 1
typical = sorted(cnt.values())[len(cnt) // 2]
days = [d for d in all_days if cnt[d] >= 0.7 * typical]
if len(days) <= TEST_N:
    sys.exit("only %d full sessions in %s; need more than %d" % (len(days), bars_dir, TEST_N))
train_days, test_days = days[:-TEST_N], days[-TEST_N:]
print("stocks", len(data), "sessions", len(days), "train", train_days[0], "to", train_days[-1],
      "test", test_days[0], "to", test_days[-1], flush=True)

STOPS = ["mid", "low"]
TARGETS = [1.0, 1.5, 2.0, 3.0, None]
# last slot allowed to trigger (bar start): 1 h after the open, 2 h after, 30 min before the close
CUTOFFS = {"open+1h": 11, "open+2h": 23, "close-30m": NBARS - 7}
FILTERS = ["all", "past_winners"]


def run(stop, tr, cut, dayset):
    per_stock = defaultdict(list)
    for sym, s in data.items():
        for d in dayset:
            if d in s:
                r = trade(s[d], stop, tr, CUTOFFS[cut])
                if r is not None:
                    per_stock[sym].append(r)
    return per_stock


def summ(rs):
    n = len(rs)
    if not n:
        return {"n": 0}
    wins = sum(r > 0 for r in rs)
    avg = sum(rs) / n
    sd = (sum((r - avg) ** 2 for r in rs) / max(n - 1, 1)) ** 0.5
    return {"n": n, "win": round(wins / n, 3), "avgR": round(avg, 4), "se": round(sd / n ** 0.5, 4),
            "totalR": round(sum(rs), 1)}


results = []
for stop, tr, cut in itertools.product(STOPS, TARGETS, CUTOFFS):
    tr_ps = run(stop, tr, cut, set(train_days))
    te_ps = run(stop, tr, cut, set(test_days))
    winners = {s for s, rs in tr_ps.items() if len(rs) >= 5 and sum(rs) / len(rs) > 0}
    for flt in FILTERS:
        keep = (lambda s: True) if flt == "all" else (lambda s: s in winners)
        train = [r for s, rs in tr_ps.items() if keep(s) for r in rs]
        test = [r for s, rs in te_ps.items() if keep(s) for r in rs]
        results.append({"stop": stop, "target": tr or "close", "cutoff": cut, "filter": flt,
                        "train": summ(train), "test": summ(test)})
    print(stop, tr, cut, "done", flush=True)

results.sort(key=lambda r: -r["train"].get("avgR", -9))
json.dump({"train_days": [train_days[0], train_days[-1], len(train_days)],
           "test_days": [test_days[0], test_days[-1], len(test_days)],
           "stocks": len(data), "cost": COST, "results": results}, open(out_path, "w"), indent=1)


def fmt(x):
    t, e = x["train"], x["test"]
    return "%-4s %-5s %-5s %-12s | train n=%5d win %.2f avgR %+.3f (se %.3f) | test n=%4d win %.2f avgR %+.3f (se %.3f)" % (
        x["stop"], x["target"], x["cutoff"], x["filter"], t["n"], t["win"], t["avgR"], t["se"],
        e["n"], e["win"], e["avgR"], e["se"])


base = [r for r in results if r["stop"] == "mid" and r["target"] == 1.0 and r["cutoff"] == "close-30m" and r["filter"] == "all"][0]
print("BASELINE (the report's rule):")
print(fmt(base))
print("TOP 10 BY TRAIN avgR:")
for r in results[:10]:
    print(fmt(r))
print("BOTTOM 3:")
for r in results[-3:]:
    print(fmt(r))
print("train-positive variants:", sum(r["train"]["avgR"] > 0 for r in results), "of", len(results),
      "| of those positive in test:", sum(r["train"]["avgR"] > 0 and r["test"]["avgR"] > 0 for r in results))
