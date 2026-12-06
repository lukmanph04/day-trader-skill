"""Package the scans, Time Machine replays, backtests and drift checks into the dashboard's data files.

usage: python build_data.py <work_dir> <out_dir> [markets=us,asx,nse,uk,eu]
Reads <work>/<market>/{daily,orb,tm,bt}.json and drift.txt (written by refresh.py).
Writes setups.json, markets.json, backtest.json and drift.json into <out>, each {rows, meta}.
A market without a backtest this run keeps no backtest rows (refresh.py --skip-backtest
reuses the files already in <work>).
"""
import json
import os
import re
import sys

work, out = sys.argv[1], sys.argv[2]
mks = (sys.argv[3] if len(sys.argv) > 3 else "us,asx,nse,uk,eu").split(",")
CODE = open(__file__, encoding="utf-8").read()
LABEL = {"us": "US", "asx": "ASX", "nse": "NSE India", "uk": "UK", "eu": "EU"}


def path(mk, name):
    return os.path.join(work, mk, name)


def load(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def dump(name, rows, inputs):
    meta = [{"label": "build_data.py", "value": CODE, "type": "code", "lang": "python"},
            {"label": "Input", "value": ", ".join(inputs)}]
    with open(os.path.join(out, name), "w", encoding="utf-8") as fh:
        json.dump({"rows": rows, "meta": meta}, fh, indent=0)


os.makedirs(out, exist_ok=True)

# setups and markets: every replayed opening-range breakout ----------------------------------------
setups, markets = [], []
for mk in mks:
    if not (os.path.exists(path(mk, "orb.json")) and os.path.exists(path(mk, "tm.json"))):
        continue
    wl, tm = load(path(mk, "orb.json")), load(path(mk, "tm.json"))
    for r in tm["rows"]:
        if "p_target" not in r:
            continue
        setups.append({
            "market": LABEL[mk], "session": tm["date"], "symbol": r["symbol"], "at": r["at"],
            "entry": r["entry"], "stop": r["stop"], "target": r["target"],
            "risk_pct": r["risk_pct"], "pct_over": r.get("pct_over"),
            "p_target": r["p_target"], "p_stop": r["p_stop"],
            "p_neither": round(max(0.0, 1 - r["p_target"] - r["p_stop"]), 4),
            "mc_avg_R": r["mc_avg_R"], "hist_fired": r["hist_fired"], "hist_target": r["hist_target"],
            "hist_stop": r["hist_stop"], "hist_close": r["hist_close"], "hist_avg_R": r["hist_avg_R"],
            "lean": (r.get("verdict") or "").split(":")[0], "verdict": r.get("verdict"),
            "outcome": r.get("today", "n/a"), "outcome_R": r.get("today_R"),
        })
    markets.append({"market": LABEL[mk], "session": tm["date"], "as_of": wl["as_of"], "state": "closed",
                    "scanned": wl["scanned"], "breakouts": len(wl["hits"]),
                    "replayed": sum(1 for r in tm["rows"] if "p_target" in r)})
dump("setups.json", setups, ["<market>/orb.json", "<market>/tm.json"])
dump("markets.json", markets, ["<market>/orb.json", "<market>/tm.json"])

# backtest: 60 rule versions per market, older sessions vs the newest 20 -----------------------------
bt = []
for mk in ("us", "asx", "nse", "uk", "eu"):
    if not os.path.exists(path(mk, "bt.json")):
        continue
    d = load(path(mk, "bt.json"))
    for i, r in enumerate(d["results"]):
        tr, te = r["train"], r["test"]
        if not tr.get("n") or not te.get("n"):
            continue
        bt.append({
            "market": LABEL[mk], "version": "%s-%02d" % (mk, i + 1),
            "entry_by": r["cutoff"], "stop": r["stop"], "target": r["target"], "filter": r["filter"],
            "cost_pct": round(d["cost"] * 100, 3),
            "train_avgR": tr["avgR"], "train_se": tr["se"], "train_n": tr["n"], "train_win": tr["win"],
            "test_avgR": te["avgR"], "test_se": te["se"], "test_n": te["n"], "test_win": te["win"],
            "train_from": d["train_days"][0], "train_to": d["train_days"][1],
            "test_from": d["test_days"][0], "test_to": d["test_days"][1],
        })
dump("backtest.json", bt, ["<market>/bt.json"])

# drift: the breakout against a plain buy at the end of the opening range --------------------------
LINE = re.compile(r"(\w+) (train|test)\s*\| buy-9:45-hold n=\s*(\d+) avg ([+-]?[\d.]+)% \| breakout n=\s*(\d+) "
                  r"avg ([+-]?[\d.]+)% \(([+-]?[\d.]+)R\) \| market-average day up on (\d+) of (\d+) days")
drift = []
for mk in ("us", "asx", "nse", "uk", "eu"):
    if not os.path.exists(path(mk, "drift.txt")):
        continue
    for m in LINE.finditer(open(path(mk, "drift.txt"), encoding="utf-8").read()):
        bh, bo = float(m.group(4)), float(m.group(6))
        drift.append({"market": LABEL[mk], "period": m.group(2), "buy_hold_pct": bh, "buy_hold_n": int(m.group(3)),
                      "breakout_pct": bo, "breakout_n": int(m.group(5)), "breakout_R": float(m.group(7)),
                      "edge_pct": round(bo - bh, 3), "up_days": int(m.group(8)), "days": int(m.group(9))})
dump("drift.json", drift, ["<market>/drift.txt"])
print("wrote %d setups, %d markets, %d versions, %d drift rows to %s" % (len(setups), len(markets), len(bt),
                                                                       len(drift), out))
