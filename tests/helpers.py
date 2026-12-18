"""Shared pieces for the browser tests.

- a local web server for app/ on a free port (nothing to start by hand)
- a seed for the app's own storage (localStorage key kupovina.db) and live views of it for the checks
- the original 14-item list as test data
- a browser that works on Windows, macOS and Linux: Playwright's own Chromium if installed,
  else the installed Google Chrome, else Microsoft Edge (always present on Windows),
  or the browser in the CHROME_PATH environment variable
"""
import functools, http.server, json, os, sys, threading
from pathlib import Path
from playwright.async_api import async_playwright  # noqa: F401  (re-exported for the tests)

for _s in (sys.stdout, sys.stderr):  # Windows consoles: never crash on a Croatian letter
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
APP = ROOT / "app"
FIX = HERE / "fixtures"           # barcode photos used by the scan tests
OUT = HERE / "out"                # screenshots from the last run (not kept in git)
OUT.mkdir(exist_ok=True)


def start_server():
    """Serve app/ from 127.0.0.1 on a free port in a background thread; returns the page URL."""
    class Quiet(http.server.SimpleHTTPRequestHandler):
        extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                          ".js": "application/javascript", ".json": "application/json",
                          ".csv": "text/plain; charset=utf-8", ".html": "text/html; charset=utf-8",
                          ".webmanifest": "application/manifest+json"}

        def log_message(self, *args):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(APP)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{httpd.server_address[1]}/index.html"


async def launch(p, extra_args=()):
    """Start a headless browser, trying the options in the order described at the top.
    extra_args: more Chromium flags, e.g. a fake camera (see test_scan.py)."""
    args = (["--no-sandbox"] if sys.platform.startswith("linux") and os.geteuid() == 0 else []) + list(extra_args)
    tries = [{}, {"channel": "chrome"}, {"channel": "msedge"}]
    if os.environ.get("CHROME_PATH"):
        tries.insert(0, {"executable_path": os.environ["CHROME_PATH"]})
    last = None
    for opt in tries:
        try:
            return await p.chromium.launch(args=args, **opt)
        except Exception as e:  # not installed - try the next one
            last = e
    raise SystemExit("No browser found for the tests. Run:  python -m playwright install chromium\n" + str(last)[:400])


def seed_items():
    """The original handwritten list (14 items), as stored by the app."""
    S = [("krompir", "Krompir", "2 vreće po 5 kg", "", "povrce", 10), ("odojak", "Odojak", "1 kg", "", "meso", 20),
         ("mlijeko", "Mlijeko", "3 l", "", "mlijecno", 30), ("grcki-jogurt", "Grčki jogurt", "250 ml", "", "mlijecno", 31),
         ("maslac", "Maslac", "3 kom", "Provjeri: broj je na papiru prepravljen, možda 2.", "mlijecno", 32),
         ("margarin", "Margarin", "", "", "mlijecno", 33), ("cokolada-za-kuhanje", "Čokolada za kuhanje", "", "", "kolaci", 40),
         ("bijela-cokolada", "Bijela čokolada za kuhanje", "", "", "kolaci", 41), ("orasi", "Orasi", "", "", "kolaci", 42),
         ("makaroni", "Makaroni", "", "", "smocnica", 50), ("kava", "Kava", "", "", "smocnica", 51),
         ("keksi", "Keksi", "", "", "smocnica", 52), ("vrece-za-smece", "Vreće za smeće", "", "", "kucanstvo", 60),
         ("cigarete", "Cigarete", "", "", "blagajna", 70)]
    return {i: {"name": n, "qty": q, "note": no, "sec": s, "ord": o, "done": False, "added": False} for i, n, q, no, s, o in S}


def storage_mock(seed, extra=None):
    """Init script that seeds the app's own storage (localStorage key kupovina.db, one entry per document path,
    only when it is still empty) and exposes window.__items / __store (the 'items' collection) and window.__cols
    as live Maps read from it, so tests can check what was saved."""
    docs = {"items/" + i: d for i, d in seed.items()}
    for c, col in (extra or {}).items():
        docs.update({c + "/" + i: d for i, d in col.items()})
    return """
(() => {
  if (!localStorage.getItem('kupovina.db')) localStorage.setItem('kupovina.db', %s);
  const all = () => JSON.parse(localStorage.getItem('kupovina.db') || '{}');
  const col = c => new Map(Object.entries(all()).filter(([p]) => p.startsWith(c + '/')).map(([p, d]) => [p.slice(c.length + 1), d]));
  Object.defineProperty(window, '__items', { get: () => col('items') });
  Object.defineProperty(window, '__store', { get: () => col('items') });
  Object.defineProperty(window, '__cols', { get: () => { const m = new Map(); for (const p of Object.keys(all())) { const c = p.split('/')[0]; if (!m.has(c)) m.set(c, col(c)); } return m; } });
})();
""" % json.dumps(json.dumps(docs, ensure_ascii=False))


def run_standalone(main):
    """Run one test file on its own:  python tests/test_main.py"""
    import asyncio
    fails = asyncio.run(main(start_server()))
    print("\nFAILURES:", fails or "none")
    return 1 if fails else 0
