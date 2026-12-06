"""--market uk / eu in trader-scanner, trader-timemachine and Tickflare's backtest. Offline."""

import datetime
import io
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

from _load import load, ROOT

scan = load("trader-scanner", "scan")
tm = load("trader-timemachine", "timemachine")
DT = datetime.datetime

FTSE = """<html><body><table class="wikitable"><tr><th>Year</th><th>Return</th></tr><tr><td>2024</td><td>5.7%</td></tr></table>
<table class="wikitable sortable" id="constituents"><tr><th>Company</th><th>Ticker</th><th>ISIN[35]</th></tr>
<tr><td>3i</td><td>III</td><td>GB00B1YW4409</td></tr><tr><td>BT Group</td><td>BT.A</td><td>GB0030913577</td></tr>
<tr><td>HSBC</td><td>HSBA</td><td>GB0005405286</td></tr><tr><td>Rolls-Royce Holdings</td><td>RR.</td><td>GB00B63H8491</td></tr>
<tr><td>Unilever</td><td>ULVR</td><td>GB00B10RZP78</td></tr><tr><td>WPP</td><td>WPP</td><td>JE00B8KF9B49</td></tr></table></body></html>"""
FTSE250 = FTSE.replace("3i</td><td>III", "3i Infrastructure</td><td>3IN")
DAX = """<table><tr><th>Ticker</th><th>Logo</th><th>Company</th></tr>
<tr><td>ADS.DE</td><td></td><td>Adidas</td></tr><tr><td>SAP.DE</td><td></td><td>SAP</td></tr>
<tr><td>AIR.PA</td><td></td><td>Airbus</td></tr><tr><td>NOKIA.HE</td><td></td><td>Nokia</td></tr>
<tr><td>ENEL.MI</td><td></td><td>Enel</td></tr><tr><td>NOVO-B.CO</td><td></td><td>Novo Nordisk</td></tr></table>"""


def run(mod, argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = mod.main(argv)
    return code, out.getvalue(), err.getvalue()


class Clock(unittest.TestCase):
    def tearDown(self):
        scan.set_market("us")
        tm.set_market("us")

    def test_london_summer_time(self):
        scan.set_market("uk")
        # BST: last Sunday of March (29 Mar 2026) to last Sunday of October (25 Oct 2026), at 01:00 UTC
        self.assertEqual(scan.eastern_offset(DT(2026, 3, 29, 0, 59)), 0)
        self.assertEqual(scan.eastern_offset(DT(2026, 3, 29, 1, 0)), 1)
        self.assertEqual(scan.eastern_offset(DT(2026, 10, 25, 0, 59)), 1)
        self.assertEqual(scan.eastern_offset(DT(2026, 10, 25, 1, 0)), 0)
        self.assertEqual(scan.eastern_to_utc(DT(2026, 7, 1, 8, 0)), DT(2026, 7, 1, 7, 0))
        self.assertEqual(scan.eastern_to_utc(DT(2026, 12, 4, 8, 0)), DT(2026, 12, 4, 8, 0))

    def test_frankfurt_is_an_hour_ahead_of_london(self):
        scan.set_market("eu")
        self.assertEqual(scan.eastern_offset(DT(2026, 7, 1, 12)), 2)
        self.assertEqual(scan.eastern_offset(DT(2026, 12, 4, 12)), 1)
        self.assertEqual(scan.eastern_offset(DT(2027, 3, 28, 1, 0)), 2)  # last Sunday of March 2027
        tm.set_market("eu")
        self.assertEqual(tm.eastern_offset(DT(2026, 7, 1, 12)), 2)

    def test_sessions_and_holidays(self):
        scan.set_market("uk")
        self.assertEqual(scan.session(datetime.date(2026, 12, 4)), (datetime.time(8, 0), datetime.time(16, 30)))
        self.assertEqual(scan.session(datetime.date(2026, 12, 24))[1], datetime.time(12, 30))
        self.assertEqual(scan.trading_day(datetime.date(2026, 12, 28)), (False, "LSE holiday: Boxing Day (substitute)"))
        scan.set_market("eu")
        self.assertEqual(scan.session(datetime.date(2026, 12, 4)), (datetime.time(9, 0), datetime.time(17, 30)))
        self.assertEqual(scan.trading_day(datetime.date(2026, 5, 1)), (False, "EU market holiday: Labour Day"))

    def test_yahoo_tickers(self):
        scan.set_market("uk")
        self.assertEqual(scan.to_yahoo("hsba"), "HSBA.L")
        self.assertEqual(scan.to_yahoo("BT-A"), "BT-A.L")
        scan.set_market("eu")
        self.assertEqual(scan.to_yahoo("sap.de"), "SAP.DE")
        tm.set_market("eu")
        self.assertEqual(tm.yahoo_symbol("AIR.PA"), "AIR.PA")
        tm.set_market("uk")
        self.assertEqual(tm.yahoo_symbol("ulvr"), "ULVR.L")

    def test_session_lengths(self):
        tm.set_market("uk")
        self.assertEqual((tm.SESSION_BARS, tm.OPEN_MIN), (102, 480))
        tm.set_market("eu")
        self.assertEqual((tm.SESSION_BARS, tm.OPEN_MIN), (102, 540))


class Universe(unittest.TestCase):
    def tearDown(self):
        scan.set_market("us")

    def test_ftse_tables(self):
        kept, counts, _ = scan.build_universe_uk([FTSE, FTSE250])
        syms = [s for s, _ in kept]
        self.assertEqual(syms, ["3IN", "BT-A", "HSBA", "III", "RR", "ULVR", "WPP"])
        self.assertEqual(counts["in two indices"], 5)
        self.assertIn(("BT-A", "BT Group"), kept)

    def test_eu_keeps_suffixes_and_cet_exchanges(self):
        kept, counts, _ = scan.build_universe_eu([DAX])
        self.assertEqual([s for s, _ in kept], ["ADS.DE", "AIR.PA", "ENEL.MI", "NOKIA.HE", "SAP.DE"])
        self.assertEqual(counts["other exchange"], 1)  # Copenhagen trades other hours

    def test_no_ticker_table(self):
        with self.assertRaises(scan.ScanError):
            scan.index_members("<table><tr><th>Year</th></tr><tr><td>1</td></tr></table>")

    def test_universe_command_offline(self):
        d = tempfile.mkdtemp()
        try:
            for page, text in (("FTSE_100_Index", FTSE), ("FTSE_250_Index", FTSE250)):
                with open(os.path.join(d, page + ".html"), "w", encoding="utf-8") as fh:
                    fh.write(text)
            out = os.path.join(d, "u.txt")
            code, o, _ = run(scan, ["universe", "--market", "uk", "--offline", d, "--out", out])
            self.assertEqual(code, 0)
            self.assertIn("Kept 7 FTSE 350 stocks", o)
            with open(out, encoding="utf-8") as fh:
                self.assertEqual(fh.read().splitlines()[0], "3IN|3i Infrastructure")
        finally:
            shutil.rmtree(d)


class Backtest(unittest.TestCase):
    def clock(self, market):
        with open(os.path.join(ROOT, "tickflare", "backtest.py"), encoding="utf-8") as fh:
            src = fh.read().split("data = {}")[0]
        ns, argv = {}, sys.argv
        sys.argv = ["backtest.py", ".", os.devnull, "20", "0.001", market]
        try:
            exec(compile(src, "backtest.py", "exec"), ns)
        finally:
            sys.argv = argv
        return ns

    def test_european_clocks(self):
        def utc(*a):
            return datetime.datetime(*a, tzinfo=datetime.timezone.utc).timestamp()
        uk, eu = self.clock("uk"), self.clock("eu")
        self.assertEqual((uk["OPEN_MIN"], uk["NBARS"]), (480, 102))
        self.assertEqual(uk["OFFSET"](utc(2026, 3, 29, 0, 59)), 0)
        self.assertEqual(uk["OFFSET"](utc(2026, 3, 29, 1)), 1)
        self.assertEqual(eu["OFFSET"](utc(2026, 10, 25, 1)), 1)
        self.assertEqual(eu["OFFSET"](utc(2026, 10, 25, 0, 59)), 2)


if __name__ == "__main__":
    unittest.main()
