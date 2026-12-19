"""The household server on its own (no browser): who may do what, the event stream, and the push
notifications it sends through ntfy (caught here by a stand-in, nothing leaves the PC).

    python tests/test_server.py
"""
import asyncio, gzip, json, os, sys, tempfile, threading, time, urllib.error, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import kucanstvo  # noqa: E402

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


async def main(_url=None):  # async only so run_all can treat every suite alike
    fails, sent = [], []

    def ok(c, name, extra=""):
        print(("PASS " if c else "FAIL ") + name + (f"  {extra}" if extra else ""), flush=True)
        if not c:
            fails.append(name)

    kucanstvo.post_ntfy = lambda url, title, body: sent.append((url, title, body))  # stand-in for ntfy.sh
    httpd = kucanstvo.make_server("127.0.0.1", 0, os.path.join(tempfile.mkdtemp(), "t.sqlite"), quiet=True, ntfy="https://ntfy.example", sweep_every=1)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    U = f"http://127.0.0.1:{httpd.server_address[1]}"

    def req(m, p, body=None, tok=None):
        r = urllib.request.Request(U + p, data=json.dumps(body).encode() if body is not None else None, method=m)
        r.add_header("Content-Type", "application/json")
        if tok:
            r.add_header("Authorization", "Bearer " + tok)
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def wait_sent(n, secs=5):
        t0 = time.time()
        while len(sent) < n and time.time() - t0 < secs:
            time.sleep(0.05)
        return len(sent) >= n

    s, A = req("POST", "/api/households", {"name": "Šimičići", "member": {"name": "Ivan", "tag": "sin"}})
    ok(s == 200 and len(A["code"]) == 6 and A["token"], "owner creates a household and gets a code")
    s, B = req("POST", "/api/join", {"code": A["code"].lower(), "name": "Ana", "tag": "mama"})
    ok(s == 200 and B["hid"] == A["hid"], "member joins with the code, any case")
    ok(req("POST", "/api/join", {"code": "XXXXXX", "name": "x", "tag": ""})[0] == 404, "wrong code is refused")
    H = "/api/h/" + A["hid"]
    ok(req("GET", H)[0] == 401, "no token, no access")
    ok(req("POST", H + "/code", tok=B["token"])[0] == 403, "member cannot change the code")
    ok(req("DELETE", H + "/members/" + A["uid"], tok=B["token"])[0] == 403, "member cannot remove the owner")
    ok(req("DELETE", H, tok=B["token"])[0] == 403, "member cannot delete the household")
    ok(req("PATCH", H + "/members/" + B["uid"], {"tag": "baka"}, A["token"])[0] == 200, "owner changes a member's tag")
    ok(req("POST", H + "/ops", {"ops": [{"op": "set", "path": "items/i1", "body": {"name": "Mlijeko", "done": False}}]}, B["token"])[0] == 200, "member writes an item")
    ok(req("POST", H + "/ops", {"ops": [{"op": "set", "path": "history/h1", "body": {"name": "Mlijeko", "at": 1, "iid": "i1"}}, {"op": "delete", "path": "items/i1"}]}, B["token"])[0] == 200, "member records a purchase and deletes the bought item in one batch")
    ok(req("POST", H + "/ops", {"ops": [{"op": "set", "path": "items/i1", "body": {"name": "Mlijeko", "done": False}}]}, B["token"])[0] == 200, "item put back for the checks below")
    ok(kucanstvo.redact("GET /api/h/x/events?since=0&t=SECRET123 HTTP/1.1") == "GET /api/h/x/events?since=0&t=… HTTP/1.1", "the member token never reaches the log")
    ok(req("POST", H + "/ops", {"ops": [{"op": "set", "path": "bundles/x", "body": {"from": A["uid"], "status": "pending", "items": []}}]}, B["token"])[0] == 403, "member cannot write a bundle as someone else")
    ok(req("POST", H + "/ops", {"ops": [{"op": "set", "path": "members/x", "body": {}}]}, A["token"])[0] == 400, "members are not documents")
    ok(req("POST", H + "/ops", {"ops": [{"op": "set", "path": "items/../x", "body": {}}]}, A["token"])[0] == 400, "odd paths are refused")

    # push: nothing until a phone turns it on
    draft = {"from": B["uid"], "status": "draft", "at": 1, "items": [{"name": "Jaja", "n": 1}, {"name": "Kruh", "n": 2}]}
    req("POST", H + "/ops", {"ops": [{"op": "set", "path": "bundles/b1", "body": draft}]}, B["token"])
    req("POST", H + "/ops", {"ops": [{"op": "update", "path": "bundles/b1", "body": {"status": "pending"}}]}, B["token"])
    time.sleep(0.3)
    ok(not sent, "no push while the owner has no topic")
    ok(req("PATCH", H + "/members/" + B["uid"], {"ntfy": "popis-owner"}, A["token"])[0] == 200 and
       req("GET", H, tok=B["token"])[1]["members"][1].get("ntfy") is None, "a phone's topic cannot be set by somebody else")
    ok(req("PATCH", H + "/members/" + A["uid"], {"ntfy": "bad topic!"}, A["token"])[0] == 400, "bad topic refused")
    ok(req("PATCH", H + "/members/" + A["uid"], {"ntfy": "popis-owner"}, A["token"])[0] == 200, "owner turns push on")
    me = [m for m in req("GET", H, tok=A["token"])[1]["members"] if m["uid"] == A["uid"]][0]
    other = [m for m in req("GET", H, tok=B["token"])[1]["members"] if m["uid"] == A["uid"]][0]
    ok(me.get("ntfy") == "popis-owner" and "ntfy" not in other, "a topic is visible to its own phone only")
    ok(req("POST", H + "/members/" + A["uid"] + "/test", tok=A["token"])[0] == 200 and wait_sent(1) and sent[-1][0] == "https://ntfy.example/popis-owner", "test push goes to the owner's topic", sent[-1][1] if sent else "")
    sent.clear()
    req("POST", H + "/ops", {"ops": [{"op": "update", "path": "bundles/b1", "body": {"status": "draft"}}]}, B["token"])
    req("POST", H + "/ops", {"ops": [{"op": "update", "path": "bundles/b1", "body": {"status": "pending", "at": 2}}]}, B["token"])
    ok(wait_sent(1) and sent[0][0].endswith("/popis-owner") and "Baka (Ana) šalje 2 stvari" in sent[0][1] and sent[0][2] == "Jaja, Kruh", "sending a bundle pushes to the owner", str(sent[:1]))
    sent.clear()
    req("POST", H + "/ops", {"ops": [{"op": "update", "path": "bundles/b1", "body": {"status": "accepted", "n": 2}}]}, A["token"])
    time.sleep(0.3)
    ok(not sent, "verdict without the sender's topic: nothing sent, nothing breaks")
    req("PATCH", H + "/members/" + B["uid"], {"ntfy": "popis-ana"}, B["token"])
    req("POST", H + "/ops", {"ops": [{"op": "set", "path": "bundles/b2", "body": dict(draft, status="pending")}]}, B["token"])
    wait_sent(1)
    sent.clear()
    req("POST", H + "/ops", {"ops": [{"op": "update", "path": "bundles/b2", "body": {"status": "declined"}}]}, A["token"])
    ok(wait_sent(1) and sent[0][0].endswith("/popis-ana") and "Nije dodano" in sent[0][1], "the verdict pushes to the sender", str(sent[:1]))
    sent.clear()
    req("POST", H + "/ops", {"ops": [{"op": "update", "path": "bundles/b2", "body": {"status": "pending"}}]}, A["token"])  # the owner's own undo
    time.sleep(0.3)
    ok(not sent, "the owner's own change does not notify the owner")

    # hand-over (zamjenik): the deputy manages while it lasts, the sweep ends it and both phones hear about it
    sent.clear()
    req("POST", H + "/ops", {"ops": [{"op": "set", "path": "bundles/b3", "body": dict(draft, status="pending")}]}, B["token"])
    ok(req("POST", H + "/ops", {"ops": [{"op": "update", "path": "bundles/b3", "body": {"status": "accepted"}}]}, B["token"])[0] == 403, "a plain member cannot accept a bundle")
    ok(req("POST", H + "/deputy", {"uid": B["uid"], "until": kucanstvo.now() + 1500}, B["token"])[0] == 403, "a member cannot hand the list to themself")
    ok(req("POST", H + "/deputy", {"uid": B["uid"], "until": kucanstvo.now() + 1500}, A["token"])[0] == 200, "owner hands the list to Ana for 1.5 s")
    ok(req("GET", H, tok=B["token"])[1]["deputy"]["uid"] == B["uid"], "the household shows the deputy")
    ok(req("POST", H + "/ops", {"ops": [{"op": "update", "path": "bundles/b3", "body": {"status": "accepted"}}]}, B["token"])[0] == 200, "the deputy accepts a bundle")
    ok(wait_sent(1) and any(x[0].endswith("/popis-ana") and "predaje popis" in x[1] for x in sent), "the deputy is told by push", str(sent[:2]))
    sent.clear()
    time.sleep(3)
    ok(req("GET", H, tok=A["token"])[1]["deputy"] is None, "the hand-over ends by itself")
    ok(req("POST", H + "/ops", {"ops": [{"op": "update", "path": "bundles/b3", "body": {"status": "declined"}}]}, B["token"])[0] == 403, "...and the deputy is a plain member again")
    ok(wait_sent(2) and any(x[0].endswith("/popis-ana") and "isteklo" in x[1] for x in sent) and any(x[0].endswith("/popis-owner") for x in sent), "both phones are told it ended", str(sent[:2]))
    ok(req("POST", H + "/deputy", {"uid": B["uid"], "until": 0}, A["token"])[0] == 200 and req("DELETE", H + "/deputy", tok=B["token"])[0] == 200 and req("GET", H, tok=A["token"])[1]["deputy"] is None, "open-ended hand-over, given back by the deputy")

    # event stream: full state first, then one message per change
    r = urllib.request.urlopen(U + H + f"/events?since=0&t={B['token']}", timeout=5)
    first = json.loads(r.readline()[6:])
    r.readline()
    ok(any(d["path"] == "items/i1" for d in first["docs"]), "event stream starts with the current state")
    req("POST", H + "/ops", {"ops": [{"op": "delete", "path": "items/i1"}]}, A["token"])
    nxt = json.loads(r.readline()[6:])
    ok(nxt["docs"][0]["path"] == "items/i1" and nxt["docs"][0]["body"] is None, "a deletion arrives as a tombstone")
    r.close()

    ok(req("DELETE", H, tok=A["token"])[0] == 200 and req("GET", H, tok=B["token"])[0] == 401, "owner deletes the household; members are out")

    # price files for the Android app: another origin, gzip, cached for a year when the address names the day
    def raw(p, enc=None):
        r = urllib.request.Request(U + p)
        if enc:
            r.add_header("Accept-Encoding", enc)
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), b""
    st, h, b = raw("/data/meta.json")
    ok(st == 200 and h.get("Access-Control-Allow-Origin") == "*" and h.get("Cache-Control") == "no-cache" and json.loads(b)["chains"], "price files: meta.json has CORS and is never cached")
    plain = (Path(kucanstvo.__file__).resolve().parent.parent / "app" / "data" / "brands.json").read_bytes()
    st, h, b = raw("/data/brands.json?v=2026-12-17", "gzip, deflate")
    ok(st == 200 and h.get("Content-Encoding") == "gzip" and gzip.decompress(b) == plain and len(b) < len(plain) // 2 and "immutable" in h.get("Cache-Control", ""), "...a day's file comes gzipped and cached for a year", str({k: h.get(k) for k in ("Content-Encoding", "Cache-Control", "Content-Type")}))
    ok(raw("/data/brands.json")[2] == plain, "...plain when the phone does not take gzip")
    ok(raw("/data/nema.csv")[0] == 404, "...a missing file is 404")
    httpd.shutdown()
    return fails


if __name__ == "__main__":
    f = asyncio.run(main())
    print("\nFAILURES: " + (", ".join(f) if f else "none"))
    sys.exit(1 if f else 0)
