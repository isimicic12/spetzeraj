"""Shared pieces for the browser tests.

- a local web server for app/ on a free port (nothing to start by hand)
- a stand-in for the claude.ai storage API (window.claude.use('db')) that the app uses today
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
ZX = (HERE / "vendor" / "zxing.min.js").read_bytes()   # served instead of the CDN copy, so tests work offline


def start_server():
    """Serve app/ from 127.0.0.1 on a free port in a background thread; returns the page URL."""
    class Quiet(http.server.SimpleHTTPRequestHandler):
        extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                          ".js": "application/javascript", ".json": "application/json",
                          ".csv": "text/plain; charset=utf-8", ".html": "text/html; charset=utf-8"}

        def log_message(self, *args):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(APP)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{httpd.server_address[1]}/index.html"


async def launch(p):
    """Start a headless browser, trying the options in the order described at the top."""
    args = ["--no-sandbox"] if sys.platform.startswith("linux") and os.geteuid() == 0 else []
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
    """Init script that fakes window.claude.use('db') (collections of docs, onSnapshot, set/update/delete).
    The test reads the data back through window.__items (the 'items' collection) and window.__cols."""
    data = {"items": seed}
    if extra:
        data.update(extra)
    return """
(() => {
  const cols = new Map(Object.entries(%s).map(([c, docs]) => [c, new Map(Object.entries(docs))]));
  const colOf = c => { if (!cols.has(c)) cols.set(c, new Map()); return cols.get(c); };
  const cl = new Map(), dl = new Map();
  const dsnap = (id, d) => ({ id, exists: !!d, data: () => d ? Object.freeze({...d}) : undefined, metadata: {fromCache:false, hasPendingWrites:false} });
  const qsnap = c => { const m = colOf(c); return { docs: [...m.keys()].sort().map(id => dsnap(id, m.get(id))), size: m.size, empty: !m.size, metadata: {fromCache:false, hasPendingWrites:false}, docChanges: () => [] }; };
  const emit = (c, id) => { (cl.get(c) || []).forEach(f => f(qsnap(c))); (dl.get(c + '/' + id) || []).forEach(f => f(dsnap(id, colOf(c).get(id)))); };
  const ref = (c, id) => ({ id, path: c + '/' + id,
    update: async d => { const m = colOf(c); if (!m.has(id)) throw {code:'invalid_argument', message:'x'}; m.set(id, {...m.get(id), ...d}); emit(c, id); await new Promise(r=>setTimeout(r,30)); },
    set: async d => { colOf(c).set(id, JSON.parse(JSON.stringify(d))); emit(c, id); await new Promise(r=>setTimeout(r,15)); },
    delete: async () => { colOf(c).delete(id); emit(c, id); },
    get: async () => dsnap(id, colOf(c).get(id)),
    onSnapshot: (next, err) => { const k = c + '/' + id; if (!dl.has(k)) dl.set(k, new Set()); dl.get(k).add(next); setTimeout(() => next(dsnap(id, colOf(c).get(id))), 60); return () => dl.get(k).delete(next); } });
  const db = {
    collection: c => ({ path: c, doc: id => ref(c, id || 'm' + Math.random().toString(36).slice(2, 10)),
      onSnapshot: (next, err) => { if (!cl.has(c)) cl.set(c, new Set()); cl.get(c).add(next); setTimeout(() => next(qsnap(c)), 100); return () => cl.get(c).delete(next); } }),
    doc: p => { const [c, id] = p.split('/'); return ref(c, id); }
  };
  window.__cols = cols;
  window.__items = colOf("items"); window.__store = window.__items;
  window.claude = { use: async n => n === 'db' ? db : null };
})();
""" % json.dumps(data, ensure_ascii=False)


def run_standalone(main):
    """Run one test file on its own:  python tests/test_main.py"""
    import asyncio
    fails = asyncio.run(main(start_server()))
    print("\nFAILURES:", fails or "none")
    return 1 if fails else 0
