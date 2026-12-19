# Plan: Prijašnje kupnje + Trgovine u blizini (council-reviewed, 19. 12. 2026.)

Status: BUILT 19. 12. 2026. (history, nearby stores, §3 fixes; see git log). Kept as the design record. Reviewed by four council seats (backend engineer, UI/UX designer, user panel = average/smart/hurried user, skeptic); chairman verified every blocking finding in the code. Rulings and open items: COUNCIL.md §"19. 12. 2026.". Mock-up of the screens: docs/mock/povijest-karta.html.

## 0. Facts (verified)

- Items: `items/<id>` with name, n, sec, done, doneBy, ean, pn, pc, q, br. No timestamps.
- Any member can tick and delete bought items (`canWrite()` only). Server `apply()` restricts only `bundles`; `COLLECTIONS = (items, bundles, meta)`; one doc ≤ 20 000 bytes; a rejected op rolls back the whole batch and the phone refetches.
- A ticked item often leaves without being deleted: "Odznači kupljeno", typing it again ("Vraćeno na popis"), "Stavi standardni popis". Recording on delete would miss most real purchases.
- Backup exports only `items/*` + `meta/standard`; restore skips other paths. `sw.js` deletes every data file whose `?v=` is not today's price version.
- Stores: cijene.dev `stores.csv` has address + city, no coordinates (2 344 stores, 8 chains). OSMF policies: bulk geocoding of a complete store list with Nominatim is forbidden; apps using tile.openstreetmap.org need permission and a custom User-Agent the WebView cannot set. Overpass (OSM POIs with brand/name) is designed for "all supermarkets of chain X" and returns coordinates.
- Android manifest has no location permission; Capacitor answers the WebView's geolocation prompt once the permission is declared, so no plugin is needed.

## 1. Prijašnje kupnje (purchase history)

### What it is
- Per list (Moj popis / Kućanstvo), a record of every item ticked as bought, with the typical price that day, grouped by day in the UI.

### How it works
- Tick = purchase. `toggle()` to done writes `history/<ts36>` = `{at, by, iid, u, + the standard-list fields (name, n, q, br, ean, pn, pc, sec)}`. One small doc per tick: no 20 KB cap, no two-phone race, SSE already syncs it.
- Untick of that row within 10 minutes deletes the entry (a mistake). Bulk resets ("Odznači kupljeno", typing again, standard list) never touch history.
- "Gotovo s kupnjom" only deletes the ticked items; history is already there. Toast: "Kupnja spremljena: 12 artikala" + Poništi.
- Server: add "history" to `COLLECTIONS`, writable by any member (same as items). Deploy server before the app.
- Cap: newest 1 500 entries per list (about a year), pruned on write via `peek`. Quota errors in `remoteDb.save()` get a toast instead of silence.
- Backup adds `history/*`; restore adds missing ones.
- Price: `u` = `priceOf(v).u` at tick time, the average over selected chains, labelled "prosjek lanaca". Then-vs-now only for exact products (ean/pc) and the "now" shows its date: "tada 1,19 € · 17. 12. 1,29 €".

### Where it lives
- List view: a row under the list, above the tools: "Prijašnje kupnje" / "Zadnja: sub 19. 12. · 12 artikala" (or "Još ništa kupljeno"). Opens a third view with the back arrow, dock hidden.
- Empty list after "Gotovo s kupnjom": "Popis je prazan. Zadnja kupnja: sub 19. 12., 12 artikala." + buttons "Dodaj sve opet", "Prijašnje kupnje".
- Home screen stays as approved (two tiles, profile, settings).

### Screen
- Top: "U prosincu kupljeno za ≈ 212 €" + small "po cjenicima, ne što si platio · 2 bez cijene".
- Search (only when ≥ 2 days): "Traži, npr. kava". Not autofocused.
- Day cards, whole header tappable (≥ 56 px): "sub 19. 12. · 12 artikala · ≈ 38,20 €". Expanded: plain rows (no strike-through), name, n, price, "uzela Mama" in household; a visible "Dodaj" button per row.
- Per day: "Dodaj sve opet" = the standard-list load path (dedupe, one toast "Dodano 9, već na popisu 3" + Poništi). Non-manager in household: "Poslano glavnom članu na odobrenje: 12 stvari".
- Tap a row → small sheet: "Dodaj na popis" (primary), "Obriši iz povijesti" (two-tap + Poništi), "Zatvori". No long press.
- Bottom: "Obriši povijest" (two-tap + Poništi 10 s).
- Empty: "Ovdje ostaje sve što kupiš. U trgovini označi što si uzeo, i to je to."

### Side effect
- Suggestions while typing rank items bought before above generic ones, with "kupljeno 4×".

## 2. Trgovine u blizini (nearby stores)

### What it is
- The nearest stores of the 8 chains as a list with distance and "Vodi me" (turn-by-turn in the phone's maps app). No map tiles in v1; "Prikaži na karti" opens the store in the maps app.

### Data (build step)
- `tools/build_stores.py`: (1) check once whether the cijene.dev v1 API returns store coordinates; if yes, use them. (2) Else Overpass, one query per chain (`shop` + brand/name), matched to `stores.csv` by zipcode + folded street; unmatched stores keep address + city, flag `approx`. No Nominatim. Output `app/data/stores.json` (chain code, name, address, city, zip, lat, lon, approx), ≈ 250 KB, cached by Overpass response in `tools/`.
- Service worker: exempt stores.json from the daily version sweep (or put it in CORE).

### Runtime
- Entry: a row on the home screen under "Moj profil": "Trgovine u blizini" / "Najbliže trgovine i kako doći".
- Before the system prompt, one sentence: "Da nađem trgovine blizu tebe, treba mi lokacija. Ostaje na mobitelu." Buttons "Koristi moju lokaciju" / "Radije upiši grad". The grad/poštanski broj field is always visible, so a denied permission is a normal path, not an error.
- `navigator.geolocation` + two manifest permissions (ACCESS_COARSE/FINE_LOCATION). No plugin. Verify once on the phone.
- List: nearest 20 within 10 km, "Prikaži više" to 25 km. Row: chain badge (full name, e.g. "Konzum"), address, "1,2 km", button "Vodi me". Approx stores: city match only, "≈ lokacija približna", no distance.
- Chips at the top for the 8 chains, all on by default, independent of the price settings.
- "Vodi me": Android `google.navigation:q=lat,lon`, fallback `geo:0,0?q=lat,lon(name)`; web `maps/dir/?api=1&destination=`.
- Offline: stores.json is cached, the list works; the maps app needs internet (its problem). "Radno vrijeme vidiš u Kartama."
- Super ušteda: the k=1 store rows get "· najbliža 1,2 km". No separate "cheapest chain" feature.
- Pins on an in-app map: only if Ivan still wants them after a week of the list. Then a vendored Leaflet with a non-OSM tile provider, full-height behind "Prikaži kartu".

## 3. Fixes to what exists (adopted, small)

- One finish action: "Gotovo s kupnjom (3)" full-width whenever ≥ 1 ticked (replaces "Obriši kupljeno"); "Odznači kupljeno" stays as the secondary. NEEDS IVAN'S OK: yesterday the button showed only when all were bought.
- Tools row → rows with a subline: "Standardni popis" / "Spremi ovaj popis i dodaj ga kad treba"; "Prijašnje kupnje".
- "123" scan button gets a word: "Upiši kod". "Kopiraj što još treba" uses the share sheet (plugin already there), clipboard as fallback.
- Footnote shrinks to one sentence + link "Kako se računa cijena" (opens the existing data dialog). One word for the price kind everywhere: "prosjek".
- List bottom padding = dock height + safe area (price box peeks behind the scan button).
- Settings dialog titled "Postavke" with groups "Lanci za cijene" and "Kopija popisa"; history clearing lives on the history screen.
- Profile row subline "kad budeš u kućanstvu" hidden when not in a household.
- Server: redact `?t=<token>` in `log_message`; document that any member may delete items.
- Restore as a non-manager in the household: count what was really added, no `remove(null)`.
- Deferred: brand chips filtered by product group (mlijeko offers Nivea), unit price €/l, daily price refresh job (goal 4), CSV export.

## 4. Order of work

1. Server: "history" in `COLLECTIONS` + token redaction; test: member batch [delete item, set history] → 200.
2. App: record on tick, 10-minute untick rule, cap, backup/restore, quota toast. Tests on every path.
3. "Prijašnje kupnje" view + list row + empty-list state + merged finish button (after Ivan's OK).
4. Suggestions ranked by history.
5. `tools/build_stores.py` (v1 API check → Overpass), stores.json, SW exemption. Run once.
6. "Trgovine u blizini": home row, location sentence + grad field, chips, list, "Vodi me". Manifest permissions, APK, test on phone.
7. Super ušteda distance.
8. §3 cleanup pass.
