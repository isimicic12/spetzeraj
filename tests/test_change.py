"""Changing an item into a specific product (Mlijeko -> Lagano jutro), long press opens the item sheet."""
import asyncio, json, sys
from helpers import FIX, OUT, async_playwright, launch, run_standalone, seed_items, storage_mock
seed = seed_items(); seed["mlijeko"].update(n=3, q="mlijeko 1 l")
MOCK = storage_mock(seed)
fails = []
def ok(c, label):
    print(("PASS " if c else "FAIL ") + label)
    if not c: fails.append(label)
async def main(URL):
    async with async_playwright() as p:
        b = await launch(p)
        page = await b.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2, service_workers="block", has_touch=True)
        errs = []
        page.on("pageerror", lambda e: errs.append(str(e)))
        page.on("console", lambda m: m.type == "error" and "ERR_FAILED" not in m.text and errs.append(m.text))
        await page.add_init_script(MOCK)
        await page.goto(URL)
        await page.click("#tilem")  # the home screen: open the private list
        await page.wait_for_selector(".it")
        await page.wait_for_function("document.getElementById('datab').textContent.startsWith('Cijene od')", timeout=60000)
        await page.wait_for_timeout(2500)
        print("   milk row before:", (await page.inner_text("li[data-id='mlijeko']")).replace("\n", " | "))
        await page.click("li[data-id='mlijeko'] .pc"); await page.wait_for_selector("#itd[open]")
        ok(await page.evaluate("document.activeElement.id") != "itn", "opening an item does not focus the name box (no keyboard)")
        print("   change button:", await page.text_content("#itpick"))
        await page.click("#itpick"); await page.wait_for_selector("#itres li")
        sel = await page.evaluate("(() => { const i = document.getElementById('itq'); return [i.value, i.selectionStart, i.selectionEnd]; })()")
        ok(sel[1] == 0 and sel[2] == len(sel[0]), f"search box prefilled and selected: {sel}")
        await page.keyboard.type("lagano jutro"); await page.wait_for_timeout(400)
        rowsx = await page.eval_on_selector_all("#itres li", "els => els.slice(0,6).map(e => e.innerText.replace(/\\n/g,' | '))")
        print("   results:", rowsx)
        target = await page.evaluate("[...document.querySelectorAll('#itres li > button[data-act=pick]')].findIndex(b => /traj\\.mlijeko 1,5/.test(b.textContent))")
        ok(target >= 0, "Lagano jutro UHT milk found")
        btns = await page.query_selector_all("#itres li > button[data-act=pick]")
        await btns[target].click(); await page.wait_for_timeout(200)
        print("   name box now:", await page.input_value("#itn"))
        print("   price box:", (await page.inner_text("#itpr"))[:120].replace("\n", " | "))
        await page.click("#itok"); await page.wait_for_timeout(400)
        d = await page.evaluate("window.__items.get('mlijeko')")
        ok(d["ean"] == "3850354017103" and d["name"].startswith("Lagano jutro") and d["n"] == 3 and d["q"] == "mlijeko 1 l", f"saved: {d['name']} / {d['ean']} / n={d['n']} / q={d['q']} / br={d.get('br')}")
        print("   milk row after:", (await page.inner_text("li[data-id='mlijeko']")).replace("\n", " | "))
        # long press opens the sheet without ticking
        box = await page.query_selector("li[data-id='kava'] .tk")
        await box.scroll_into_view_if_needed()
        bb = await box.bounding_box()
        await page.mouse.move(bb["x"] + 40, bb["y"] + bb["height"] / 2); await page.mouse.down(); await page.wait_for_timeout(750); await page.mouse.up()
        await page.wait_for_timeout(600)
        ok(await page.is_visible("#itd[open]"), "long press opens the item")
        ok(await page.evaluate("window.__items.get('kava').done") is False, "long press didn't tick it")
        await page.click("#itok"); await page.wait_for_timeout(200)
        await page.click("li[data-id='kava'] .tk"); await page.wait_for_timeout(300)
        ok(await page.evaluate("window.__items.get('kava').done") is True, "a normal tap still ticks")
        await page.evaluate("scrollTo(0, 0)")
        await page.screenshot(path=str(OUT / "c_main.png"))
        ok(not errs, f"no script errors {errs}")
        await b.close()
    return fails


if __name__ == "__main__":
    sys.exit(run_standalone(main))
