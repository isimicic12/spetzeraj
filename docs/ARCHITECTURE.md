# How the app works inside

Everything is in `app/index.html`: HTML, then CSS, then one `<script>`. The script is split into
sections marked `/* ---------- name ---------- */`, in this order: constants · small helpers ·
price data · list state (db) · adding by name · item sheet · settings · barcode scanning ·
super ušteda · standardni popis · list actions · db subscription.

## Storage today (claude.ai artifact database)

`const db = await window.claude.use('db')` gives a Firestore-like database shared by everyone who
opens the artifact. Calls the app makes:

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

Other claude.ai-only bits: `window.claude.hot` keeps a half-typed item across page updates (can be
dropped), and `<claude-header>` is claude.ai's page header element (replace with a normal `<header>`).
Without `window.claude` the page says "Popis se ovdje ne može otvoriti. Otvori ga u aplikaciji Claude…".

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

`kupovina.lanci` chosen chain letters · `kupovina.meta` last meta.json (fallback when offline) ·
`kupovina.zamjena` super ušteda "allow other brands" switch.

## Price files (app/data, made by tools/build_prices.py)

Load order: `meta.json` (never cached) → `brands.json` → `base.csv` (≈55k rows, 3.3 MB; the app is
usable from here) → `tail.csv` (≈137k rows, 8 MB) in the background. Requests add `?v=<date>`, so a
new day's files are never served from an old cache.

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

A photo input (`<input type=file accept=image/* capture=environment>`), because the claude.ai sandbox
blocks the live camera. `decode()` uses the browser's BarcodeDetector if present, else ZXing (pinned
0.21.3, loaded from jsDelivr) trying several sizes, crops and a rotation. `normEan` turns a 12-digit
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

## Tests (tests/)

Playwright for Python. `helpers.storage_mock` fakes the database API and exposes `window.__items`
(the items collection) and `window.__cols` so tests can check what was saved. ZXing is served from
`tests/vendor`. The fixtures are photos of real barcodes: dorina.jpg (EAN-13 3850102113613),
aperol.jpg (vertical EAN-13 8002230000302), squish.jpg (UPC-A 191726887959 → 0191726887959).
