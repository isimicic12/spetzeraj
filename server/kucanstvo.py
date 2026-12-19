"""Popis za kupovinu - the household server (kućanstvo).

Serves the app (../app) and a small JSON API for shared household lists. Standard library only, so the
same file runs on the PC today and on a Raspberry Pi tomorrow:

    python server/kucanstvo.py                 # http://127.0.0.1:8000, data in server/kucanstvo.sqlite
    python server/kucanstvo.py --bind 0.0.0.0 --port 8000 --db /var/lib/popis/kucanstvo.sqlite

Model: every household has a stream of documents (items/<id>, bundles/<id>, meta/standard) with a growing
revision number. Phones write operations (set/update/delete) and read every document changed since the
revision they have, live over server-sent events. Deleted documents stay as tombstones so every phone
hears about the deletion. Members are phones: joining with the household code gives the phone a token;
no accounts, no passwords. docs/HOUSEHOLD.md explains the flows; the API is listed at the bottom.
"""
import re
import argparse, base64, functools, gzip, hashlib, http.server, io, json, os, secrets, sqlite3, sys, threading, time, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent / "app"
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I: the code is read out loud and typed
COLLECTIONS = ("items", "bundles", "meta", "history")  # any member may write items and history (ticks, deletes); bundles are checked below
TOKEN_Q = re.compile(r"([?&]t=)[^&\s\"]+")


def redact(s):
    """Hide the member token the event stream carries in its URL, so it never lands in a log."""
    return TOKEN_Q.sub(r"\1…", s)
MAX_BODY = 200_000  # bytes per request; a bundle of 50 items is about 5 KB
GZ = {}  # gzipped price files: (path, mtime, size) -> bytes
NO_CACHE = ("/", "/index.html", "/sw.js", "/manifest.webmanifest", "/data/meta.json")
NTFY = "https://ntfy.sh"  # push notifications go through ntfy (open source); --ntfy points at a self-hosted one later
TOPIC_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

try:  # optional: a QR picture of the invite link, if `pip install segno` was done
    import segno
except ImportError:
    segno = None


class Store:
    """All database access, one connection per thread, one write at a time."""

    def __init__(self, path, ntfy=NTFY):
        self.path = str(path)
        self.ntfy = ntfy.rstrip("/")
        self.lock = threading.Lock()
        self.cond = threading.Condition()  # wakes event streams when a household changed
        self.local = threading.local()
        with self.conn() as c:
            c.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS households(hid TEXT PRIMARY KEY, name TEXT, owner TEXT, code TEXT UNIQUE, rev INTEGER NOT NULL DEFAULT 0, created INTEGER);
            CREATE TABLE IF NOT EXISTS members(hid TEXT, uid TEXT, token TEXT UNIQUE, name TEXT, tag TEXT, joined INTEGER, PRIMARY KEY(hid, uid));
            CREATE TABLE IF NOT EXISTS docs(hid TEXT, path TEXT, rev INTEGER, body TEXT, by TEXT, at INTEGER, PRIMARY KEY(hid, path));
            CREATE INDEX IF NOT EXISTS docs_rev ON docs(hid, rev);
            """)
            for col in ("ALTER TABLE members ADD COLUMN ntfy TEXT",  # databases made before push notifications
                        "ALTER TABLE households ADD COLUMN deputy TEXT",  # ... and before the hand-over (zamjenik)
                        "ALTER TABLE households ADD COLUMN deputy_until INTEGER"):
                try:
                    c.execute(col)
                except sqlite3.OperationalError:
                    pass

    def conn(self):
        c = getattr(self.local, "c", None)
        if c is None:
            c = self.local.c = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
            c.row_factory = sqlite3.Row
        return c

    @staticmethod
    def h(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def new_code(self, c):
        while True:
            code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
            if not c.execute("SELECT 1 FROM households WHERE code=?", (code,)).fetchone():
                return code

    def add_member(self, c, hid, name, tag):
        uid, token = secrets.token_urlsafe(9), secrets.token_urlsafe(24)
        c.execute("INSERT INTO members(hid, uid, token, name, tag, joined) VALUES(?,?,?,?,?,?)", (hid, uid, self.h(token), name, tag, now()))
        return uid, token

    def create(self, name, member):
        with self.lock:
            c = self.conn()
            hid = secrets.token_urlsafe(9)
            code = self.new_code(c)
            c.execute("BEGIN")
            uid, token = self.add_member(c, hid, member["name"], member["tag"])
            c.execute("INSERT INTO households(hid, name, owner, code, rev, created) VALUES(?,?,?,?,0,?)", (hid, name, uid, code, now()))
            c.execute("COMMIT")
            return {"hid": hid, "code": code, "uid": uid, "token": token, "name": name}

    def join(self, code, name, tag):
        with self.lock:
            c = self.conn()
            h = c.execute("SELECT * FROM households WHERE code=?", (code.upper().strip(),)).fetchone()
            if not h:
                return None
            uid, token = self.add_member(c, h["hid"], name, tag)
            self.touch(c, h["hid"])  # members changed: tell the phones
            return {"hid": h["hid"], "uid": uid, "token": token, "name": h["name"]}

    def auth(self, token, hid):
        if not token:
            return None
        m = self.conn().execute("SELECT * FROM members WHERE token=? AND hid=?", (self.h(token), hid)).fetchone()
        return m

    def household(self, hid, me):
        c = self.conn()
        h = c.execute("SELECT * FROM households WHERE hid=?", (hid,)).fetchone()
        ms = c.execute("SELECT uid, name, tag, joined, ntfy FROM members WHERE hid=? ORDER BY joined", (hid,)).fetchall()
        out = []
        for m in ms:
            d = dict(m)
            if d["uid"] != me:
                d.pop("ntfy")  # a member's push topic is theirs alone
            out.append(d)
        dep = {"uid": h["deputy"], "until": h["deputy_until"] or 0} if h["deputy"] and (not h["deputy_until"] or h["deputy_until"] > now()) else None
        return {"hid": hid, "name": h["name"], "owner": h["owner"], "code": h["code"], "rev": h["rev"], "me": me, "members": out, "deputy": dep}

    def is_manager(self, h, uid):
        """The owner, or the deputy while the hand-over lasts."""
        return uid == h["owner"] or (h["deputy"] is not None and h["deputy"]["uid"] == uid)

    def set_deputy(self, hid, uid, until, actor):
        """Hand the list to a member (uid) until a time (ms; 0 = until taken back), or take it back (uid None)."""
        with self.lock:
            c = self.conn()
            old = c.execute("SELECT deputy, deputy_until FROM households WHERE hid=?", (hid,)).fetchone()
            if uid and not c.execute("SELECT 1 FROM members WHERE hid=? AND uid=?", (hid, uid)).fetchone():
                return False
            c.execute("UPDATE households SET deputy=?, deputy_until=? WHERE hid=?", (uid, until if uid else None, hid))
            self.touch(c, hid)
        threading.Thread(target=self.notify_deputy, args=(hid, actor, old["deputy"] if old else None, uid, until, "set"), daemon=True).start()
        return True

    def sweep(self):
        """Every so often: hand-overs whose time ran out end, both phones hear about it."""
        c = self.conn()
        rows = c.execute("SELECT hid, deputy, deputy_until FROM households WHERE deputy IS NOT NULL AND deputy_until > 0 AND deputy_until <= ?", (now(),)).fetchall()
        for r in rows:
            with self.lock:
                c.execute("UPDATE households SET deputy=NULL, deputy_until=NULL WHERE hid=? AND deputy=?", (r["hid"], r["deputy"]))
                self.touch(c, r["hid"])
            self.notify_deputy(r["hid"], None, r["deputy"], None, 0, "expired")

    def notify_deputy(self, hid, actor, old_uid, new_uid, until, why):
        try:
            h = self.household(hid, "")
        except Exception:
            return
        topics = {m["uid"]: m["ntfy"] for m in self.conn().execute("SELECT uid, ntfy FROM members WHERE hid=?", (hid,)).fetchall()}
        names = {m["uid"]: (m["tag"].capitalize() + (" (" + m["name"] + ")" if m["name"] and m["name"].lower() != m["tag"].lower() else "")) if m["tag"] else m["name"] for m in h["members"]}
        owner = h["owner"]
        when = ("do " + time.strftime("%H:%M", time.localtime(until / 1000))) if until else "dok ga ne vrati"
        msgs = []  # (to, title, text)
        if new_uid and new_uid != actor:
            msgs.append((new_uid, f"{names.get(owner, 'Glavni član')} ti predaje popis", f"Vodiš zajednički popis {when}: odobravaš što drugi pošalju."))
        if old_uid and old_uid != new_uid:
            if why == "expired":
                msgs.append((old_uid, "Vrijeme je isteklo", f"Popis opet vodi {names.get(owner, 'glavni član')}."))
                msgs.append((owner, f"{names.get(old_uid, 'Zamjenik')} više ne vodi popis", "Vrijeme predaje je isteklo."))
            elif actor == old_uid:
                msgs.append((owner, f"{names.get(old_uid, 'Zamjenik')} ti vraća popis", "Opet ti odobravaš što drugi pošalju."))
            else:
                msgs.append((old_uid, f"Popis opet vodi {names.get(owner, 'glavni član')}", "Hvala na vođenju."))
        for to, title, text in msgs:
            if to and topics.get(to):
                post_ntfy(self.ntfy + "/" + topics[to], h["name"] + ": " + title, text)

    def touch(self, c, hid):
        """Bump the household revision (inside the caller's lock) and wake the event streams."""
        c.execute("UPDATE households SET rev=rev+1 WHERE hid=?", (hid,))
        with self.cond:
            self.cond.notify_all()

    def regen_code(self, hid):
        with self.lock:
            c = self.conn()
            code = self.new_code(c)
            c.execute("UPDATE households SET code=? WHERE hid=?", (code, hid))
            self.touch(c, hid)
            return code

    def set_member(self, hid, uid, fields):
        with self.lock:
            c = self.conn()
            if not c.execute("SELECT 1 FROM members WHERE hid=? AND uid=?", (hid, uid)).fetchone():
                return False
            if "name" in fields:
                c.execute("UPDATE members SET name=? WHERE hid=? AND uid=?", (fields["name"], hid, uid))
            if "tag" in fields:
                c.execute("UPDATE members SET tag=? WHERE hid=? AND uid=?", (fields["tag"], hid, uid))
            if "ntfy" in fields:
                c.execute("UPDATE members SET ntfy=? WHERE hid=? AND uid=?", (fields["ntfy"] or None, hid, uid))
            self.touch(c, hid)
            return True

    def remove_member(self, hid, uid):
        with self.lock:
            c = self.conn()
            n = c.execute("DELETE FROM members WHERE hid=? AND uid=?", (hid, uid)).rowcount
            self.touch(c, hid)
            return n > 0

    def changes(self, hid, since):
        c = self.conn()
        rev = c.execute("SELECT rev FROM households WHERE hid=?", (hid,)).fetchone()
        if not rev:
            return None
        rows = c.execute("SELECT path, body, rev FROM docs WHERE hid=? AND rev>? ORDER BY rev", (hid, since)).fetchall()
        return {"rev": rev["rev"], "docs": [{"path": r["path"], "body": json.loads(r["body"]) if r["body"] else None, "rev": r["rev"]} for r in rows]}

    def apply(self, hid, uid, owner, ops):
        """Apply a phone's operations in one transaction; `owner` here means "may manage" (owner or deputy).
        Returns (rev, None) or (None, error message)."""
        events = []  # bundle status changes worth a push notification
        with self.lock:
            c = self.conn()
            c.execute("BEGIN")
            try:
                rev = c.execute("SELECT rev FROM households WHERE hid=?", (hid,)).fetchone()["rev"] + 1
                for op in ops:
                    path = op.get("path", "")
                    col, _, did = path.partition("/")
                    if col not in COLLECTIONS or not did or "/" in did or len(path) > 120:
                        raise ValueError("bad path " + path[:40])
                    row = c.execute("SELECT body FROM docs WHERE hid=? AND path=?", (hid, path)).fetchone()
                    old = json.loads(row["body"]) if row and row["body"] else None
                    kind = op.get("op")
                    if kind == "set":
                        body = op.get("body")
                        if not isinstance(body, dict):
                            raise ValueError("set needs a body")
                    elif kind == "update":
                        if old is None:
                            continue  # deleted meanwhile: nothing to update, not an error
                        if not isinstance(op.get("body"), dict):
                            raise ValueError("update needs fields")
                        body = {**old, **op["body"]}
                    elif kind == "delete":
                        body = None
                    else:
                        raise ValueError("unknown op")
                    if col == "bundles" and not owner:  # a member may only touch their own bundle, and never decide on it
                        frm = (body or old or {}).get("from")
                        if (old is not None and old.get("from") != uid) or (body is not None and frm != uid):
                            raise PermissionError("not your bundle")
                        if body is not None and body.get("status") in ("accepted", "declined"):
                            raise PermissionError("only the main member decides")
                    if col == "members":
                        raise PermissionError("members are not documents")
                    if body is not None and len(json.dumps(body)) > 20_000:
                        raise ValueError("document too large")
                    if col == "bundles" and body is not None and body.get("status") != (old or {}).get("status"):
                        events.append(((old or {}).get("status"), body))
                    c.execute("INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)", (hid, path, rev, json.dumps(body, ensure_ascii=False) if body is not None else None, uid, now()))
                c.execute("UPDATE households SET rev=? WHERE hid=?", (rev, hid))
                c.execute("COMMIT")
            except (ValueError, PermissionError) as e:
                c.execute("ROLLBACK")
                return None, (403 if isinstance(e, PermissionError) else 400, str(e))
            except Exception:
                c.execute("ROLLBACK")
                raise
        with self.cond:
            self.cond.notify_all()
        if events:
            threading.Thread(target=self.notify, args=(hid, uid, events), daemon=True).start()
        return rev, None

    def notify(self, hid, actor, events):
        """Push through ntfy: the owner hears about a bundle sent for approval, the sender about the verdict."""
        try:
            h = self.household(hid, "")
        except Exception:
            return
        topics = {m["uid"]: m["ntfy"] for m in self.conn().execute("SELECT uid, ntfy FROM members WHERE hid=?", (hid,)).fetchall()}
        names = {m["uid"]: (m["tag"].capitalize() + (" (" + m["name"] + ")" if m["name"] and m["name"].lower() != m["tag"].lower() else "")) if m["tag"] else m["name"] for m in h["members"]}
        for old, b in events:
            items = [str(t.get("name", "")) for t in b.get("items", []) if isinstance(t, dict)]
            n = len(items)
            stv = f"{n} stvar" if n == 1 else f"{n} stvari"
            frm = b.get("from")
            if b.get("status") == "pending" and old != "pending":
                to, title, text = h["owner"], f"{names.get(frm, 'Netko')} šalje {stv} na odobrenje", ", ".join(items)
            elif b.get("status") == "accepted" and old == "pending":
                to, title, text = frm, f"Odobreno: {stv} je na zajedničkom popisu", ", ".join(items)
            elif b.get("status") == "declined" and old == "pending":
                to, title, text = frm, "Nije dodano na popis", ", ".join(items)
            else:
                continue
            if to and to != actor and topics.get(to):
                post_ntfy(self.ntfy + "/" + topics[to], h["name"] + ": " + title, text)

    def push_test(self, hid, uid):
        row = self.conn().execute("SELECT ntfy FROM members WHERE hid=? AND uid=?", (hid, uid)).fetchone()
        if not row or not row["ntfy"]:
            return False
        h = self.household(hid, uid)
        post_ntfy(self.ntfy + "/" + row["ntfy"], h["name"] + ": obavijesti rade", "Ovako će izgledati poruka kad netko pošalje stvari na popis.")
        return True

    def delete_household(self, hid):
        """The owner deletes the household: every member's next request gets 401 and their app forgets it."""
        with self.lock:
            c = self.conn()
            c.execute("BEGIN")
            c.execute("DELETE FROM docs WHERE hid=?", (hid,))
            c.execute("DELETE FROM members WHERE hid=?", (hid,))
            c.execute("DELETE FROM households WHERE hid=?", (hid,))
            c.execute("COMMIT")
        with self.cond:
            self.cond.notify_all()

    def rev_of(self, hid):
        r = self.conn().execute("SELECT rev FROM households WHERE hid=?", (hid,)).fetchone()
        return r["rev"] if r else None


def now():
    return int(time.time() * 1000)


class Handler(http.server.SimpleHTTPRequestHandler):
    store: Store = None
    quiet = False

    def log_message(self, fmt, *args):
        if not self.quiet:
            super().log_message(fmt, *(redact(str(a)) for a in args))

    # ----- static app -----
    def end_headers(self):
        p = urllib.parse.urlsplit(self.path).path
        if p in NO_CACHE or p.startswith("/j/"):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def do_GET(self):
        p = urllib.parse.urlsplit(self.path).path
        if p.startswith("/api/"):
            return self.api("GET")
        if p.startswith("/j/"):  # invite link: the app opens and reads the code from the address
            self.path = "/index.html"
        if p.startswith("/data/"):
            return self.data(p)
        return super().do_GET()

    def data(self, p):
        """Price files, also for the Android app (other origin): CORS, gzip, and when the address names the
        day (?v=) cached for a year, since that day's file never changes."""
        path = self.translate_path(p)
        try:
            with open(path, "rb") as f:
                body = f.read()
        except OSError:
            return self.send_error(404)
        gz = "gzip" in self.headers.get("Accept-Encoding", "") and len(body) > 1024
        if gz:
            key = (path, os.path.getmtime(path), len(body))
            if key not in GZ:
                GZ.clear()  # one day's files at a time
                GZ[key] = gzip.compress(body, 6)
            body = GZ[key]
        self.send_response(200)
        self.cors()
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Vary", "Accept-Encoding")
        if gz:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Cache-Control", "public, max-age=31536000, immutable" if "v=" in urllib.parse.urlsplit(self.path).query else "no-cache")
        super(http.server.SimpleHTTPRequestHandler, self).end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.cors()
        self.send_header("Content-Length", "0")
        super(http.server.SimpleHTTPRequestHandler, self).end_headers()

    def do_POST(self):
        return self.api("POST")

    def do_PATCH(self):
        return self.api("PATCH")

    def do_DELETE(self):
        return self.api("DELETE")

    # ----- api -----
    def cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")  # the Android app runs from its own origin
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")

    def send(self, code, obj):
        data = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        super(http.server.SimpleHTTPRequestHandler, self).end_headers()
        self.wfile.write(data)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise ValueError("too large")
        return json.loads(self.rfile.read(n) or b"{}")

    def token(self, query):
        a = self.headers.get("Authorization", "")
        if a.startswith("Bearer "):
            return a[7:].strip()
        return (query.get("t") or [""])[0]  # EventSource cannot send headers

    def api(self, method):
        u = urllib.parse.urlsplit(self.path)
        parts = u.path.strip("/").split("/")[1:]  # after "api"
        q = urllib.parse.parse_qs(u.query)
        try:
            self.route(method, parts, q)
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as e:
            self.send(400, {"error": "bad request", "detail": str(e)[:200]})
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def route(self, method, parts, q):
        s = self.store
        if parts == ["ping"] and method == "GET":
            return self.send(200, {"app": "popis-za-kupovinu", "qr": bool(segno), "ntfy": s.ntfy})
        if parts == ["households"] and method == "POST":
            b = self.body()
            m = b.get("member") or {}
            return self.send(200, s.create(text(b.get("name"), 40) or "Kućanstvo", {"name": text(m.get("name"), 40) or "Ja", "tag": text(m.get("tag"), 30)}))
        if parts == ["join"] and method == "POST":
            b = self.body()
            r = s.join(text(b.get("code"), 12), text(b.get("name"), 40) or "Član", text(b.get("tag"), 30))
            return self.send(200, r) if r else self.send(404, {"error": "no such code"})
        if len(parts) >= 2 and parts[0] == "h":
            hid = parts[1]
            m = s.auth(self.token(q), hid)
            if not m:
                return self.send(401, {"error": "not a member"})
            h = s.household(hid, m["uid"])
            owner = h["owner"] == m["uid"]
            manager = s.is_manager(h, m["uid"])  # the owner, or the deputy while the hand-over lasts
            rest = parts[2:]
            if not rest and method == "GET":
                return self.send(200, h)
            if rest == ["deputy"]:
                if method == "POST" and owner:
                    b = self.body()
                    until = int(b.get("until") or 0)
                    if until and not (now() < until <= now() + 14 * 86400_000):
                        raise ValueError("until must be within 14 days")
                    uid = text(b.get("uid"), 40)
                    if uid == h["owner"]:
                        raise ValueError("the owner is the owner")
                    return self.send(200 if s.set_deputy(hid, uid, until, m["uid"]) else 404, {})
                if method == "DELETE" and (owner or (h["deputy"] and h["deputy"]["uid"] == m["uid"])):
                    s.set_deputy(hid, None, 0, m["uid"])
                    return self.send(200, {})
                return self.send(403, {"error": "owner only"})
            if not rest and method == "DELETE":
                if not owner:
                    return self.send(403, {"error": "owner only"})
                s.delete_household(hid)
                return self.send(200, {})
            if rest == ["code"] and method == "POST":
                return self.send(200, {"code": s.regen_code(hid)}) if owner else self.send(403, {"error": "owner only"})
            if rest == ["qr.svg"] and method == "GET":
                return self.qr(h)
            if len(rest) == 3 and rest[0] == "members" and rest[2] == "test" and method == "POST" and rest[1] == m["uid"]:
                return self.send(200 if s.push_test(hid, m["uid"]) else 404, {})
            if len(rest) == 2 and rest[0] == "members":
                uid = rest[1]
                if method == "PATCH" and (owner or uid == m["uid"]):
                    b = self.body()
                    f = {k: text(b[k], 40 if k == "name" else 30) for k in ("name", "tag") if k in b}
                    if "ntfy" in b and uid == m["uid"]:  # only a phone sets its own push topic
                        t = text(b["ntfy"], 64)
                        if t and not TOPIC_RE.match(t):
                            raise ValueError("bad topic")
                        f["ntfy"] = t
                    return self.send(200 if s.set_member(hid, uid, f) else 404, {})
                if method == "DELETE" and (owner or uid == m["uid"]) and uid != h["owner"]:
                    return self.send(200 if s.remove_member(hid, uid) else 404, {})
                return self.send(403, {"error": "owner only"})
            if rest == ["ops"] and method == "POST":
                ops = self.body().get("ops")
                if not isinstance(ops, list) or len(ops) > 200:
                    raise ValueError("ops must be a list of at most 200")
                rev, err = s.apply(hid, m["uid"], manager, ops)
                return self.send(200, {"rev": rev}) if err is None else self.send(err[0], {"error": err[1]})
            if rest == ["docs"] and method == "GET":
                return self.send(200, s.changes(hid, int((q.get("since") or ["0"])[0])))
            if rest == ["events"] and method == "GET":
                return self.events(hid, int((q.get("since") or ["0"])[0]))
        self.send(404, {"error": "not found"})

    def qr(self, h):
        if not segno:
            return self.send(404, {"error": "pip install segno for QR codes"})
        link = invite_link(self.headers, h["code"])
        buf = io.BytesIO()
        segno.make(link, error="m").save(buf, kind="svg", scale=6, dark="#151a2c", light=None, xmldecl=False)  # with xmlns: svg_inline() leaves it out and an <img> then shows nothing
        data = buf.getvalue()
        self.send_response(200)
        self.cors()
        self.send_header("Content-Type", "image/svg+xml")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        super(http.server.SimpleHTTPRequestHandler, self).end_headers()
        self.wfile.write(data)

    def events(self, hid, since):
        """Server-sent events: one message per batch of changed documents; a comment every 25 s keeps
        proxies and the phone's connection alive. The phone reconnects itself with the last revision."""
        self.send_response(200)
        self.cors()
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        super(http.server.SimpleHTTPRequestHandler, self).end_headers()
        s = self.store
        first = True  # the first batch always goes out, even when empty, so the app knows it is connected
        while True:
            ch = s.changes(hid, since)
            if ch is None:
                return
            if first or ch["rev"] > since:
                # a member change bumps rev without documents: an empty batch still tells the app to refresh members
                self.wfile.write(("data: " + json.dumps(ch, ensure_ascii=False) + "\n\n").encode())
                self.wfile.flush()
                since, first = ch["rev"], False
            with s.cond:
                s.cond.wait_for(lambda: (s.rev_of(hid) or 0) > since, timeout=25)
            if (s.rev_of(hid) or 0) <= since:
                self.wfile.write(b": ping\n\n")
                self.wfile.flush()


def text(v, n):
    return (v if isinstance(v, str) else "").strip()[:n]


def post_ntfy(url, title, body):
    """One ntfy message; a failure is logged and otherwise ignored (the list itself is not affected)."""
    try:
        req = urllib.request.Request(url, data=body.encode(), method="POST")
        req.add_header("Title", "=?UTF-8?B?" + base64.b64encode(title.encode()).decode() + "?=")  # headers must be ASCII
        req.add_header("Tags", "shopping_cart")
        req.add_header("Click", "popis://kucanstvo")  # opens the Android app
        req.add_header("Content-Type", "text/plain; charset=utf-8")
        urllib.request.urlopen(req, timeout=10).read()
    except Exception as e:
        print("ntfy:", url.rsplit("/", 1)[0], str(e)[:120], file=sys.stderr, flush=True)


def invite_link(headers, code):
    host = headers.get("X-Forwarded-Host") or headers.get("Host") or "localhost"
    proto = headers.get("X-Forwarded-Proto") or ("http" if host.startswith(("127.", "localhost", "192.168.", "10.")) else "https")
    return f"{proto}://{host}/j/{code}"


def make_server(bind="127.0.0.1", port=8000, db=HERE / "kucanstvo.sqlite", quiet=False, ntfy=NTFY, sweep_every=30):
    store = Store(db, ntfy)

    def sweeper():
        while True:
            time.sleep(sweep_every)
            try:
                store.sweep()
            except Exception as e:  # never let the timer thread die
                print("sweep:", str(e)[:120], file=sys.stderr, flush=True)
    threading.Thread(target=sweeper, daemon=True).start()
    H = type("H", (Handler,), {"store": store, "quiet": quiet,
                               "extensions_map": {**Handler.extensions_map, ".js": "application/javascript", ".json": "application/json",
                                                  ".csv": "text/plain; charset=utf-8", ".html": "text/html; charset=utf-8",
                                                  ".webmanifest": "application/manifest+json", ".svg": "image/svg+xml"}})
    httpd = http.server.ThreadingHTTPServer((bind, port), functools.partial(H, directory=str(APP)))
    httpd.daemon_threads = True
    return httpd


def main():
    ap = argparse.ArgumentParser(description="Popis za kupovinu: app + household API")
    ap.add_argument("--bind", default="127.0.0.1", help="0.0.0.0 to serve the whole network")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--db", default=str(HERE / "kucanstvo.sqlite"))
    ap.add_argument("--ntfy", default=NTFY, help="ntfy server for push notifications (your own one later)")
    a = ap.parse_args()
    httpd = make_server(a.bind, a.port, a.db, ntfy=a.ntfy)
    print(f"Popis za kupovinu: http://{a.bind}:{a.port}/  (data: {a.db}, QR codes: {'yes' if segno else 'no, pip install segno'}, push: {a.ntfy})", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

# API (JSON; members authenticate with  Authorization: Bearer <token>, or ?t=<token> for the event stream)
#   GET  /api/ping                               -> {app, qr}
#   POST /api/households  {name, member:{name, tag}}  -> {hid, code, uid, token, name}   (the creator is the owner)
#   POST /api/join        {code, name, tag}       -> {hid, uid, token, name}
#   GET  /api/h/<hid>                             -> {name, owner, code, rev, me, members:[{uid, name, tag, joined}]}
#   DELETE /api/h/<hid>                           -> owner only: deletes the household, its list and its members
#   POST /api/h/<hid>/code                        -> {code}            owner only: new invite code
#   POST /api/h/<hid>/deputy {uid, until}         -> owner hands the list to a member until <until> (ms; 0 = until taken back)
#   DELETE /api/h/<hid>/deputy                    -> owner or the deputy ends the hand-over; a sweep ends expired ones and pushes to both
#   GET  /api/h/<hid>/qr.svg                      -> QR of the invite link (needs segno)
#   PATCH/DELETE /api/h/<hid>/members/<uid>       -> owner, or the member themself; the owner cannot be removed
#                                                    PATCH {name?, tag?, ntfy?}: ntfy = this phone's push topic ('' = off), self only
#   POST /api/h/<hid>/members/<uid>/test          -> sends a test push to that topic (self only)
#   Push: a bundle turning 'pending' notifies the owner; 'accepted'/'declined' notifies the sender, via <ntfy>/<topic>
#   POST /api/h/<hid>/ops  {ops:[{op:set|update|delete, path, body}]} -> {rev}   paths: items/x, bundles/x, meta/x
#   GET  /api/h/<hid>/docs?since=<rev>            -> {rev, docs:[{path, body|null, rev}]}
#   GET  /api/h/<hid>/events?since=<rev>&t=<token> -> server-sent events, same shape as /docs
