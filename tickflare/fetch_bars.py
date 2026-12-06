"""Cache 60 days of 5-minute Yahoo bars for a list of tickers.

usage: python fetch_bars.py <out_dir> <tickers.txt>
"""
import json, os, sys, time, urllib.request, urllib.error

out_dir, tick_file = sys.argv[1:3]
os.makedirs(out_dir, exist_ok=True)
ticks = [t.strip() for t in open(tick_file, encoding="utf-8") if t.strip()]
ok = fail = 0
for i, t in enumerate(ticks):
    path = os.path.join(out_dir, t + ".json")
    if os.path.exists(path):
        ok += 1
        continue
    url = "https://query2.finance.yahoo.com/v8/finance/chart/%s?range=60d&interval=5m" % t
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for attempt in range(3):
        try:
            data = urllib.request.urlopen(req, timeout=30).read()
            json.loads(data)["chart"]["result"][0]["timestamp"]
            open(path, "wb").write(data)
            ok += 1
            break
        except Exception as exc:  # noqa
            if attempt == 2:
                fail += 1
                print("fail", t, exc, flush=True)
            time.sleep(2)
    time.sleep(0.3)
    if i % 50 == 0:
        print(i, "of", len(ticks), flush=True)
print("ok", ok, "fail", fail)
