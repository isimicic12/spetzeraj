"""Household (kućanstvo) checks against the real server in server/kucanstvo.py, started here on a free
port with a throw-away database. Two phones: Ivan makes the household and is the main member, Ana joins
with the invite link; her items go to Ivan for approval, ticks sync both ways, offline changes catch up,
and the private list stays private.

    python tests/test_household.py
"""
import os, sys, tempfile, threading
from pathlib import Path
from helpers import OUT, async_playwright, launch, run_standalone, seed_items, storage_mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import kucanstvo  # noqa: E402

PRICES = "document.querySelector('#datab').textContent.startsWith('Cijene od')"
LIST_HAS = "document.querySelector('#list').textContent.includes(%r)"


def start_household_server():
    db = os.path.join(tempfile.mkdtemp(), "kucanstvo.sqlite")
    httpd = kucanstvo.make_server("127.0.0.1", 0, db, quiet=True)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{httpd.server_address[1]}"


async def open_phone(b, base, seed, path="/index.html"):
    ctx = await b.new_context(viewport={"width": 360, "height": 780}, service_workers="block")
    page = await ctx.new_page()
    await page.add_init_script(storage_mock(seed))
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    await page.goto(base + path)
    await page.wait_for_function(PRICES, timeout=60000)
    return ctx, page, errors


async def add(page, text):
    await page.fill("#nyt", text)
    await page.press("#nyt", "Enter")


async def main(_url_of_plain_server=None):
    fails = []

    def ok(c, name, extra=""):
        print(("PASS " if c else "FAIL ") + name + (f"  {extra}" if extra else ""), flush=True)
        if not c:
            fails.append(name)

    base = start_household_server()
    async with async_playwright() as p:
        b = await launch(p)
        # Ivan: has a private list of 14 items, makes the household
        ctxA, A, errA = await open_phone(b, base, seed_items())
        await A.click("#tilek")  # no household yet: the tile opens the create/join dialog
        await A.wait_for_selector("#hhd[open]")
        await A.click("#hhgomk")
        await A.fill("#hhname", "Test")
        await A.fill("#hhme", "Ivan")
        await A.select_option("#hhtag", "sin")
        await A.click("#hhok")
        await A.wait_for_selector("#hhin:not([hidden])", timeout=15000)
        await A.wait_for_function("/^[A-Z0-9]{6}$/.test(document.querySelector('#hhcodev').textContent)", timeout=15000)
        code = await A.evaluate("document.querySelector('#hhcodev').textContent")
        ok(await A.evaluate("document.querySelector('#hhlink').textContent.includes('/j/' + %r)" % code), "household made, invite link shown", code)
        await A.keyboard.press("Escape")
        ok(await A.evaluate("document.querySelector('#h1t').textContent.startsWith('Kućanstvo') && !document.querySelector('#lview').hidden && document.querySelector('#ph').textContent.includes('prazan')"), "creating it opens the empty household list")
        await add(A, "banane")
        await A.wait_for_function(LIST_HAS % "Banane", timeout=10000)
        ok(not await A.evaluate("document.querySelector('#bund') && !document.querySelector('#bund').hidden"), "the main member's item goes straight on the list")

        # Ana joins through the invite link
        ctxB, B, errB = await open_phone(b, base, {}, "/j/" + code)
        await B.wait_for_selector("#hhd[open]")
        ok(await B.evaluate("document.querySelector('#hhcode').value") == code, "invite link opens the join form with the code")
        await B.fill("#hhme", "Ana")
        await B.select_option("#hhtag", "mama")
        await B.click("#hhok")
        await B.wait_for_selector("#hhin:not([hidden])", timeout=15000)
        ok(await B.evaluate("document.querySelector('#hhmem').textContent.includes('Ivan') && document.querySelector('#hhmem').textContent.includes('Ana')"), "Ana sees both members")
        await B.keyboard.press("Escape")
        await B.wait_for_function(LIST_HAS % "Banane", timeout=15000)
        ok(True, "Ana sees Ivan's item live")

        # Ana's items wait in a bundle until Ivan approves them
        await add(B, "jaja")
        await add(B, "2 kruh")
        await B.wait_for_function("document.querySelector('#bund').textContent.includes('Za slanje: 2 stvari')", timeout=10000)
        ok(not await B.evaluate(LIST_HAS % "Jaja"), "Ana's items are not on the list yet")
        await B.click("#bund [data-send]")
        await B.wait_for_function("document.querySelector('#bund').textContent.includes('čeka odobrenje')", timeout=10000)
        await A.wait_for_function("document.querySelector('#bund').textContent.includes('šalje 2 stvari') && document.querySelector('#tkn').textContent === '1'", timeout=15000)
        ok(await A.evaluate("document.querySelector('#bund').textContent.includes('Mama (Ana)')"), "Ivan gets the bundle, labelled with her tag and name")
        await A.screenshot(path=str(OUT / "household-bundle.png"))
        await A.click("#bund [data-acc]")
        await A.wait_for_function(LIST_HAS % "Jaja", timeout=10000)
        ok(await A.evaluate(LIST_HAS % "Kruh") and await A.evaluate("document.querySelector('#tkn').hidden"), "approved items are on Ivan's list, home badge gone")
        await B.wait_for_function(LIST_HAS % "Kruh", timeout=15000)
        ok(await B.evaluate("document.querySelector('#bund').textContent.includes('Odobreno: 2 stvari')"), "Ana sees them on the list and a receipt")
        await B.click("#bund [data-ok]")

        # Ana ticks an item: Ivan sees who took it
        jid = await B.evaluate("[...document.querySelectorAll('#list .it')].find(li => li.textContent.includes('Jaja')).dataset.id")
        await B.click(f"li[data-id='{jid}'] .tk")
        await A.wait_for_function(f"document.querySelector(\"li[data-id='{jid}']\").classList.contains('on')", timeout=15000)
        ok(await A.evaluate(f"document.querySelector(\"li[data-id='{jid}']\").textContent.includes('uzeto: Mama')"), "Ivan sees the tick and 'uzeto: Mama'")

        # 'kupljeno' on a waiting bundle: the item never reaches Ivan
        await add(B, "sir")
        await B.wait_for_function("document.querySelector('#bund').textContent.includes('Za slanje: 1 stvar')", timeout=10000)
        await B.click("#bund [data-send]")
        await B.wait_for_selector("#bund [data-bought]", timeout=10000)
        await A.wait_for_function("document.querySelector('#bund').textContent.includes('šalje 1 stvar')", timeout=15000)
        await B.click("#bund [data-bought]")
        await A.wait_for_function("!document.querySelector('#bund').textContent.includes('šalje')", timeout=15000)
        ok(not await A.evaluate(LIST_HAS % "Sir"), "an item marked bought while waiting disappears from Ivan's cards and never hits the list")

        # offline: Ana's tick waits in the queue and arrives when the connection is back
        kid = await B.evaluate("[...document.querySelectorAll('#list .it')].find(li => li.textContent.includes('Kruh')).dataset.id")
        await ctxB.set_offline(True)
        await B.click(f"li[data-id='{kid}'] .tk")
        await B.wait_for_function("document.querySelector('#msg').textContent.includes('slanje')", timeout=10000)
        ok(await B.evaluate(f"document.querySelector(\"li[data-id='{kid}']\").classList.contains('on')"), "offline tick shows at once with a 'waiting to send' note")
        await B.wait_for_timeout(1500)
        ok(not await A.evaluate(f"document.querySelector(\"li[data-id='{kid}']\").classList.contains('on')"), "...and has not reached Ivan while offline")
        await ctxB.set_offline(False)
        await A.wait_for_function(f"document.querySelector(\"li[data-id='{kid}']\").classList.contains('on')", timeout=30000)
        await B.wait_for_function("!document.querySelector('#msg').textContent.includes('slanje')", timeout=30000)
        ok(True, "back online: the tick reaches Ivan and the note clears")

        # private list stays private; reload keeps the household
        await A.click("#back")
        ok(await A.evaluate("!document.querySelector('#home').hidden && document.querySelector('#tms').textContent.includes('14 artikala')"), "home screen shows the private list's count")
        await A.click("#tilem")
        await A.wait_for_function(LIST_HAS % "Krompir", timeout=10000)
        # copy two private items into the household list
        await A.click("#selb")
        await A.click("li[data-id='krompir'] .tk")
        await A.click("li[data-id='kava'] .tk")
        await A.click("#selcopy")
        await A.wait_for_function("document.querySelector('#tt').textContent.startsWith('Kopirano u Kućanstvo: 2 artikla')", timeout=10000)
        await B.wait_for_function("%s && %s" % (LIST_HAS % "Krompir", LIST_HAS % "Kava"), timeout=15000)
        ok(await A.evaluate(LIST_HAS % "Krompir") and await A.evaluate(LIST_HAS % "Kava"), "'Kopiraj u Kućanstvo' puts the picked items on the shared list and keeps them here")
        ok(not await A.evaluate(LIST_HAS % "Banane"), "'Moj popis' shows the private items only")
        await A.click("#back")
        await A.click("#tilek")
        await A.wait_for_function(LIST_HAS % "Banane", timeout=10000)
        await A.reload()
        await A.wait_for_function(PRICES, timeout=60000)
        await A.wait_for_function("document.querySelector('#tks').textContent.includes('Test')", timeout=15000)
        await A.click("#tilek")
        await A.wait_for_function(LIST_HAS % "Banane", timeout=15000)
        ok(await A.evaluate("document.querySelector('#h1t').textContent === 'Kućanstvo Test'"), "after a reload the household tile reopens the household list")
        ok(await A.evaluate("JSON.parse(localStorage.getItem('kupovina.db'))['items/krompir'] != null"), "private storage untouched")

        # Ivan hands the list to Ana for 4 hours: her items go straight on, then he takes it back
        await A.click("#back")
        await A.click("#tilep")
        await A.wait_for_selector("#hhdepok:not([hidden])", timeout=10000)
        await A.select_option("#hhdephow", "4h")
        await A.click("#hhdepok")
        await A.wait_for_function("document.querySelector('#hhdepp').textContent.includes('Popis vodi Mama')", timeout=10000)
        await B.wait_for_function("document.querySelector('#tks').textContent.includes('ti vodiš popis')", timeout=15000)
        ok(True, "hand-over: Ana's home tile says she runs the list")
        await add(B, "maslac")
        await B.wait_for_function(LIST_HAS % "Maslac", timeout=10000)
        await A.keyboard.press("Escape")
        await A.click("#tilek")
        await A.wait_for_function(LIST_HAS % "Maslac", timeout=15000)
        ok(not await B.evaluate("document.querySelector('#bund').textContent.includes('Za slanje')"), "as deputy her item lands on the shared list without approval")
        await A.click("#back")
        await A.click("#tilep")
        await A.wait_for_selector("#hhdepx:not([hidden])", timeout=10000)
        await A.click("#hhdepx")
        await A.wait_for_selector("#hhdepok:not([hidden])", timeout=10000)
        await B.wait_for_function("!document.querySelector('#tks').textContent.includes('ti vodiš popis')", timeout=15000)
        await add(B, "sir")
        await B.wait_for_function("document.querySelector('#bund').textContent.includes('Za slanje')", timeout=10000)
        ok(True, "taken back: her next item waits for approval again")

        # Ivan removes Ana: her phone falls back to the private list
        await A.wait_for_selector("#hhin:not([hidden])")
        await A.wait_for_function("document.querySelectorAll('#hhmem li').length === 2", timeout=10000)
        await A.click("#hhmem [data-rm]")
        await A.click("#hhmem [data-rm]")
        await A.wait_for_function("document.querySelectorAll('#hhmem li').length === 1", timeout=10000)
        await B.wait_for_function("!document.querySelector('#home').hidden && !localStorage.getItem('kupovina.kuc')", timeout=20000)
        ok(await B.evaluate("document.querySelector('#tks').textContent.includes('pridruži')"), "removed member is sent back to the home screen, household tile empty")

        ok(not errA and not errB, "no script errors", str((errA + errB)[:3]))
        await ctxA.close()
        await ctxB.close()

        # the Android app (window.Capacitor set) takes the price files from the household server it knows,
        # and from its own built-in copy when that server does not answer
        plain = (_url_of_plain_server or base).split("/index.html")[0]  # origin only
        for srv, want, name in ((base, base, "Android: price files come from the household server"),
                                ("http://127.0.0.1:1", plain, "Android: dead server address → built-in price files")):
            ctx = await b.new_context(viewport={"width": 360, "height": 780}, service_workers="block")
            page = await ctx.new_page()
            await page.add_init_script(storage_mock(seed_items()))
            await page.add_init_script("window.Capacitor = {}; localStorage.setItem('kupovina.kuc.url', JSON.stringify(%r));" % srv)
            urls = []
            page.on("request", lambda r: urls.append(r.url) if "/data/" in r.url else None)
            errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            await page.goto(plain + "/index.html")
            await page.wait_for_function(PRICES, timeout=60000)
            got = [u for u in urls if "base.csv" in u]
            ok(got and got[-1].startswith(want + "/data/base.csv?v=") and not errs, name, str(urls[:6]) + str(errs[:1]))
            if srv == base:  # the server moved: the Android app changes the address and keeps the membership
                await page.goto(base + "/j/" + code)  # the invite link is the household server's
                await page.wait_for_selector("#hhd[open]")
                await page.fill("#hhme", "Luka")
                await page.click("#hhok")
                await page.wait_for_selector("#hhin:not([hidden])", timeout=15000)
                ok(await page.evaluate("!document.querySelector('#hhsrv').hidden && document.querySelector('#hhsrvp').textContent.includes(%r)" % base), "Android: the household dialog shows the server address")
                await page.click("#hhsrvb")
                await page.fill("#hhsrvu", "http://127.0.0.1:1")
                await page.click("#hhsrvok")
                await page.wait_for_function("document.querySelector('#hhsrverr').textContent.includes('ne javlja')", timeout=15000)
                await page.fill("#hhsrvu", base + "/nema")  # answers, but not with this household
                await page.click("#hhsrvok")
                await page.wait_for_function("document.querySelector('#hhsrverr').textContent.includes('nema tvog')", timeout=15000)
                ok(await page.evaluate("JSON.parse(localStorage.getItem('kupovina.kuc')).url") == base, "...a dead or wrong address changes nothing")
                await page.fill("#hhsrvu", base + "/")
                await page.click("#hhsrvok")
                await page.wait_for_function("document.querySelector('#tt').textContent.includes('spremljena')", timeout=15000)
                ok(await page.evaluate("JSON.parse(localStorage.getItem('kupovina.kuc')).url + '|' + JSON.parse(localStorage.getItem('kupovina.kuc.url'))") == base + "|" + base and await page.evaluate("document.querySelector('#hhsrvf').hidden"), "...the right address is saved without the trailing slash and the form closes")
                ok(await page.evaluate("document.querySelector('#hhmem').textContent.includes('Luka')") and not errs, "...still a member, no script errors", str(errs[:1]))
            await ctx.close()
        await b.close()
    return fails


if __name__ == "__main__":
    run_standalone(main)
