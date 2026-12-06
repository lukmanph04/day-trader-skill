"""Breakout vs. plain buy-at-9:30-hold-to-close, in % of price, per market.

usage: python drift_check.py <bars_dir> <market> <test_sessions> <cost>
Breakout = stop at range middle, entry within 1 h of the open, hold to the close.
Benchmark = buy every stock at the close of the 3rd bar (end of the opening range), sell at the close.
"""
import sys, os, runpy
from collections import defaultdict

bars_dir, market, test_n, cost = sys.argv[1], sys.argv[2], int(sys.argv[3]), float(sys.argv[4])
sys.argv = ["backtest.py", bars_dir, os.devnull, str(test_n), str(cost), market]
# reuse the backtest's session parser without running its grid
src = open(os.path.join(os.path.dirname(__file__), "backtest.py"), encoding="utf-8").read()
src = src.split("data = {}")[0]
ns = {}
exec(compile(src, "backtest.py", "exec"), ns)
sessions_for, NBARS = ns["sessions_for"], ns["NBARS"]

data = {f[:-5]: sessions_for(os.path.join(bars_dir, f)) for f in os.listdir(bars_dir)}
cnt = defaultdict(int)
for s in data.values():
    for d in s:
        cnt[d] += 1
days = sorted(d for d in cnt if cnt[d] >= 0.7 * sorted(cnt.values())[len(cnt) // 2])  # as backtest.py: vs the median day
periods = {"train": set(days[:-test_n]), "test": set(days[-test_n:])}


def last_close(b):
    for x in reversed(b):
        if x:
            return x[2]


for name, ds in periods.items():
    bench, brk, brk_r, up_days = [], [], [], defaultdict(list)
    for sym, s in data.items():
        for d in ds:
            b = s.get(d)
            if not b or not b[2]:
                continue
            lc = last_close(b)
            r = lc / b[2][2] - 1 - cost
            bench.append(r)
            up_days[d].append(r)
            orh = max(b[k][0] for k in range(3)); orl = min(b[k][1] for k in range(3))
            for k in range(3, 12):
                if b[k] and b[k][2] > orh:
                    e = b[k][2]; stop = (orh + orl) / 2
                    if e - stop <= 0 or (e - stop) / e < 0.001:
                        break
                    out = None
                    for j in range(k + 1, NBARS):
                        if b[j] and b[j][1] <= stop:
                            out = stop; break
                    out = out or lc
                    brk.append(out / e - 1 - cost)
                    brk_r.append((out - e) / (e - stop) - cost * e / (e - stop))
                    break
    avg = lambda v: sum(v) / len(v) * 100
    green_days = sum(1 for d, v in up_days.items() if sum(v) / len(v) > 0)
    print("%s %-5s | buy-9:45-hold n=%5d avg %+.3f%% | breakout n=%5d avg %+.3f%% (%+.3fR) | market-average day up on %d of %d days" % (
        market, name, len(bench), avg(bench), len(brk), avg(brk), sum(brk_r) / len(brk_r), green_days, len(up_days)))
