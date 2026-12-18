"""Brand picker (all brands from all chains), standard list, clearing bought items, super ušteda with a locked brand."""
import asyncio, json, sys
from helpers import FIX, OUT, ZX, async_playwright, launch, run_standalone, seed_items, storage_mock
seed = seed_items()
seed["krompir"].update(n=2, q="krumpir 5 kg"); seed["maslac"].update(n=3); seed["mlijeko"].update(n=3, q="mlijeko 1 l")
MOCK = storage_mock(seed)
fails = []
def ok(c, label):
    print(("PASS " if c else "FAIL ") + label)
    if not c: fails.append(label)
async def main(URL):
    async with async_playwright() as p:
        b = await launch(p)
        page = await b.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        await page.route("**/fonts.g*/**", lambda r: r.abort())
        await page.route("https://cdn.jsdelivr.net/**", lambda r: r.fulfill(status=200, body=ZX, content_type="application/javascript"))
        errs = []
        page.on("pageerror", lambda e: errs.append(str(e)))
        page.on("console", lambda m: m.type == "error" and "ERR_FAILED" not in m.text and errs.append(m.text))
        await page.add_init_script(MOCK)
        await page.goto(URL)
        await page.wait_for_selector(".it")
        await page.wait_for_function("document.getElementById('datab').textContent.startsWith('Cijene od')", timeout=60000)
        await page.wait_for_timeout(2500)   # let the single-chain file load too
        ok(await page.text_content("#tplb") == "Standardni popis", "standard-list button shown")
        # --- brand picker ---
        await page.fill("#nyt", "mlijeko"); await page.wait_for_selector("#sug .chip")
        lbl = await page.text_content("#sug .brands .lbl"); chips = await page.eval_on_selector_all("#sug .chips .chip", "els => els.map(e => e.textContent.trim())")
        print("   ", lbl, "|", chips[:13])
        ok(any(c.startswith("Dukat") for c in chips), "brand chips include Dukat")
        await page.click("#sug .chip.more"); await page.wait_for_timeout(200)
        allchips = await page.eval_on_selector_all("#sug .chips .chip", "els => els.map(e => e.textContent.trim().replace(/\\s+\\d+$/, ''))")
        print("    all brands:", len(allchips), [c for c in allchips if c.lower().startswith(("spar", "s-b", "k plus", "pilos", "milbona", "k-classic", "z bregov", "moja"))])
        ok(any(c.lower().startswith("spar") or c.lower().startswith("s-budget") for c in allchips), "Spar brands available")
        # pick Dukat -> any Dukat
        dukat = await page.evaluate("[...document.querySelectorAll('#sug .chip')].find(c => c.textContent.trim().startsWith('Dukat ')).dataset.b")
        await page.click(f"#sug .chip[data-b='{dukat}']"); await page.wait_for_selector("#sug .bh")
        print("    brand view:", (await page.inner_text("#sug"))[:300].replace("\n", " | "))
        await page.click("#sug li > button.gen")
        await page.wait_for_timeout(400)
        it = await page.evaluate("[...window.__items.values()].sort((a,b)=>b.ord-a.ord)[0]")
        ok(it["br"] == "Dukat" and it["q"] == "mlijeko" and not it.get("ean"), f"added 'Mlijeko' locked to Dukat: {it.get('name')} br={it.get('br')} tp={it.get('tp')}")
        # Enter with a brand selected
        await page.fill("#nyt", "maslac"); await page.wait_for_selector("#sug .chip")
        mb = await page.evaluate("[...document.querySelectorAll('#sug .chips .chip')][0].dataset.b")
        await page.click(f"#sug .chip[data-b='{mb}']"); await page.wait_for_selector("#sug .bh")
        await page.press("#nyt", "Enter"); await page.wait_for_timeout(400)
        it2 = await page.evaluate("[...window.__items.values()].sort((a,b)=>b.ord-a.ord)[0]")
        ok(it2["name"] == "Maslac" and it2["br"], f"Enter adds the chosen brand: {it2['name']} / {it2['br']}")
        # a Spar-only product chosen even though the averages use only Konzum
        await page.click("#setb"); await page.wait_for_selector("#setd[open]")
        for cb in await page.query_selector_all("#setl input"):
            if await cb.get_attribute("value") != "konzum": await cb.uncheck()
        await page.click("#setok"); await page.wait_for_timeout(300)
        await page.fill("#nyt", "mlijeko"); await page.wait_for_selector("#sug .chip")
        await page.click("#sug .chip.more"); await page.wait_for_timeout(150)
        sb = await page.evaluate("(() => { const c = [...document.querySelectorAll('#sug .chip')].find(c => /^(S-budget|Spar)\\b/i.test(c.textContent.trim())); return c && c.dataset.b; })()")
        ok(sb is not None, "Spar brand still offered while only Konzum is selected")
        if sb:
            await page.click(f"#sug .chip[data-b='{sb}']"); await page.wait_for_selector("#sug .bh")
            first = await page.inner_text("#sug li:nth-child(3)")
            print("    spar product row:", first.replace("\n", " | "))
            await page.click("#sug li:nth-child(3) > button"); await page.wait_for_timeout(400)
            it3 = await page.evaluate("[...window.__items.values()].sort((a,b)=>b.ord-a.ord)[0]")
            ok(bool(it3.get("ean")) and it3.get("pc", "").find("d") >= 0, f"Spar product added with its prices: {it3['name']} {it3['pc']}")
            chipt = await page.text_content(f"li[data-id='{[k for k,v in (await page.evaluate('[...window.__items.entries()]')) if v.get('ean') == it3['ean']][0]}'] .pc")
            print("    its price chip:", chipt)
        await page.click("#setb"); await page.click("#setall"); await page.click("#setok"); await page.wait_for_timeout(300)
        # item sheet: switch the Dukat milk to any brand
        mid = await page.evaluate("[...window.__items.entries()].find(e => e[1].br === 'Dukat' && e[1].q === 'mlijeko')[0]")
        await page.click(f"li[data-id='{mid}'] .pc"); await page.wait_for_selector("#itd[open]")
        print("    sheet:", (await page.inner_text("#itpr"))[:140].replace("\n", " | "))
        ok(await page.is_visible("#itgen"), "sheet offers 'any brand'")
        await page.click("#itpick"); await page.wait_for_selector("#itres .chip, #itres .bh")
        ok(await page.is_visible("#itres .bh"), "sheet search opens on the chosen brand")
        await page.click("#itres .bh .chip"); await page.wait_for_selector("#itres .brands")
        await page.click("#itres li > button.gen"); await page.click("#itok"); await page.wait_for_timeout(300)
        ok(await page.evaluate(f"window.__items.get('{mid}').br") == "", "brand cleared from the sheet")
        # --- standard list ---
        await page.click("#tplb"); await page.wait_for_selector("#tpd[open]")
        ok(await page.is_disabled("#tpload"), "load disabled before a list is saved")
        await page.click("#tpsave"); await page.wait_for_timeout(400)
        tdoc = await page.evaluate("window.__cols.get('meta') && window.__cols.get('meta').get('standard')")
        n_items = await page.evaluate("window.__items.size")
        ok(tdoc and len(tdoc["items"]) == n_items, f"saved {len(tdoc['items']) if tdoc else 0} of {n_items} items as the standard list")
        print("    toast:", await page.text_content("#tt"))
        ok("(" in await page.text_content("#tplb"), "button shows the count: " + await page.text_content("#tplb"))
        await page.click("#tpsave"); ok("Dodirni opet" in await page.text_content("#tpsave"), "replacing asks for a second tap")
        await page.click("#tpx")
        # tick everything, then delete what was bought
        for el in await page.query_selector_all("li.it:not(.on) .tk"): await el.click()
        await page.wait_for_timeout(500)
        await page.click("#delb"); ok("Dodirni opet" in await page.text_content("#delb"), "clear-bought asks first")
        await page.click("#delb"); await page.wait_for_timeout(800)
        ok(await page.evaluate("window.__items.size") == 0, "bought items deleted")
        await page.wait_for_selector("#tpquick:not([hidden])")
        print("    empty-state button:", await page.text_content("#tpquick"))
        await page.click("#tpquick"); await page.wait_for_function("document.getElementById('tt').textContent.startsWith('Sa standardnog popisa')", timeout=20000)
        print("    toast:", await page.text_content("#tt"))
        ok(await page.evaluate("window.__items.size") == n_items, "standard list put back on the list")
        ok(await page.evaluate("[...window.__items.values()].every(d => !d.done)"), "all restored items are unticked")
        ok(await page.evaluate("[...window.__items.values()].some(d => d.br === 'Spar' || d.br === 'S-budget' || (d.ean && d.pc.includes('d')))"), "brand/product choices kept in the standard list")
        # loading again adds nothing
        await page.click("#tplb"); await page.click("#tpload"); await page.wait_for_timeout(500)
        ok("već je na popisu" in await page.text_content("#tt"), "loading twice doesn't duplicate")
        # super ušteda keeps a locked brand when swapping is off
        await page.fill("#nyt", "mlijeko"); await page.wait_for_selector("#sug .chip")
        await page.click(f"#sug .chip[data-b='{dukat}']"); await page.wait_for_selector("#sug .bh"); await page.click("#sug li > button.gen"); await page.wait_for_timeout(300)
        await page.click("#svb"); await page.wait_for_selector("#svbody .bar2", timeout=60000)
        if await page.is_checked("#svsub"): await page.click("#svsub")
        await page.wait_for_selector("#svbody .bar2", timeout=60000)
        rows_ = await page.eval_on_selector_all("#svbody .grp li", "els => els.map(e => e.innerText.replace(/\\n/g, ' | '))")
        milk = [r for r in rows_ if r.startswith("Mlijeko |")]
        print("    milk rows in plan:", milk)
        ok(any("dukat" in r.lower() for r in milk), "with swapping off, the Dukat milk stays Dukat")
        await page.click("#svx")
        await page.screenshot(path=str(OUT / "b_main.png"))
        await page.fill("#nyt", "mlijeko"); await page.wait_for_selector("#sug .chip"); await page.wait_for_timeout(200)
        await page.evaluate("document.getElementById('sug').scrollIntoView({block:'start'})")
        await page.screenshot(path=str(OUT / "b_sug.png"))
        ok(not errs, f"no script errors {errs}")
        await b.close()
    return fails


if __name__ == "__main__":
    sys.exit(run_standalone(main))
