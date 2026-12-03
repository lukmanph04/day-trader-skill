"""--market asx / nse in trader-scanner and trader-timemachine. Offline, on real data:
CPU.AX and AXISBANK.NS, Yahoo v8 range=60d interval=5m, fetched 2026-12-01 (after the 2026-11-30 sessions)."""

import datetime
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

from _load import load, FIX

scan = load("trader-scanner", "scan")
tm = load("trader-timemachine", "timemachine")

MDIR = os.path.join(FIX, "trader-markets")
CPU = os.path.join(MDIR, "CPU.AX-60d5m.json.gz")
AXIS = os.path.join(MDIR, "AXISBANK.NS-60d5m.json.gz")
DT = datetime.datetime


def run(mod, argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = mod.main(argv)
    return code, out.getvalue(), err.getvalue()


class Clock(unittest.TestCase):
    def tearDown(self):
        scan.set_market("us")
        tm.set_market("us")

    def test_us_is_the_default_and_unchanged(self):
        self.assertEqual(scan.MARKET["key"], "us")
        self.assertEqual(scan.eastern_offset(DT(2026, 10, 19, 14)), -4)
        self.assertEqual(scan.eastern_offset(DT(2026, 11, 30, 14)), -5)
        self.assertEqual(scan.to_yahoo("BRK.B"), "BRK-B")

    def test_sydney_daylight_saving(self):
        scan.set_market("asx")
        # AEDT starts Sun 4 Oct 2026 at 2:00 AEST = Sat 3 Oct 16:00 UTC; AEST from Sun 5 Apr 2026
        self.assertEqual(scan.eastern_offset(DT(2026, 10, 3, 15, 59)), 10)
        self.assertEqual(scan.eastern_offset(DT(2026, 10, 3, 16, 0)), 11)
        self.assertEqual(scan.eastern_offset(DT(2026, 4, 4, 15, 59)), 11)
        self.assertEqual(scan.eastern_offset(DT(2026, 4, 4, 16, 0)), 10)
        # 10:00 AM Sydney on 30 Nov 2026 (AEDT) is 23:00 UTC the day before
        self.assertEqual(scan.eastern_to_utc(DT(2026, 11, 30, 10, 0)), DT(2026, 11, 29, 23, 0))
        self.assertEqual(scan.to_eastern(DT(2026, 7, 1, 0, 0)), DT(2026, 7, 1, 10, 0))  # AEST in winter

    def test_india_is_five_thirty_all_year(self):
        scan.set_market("nse")
        for d in (DT(2026, 1, 15, 4), DT(2026, 7, 15, 4)):
            self.assertEqual(scan.to_eastern(d), d + datetime.timedelta(hours=5, minutes=30))
        self.assertEqual(scan.eastern_to_utc(DT(2026, 11, 30, 9, 15)), DT(2026, 11, 30, 3, 45))

    def test_sessions_and_holidays(self):
        scan.set_market("asx")
        self.assertEqual(scan.session(datetime.date(2026, 11, 30)), (datetime.time(10, 0), datetime.time(16, 0)))
        self.assertEqual(scan.session(datetime.date(2026, 12, 24))[1], datetime.time(14, 10))
        self.assertEqual(scan.trading_day(datetime.date(2026, 1, 26)), (False, "ASX holiday: Australia Day"))
        scan.set_market("nse")
        self.assertEqual(scan.session(datetime.date(2026, 11, 30)), (datetime.time(9, 15), datetime.time(15, 30)))
        self.assertEqual(scan.trading_day(datetime.date(2026, 11, 28)), (False, "weekend"))

    def test_yahoo_tickers(self):
        scan.set_market("asx")
        self.assertEqual(scan.to_yahoo("bhp"), "BHP.AX")
        self.assertEqual(scan.to_yahoo("BHP.AX"), "BHP.AX")
        scan.set_market("nse")
        self.assertIn("symbols=M%26M.NS,RELIANCE.NS&", scan.spark_path(["M&M", "RELIANCE"], "1d", "5m"))
        self.assertEqual(scan.chart_path("BAJAJ-AUTO", "1d", "5m"), "/v8/finance/chart/BAJAJ-AUTO.NS?range=1d&interval=5m")
        scan.set_market("us")
        self.assertEqual(scan.spark_path(["BRK.B", "TSLA"], "1d", "5m"),
                         "/v7/finance/spark?symbols=BRK-B,TSLA&range=1d&interval=5m")

    def test_unknown_market(self):
        with self.assertRaises(scan.ScanError):
            scan.set_market("lse")


class Universe(unittest.TestCase):
    ASX = ('"ASX code","Company name","GICs industry group","Listing date","Market Cap"\n'
           '"BHP","BHP GROUP LIMITED","Materials","13/08/1885",250000000000\n'
           '"14D","1414 DEGREES LIMITED","Capital Goods","12/09/2018",17575907\n'
           '"XX-Y","NOT A CODE","Other","01/01/2020",1\n')
    NSE = ("SYMBOL,NAME OF COMPANY, SERIES, DATE OF LISTING, PAID UP VALUE, MARKET LOT, ISIN NUMBER, FACE VALUE\n"
           "RELIANCE,Reliance Industries Limited,EQ,29-NOV-1995,10,1,INE002A01018,10\n"
           "M&M,Mahindra & Mahindra Limited,EQ,29-NOV-1995,5,1,INE101A01026,5\n"
           "21STCENMGM,21st Century Management Services Limited,BE,03-MAY-1995,10,1,INE253B01015,10\n")

    def tearDown(self):
        scan.set_market("us")

    def test_asx_directory(self):
        kept, counts, _ = scan.build_universe_asx(self.ASX)
        self.assertEqual(kept, [("14D", "1414 Degrees Limited"), ("BHP", "Bhp Group Limited")])
        self.assertEqual(counts["not a plain code"], 1)

    def test_nse_keeps_the_eq_series_only(self):
        kept, counts, _ = scan.build_universe_nse(self.NSE)
        self.assertEqual([s for s, _ in kept], ["M&M", "RELIANCE"])
        self.assertEqual(counts["series BE"], 1)

    def test_universe_command_offline(self):
        d = tempfile.mkdtemp()
        try:
            with open(os.path.join(d, scan.NSE_FILE), "w", encoding="utf-8") as fh:
                fh.write(self.NSE)
            out = os.path.join(d, "u.txt")
            code, o, _ = run(scan, ["universe", "--market", "nse", "--offline", d, "--out", out])
            self.assertEqual(code, 0)
            self.assertIn("Kept 2 NSE stocks in the EQ series", o)
            with open(out, encoding="utf-8") as fh:
                self.assertEqual(fh.read().splitlines()[0], "M&M|Mahindra & Mahindra Limited")
        finally:
            shutil.rmtree(d)


class OrbReplay(unittest.TestCase):
    """The scanner on the real bars of 30 Nov 2026, offline."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        import gzip
        for src in (CPU, AXIS):
            name = os.path.basename(src).replace("-60d5m.json.gz", ".json")
            with gzip.open(src, "rt", encoding="utf-8") as fi, open(os.path.join(self.d, name), "w",
                                                                    encoding="utf-8") as fo:
                fo.write(fi.read())

    def tearDown(self):
        shutil.rmtree(self.d)
        scan.set_market("us")

    def test_asx_breakout(self):
        code, o, _ = run(scan, ["orb", "--market", "asx", "--offline", os.path.join(self.d, "CPU.AX.json"),
                                "--now", "2026-11-30 10:45", "--no-write", "--json"])
        doc = json.loads(o)
        self.assertEqual(code, 0)
        self.assertEqual(doc["market"], "asx")
        self.assertEqual(doc["as_of"], "2026-11-30 10:45 Sydney time")
        h = doc["hits"][0]
        self.assertEqual((h["at"], h["price"], h["or_low"], h["or_high"]), ("10:20 AM", 47.38, 46.88, 47.32))

    def test_nse_breakout_and_wording(self):
        code, o, _ = run(scan, ["orb", "--market", "nse", "--offline", os.path.join(self.d, "AXISBANK.NS.json"),
                                "--now", "2026-11-30 10:00", "--no-write"])
        self.assertEqual(code, 0)
        self.assertIn("Opening-range breakout scan (NSE India), Mon 2026-11-30 10:00 AM IST: "
                      "15-minute range (9:15 to 9:30 AM)", o)
        self.assertIn("9:35 AM  AXISBANK.NS Rs 1,405.40  range 1,386.40 to 1,403.60  +0.13% over", o)

    def test_nse_entries_stop_at_three(self):
        code, _, e = run(scan, ["orb", "--market", "nse", "--offline", os.path.join(self.d, "AXISBANK.NS.json"),
                                "--now", "2026-11-30 15:05", "--no-write"])
        self.assertEqual(code, 1)
        self.assertIn("It is 3:05 PM IST, after 15:00", e)

    def test_too_early_names_the_local_open(self):
        code, _, e = run(scan, ["orb", "--market", "asx", "--offline", os.path.join(self.d, "CPU.AX.json"),
                                "--now", "2026-11-30 10:10", "--no-write"])
        self.assertEqual(code, 1)
        self.assertIn("runs 10:00 to 10:15 AM", e)


class TimeMachine(unittest.TestCase):
    def tearDown(self):
        tm.set_market("us")

    def test_session_lengths(self):
        self.assertEqual(tm.SESSION_BARS, 78)
        tm.set_market("asx")
        self.assertEqual((tm.SESSION_BARS, tm.OPEN_MIN), (72, 600))
        tm.set_market("nse")
        self.assertEqual((tm.SESSION_BARS, tm.OPEN_MIN, tm.CLOSE_MIN), (72, 555, 915))  # ends 15:15, see MARKETS
        self.assertEqual(tm.yahoo_symbol("axisbank"), "AXISBANK.NS")

    def test_nse_replay(self):
        code, o, _ = run(tm, ["run", "--market", "nse", "--symbol", "AXISBANK", "--date", "2026-11-30",
                              "--entry", "1405.40", "--stop", "1395.00", "--target", "1415.80",
                              "--entry-time", "9:35 AM", "--offline", AXIS, "--now", "2026-12-01 09:00", "--json"])
        self.assertEqual(code, 0)
        doc = json.loads(o)
        self.assertEqual(doc["market"], "nse")
        self.assertEqual(doc["mc"]["until"], "15:15")
        self.assertEqual(doc["mc"]["pool_sessions"], 58)
        self.assertEqual((doc["mc"]["p_target"], doc["mc"]["p_stop"]), (0.547, 0.3511))
        h = doc["history"]
        self.assertEqual((h["triggered"], h["target"], h["stop"], h["close"]), (36, 14, 18, 4))
        self.assertTrue(doc["data"]["last_bar"].endswith(" IST"))

    def test_asx_replay(self):
        code, o, _ = run(tm, ["run", "--market", "asx", "--symbol", "CPU", "--date", "2026-11-30",
                              "--entry", "47.38", "--stop", "47.10", "--target", "47.66",
                              "--entry-time", "10:20 AM", "--offline", CPU, "--now", "2026-12-01 09:00"])
        self.assertEqual(code, 0)
        self.assertIn("10:20 AM to 4:00 PM (68 five-minute bars)", o)
        self.assertIn("target first   51.5 %", o)
        self.assertIn("fired 34 times: 10 target, 15 stop, 9 neither", o)

    def test_wrong_market_for_the_data(self):
        code, _, e = run(tm, ["run", "--symbol", "CPU", "--date", "2026-11-30", "--entry", "47.38",
                              "--stop", "47.10", "--target", "47.66", "--entry-time", "10:20 AM",
                              "--offline", CPU, "--now", "2026-12-01 09:00"])
        self.assertEqual(code, 1)
        self.assertIn("the data is for CPU.AX but the plan is for CPU", e)

    def test_market_from_the_plan_file(self):
        d = tempfile.mkdtemp()
        try:
            plan = os.path.join(d, "plan.json")
            with open(plan, "w", encoding="utf-8") as fh:
                json.dump({"market": "asx", "symbol": "CPU", "side": "buy", "date": "2026-11-30", "entry": 47.38,
                           "stop": 47.10, "target": 47.66, "entry_time": "10:20 AM", "setup": "orb"}, fh)
            code, o, _ = run(tm, ["run", "--plan", plan, "--offline", CPU, "--now", "2026-12-01 09:00", "--json"])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(o)["market"], "asx")
        finally:
            shutil.rmtree(d)


if __name__ == "__main__":
    unittest.main()
