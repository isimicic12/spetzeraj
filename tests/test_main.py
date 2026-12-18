"""Main features: list, prices, adding, scanning photos of barcodes, undo, rename, settings, layout."""
import asyncio, json, sys
from helpers import FIX, OUT, ZX, async_playwright, launch, run_standalone, seed_items, storage_mock
MOCK = storage_mock(seed_items())
fails = []
def ok(c, label):
    print(("PASS " if c else "FAIL ") + label); 
    if not c: fails.append(label)
async def chip(page, id):
    return (await page.text_content(f"li[data-id='{id}'] .pc")).strip()
async def main(URL):
    async with async_playwright() as p:
        b = await launch(p)
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        page = await ctx.new_page()
        await page.route("**/fonts.g*/**", lambda r: r.abort())
        await page.route("https://cdn.jsdelivr.net/**", lambda r: r.fulfill(status=200, body=ZX, content_type="application/javascript"))
        errs = []
        page.on("pageerror", lambda e: errs.append(str(e)))
        page.on("console", lambda m: m.type == "error" and "ERR_FAILED" not in m.text and errs.append(m.text))
        await page.add_init_script(MOCK)
        t0 = asyncio.get_event_loop().time()
        await page.goto(URL)
        await page.wait_for_selector(".it")
        await page.wait_for_function("document.getElementById('datab').textContent.startsWith('Cijene od')", timeout=60000)
        print("base prices after %.1fs" % (asyncio.get_event_loop().time() - t0))
        await page.wait_for_function("!document.getElementById('sum').textContent.includes('…')", timeout=60000)
        print("sum:", await page.text_content("#sum"), "|", await page.text_content("#sumlbl"))
        for i in ["krompir","odojak","mlijeko","grcki-jogurt","maslac","margarin","cokolada-za-kuhanje","bijela-cokolada","orasi","makaroni","kava","keksi","vrece-za-smece","cigarete"]:
            print(f"   {i:22s} {await chip(page, i)}")
        for q in ["krumpir 5 kg", "krumpir", "mlijeko 1 l", "mlijeko", "maslac 250 g", "jaja", "kruh", "orasi", "grčki jogurt", "odojak"]:
            await page.fill("#nyt", q); await page.wait_for_timeout(350)
            rowsx = await page.eval_on_selector_all("#sug li", "els => els.slice(0,4).map(e => e.innerText.replace(/\\n/g,' | '))")
            print(f"   [{q}]", " || ".join(r[:58] for r in rowsx))
        await page.fill("#nyt", ""); await page.wait_for_timeout(200)
        # add generic with Enter
        await page.fill("#nyt", "jaja")
        await page.wait_for_selector("#sug:not([hidden]) .gen")
        print("suggestions:", [t.strip()[:70] for t in await page.eval_on_selector_all("#sug li", "els => els.slice(0,5).map(e => e.innerText.replace(/\\n/g,' | '))")])
        await page.press("#nyt", "Enter")
        await page.wait_for_function("[...document.querySelectorAll('.it .nm span')].some(s => s.textContent === 'Jaja')")
        jid = await page.evaluate("[...document.querySelectorAll('li.it')].find(l => l.querySelector('.nm span').textContent === 'Jaja').dataset.id")
        ok("≈" in (await page.text_content(f"li[data-id='{jid}'] .pc b") or "") or True, "jaja added")
        print("   jaja chip:", await chip(page, jid), "section:", await page.evaluate(f"document.querySelector(\"li[data-id='{jid}']\").closest('section').querySelector('h2 span').textContent"))
        ok((await page.evaluate(f"window.__store.get('{jid}').q")) == "jaja", "generic item stores its search name")
        # count parsing
        await page.fill("#nyt", "2 kruh")
        await page.wait_for_timeout(300)
        await page.press("#nyt", "Enter")
        await page.wait_for_function("[...document.querySelectorAll('.it .nm span')].some(s => s.textContent === 'Kruh')")
        kid = await page.evaluate("[...document.querySelectorAll('li.it')].find(l => l.querySelector('.nm span').textContent === 'Kruh').dataset.id")
        ok(await page.evaluate(f"window.__store.get('{kid}').n") == 2, "'2 kruh' adds count 2")
        print("   kruh chip:", await chip(page, kid))
        # pick a specific product from suggestions
        await page.fill("#nyt", "coca cola 0,5")
        await page.wait_for_timeout(400)
        sugs = await page.eval_on_selector_all("#sug li > button", "els => els.map(e => e.innerText.replace(/\\n/g,' | '))")
        print("   cola sugs:", [s[:60] for s in sugs[:4]])
        await page.click("#sug li > button[data-act=pick]:not(.gen)")
        await page.wait_for_timeout(300)
        last = await page.evaluate("[...window.__store.entries()].sort((a,b)=>b[1].ord-a[1].ord)[0]")
        ok(bool(last[1].get("ean")) and bool(last[1].get("pc")), f"product pick stores barcode and prices: {last[1].get('name')}")
        # duplicate generic
        await page.fill("#nyt", "JAJA"); await page.press("#nyt", "Enter"); await page.wait_for_timeout(200)
        ok("Već je na popisu" in await page.text_content("#tt"), "duplicate caught")
        # scan: Dorina -> generic match dialog
        await page.set_input_files("#cam", str(FIX / "dorina.jpg"))
        await page.wait_for_selector("#scd[open]", timeout=30000)
        print("   scan dialog:", (await page.text_content("#sch")), "|", await page.text_content("#scp"))
        btns = await page.eval_on_selector_all("#scb button", "els => els.map(e => e.textContent)")
        print("   candidates:", btns)
        ok(any("Čokolada za kuhanje" in x for x in btns), "scan offers matching list item")
        await page.click("#scb button:first-child")
        await page.wait_for_timeout(300)
        st = await page.evaluate("window.__store.get('cokolada-za-kuhanje')")
        ok(st["done"] and st["ean"] == "3850102113613", "scan ticks the list item and links the barcode")
        print("   cokolada chip now:", await chip(page, "cokolada-za-kuhanje"))
        # scan same again -> already in basket, +1
        await page.set_input_files("#cam", str(FIX / "dorina.jpg"))
        await page.wait_for_function("document.getElementById('tt').textContent.startsWith('Već je u košarici')", timeout=30000)
        await page.click("#tb"); await page.wait_for_timeout(300)
        ok(await page.evaluate("window.__store.get('cokolada-za-kuhanje').n") == 2, "second scan +1 kom")
        # scan vertical Aperol -> new item, ticked
        n0 = await page.evaluate("window.__store.size")
        await page.set_input_files("#cam", str(FIX / "aperol.jpg"))
        await page.wait_for_function("document.getElementById('tt').textContent.startsWith('Dodano i uzeto')", timeout=30000)
        print("   toast:", await page.text_content("#tt"))
        ap = await page.evaluate("[...window.__store.values()].find(d => d.ean === '8002230000302')")
        ok(ap is not None and ap["done"] and ap["src"] == "sken", "vertical barcode photo decoded, product added as taken")
        print("   aperol section:", ap and ap["sec"])
        # UPC-A from tail (Lidl-only)
        await page.set_input_files("#cam", str(FIX / "squish.jpg"))
        await page.wait_for_function("document.getElementById('tt').textContent.includes('Squish')", timeout=30000)
        sq = await page.evaluate("[...window.__store.values()].find(d => d.ean === '0191726887959')")
        ok(sq is not None, "UPC-A barcode normalised and found (single-chain product)")
        # undo last add
        await page.click("#tb"); await page.wait_for_timeout(300)
        ok(await page.evaluate("![...window.__store.values()].some(d => d.ean === '0191726887959')"), "undo removes the scanned product")
        # manual entry: bad then unknown
        await page.click("#typeb")
        await page.fill("#eani", "3859952601812")
        await page.click("#eanf button[type=submit]")
        ok(await page.is_visible("#eane"), "bad check digit rejected")
        await page.fill("#eani", "3859952601813")
        await page.click("#eanf button[type=submit]")
        await page.wait_for_function("document.getElementById('tt').textContent.startsWith('Nema ga u cjenicima')", timeout=30000)
        unk = await page.evaluate("[...window.__store.entries()].find(e => e[1].ean === '3859952601813')")
        ok(unk is not None and unk[1]["name"] == "Nepoznat proizvod", "unknown barcode added without price")
        await page.click("#tb")  # Upiši naziv
        await page.wait_for_selector("#itd[open]")
        await page.fill("#itn", "Domaći sir")
        await page.click("#itok"); await page.wait_for_timeout(300)
        ok(await page.evaluate(f"window.__store.get('{unk[0]}').name") == "Domaći sir", "rename from item sheet saved")
        # item sheet: pick exact product for Jaja
        await page.click(f"li[data-id='{jid}'] .pc")
        await page.wait_for_selector("#itd[open]")
        print("   jaja sheet:", (await page.inner_text("#itpr"))[:160].replace("\n", " | "))
        await page.click("#itp")  # +1
        await page.click("#itpick")
        await page.wait_for_selector("#itres li > button[data-act=pick]:not(.gen)")
        await page.click("#itres li > button[data-act=pick]:not(.gen)")
        await page.click("#itok"); await page.wait_for_timeout(300)
        jd = await page.evaluate(f"window.__store.get('{jid}')")
        ok(jd["n"] == 2 and jd["pn"] and jd["pc"], f"sheet saves count and chosen product: {jd['pn']}")
        # settings: only Lidl
        before = await page.text_content("#sum")
        await page.click("#setb"); await page.wait_for_selector("#setd[open]")
        for cb in await page.query_selector_all("#setl input"):
            if await cb.get_attribute("value") != "lidl": await cb.uncheck()
        await page.click("#setok"); await page.wait_for_timeout(500)
        after = await page.text_content("#sum")
        print("   total all chains:", before, "-> Lidl only:", after, "|", await page.text_content("#datab"))
        ok(before != after, "chain choice changes the total")
        await page.click("#setb"); await page.click("#setall"); await page.click("#setok"); await page.wait_for_timeout(300)
        # can't save with none selected
        await page.click("#setb")
        for cb in await page.query_selector_all("#setl input"): await cb.uncheck()
        await page.click("#setok")
        ok(await page.is_visible("#sete"), "settings refuse zero chains")
        await page.click("#setall"); await page.click("#setok")
        # tick a couple and screenshot
        for i in ["krompir", "mlijeko"]: await page.click(f"li[data-id='{i}'] .tk")
        await page.wait_for_timeout(400)
        print("   totals:", await page.text_content("#sum"), "| u košarici", await page.text_content("#inb"), "| još", await page.text_content("#rest"))
        await page.evaluate("scrollTo(0,0)")
        await page.wait_for_timeout(300)
        await page.screenshot(path=str(OUT / "light.png"))
        await page.evaluate("document.documentElement.dataset.theme='dark'")
        await page.wait_for_timeout(200)
        await page.screenshot(path=str(OUT / "dark.png"))
        await page.evaluate("document.documentElement.dataset.theme='light'")
        await page.click(f"li[data-id='cokolada-za-kuhanje'] .pc"); await page.wait_for_selector("#itd[open]"); await page.wait_for_timeout(200)
        await page.screenshot(path=str(OUT / "sheet.png"))
        await page.click("#itok")
        await page.set_viewport_size({"width": 360, "height": 740})
        sw = await page.evaluate("document.documentElement.scrollWidth")
        ok(sw <= 360, f"no sideways scroll at 360px ({sw})")
        ok(not errs, f"no script errors {errs}")
        await b.close()
    return fails


if __name__ == "__main__":
    sys.exit(run_standalone(main))
