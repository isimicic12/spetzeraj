# How the app works inside

Everything is in `app/index.html`: HTML, then CSS, then one `<script>`. The script is split into
sections marked `/* ---------- name ---------- */`, in this order: constants · small helpers ·
price data · list state (db) · adding by name · item sheet · settings · barcode scanning ·
super ušteda · standardni popis · list actions · db subscription.

## Screens

`#home` (tiles) and `#lview` (the list) live in the same page; `goHome()` / `openList(mode)` toggle them
and `setMode()` picks the storage adapter. `drawHome()` sums both lists from the adapters' `peek(col)`
(current documents without subscribing), so the tiles show totals for the list that is not open too.
Colours are the CSS variables in `:root` (`--pen` terracotta for actions, `--ok` sage for done and
savings, `--acc` brick for destructive and alerts), with dark values through `light-dark()`.

## Storage (Firestore-shaped; two adapters)

`db` is either `localDb()` (the private list, below) or `remoteDb()` (the shared household list, see
"Kućanstvo"); `useDb()` switches between them and the rest of the app does not care which one it talks to.

`localDb()` keeps every document in one localStorage key `kupovina.db` as `{ "items/<id>": doc,
"meta/standard": doc }` and exposes the Firestore-like API the claude.ai artifact database had, so the
app code did not change. Every write rewrites the blob and calls every listener synchronously; the
`storage` event does the same for a second tab or window. `metadata.fromCache` is always false.
Errors are `{code}`: `quota_exceeded` (localStorage full), `invalid_argument` (update of a missing
document), `storage_error` (anything else; in `HARD`). A shared backend later = another object with
these same methods. Calls the app makes:

- `db.collection('items').onSnapshot(next, err)` — live list; `snap.docs[i].id / .exists / .data()`,
  `snap.metadata.fromCache` (true = offline copy, shown as "may not be the newest").
- `db.collection('items').doc()` — new document with a fresh id; then `.set(body)`.
- `db.doc('items/<id>').update(fields)`, `.set(body)` (undo of a delete), `.delete()`.
- `db.doc('meta/standard').set(data)`, `.delete()`, `.onSnapshot(next, err)`.

Errors are objects with a `code`. These mean "stop, retrying won't help" (constant `HARD`):
invalid_argument, quota_exceeded, revoked, not_granted, capability_disabled, capability_removed,
transform_error. Anything else is treated as a bad connection and retried. Writes for one item are
queued and sent one at a time (`patch()` stores pending fields and redraws at once, `flush()` sends them,
`retry()` resends parked ones), so taps never get lost or reordered.

If localStorage cannot be opened (private mode, no space) the page says "Popis se ne može otvoriti na
ovom mobitelu…" and only the prices work.

### Backup copy (settings dialog)

"Spremi kopiju popisa" downloads `popis-za-kupovinu-<date>.json`: `{ app: 'popis-za-kupovinu', v: 1, at,
docs }` where `docs` has the same paths and documents as the store. "Vrati popis iz kopije" reads such a
file and only adds the items that are not on the list (`findDup`) plus the standard list if there is none;
it never deletes, and the toast has Poništi.

### Item document (collection `items`)

| field | meaning |
| --- | --- |
| name | shown name (max 120 characters) |
| qty | free-text quantity from the original paper list, e.g. "2 vreće po 5 kg" |
| note | small note under the name |
| sec | section: povrce, pekara, meso, mlijecno, kolaci, smocnica, pica, kucanstvo, blagajna, ostalo |
| ord | order inside the section (new items use `Date.now()`) |
| done | ticked = in the basket |
| added | added in the app (typed or scanned), not from the original paper list |
| n | count 1–99; price × n goes into the totals |
| q | text used to find the typical price, e.g. "mlijeko 1 l" (falls back to name) |
| br | chosen brand, e.g. "Dukat"; empty = any brand |
| ean | barcode of the exact product (8 or 13 digits) |
| pn | exact product name from the price files |
| pc | that product's prices in the "a329c319" format (kept so the price survives a missing row) |
| tp | typical price in cents saved when the item was typed in; shown only until the price files load |
| src | "ruka" typed in, "sken" scanned |

`clean(id, data)` validates every field when reading; keep that validation when storage changes.

### Standard list (document `meta/standard`)

`{ items: [{name, n, q, br, ean, pn, pc, sec, qty, note}], at: <milliseconds> }`.
Loading it adds only the entries that are not already on the list (`findDup` compares name, ean, brand).

### Per device (localStorage)

`kupovina.db` the list (above) · `kupovina.lanci` chosen chain letters · `kupovina.meta` last meta.json
(used when offline) · `kupovina.zamjena` super ušteda "allow other brands" switch.

## Installable app (app/manifest.webmanifest, app/sw.js)

The service worker is registered at start-up (browsers only run it on HTTPS or localhost). It precaches
the shell (index.html, manifest, icons, vendor/zxing.min.js) with network-first and a 3 s timeout, so a
new version is picked up on the next open and the old one is used without signal. `data/meta.json` is
never intercepted: it names the day, and offline the app uses its `kupovina.meta` copy. Price files with
`?v=<date>` are cache-first in the `data` cache. When the app has loaded a day's files it posts
`{ keep: date }` through `navigator.serviceWorker.ready`; the worker deletes other days and stores any of
that day's three files it is missing (on the first visit they were fetched before it took over).
`navigator.storage.persist()` is requested once; browsers grant it silently for installed apps. Icons:
`python tools/make_icons.py`.

## Price files (app/data, made by tools/build_prices.py)

Load order: `meta.json` (never cached) → `brands.json` → `base.csv` (≈55k rows, 3.3 MB; the app is
usable from here) → `tail.csv` (≈137k rows, 8 MB) in the background. Requests add `?v=<date>`, so a
new day's files are never served from an old cache (there is no unversioned fallback: it could mix days).

Each line: `barcode TAB name TAB prices TAB brand-id` (barcode empty for products without one, such
as fresh food; brand id = index in brands.json, may be empty). Prices like `a329c319` = chain letter +
cents. Letters come from `meta.chains` (don't hard-code them): a Konzum, b Lidl, c Plodine,
d Spar/Interspar, e Kaufland, f Tommy, g Studenac, h Eurospin. A chain's price is the median current
shelf price over its stores (the sale price if lower). Names end with " · Brand" when the brand wasn't
already in the name; weighed products end with "(kg)". `base.csv` = products sold by 2+ chains plus
products without a barcode; `tail.csv` = barcoded products sold by one chain only.

In memory (object `D`): `N` names, `P` price strings, `F` folded names (lower case, no č/ć/š/ž/đ),
`E` barcodes, `B` brand ids, `byEan`, `byName`, `baseN` = number of rows from base.csv.

## Prices shown on the list

- `avgOf(prices, SEL)`: average over the chains chosen in settings (over all chains if none of the
  chosen ones sells it).
- Item with an exact product (ean/pc) → that product's average.
- Otherwise `typical(q, brand)`: search the base rows, keep results within 4 points of the best (max 12),
  take the median of their averages; shown with "≈" as "tipično". With a brand: only that brand's
  products (base and tail).
- Totals: sum of price × n; "u košarici" = ticked, "još" = not ticked.

## Search (`search`, `qTokens`, `scoreW`)

Query and names are folded (no diacritics, lower case). Every query word must match a word of the name:
exact 6 points, prefix 4 or 2, stem 3 or 1 (stem = word without its last vowel, words of 4+ letters),
plus synonyms (`SYN`: krompir→krumpir, orasi→orah…) and a bonus for matching early in the name.
Penalties: a "za/s/sa/od/u/i/na/bez" right before or after the match ("keksi s orasima" is not orasi),
modifiers such as čokoladni/kakao/sojin (`PREMOD`), multipacks ("6x"), pet food unless asked for.
Small bonus for products sold by many chains; shorter names win ties.

## Brand picker and changing an item (`pickRows`, `pickerClick`, item sheet)

For a typed text the picker lists the brands of all matching products from all chains (also chains not
chosen in settings), then the products themselves with price and where they're sold. Picking a brand
stores `br`; picking a product stores `ean`, `pn`, `pc` and `br`. When adding, the item keeps the typed
name; in the item sheet ("Promijeni u drugi proizvod") picking a product also renames the item to it.
Adding something already on the list doesn't duplicate it (`findDup`: same barcode, or same name and
brand): a ticked one goes back on the list, otherwise only the count is updated.

## Barcode scanning

"Skeniraj barkod" opens the live camera (`liveStart`, dialog `#livd`, non-modal so toasts stay tappable)
when `getUserMedia` exists (HTTPS, localhost, or inside the Android app). Frames are decoded in a loop:
BarcodeDetector where the browser has it, else ZXing on a 960 px canvas of the video. Every code goes
to `handleEan`; a code that stays in view is counted once (`liveFound`, 2.5 s after it was last seen),
the phone vibrates on each hit, decoding pauses while the "which item is it" dialog is open, the dialog
fills the screen (`#livd[open]`, `body.scanning` hides the dock), "Iz galerije" (`#gal`, multiple) decodes
each picture with `decode()` and feeds the codes to `handleEan` one at a time, waiting for the match dialog
between them, then shows one summary toast, and the
camera is released on "Gotovo" or when the app goes to the background. "Slikaj umjesto toga" and plain
http fall back to the photo input (`<input type=file accept=image/* capture=environment>`); `decode()`
uses BarcodeDetector if present, else ZXing (pinned 0.21.3, our copy in `app/vendor/`, so it works without
signal) trying several sizes, crops and a rotation. `normEan` turns a 12-digit
UPC-A into EAN-13, `eanOk` checks the check digit; in-store codes starting with 2 have no price.
`handleEan()`: an unticked item with that barcode → tick it; already ticked → offer "+1 kom";
a known product whose name matches unticked items that have no exact product yet → ask which one it
is (`askMatch`, up to 3 choices, or "add as new");
otherwise add it as taken (`addScanned`), with its price, or as "Nepoznat proizvod" without one.

## Super ušteda (`offersFor`, `planAll`, `recommend`)

Per item, candidates = search results within 5 points of the best one, always including the item's own
exact product; with "allow other brands" off, only the item's chosen brand. A candidate counts only if
it has no "different product" word (`DERIV`: keks, čips, namaz, sok… unless the item itself has it) and
its size is within 0.75–1.34× of the reference size (the size typed in the item, else its product's
size, else the most common size among the candidates). Weighed "(kg)" offers are only scaled when the
item states a size. Per chain the cheapest comparable offer wins.
`planAll`: for 1 to 5 stores, try every combination and keep the cheapest (an item a combination can't
supply is counted at its average price), plus "all stores". `recommend`: moves to one more store only
if that saves at least max(3 €, 5 %).

## Kućanstvo (shared household list)

Built on the same storage API: `remoteDb()` mirrors the household's documents from `server/kucanstvo.py`
(standard-library Python, sqlite, server-sent events) into localStorage and queues writes until the server
takes them. Members, codes, the approval flow (bundles), push notifications through ntfy and the server's rules
are described in docs/HOUSEHOLD.md; the API is listed at the bottom of the server file. Items carry `doneBy` (who ticked
them) and `by` (who proposed them) in the household; the private list ignores both.

## Tests (tests/)

Playwright for Python. `helpers.storage_mock` seeds the app's own store (`kupovina.db`) and exposes
`window.__items` (the items collection) and `window.__cols` as live views of it. The three feature
suites block the service worker; `test_pwa.py` lets it install and checks reload, backup/restore and an
offline reload with the network cut. `test_scan.py` starts Chromium with a fake camera showing
dorina.jpg (`launch(p, extra_args)`) and checks the live scanner. `test_server.py` checks the server alone (rules, event stream, push messages caught by a stand-in for
ntfy). `test_household.py` starts the real household server on a free port with a
throw-away database and drives two browser contexts (owner and member) through create, join by link,
send/approve, ticks with "uzeto", "kupljeno" on a waiting bundle, an offline queue and removal. The fixtures are photos of real barcodes: dorina.jpg (EAN-13 3850102113613),
aperol.jpg (vertical EAN-13 8002230000302), squish.jpg (UPC-A 191726887959 → 0191726887959).
