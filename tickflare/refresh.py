"""Refresh Tickflare's data: scan, replay and backtest the US, ASX, NSE India, UK and EU.

usage: python refresh.py [--markets us,asx,nse,uk,eu] [--out trader/tickflare] [--work trader/tickflare/work]
                         [--tm-limit 40] [--bars 300] [--skip-backtest]

For each market, after its last session has closed:
  1. trader-scanner universe, then daily (setups on the last close)
  2. trader-scanner orb, replayed at one hour after that session's open
  3. trader-timemachine on each breakout (10,000 replays, seed 19), plus what really happened
  4. the 60-version opening-range backtest on the most traded stocks, and the drift check
Then it writes seven JSON files the dashboard page reads, each {rows, meta}:
  setups.json, markets.json, backtest.json, drift.json, shortlist.json,
  news.json (the day's headlines) and history.json (15 years of daily closes)
A market that fails is reported and left out; the others still build.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SCAN = os.path.join(REPO, "trader-scanner", "scan.py")
# entry window for the opening-range replay: one hour after the open, local time
ORB_AT = {"us": "10:30", "asx": "11:00", "nse": "10:15", "uk": "09:00", "eu": "10:00"}
# round-trip cost, % of price as a fraction. UK share purchases pay 0.5 % stamp duty (SDRT) even
# when sold the same day, so the UK figure includes it; France, Italy and Spain tax only shares
# still held at the end of the day, so a day trade there pays none.
COST = {"us": "0.0005", "asx": "0.001", "nse": "0.001", "uk": "0.006", "eu": "0.001"}
SUFFIX = {"us": "", "asx": ".AX", "nse": ".NS", "uk": ".L", "eu": ""}
UNIVERSE = {"us": "universe.txt", "asx": "universe-asx.txt", "nse": "universe-nse.txt",
            "uk": "universe-uk.txt", "eu": "universe-eu.txt"}
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def run(args, cwd, timeout=3600):
    log("  $", " ".join(os.path.basename(x) if i < 2 else x for i, x in enumerate(args)))
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    tail = (p.stdout or "").strip().splitlines()[-2:]
    for line in tail:
        log("   ", line[:200])
    if p.returncode not in (0, 1) or (p.returncode == 1 and "Wrote" not in (p.stdout or "")
                                       and "wrote" not in (p.stdout or "")):
        raise RuntimeError(((p.stderr or "") + (p.stdout or "")).strip()[-400:] or "exit %d" % p.returncode)
    return p.stdout


def yahoo(sym, mk):
    return sym.replace(".", "-") if mk == "us" else sym + SUFFIX[mk]


def top_liquid(universe_path, mk, n):
    """The n most traded symbols (last price x last volume, Yahoo spark meta)."""
    syms = []
    for line in open(universe_path, encoding="utf-8"):
        if "|" in line and not line.startswith("#"):
            syms.append(yahoo(line.split("|", 1)[0].strip(), mk))
    turnover = {}
    for i in range(0, len(syms), 20):
        url = ("https://query1.finance.yahoo.com/v7/finance/spark?symbols=%s&range=1mo&interval=1d"
               % ",".join(urllib.parse.quote(s, safe=".-^=") for s in syms[i:i + 20]))
        try:
            doc = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read())
        except Exception as exc:  # noqa: BLE001 - one bad batch should not stop the refresh
            log("   spark batch failed:", exc)
            time.sleep(2)
            continue
        for res in (doc.get("spark") or {}).get("result") or []:
            try:
                m = res["response"][0]["meta"]
                closes = [c for c in res["response"][0]["indicators"]["quote"][0]["close"] if c]
                px, vol = m.get("regularMarketPrice") or 0, m.get("regularMarketVolume") or 0
                if len(closes) >= 15 and px >= {"us": 5, "uk": 50}.get(mk, 1):  # UK prices are in pence
                    turnover[res["symbol"]] = px * vol
            except (KeyError, IndexError, TypeError):
                pass
        time.sleep(0.25)
    return sorted(turnover, key=lambda s: -turnover[s])[:n]


def market(mk, a, work):
    py = sys.executable
    mdir = os.path.join(work, mk)
    os.makedirs(mdir, exist_ok=True)
    log("== %s" % mk)
    run([py, SCAN, "universe", "--market", mk], work)
    run([py, SCAN, "daily", "--market", mk, "--out", os.path.join(mdir, "daily.json"), "--quiet"], work)
    last = json.load(open(os.path.join(mdir, "daily.json"), encoding="utf-8"))["as_of"][:10]
    run([py, SCAN, "orb", "--market", mk, "--now", "%s %s" % (last, ORB_AT[mk]),
         "--out", os.path.join(mdir, "orb.json"), "--quiet"], work)
    run([py, os.path.join(HERE, "batch_tm.py"), REPO, os.path.join(mdir, "orb.json"),
         os.path.join(mdir, "tm.json"), mk, str(a.tm_limit)], work)
    if a.skip_backtest:
        return
    bars = os.path.join(mdir, "bars")
    shutil.rmtree(bars, ignore_errors=True)  # 60 fresh days every run
    ticks = top_liquid(os.path.join(work, "trader", UNIVERSE[mk]), mk, a.bars)
    with open(os.path.join(mdir, "tickers.txt"), "w", encoding="ascii") as fh:
        fh.write("\n".join(ticks) + "\n")
    log("   %d most traded stocks for the backtest" % len(ticks))
    run([py, os.path.join(HERE, "fetch_bars.py"), bars, os.path.join(mdir, "tickers.txt")], work)
    run([py, os.path.join(HERE, "backtest.py"), bars, os.path.join(mdir, "bt.json"), "20", COST[mk], mk], work)
    out = run([py, os.path.join(HERE, "drift_check.py"), bars, mk, "20", COST[mk]], work)
    with open(os.path.join(mdir, "drift.txt"), "w", encoding="utf-8") as fh:
        fh.write(out)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--markets", default="us,asx,nse,uk,eu")
    p.add_argument("--out", default=os.path.join("trader", "tickflare"))
    p.add_argument("--work", default=None, help="scratch folder (default OUT/work)")
    p.add_argument("--tm-limit", type=int, default=40, help="breakouts per market to replay")
    p.add_argument("--bars", type=int, default=300, help="stocks per market in the backtest")
    p.add_argument("--skip-backtest", action="store_true", help="keep last run's backtest and drift files")
    a = p.parse_args()
    out = os.path.abspath(a.out)
    work = os.path.abspath(a.work or os.path.join(out, "work"))
    os.makedirs(work, exist_ok=True)
    ok, failed = [], {}
    for mk in [m.strip() for m in a.markets.split(",") if m.strip()]:
        try:
            market(mk, a, work)
            ok.append(mk)
        except Exception as exc:  # noqa: BLE001 - report and carry on with the next market
            failed[mk] = str(exc)[-300:]
            log("!! %s failed: %s" % (mk, failed[mk]))
    if not ok:
        log("No market refreshed; nothing written.")
        return 2
    py = sys.executable
    run([py, os.path.join(HERE, "build_data.py"), work, out, ",".join(ok)], work)
    run([py, os.path.join(HERE, "shortlist.py"), work, os.path.join(out, "shortlist.json"), ",".join(ok)], work)
    for step, name in (("headlines.py", "news.json"), ("history.py", "history.json")):
        try:  # the news and the long view are extras: a failure here keeps the rest
            run([py, os.path.join(HERE, step), os.path.join(out, "shortlist.json"), os.path.join(out, name)], work)
        except Exception as exc:  # noqa: BLE001
            failed[step] = str(exc)[-300:]
            log("!! %s failed: %s" % (step, failed[step]))
    with open(os.path.join(out, "refresh.json"), "w", encoding="utf-8") as fh:
        json.dump({"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "ok": ok, "failed": failed}, fh)
    log("Done: %s refreshed%s. Files in %s" % (", ".join(ok), (", failed: " + ", ".join(failed)) if failed else "", out))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
