# Household sharing (kućanstvo)

Built 18. 12. 2026. from Ivan's description. Runs on Ivan's own server (`server/kucanstvo.py`, standard
library only): on the PC now, on a Raspberry Pi later, nothing outside his control. Firebase was the
alternative and was turned down for that reason.

## What the user gets

- **Two lists on every phone.** "Moj popis" is the private list (on the phone, no account, no internet
  needed). "Kućanstvo" is the shared one. The switch under the title flips between them; prices, brands,
  scanning, Super ušteda and Standardni popis work the same on both (the household has its own standard list).
- **Create a household.** Kućanstvo → "Napravi novo kućanstvo": name it, your name, your tag. You are the
  main member (glavni član). You get a 6-character code, an invite link and, if the server has `segno`
  installed, a QR code; "Podijeli pozivnicu" sends it through WhatsApp or any app.
- **Join.** Open the link (the app opens with the code filled in) or Kućanstvo → "Pridruži se postojećem"
  and type the code or paste the link; then your name and a tag (mama, tata, baka, susjeda… or anything).
  No account, no password. The Android app also asks for the server address the first time, because it
  cannot know it; the link carries it.
- **Members.** The people icon next to the switch lists everyone with their tags. The main member changes
  tags, removes members and can issue a new code (the old one stops working). Everyone can change their own tag.
- **Everyone adds, the main member approves.** The main member's additions go straight on the list. Other
  members' additions collect in a "Za slanje" card until they tap "Pošalji"; the main member then sees
  "Mama (Ana) šalje 3 stvari" with a checkbox per item, "Dodaj odabrano na popis" and "Odbij". Accepted items
  go through the usual price flow. A badge on the "Kućanstvo" button counts bundles waiting.
- **"Kupljeno".** While a bundle is waiting, the sender can mark any item "kupljeno": it leaves the bundle
  and never reaches the list. Once items are on the shared list, ticking one shows "uzeto: Mama (Ana)" to
  everyone else, so nobody buys it twice.
- **Offline in the shop.** Ticks and edits apply at once on the phone and queue in localStorage; a note says
  how many changes wait. They are sent when the connection is back; the shared list is also cached on the
  phone, so it opens with no signal.
- **Notifications.** "Uključi obavijesti" in the Kućanstvo dialog: the main member's phone buzzes when
  someone sends items for approval, a member's phone when the verdict comes, app closed or not. Needs the
  free ntfy app once (three steps shown in the dialog, with a test button).
- **Handing the list over (predaja popisa).** Somebody else goes shopping? In the Kućanstvo dialog the main
  member picks a member and a duration (4 hours, until tomorrow evening, or until taken back) and taps
  "Predaj popis". That member is the deputy (zamjenik): their additions go straight on the list and they
  approve what others send, exactly like the main member, who keeps every right too. The home tile and the
  dialog show who runs the list and until when; the deputy has "Vrati popis", the main member too. When the
  time runs out the server ends it by itself and both phones get a push. One deputy at a time.
- **Leaving.** A member leaves with "Napusti kućanstvo" (private list stays, rejoin with the code). The main
  member's button is "Obriši kućanstvo": deletes the shared list for everyone, two taps, no undo.

## How it works inside

**Server** (`server/kucanstvo.py`): `ThreadingHTTPServer` + sqlite (WAL). Serves `app/` as static files and
`/api/…`. Every household has a growing revision number and a table of documents (`items/<id>`,
`bundles/<id>`, `meta/standard`), deleted ones kept as tombstones so every phone hears about deletions.
Phones send operations (`set`, `update` = merge fields, `delete`) in one transaction and receive every
document changed since the revision they have, live over server-sent events (`/events?since=…`, a `: ping`
every 25 s). A member is a phone: joining stores a random token (hashed) and returns it once. Rules: a
member reads and writes items and meta, and only their own bundles; the owner also writes other bundles
(accept/decline), members and the code. CORS is open because the Android app runs from its own origin.
The API is listed at the bottom of the file.

**Client** (`remoteDb()` in app/index.html): the same ten-method API as `localDb()`, over a mirror of the
household's documents in localStorage (`kupovina.kuc.cache.<hid>`) and a write queue
(`kupovina.kuc.q.<hid>`). Writes apply to the mirror and emit immediately, then post in batches of 50;
4xx answers drop the batch and refetch everything (the server knows better), 401 means "removed from the
household" and the phone forgets it. `kupovina.kuc` holds the membership (`url, hid, uid, token, owner,
name`), `kupovina.mode` which list is shown. Switching lists (`useDb`) unsubscribes everything and
re-subscribes on the other adapter, so the rest of the app did not change.

**Bundles** are documents `bundles/<id>`: `{from, status: draft|pending|accepted|declined, at,
items: [tplEntry + bought], n}`. `create()` routes a non-owner's new item into their draft bundle
instead of `items`; accepting creates the items (dedup against the list, typical price looked up,
bought ones ticked with `doneBy`).

**Deputy.** `households.deputy` + `deputy_until` (ms, 0 = open-ended). `POST /api/h/<hid>/deputy {uid, until}`
(owner), `DELETE` (owner or the deputy). The server's "may manage" check is owner-or-active-deputy; a sweep
thread (every 30 s) clears expired hand-overs, bumps the revision so phones refresh, and pushes to both. The
app mirrors it as `isManager()`; `isOwner()` stays for members, codes and deleting the household.

**Notifications** go through [ntfy](https://ntfy.sh) (open source, no account; `--ntfy` points the
server at a self-hosted ntfy later). In the Kućanstvo dialog, "Uključi obavijesti" makes the phone a random
topic (`popis-…`, stored only for that member, never shown to others) and lists the steps: install the ntfy
app, open the subscribe link, send a test. The server posts a message when a bundle turns `pending` (to the
owner: "Šimičići: Mama (Ana) šalje 2 stvari na odobrenje · Jaja, Kruh") and when it turns `accepted` or
`declined` (to the sender). Nobody is notified of their own action. Tapping the notification opens the
Android app (`popis://` scheme in the manifest). The message text is visible to the ntfy server, so a
self-hosted ntfy is the end state; the topic name is the only secret.

## Running the server

- PC, today: `python server/kucanstvo.py --bind 0.0.0.0 --port 8000` (or the default 127.0.0.1 behind the
  dev tunnel). Data: `server/kucanstvo.sqlite` (ignored by git; back it up by copying the file).
  `pip install segno` for QR codes in the invite.
- Raspberry Pi, later: copy the folder, same command under a systemd service, Caddy in front for HTTPS
  (the camera and the install prompt need HTTPS; the API itself does not). The tunnel address today is
  the "server address" the Android app asks for; it changes when the server moves, and then every phone
  re-joins with a new link (one tap each).

## Not in scope (say if wanted)
Multiple households per phone; comments on items; per-member spending; price alerts; iOS; promoting
a second approver (one field on the server); push without the ntfy app (would need Firebase Cloud Messaging).
