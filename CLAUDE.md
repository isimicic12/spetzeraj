# Popis za kupovinu — shopping list app

Ivan's personal shopping-list app for Croatian supermarkets. It was built and used as a claude.ai
artifact; on 18. 12. 2026. this copy was made standalone (list stored on the phone, installable PWA,
offline in the shop). The claude.ai version keeps running separately. Decisions and why: COUNCIL.md.

## Working with Ivan
- Ivan writes in English. The app's UI is Croatian: keep every text the user sees in Croatian.
- His standing rule for every feature: follow best practices, make it convenient, make it idiot-proof.
  In practice: no dead ends, clear Croatian messages that say what to do next, two-tap confirm plus
  "Poništi" (undo) for anything destructive, big touch targets, one-handed use on a 360 px wide phone,
  no sideways scrolling, nothing lost on a bad connection.
- He is not a full-time developer: explain choices in plain words and give exact commands to run.
- Ask before anything that costs money or is hard to undo (servers, domains, paid services, deleting data).

## What already works (keep it working)
- Home screen first: two tiles ("Moj popis", "Kućanstvo", each with what is still to buy, the household
  one with a badge for bundles waiting), a "Moj profil" row and the settings button top right. A back
  arrow returns from a list. The scan button on the home screen opens the list used last.
- Look: warm, soft palette (cream page, sand cards, terracotta actions, sage for ticked and savings, brick
  for delete and alerts; CSS variables at the top of app/index.html, dark variants via light-dark()), the
  phone's own font. Ivan chose this over the earlier blue; every text/background pair is at least 4.5:1.
- Typing items ("2 mlijeko", "jaja", "krumpir 5 kg") with a typical price: median across Konzum, Lidl,
  Plodine, Spar/Interspar, Kaufland, Tommy, Studenac and Eurospin; totals for the list, in the basket, still to buy.
- Brand picker that offers every brand from every chain (e.g. mlijeko → Dukat, Moja Kravica, K Plus, S-Budget…),
  also chains not selected in settings; changing an existing item into an exact product (item sheet).
- Barcode scanning with the live camera, one product after another (EAN-13, EAN-8, UPC-A): ticks the item on
  the list, or adds an unlisted product as already taken, with its price. The scanner fills the screen and
  hides the scan buttons while open; "Iz galerije" reads several photos at once (one summary at the end),
  "Slikaj" takes one photo, and typing the barcode by hand also works.
- "Super ušteda": the cheapest comparable version of each item, grouped per store, the best 1–5 store
  combinations and what each saves (recommends another store only if it saves at least 3 € or 5 %).
- "Standardni popis": save the current list as a default list and add it back later without duplicates.
- Settings: which chains count for prices (saved per device); backup copy of the list as a JSON file and
  restore from it (restore only adds what is missing).
- The list is stored on the phone (localStorage, key `kupovina.db`) behind a Firestore-shaped `localDb()`.
- Kućanstvo (household): a shared list on Ivan's own server (`server/kucanstvo.py`), next to the private one.
  Create with a name, join with a 6-character code or link, tags per member (mama, tata, susjeda…), the main
  member approves what others send ("Mama (Ana) šalje 3 stvari"), "kupljeno" while waiting, "uzeto: Mama" on
  ticks, offline queue, push notifications through the ntfy app (sent items, verdicts), and "Predaja popisa":
  the main member hands the list to one member for 4 h / until tomorrow / until taken back, the server ends it
  on time and tells both phones. Details and the API: docs/HOUSEHOLD.md.
- Installable PWA: `app/manifest.webmanifest`, `app/sw.js` (app shell cached, price files cached per day,
  meta.json always from the network). Needs HTTPS or localhost to be active; over plain http the app still works.

## Folder layout
- `app/index.html` — the whole app: HTML, CSS and vanilla JS in one file, no build step. Only outside
  dependency: ZXing (barcode reader) in `app/vendor/`, loaded lazily when the phone has no BarcodeDetector.
- `app/sw.js`, `app/manifest.webmanifest`, `app/icon-*.png` (drawn by `tools/make_icons.py`) — the PWA bits.
- `app/data/` — price files (meta.json, base.csv, tail.csv, brands.json). Generated: never edit by hand,
  and never commit regenerated files automatically (11 MB a day would bloat the repository).
- `tools/build_prices.py` — downloads the newest cijene.dev archive and regenerates app/data safely.
- `server/kucanstvo.py` — the household server: serves `app/` plus the JSON API, standard library only, data
  in `server/kucanstvo.sqlite` (not in git). Runs on the PC now, meant for a Raspberry Pi later.
- `android/`, `capacitor.config.json`, `package.json` — the Android app: the same `app/` packed into an APK by
  Capacitor, no server needed. How to build and install it: docs/ANDROID.md.
- `tests/` — Playwright browser tests; `tests/run_all.py` runs them all.
- `docs/ARCHITECTURE.md` — how it works inside (storage API, data format, prices, search, scanning,
  super ušteda). Read it before changing any of those.

## Commands (on Windows use `py` instead of `python` if `python` is not found)
- Install once: `python -m pip install -r requirements.txt`
- Tests: `python tests/run_all.py` → must end with `ALL PASSED`. Run them before calling any change done,
  and add checks for every new feature. They start their own local server and use Playwright's Chromium,
  or the installed Chrome or Edge. Screenshots of the last run: `tests/out/`.
- Run the app with the household server: `python server/kucanstvo.py` (add `--bind 0.0.0.0` for the
  network), then open http://127.0.0.1:8000 (everything works there; only installing and offline use need
  HTTPS). `python -m http.server 8000 --directory app` still serves the private list alone.
- Android APK: `npm run android:apk` → `android/app/build/outputs/apk/debug/app-debug.apk` (docs/ANDROID.md).
- Refresh prices: `python tools/build_prices.py` (downloads about 370 MB, builds in about a minute,
  needs about 1 GB RAM, skips the download when already up to date, leaves app/data untouched on any error).

## Storage
The list lives on the phone: `localDb()` in app/index.html keeps every document under one localStorage
key (`kupovina.db`: `items/<id>` and `meta/standard`) and exposes the same Firestore-shaped API the
claude.ai database had (collection/doc/onSnapshot/set/update/delete, `snap.metadata.fromCache`, errors as
`{code}`: `quota_exceeded`, `invalid_argument`, `storage_error`). All app code and the tests talk to that
API only, so a shared backend later is one more adapter with the same ten methods. `tests/helpers.py`
seeds that key and reads it back through `window.__items` / `window.__cols`.

## Goals for the standalone version (agree the order and details with Ivan first)
1. Done: storage on the phone, backup/restore, PWA shell, and the shared household list on Ivan's own
   server (he chose that over Firebase so everything stays under his control; Pi later).
2. Done: manifest + service worker. Active only on HTTPS or localhost, so it needs goal 5 to matter.
3. Done: live camera scanning (getUserMedia + BarcodeDetector, ZXing fallback), continuous; photo kept as
   fallback and used automatically on plain http.
4. Done on the PC (19. 12. 2026.): the Task Scheduler job "Popis za kupovinu - cijene" runs
   `tools/refresh_prices.cmd` daily at 22:30 (log: logs/cijene.log). The server serves `/data/` gzipped with
   CORS, and the Android app loads prices from the household server, its built-in copy as fallback. On the
   Pi: the same script from cron, late evening (cijene.dev publishes the day's archive in the afternoon).
5. Hosting: domain + HTTPS (for example Caddy, which gets certificates automatically).
Later, optional: prices of one chosen store (needs a free cijene.dev v1 API key), price history.

## Price data rules
Prices come from cijene.dev daily archives: free for non-commercial use, which this personal app is.
Selling the app, showing ads or using it in a business needs their paid plan, so tell Ivan before
anything like that. Download at most once a day and keep the clear User-Agent the script sends.

## When Ivan's first message is just "start"
1. Read docs/ARCHITECTURE.md and COUNCIL.md (its "Open items" list is what still needs Ivan).
2. If Git or Python is missing, give Ivan the exact install command (winget) and wait for him.
3. Install the requirements and run `python tests/run_all.py`; report the result in one line.
4. Ask Ivan, in one short message, the open items: when the server moves to the Raspberry Pi (HTTPS in
   front of it), the daily price job, and whether the claude.ai list should be re-typed once.
5. Propose a short step-by-step plan and wait for his OK before changing code.

To try it on the phone today: `python server/kucanstvo.py --bind 0.0.0.0` on the PC, phone on the same
Wi-Fi opens `http://<pc-ip>:8000` (or the dev tunnel address, see docs/ANDROID.md). List, prices, the
household and photo scanning work there; install, offline and the live camera need HTTPS.
