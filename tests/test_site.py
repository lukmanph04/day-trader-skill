"""Tickflare's standalone website: build_site.py and the server setup script. Offline."""

import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout

from _load import load, ROOT

site = load(os.path.join("tickflare", "site"), "build_site")


class BuildSite(unittest.TestCase):
    def setUp(self):
        self.src, self.out = tempfile.mkdtemp(), tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.src)
        shutil.rmtree(self.out)

    def write(self, names):
        for n in names:
            with open(os.path.join(self.src, n + ".json"), "w", encoding="utf-8") as fh:
                json.dump({"rows": [{"market": "US", "n": 1}], "meta": []}, fh)

    def test_builds_page_shim_and_data(self):
        self.write(site.DATASETS)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(site.main(["build_site.py", self.src, self.out]), 0)
        html = open(os.path.join(self.out, "index.html"), encoding="utf-8").read()
        self.assertTrue(html.startswith("<!DOCTYPE html>"))
        self.assertIn('<script src="dash.js"></script>', html)
        self.assertIn("dash.draw('shortlist'", html)
        self.assertIn('dash.start(["setups", "markets", "backtest", "drift", "shortlist", "news", "history"])', html)
        self.assertIn("noindex", html)
        shim = open(os.path.join(self.out, "dash.js"), encoding="utf-8").read()
        for api in ("calc:", "draw:", "start:", "data,"):
            self.assertIn(api, shim)
        self.assertEqual(sorted(os.listdir(os.path.join(self.out, "data"))), sorted(d + ".json" for d in site.DATASETS))

    def test_missing_data_stops(self):
        self.write(site.DATASETS[:-1])
        with self.assertRaises(SystemExit) as cm:
            site.main(["build_site.py", self.src, self.out])
        self.assertIn("history", str(cm.exception))

    def test_every_page_source_is_served(self):
        page = open(site.PAGE, encoding="utf-8").read()
        calcs = {"bt_summary", "drift_test"}
        import re
        used = set(re.findall(r"dash\.data\('([a-z_]+)'\)", page))
        self.assertTrue(used)
        self.assertLessEqual(used - calcs, set(site.DATASETS))


class SetupScript(unittest.TestCase):
    def test_never_sets_secrets(self):
        sh = open(os.path.join(ROOT, "tickflare", "site", "setup_server.sh"), encoding="utf-8").read()
        self.assertNotIn("htpasswd -b", sh)  # the password is typed by the owner, never scripted
        self.assertNotIn("certbot --nginx -d", sh.split("echo")[0])  # HTTPS is the owner's step
        self.assertIn("auth_basic_user_file", sh)
        self.assertIn("30 22 * * 1-5", sh)


if __name__ == "__main__":
    unittest.main()
