# Council decision log — standalone Android version

Date: 18. 12. 2026. Brief: take the claude.ai artifact and make it a real app on Ivan's Android phone, with the least new code. Four independent read-only seats reviewed CLAUDE.md goals 1–5; the chairman (senior Android developer) verified the findings in the code and ruled on conflicts. Decisions only; transcripts are not kept.

| Seat | Lens |
|---|---|
| Android platform engineer | PWA vs TWA vs Capacitor vs native, Chrome/Samsung Internet behaviour, camera, storage eviction |
| Web / offline engineer | storage module seam, IndexedDB vs localStorage, service worker and cache strategy, tests |
| Mobile UX (house rules) | Croatian copy, idiot-proof flows, undo, data loss, offline states |
| Skeptic | scope, what not to build, what gives Ivan a working phone app this week |

## 1. Consensus (adopted as is)

- **Delivery = installed PWA from Chrome, nothing else.** TWA/Bubblewrap needs Node + JDK + Android SDK, a signing key and a 25 USD Play account for only a store listing; Capacitor's WebView has no BarcodeDetector so scanning would get worse; native Kotlin is a rewrite of 1600 working lines.
- **Keep the Firestore-shaped storage API as the seam** (`collection().onSnapshot/doc()`, `doc().set/update/delete/onSnapshot`, `snap.metadata.fromCache`, `err.code`). The app's write queue, undo and `clean()` validation transfer unchanged, 27 test assertions keep working, and a later shared backend implements the same ~10 methods.
- **Normalise error codes.** Browser storage throws `DOMException`s with `.name`, not `.code`; `soft()` would treat them as "bad connection" and retry forever. The adapter throws only `quota_exceeded`, `invalid_argument` (update of a missing doc) and a new hard code `storage_error`.
- **Vendor ZXing** from tests/vendor into app/vendor; the jsDelivr copy fails offline in the shop on phones without BarcodeDetector.
- **Remove every claude.ai leftover:** `<claude-header>` → `<header>`, `window.claude.hot`, the `claude:export` listener, `meta name="claude:search"`, the "open it in Claude" dead end.
- **Do not precache the 11 MB of prices at install** (a slow connection would fail the whole install). Precache only the shell; price files go into a runtime cache keyed by their full `?v=<date>` URL and old dates are deleted once the new day's files have loaded.
- **meta.json is always network**, never served from the service worker cache; offline the app already falls back to the copy in localStorage.
- **Delete the unversioned fallback in `getText`:** behind a cache it could silently mix yesterday's base.csv with today's brands.json (brand ids are row indices).
- **Call `navigator.storage.persist()`** once; granted silently on an installed PWA.
- **Photo scanning stays** as is until HTTPS exists; live camera needs it anyway.
- **Price files are committed once, never automatically** (daily 11 MB commits would bloat the repository by GBs per year).

## 2. Rulings on conflicts

| # | Conflict | Ruling | Why |
|---|---|---|---|
| R1 | IndexedDB (Android, Web, UX) vs localStorage (Skeptic) | **localStorage**, one key `kupovina.db` holding `{ "items/<id>": doc, "meta/standard": doc }` | Under 200 items is under 100 KB. Synchronous, no transactions or schema versions, the `storage` event gives multi-tab sync for free, and eviction rules are identical per origin. A server adapter later is a JSON upload either way. |
| R2 | Ship manifest + service worker now (Android, Web, UX) vs defer until HTTPS (Skeptic) | **Ship now** | About 50 lines, inert over plain http, testable on localhost in Playwright, and it makes the app installable and offline-capable the day Ivan picks a host. |
| R3 | JSON backup now (UX: blocking) vs before family sharing (Web) vs not mentioned (Skeptic) | **Now**, "Spremi kopiju popisa" / "Vrati popis iz kopije" in settings | Local-only storage means clearing site data deletes the only copy; "nothing lost" is a house rule. Restore only adds what is missing (never deletes), so it needs no confirm; it has Poništi. |
| R4 | Custom install prompt (UX) vs one-line hint (Android) | **Neither**: Chrome and Samsung Internet show their own install UI | Zero code; `beforeinstallprompt` is unreliable on Samsung Internet anyway. |
| R5 | Note when `persist()` is denied (UX) vs silent (Android) | **Silent `persist()`, plus a static line in settings** saying the list lives only on this phone, next to the backup buttons | A plain tab always denies, so the note would nag every first-time user. |
| R6 | Drop the `parked`/retry code as dead (UX) vs keep (Skeptic, Web) | **Keep** | Harmless now, needed again the moment a shared backend exists. |
| R7 | Update toast "Nova verzija, osvježi" (UX) vs network-first index.html (Web) | **Network-first with cache fallback, no toast** | index.html is small; a reload mid-shopping could lose queued writes. |
| R8 | `light-dark()` fallback colours for old Samsung Internet (Android) | **Add** | One CSS line; without it old browsers render black on white. |
| R9 | Scan polish: "Čitam barkod…" toast, 8 s tail cap (UX) | **Deferred**, open item | Not part of the plan under review; cheap to do later. |

## 2a. Overruled by Ivan the same day

Ivan wants a real Android app, not a browser install. Ruling: **Capacitor**, the one wrapper the Android
seat accepted as workable, because it packs `app/` and the prices into the APK (no server, no tunnel,
works offline by construction) and keeps the photo scanning path. TWA stays rejected (needs a hosted HTTPS
origin and a Play account); native Kotlin stays rejected. Details: docs/ANDROID.md.

Also at Ivan's request the same day: **live, continuous camera scanning** (R9's deferral and goal 3 brought
forward). Done with `getUserMedia` plus the existing decoders, no plugin; the photo stays as fallback.

- **Family sharing on his own server, not Firebase** (18. 12. 2026.): Ivan wants everything under his
  control and plans a Raspberry Pi, so `server/kucanstvo.py` (standard library, sqlite, server-sent events)
  replaces the Firebase option. Built with approval bundles, tags, offline queue; docs/HOUSEHOLD.md.

- **Home screen and warm palette** (18. 12. 2026.): Ivan asked for a home screen with the two lists and a
  profile entry (tiles with totals) and for warm, soft colours instead of the blue; sources on colour
  psychology agree warm tones read as inviting while red reads as urgent, so terracotta for actions, sage
  for "done" and savings, brick only for destructive actions. Contrast checked at AA for both modes.

## 3. Open items for Ivan (nothing here is decided for him)

- **Hosting with HTTPS:** free static host (GitHub Pages or Cloudflare Pages, 11 MB is fine) vs his own server with Caddy and a domain (about 10 EUR/year). Unlocks install, offline mode, live camera and use away from home. Until then: `python -m http.server 8000 --directory app` on the PC and the phone on the same Wi-Fi opens `http://<pc-ip>:8000`.
- **Family sharing: done** on his own server (docs/HOUSEHOLD.md). Still open: HTTPS in front of it when it moves to the Pi.
- **The claude.ai list is not migrated.** The standalone list starts empty; "Standardni popis" is the practical way to seed it once.
- **Publishing app/data on a public URL redistributes cijene.dev data**: check their non-commercial terms once, or keep the site unlisted.
- **Google Fonts: dropped** (18. 12. 2026.). Ivan found the web fonts ugly (slashed zeros, handwritten title, huge fallback title offline); the app now uses the phone's own font. Nothing loads from Google any more.
- Server cache headers once hosted: `no-cache` for index.html, sw.js, manifest and data/meta.json; `immutable` for versioned data files.
- Later: scan polish (R9: tail-load cap), daily price refresh job, price history.

---

# Council, round 3 — 19. 12. 2026.: purchase history, nearby stores, review of the app

Brief: Ivan asked for a plan (no code) for purchase history and a map of nearby stores, judged through the eyes of a backend engineer, a UI/UX designer, an average / smart / hurried user and a skeptic, plus a review of the app as it is. Plan: docs/PLAN-povijest-karta.md. Mock-up: docs/mock/povijest-karta.html.

| Seat | Lens |
|---|---|
| Backend / software engineer | data model, sync batches, server rules, storage limits, geocoding sources |
| UI/UX designer (house rules) | entry points, hierarchy, copy, touch targets, states |
| User panel | average parent, price-savvy user, hurried user with glasses off |
| Skeptic | scope, OSMF policies, what to cut, real-world failure |

## 1. Consensus (adopted as is)
- History and store data live behind the existing storage seam (`history/*` docs, static `stores.json`): no new endpoints.
- Record purchases when an item is ticked, not when it is deleted; three common flows untick without deleting (verified: "Odznači sve", typing again, standard list).
- Any member may write history, the same as items; a manager-only rule would reject a member's whole batch and un-do their deletes on their phone (verified in `apply()` and `flushQ()`).
- Backup/restore and the service worker need explicit history/stores handling (verified: backup exports items + standard list only; `sw.js` sweeps other `?v=`).
- Entry points off the tools row: history as a row under the list and in the empty-list state; stores as a row on the home screen. Home tiles stay as Ivan approved.
- Totals are labelled as catalogue averages, with "N bez cijene"; one word for the price kind ("prosjek").
- "Vodi me" is navigation, not a pin. Pre-permission sentence; city/zip field always visible.
- Cut: Leaflet + OSM tiles (policy forbids app use without permission; WebView cannot set the User-Agent), Nominatim bulk geocoding (policy), separate "cheapest chain" screen (Super ušteda k=1 already is that; add distance there), `@capacitor/geolocation` (manifest permissions + `navigator.geolocation` suffice, verify on phone).

## 2. Rulings on conflicts
| # | Conflict | Ruling | Why |
|---|---|---|---|
| 1 | History granularity: per-day doc (plan), per clearing event (backend), per tick (skeptic) | One doc per tick | No 20 KB cap, no two-phone read-modify-write race, undo = delete one doc; grouped by day in the UI |
| 2 | Untick removes the entry (symmetry) vs "Odznači sve" must keep it | Single-row untick within 10 min removes; bulk resets never touch history | Mistakes are quick and single; a reset after shopping is not a refund |
| 3 | History entry on home (users) vs in list view (UX) | List view row + empty-list state | History is per list; home stays the approved three things |
| 4 | Chain filter follows price settings (plan) vs own chips (users) | Own chips, all 8 on by default | A chain unticked for prices months ago must not vanish from the map |
| 5 | Merge "Obriši kupljeno" into "Gotovo s kupnjom (n)" at ≥1 ticked (UX, users) vs keep all-bought rule Ivan approved | Recommended, open item for Ivan | Changes behaviour he chose yesterday |
| 6 | Geocode misses: hide (plan) vs zip centroid "≈" (backend) vs no Nominatim at all (skeptic) | Overpass only; unmatched stores listed by city without distance, flagged "približna" | Policy-clean, honest, no wrong "Vodi me" |
| 7 | Then-vs-now price | Exact products only, "now" carries its date | Averages compared to averages read as a receipt; APK prices are install-day prices |
| 8 | Cap: 400 days (plan) vs 90–120 days vs ~150 events | Newest 1 500 tick docs per list | ≈ a year for a family; localStorage rewrites stay small |

## 3. Open items for Ivan
- OK to show "Gotovo s kupnjom (n)" whenever at least one item is ticked, replacing "Obriši kupljeno"?
- Pins on an in-app map: not in v1. Decide after a week with the list + "Vodi me"; if yes, a tile provider other than openstreetmap.org (free tiers exist, usually need a key).
- Daily price refresh (goal 4) before any "today's price" wording in history.
- Server token redaction and "any member may delete items" documented: small, will do in the cleanup pass.
