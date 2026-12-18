# Popis za kupovinu — shopping list app

Ivan's personal shopping-list app for Croatian supermarkets. It was built and used as a claude.ai
artifact; this folder is an exact working copy of that version (17. 12. 2026.), moved here so it can
become a standalone app on Ivan's own server. The claude.ai version keeps running separately.

## Working with Ivan
- Ivan writes in English. The app's UI is Croatian: keep every text the user sees in Croatian.
- His standing rule for every feature: follow best practices, make it convenient, make it idiot-proof.
  In practice: no dead ends, clear Croatian messages that say what to do next, two-tap confirm plus
  "Poništi" (undo) for anything destructive, big touch targets, one-handed use on a 360 px wide phone,
  no sideways scrolling, nothing lost on a bad connection.
- He is not a full-time developer: explain choices in plain words and give exact commands to run.
- Ask before anything that costs money or is hard to undo (servers, domains, paid services, deleting data).

## What already works (keep it working)
- Typing items ("2 mlijeko", "jaja", "krumpir 5 kg") with a typical price: median across Konzum, Lidl,
  Plodine, Spar/Interspar, Kaufland, Tommy, Studenac and Eurospin; totals for the list, in the basket, still to buy.
- Brand picker that offers every brand from every chain (e.g. mlijeko → Dukat, Moja Kravica, K Plus, S-Budget…),
  also chains not selected in settings; changing an existing item into an exact product (item sheet).
- Barcode scanning from a photo (EAN-13, EAN-8, UPC-A): ticks the item on the list, or adds an unlisted
  product as already taken, with its price; typing the barcode by hand also works.
- "Super ušteda": the cheapest comparable version of each item, grouped per store, the best 1–5 store
  combinations and what each saves (recommends another store only if it saves at least 3 € or 5 %).
- "Standardni popis": save the current list as a default list and add it back later without duplicates.
- Settings: which chains count for prices (saved per device).

## Folder layout
- `app/index.html` — the whole app: HTML, CSS and vanilla JS in one file, no build step. Only outside
  dependency: ZXing (barcode reader) from jsDelivr, loaded lazily when the phone has no BarcodeDetector.
- `app/data/` — price files (meta.json, base.csv, tail.csv, brands.json). Generated: never edit by hand.
- `tools/build_prices.py` — downloads the newest cijene.dev archive and regenerates app/data safely.
- `tests/` — Playwright browser tests; `tests/run_all.py` runs them all.
- `docs/ARCHITECTURE.md` — how it works inside (storage API, data format, prices, search, scanning,
  super ušteda). Read it before changing any of those.

## Commands (on Windows use `py` instead of `python` if `python` is not found)
- Install once: `python -m pip install -r requirements.txt`
- Tests: `python tests/run_all.py` → must end with `ALL PASSED`. Run them before calling any change done,
  and add checks for every new feature. They start their own local server and use Playwright's Chromium,
  or the installed Chrome or Edge. Screenshots of the last run: `tests/out/`.
- Look at the app: `python -m http.server 8000 --directory app`, then open http://localhost:8000
  (prices and search work there; the list, adding and scanning need storage, see below).
- Refresh prices: `python tools/build_prices.py` (downloads about 370 MB, builds in about a minute,
  needs about 1 GB RAM, skips the download when already up to date, leaves app/data untouched on any error).

## First thing to fix: storage
The list is stored in the claude.ai artifact database: `await window.claude.use('db')` returns a
Firestore-like API (collection `items`, document `meta/standard`, onSnapshot/set/update/delete).
Outside claude.ai `window.claude` doesn't exist, so the page shows prices but says the list can't be opened.
Every storage call is in a few functions: `listen`/`onSnap`, `patch`/`flush`, `create`, `remove`,
`writeTpl`/`loadTpl`/`listenTpl`, the "clear bought" handler and the start-up block at the end of the script.
Put them behind one small storage module, keep the document shapes from docs/ARCHITECTURE.md, keep the
offline-safe behaviour (queued writes, undo), and update the fake in `tests/helpers.py` to match.

## Goals for the standalone version (agree the order and details with Ivan first)
1. Storage outside claude.ai. Decide with Ivan: only his phone (IndexedDB) or shared with family on
   several phones (a small API on his server with SQLite, or a hosted database such as Supabase).
2. Installable PWA that works offline in the shop: manifest, service worker caching index.html and app/data.
3. Live camera scanning (getUserMedia + BarcodeDetector, ZXing fallback); needs HTTPS (localhost is fine
   for testing). Keep the photo method as a fallback.
4. Daily price refresh on the server: run `tools/build_prices.py` on a schedule (cron or a systemd timer on
   Linux, Task Scheduler on Windows). cijene.dev publishes each day's archive in the afternoon or evening,
   so schedule it for late evening.
5. Hosting: domain + HTTPS (for example Caddy, which gets certificates automatically).
Later, optional: prices of one chosen store (needs a free cijene.dev v1 API key), price history.

## Price data rules
Prices come from cijene.dev daily archives: free for non-commercial use, which this personal app is.
Selling the app, showing ads or using it in a business needs their paid plan, so tell Ivan before
anything like that. Download at most once a day and keep the clear User-Agent the script sends.

## When Ivan's first message is just "start"
1. Read docs/ARCHITECTURE.md.
2. If this folder is not a git repository yet: `git init`, then commit everything with the message
   "Starting point: version from the Claude artifact (17. 12. 2026.)". If Git or Python is missing,
   give Ivan the exact install command (winget) and wait for him.
3. Install the requirements and run `python tests/run_all.py`; report the result in one line.
4. Ask Ivan, in one short message, what decides the plan: who uses the list (only him, or family on
   several phones), what server he has (system, always on, domain or not), and whether the app must
   work without internet in the shop.
5. Propose a short step-by-step plan for the goals above and wait for his OK before changing code.
