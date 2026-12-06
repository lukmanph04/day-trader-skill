"""Turn Tickflare's page into a standalone website (no Claude artifact runtime needed).

usage: python build_site.py <data_dir> <out_dir>

Reads tickflare/page/index.html and the 7 data files in <data_dir> (setups, markets, backtest,
drift, shortlist, news, history; each {rows, meta}, as refresh.py writes them) and writes
<out_dir>/index.html, <out_dir>/dash.js and <out_dir>/data/<id>.json.
dash.js is a small stand-in for the artifact runtime: dash.data, dash.calc and dash.draw.
Serve <out_dir> with any web server (tickflare/site/SERVER.md sets up nginx with a login and HTTPS).
"""
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "..", "page", "index.html")
DATASETS = ["setups", "markets", "backtest", "drift", "shortlist", "news", "history"]
D3 = "https://cdn.jsdelivr.net/npm/d3@7.9.0/dist/d3.min.js"

HEAD = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>Tickflare</title>
<style>
:root { --font-anthropic-sans: 'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif; --font-anthropic-serif: 'Cormorant Garamond', Georgia, serif; }
html, body { margin: 0; background: #0c0e13; }
</style>
<script src="%s"></script>
<script src="dash.js"></script>
</head>
<body>
<div id="dash-root">
""" % D3

TAIL = """
</div>
<script>dash.start(%s);</script>
</body>
</html>
"""

SHIM = r"""// Stand-in for the Claude artifact runtime used by Tickflare's page.
window.dash = (function () {
  const sets = {}, calcs = {}, draws = {};
  const data = (name) => {
    if (calcs[name]) {
      const ins = calcs[name].inputs.map(data);
      if (ins.some((d) => d.status === 'error')) return { status: 'error', data: [] };
      if (ins.some((d) => d.status !== 'ok')) return { status: 'loading', data: [] };
      try { return { status: 'ok', data: calcs[name].fn(...ins.map((d) => d.data)) }; } catch (e) { console.error(e); return { status: 'error', data: [] }; }
    }
    return sets[name] || { status: 'loading', data: [] };
  };
  const run = (name) => document.querySelectorAll('[data-draw="' + name + '"]').forEach((el) => {
    try { draws[name](el); } catch (e) { console.error(name, e); }
  });
  return {
    data,
    calc: (name, spec) => { calcs[name] = spec; },
    draw: (name, fn) => { if (fn) draws[name] = fn; else if (draws[name]) run(name); },
    start: (ids) => {
      const all = () => Object.keys(draws).forEach(run);
      all();
      ids.forEach((id) => fetch('data/' + id + '.json', { cache: 'no-cache' })
        .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
        .then((j) => { sets[id] = { status: 'ok', data: j.rows || [], meta: j.meta || [] }; })
        .catch(() => { sets[id] = { status: 'error', data: [] }; })
        .finally(all));
    },
  };
})();
"""


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    src, out = argv[1], argv[2]
    os.makedirs(os.path.join(out, "data"), exist_ok=True)
    missing = [d for d in DATASETS if not os.path.exists(os.path.join(src, d + ".json"))]
    if missing:
        sys.exit("missing data files in %s: %s" % (src, ", ".join(missing)))
    for d in DATASETS:
        json.load(open(os.path.join(src, d + ".json"), encoding="utf-8"))  # must parse
        shutil.copyfile(os.path.join(src, d + ".json"), os.path.join(out, "data", d + ".json"))
    page = open(PAGE, encoding="utf-8").read()
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(HEAD + page + TAIL % json.dumps(DATASETS))
    with open(os.path.join(out, "dash.js"), "w", encoding="utf-8") as fh:
        fh.write(SHIM)
    print("Wrote the Tickflare site to %s (%d data files)" % (out, len(DATASETS)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
