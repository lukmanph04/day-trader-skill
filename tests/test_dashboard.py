"""tickflare: the backtest's clock and sessions, the data builder, and the page's sources. Offline."""
import datetime
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from _load import ROOT

DASH = os.path.join(ROOT, "tickflare")
FIX = os.path.join(ROOT, "tests", "fixtures", "trader-markets")


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as fh:
        return fh.read()


def backtest_ns(market):
    """backtest.py's helpers without running its grid (the same trick drift_check.py uses)."""
    src = read(DASH, "backtest.py").split("data = {}")[0]
    ns = {}
    argv = sys.argv
    sys.argv = ["backtest.py", ".", os.devnull, "20", "0.001", market]
    try:
        exec(compile(src, "backtest.py", "exec"), ns)
    finally:
        sys.argv = argv
    return ns


def utc(*a):
    return datetime.datetime(*a, tzinfo=datetime.timezone.utc).timestamp()


class Clock(unittest.TestCase):
    def test_new_york_daylight_time_any_year(self):
        off = backtest_ns("us")["ny_offset"]
        self.assertEqual(off(utc(2026, 3, 8, 6, 59)), -5)
        self.assertEqual(off(utc(2026, 3, 8, 7)), -4)
        self.assertEqual(off(utc(2026, 11, 1, 6)), -5)
        self.assertEqual(off(utc(2027, 3, 14, 7)), -4)   # 2nd Sunday of March 2027
        self.assertEqual(off(utc(2027, 3, 13, 12)), -5)

    def test_sydney_daylight_time_any_year(self):
        off = backtest_ns("asx")["syd_offset"]
        self.assertEqual(off(utc(2026, 4, 4, 15, 59)), 11)
        self.assertEqual(off(utc(2026, 4, 4, 16)), 10)
        self.assertEqual(off(utc(2026, 10, 3, 16)), 11)
        self.assertEqual(off(utc(2027, 4, 3, 16)), 10)    # 1st Sunday of April 2027 is the 4th


class Sessions(unittest.TestCase):
    def sessions(self, name, market):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        path = os.path.join(tmp, name + ".json")
        with gzip.open(os.path.join(FIX, name + "-60d5m.json.gz"), "rb") as src, open(path, "wb") as dst:
            dst.write(src.read())
        return backtest_ns(market)["sessions_for"](path)

    def test_asx_sessions_are_72_bars_from_10_am(self):
        s = self.sessions("CPU.AX", "asx")
        self.assertGreater(len(s), 30)
        self.assertTrue(all(len(bars) == 72 for bars in s.values()))
        self.assertIsNotNone(s["2026-11-30"][0])

    def test_nse_sessions_start_at_9_15(self):
        s = self.sessions("AXISBANK.NS", "nse")
        self.assertGreater(len(s), 30)
        self.assertIsNotNone(s["2026-11-30"][3])  # the 9:30 bar


class BuildData(unittest.TestCase):
    def test_builds_the_five_sources_from_a_work_folder(self):
        work, out = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, work)
        self.addCleanup(shutil.rmtree, out)
        os.makedirs(os.path.join(work, "nse"))

        def put(name, doc):
            with open(os.path.join(work, "nse", name), "w", encoding="utf-8") as fh:
                fh.write(doc if isinstance(doc, str) else json.dumps(doc))

        put("orb.json", {"as_of": "2026-11-30 10:15 IST", "scanned": 900,
                         "hits": [{"symbol": "AXISBANK"}, {"symbol": "TITAN"}]})
        put("tm.json", {"date": "2026-11-30", "rows": [
            {"symbol": "AXISBANK", "entry": 1405.4, "at": "9:35 AM", "stop": 1395.0, "target": 1415.8,
             "risk": 10.4, "risk_pct": 0.74, "p_target": 0.547, "p_stop": 0.3511, "mc_avg_R": 0.1,
             "hist_fired": 18, "hist_target": 4, "hist_stop": 14, "hist_close": 0, "hist_avg_R": -0.2,
             "verdict": "Leans toward the target: target first 54.7 % vs stop first 35.1 %.",
             "today": "target", "today_R": 1.0},
            {"symbol": "TITAN", "error": "no data"}]})
        put("bt.json", {"train_days": ["2026-09-02", "2026-10-29", 40], "test_days": ["2026-10-30", "2026-11-30", 20],
                        "cost": 0.001, "results": [
                            {"stop": "mid", "target": "close", "cutoff": "open+1h", "filter": "all",
                             "train": {"n": 10, "win": 0.5, "avgR": 0.05, "se": 0.04, "totalR": 0.5},
                             "test": {"n": 8, "win": 0.5, "avgR": 0.12, "se": 0.04, "totalR": 1.0}}]})
        put("drift.txt", "nse train | buy-9:45-hold n= 8008 avg -0.067% | breakout n= 2755 avg +0.066% (+0.052R) "
                         "| market-average day up on 16 of 30 days\n")
        p = subprocess.run([sys.executable, os.path.join(DASH, "build_data.py"), work, out, "nse"],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        rows = {n: json.loads(read(out, n + ".json"))["rows"]
                for n in ("setups", "markets", "backtest", "drift")}
        self.assertEqual([r["symbol"] for r in rows["setups"]], ["AXISBANK"])  # the failed replay is left out
        self.assertEqual(rows["setups"][0]["lean"], "Leans toward the target")
        self.assertEqual(rows["markets"][0], {"market": "NSE India", "session": "2026-11-30",
                                              "as_of": "2026-11-30 10:15 IST", "state": "closed", "scanned": 900,
                                              "breakouts": 2, "replayed": 1})
        self.assertEqual(rows["backtest"][0]["test_avgR"], 0.12)
        self.assertEqual(rows["drift"][0]["edge_pct"], 0.133)


class Page(unittest.TestCase):
    def test_every_source_the_page_reads_is_named(self):
        page = read(DASH, "page", "index.html")
        named = set(json.loads(read(DASH, "page", "datasets.json")))
        calcs = set(re.findall(r"dash\.calc\('(\w+)'", page))
        used = set(re.findall(r"dash\.data\('(\w+)'\)", page)) | set(re.findall(r'data-source="(\w+)"', page))
        self.assertEqual(named, {"setups", "markets", "backtest", "drift", "shortlist", "news", "history"})
        self.assertLessEqual(used, named | calcs)
        self.assertTrue(page.startswith('<meta name="dash-one-writer">'))

    def test_refresh_files_match_the_page(self):
        named = json.loads(read(DASH, "page", "datasets.json"))
        build = read(DASH, "build_data.py")
        for ds in named.values():
            if ds["file"] not in ("shortlist.json", "news.json", "history.json"):
                self.assertIn('"%s"' % ds["file"], build)


class History(unittest.TestCase):
    def test_long_view_stats(self):
        ns = {}
        exec(compile(read(DASH, "history.py").split("def main(")[0], "history.py", "exec"), ns)
        start = datetime.date(2011, 1, 3)
        # a steady 10 % a year, with one 30 % fall in 2015 that recovers by 2017
        series, px = [], 100.0
        for i in range(252 * 8):
            day = start + datetime.timedelta(days=int(i * 365.25 / 252))
            px *= 1.10 ** (1 / 252)
            dip = 0.7 if day.year in (2015, 2016) else 1.0
            series.append((day, px * dip))
        s = ns["stats"](series)
        self.assertAlmostEqual(s["years"], 8.0, delta=0.1)
        self.assertAlmostEqual(s["max_dd"], -30.0, delta=0.5)
        self.assertEqual(s["from_high"], 0.0)
        self.assertEqual(s["worst_year"], 2015)
        self.assertGreater(s["bo_n"], 0)
        self.assertIn("2012:", s["yearly"])


if __name__ == "__main__":
    unittest.main()
