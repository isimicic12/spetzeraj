"""Standalone-app checks: the list lives in the phone's storage and survives a reload, the backup file
round-trips (restore only adds what is missing), and once the service worker is installed the app and
the prices open with no network at all.

    python tests/test_pwa.py
"""
import json
from helpers import OUT, async_playwright, launch, run_standalone, seed_items, storage_mock

PRICES = "document.querySelector('#datab').textContent.startsWith('Cijene od')"


async def main(URL):
    fails = []

    def ok(c, name, extra=""):
        print(("PASS " if c else "FAIL ") + name + (f"  {extra}" if extra else ""), flush=True)
        if not c:
            fails.append(name)

    async with async_playwright() as p:
        b = await launch(p)
        ctx = await b.new_context(viewport={"width": 360, "height": 780}, accept_downloads=True)
        page = await ctx.new_page()
        await page.add_init_script(storage_mock(seed_items()))
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.goto(URL)
        await page.click("#tilem")  # the home screen: open the private list
        await page.wait_for_function(PRICES, timeout=60000)
        await page.wait_for_function("navigator.serviceWorker.controller !== null", timeout=30000)
        await page.wait_for_function("caches.open('data').then(c => c.keys()).then(k => ['brands.json', 'base.csv', 'tail.csv'].every(f => k.some(r => r.url.includes(f))))", timeout=60000)

        await page.fill("#nyt", "jaja")
        await page.press("#nyt", "Enter")
        await page.wait_for_function("[...window.__items.values()].some(d => d.name === 'Jaja')")
        n = await page.evaluate("window.__items.size")

        # selection mode: pick two, delete, undo
        await page.click("#selb")
        await page.click("li[data-id='kava'] .tk")
        await page.click("li[data-id='keksi'] .tk")
        ok(await page.evaluate("document.querySelector('#seln').textContent") == "2 odabrano" and await page.evaluate("document.querySelector('li[data-id=\"kava\"]').classList.contains('sel')"), "selection mode counts the picked items")
        await page.click("#seldel")
        await page.click("#seldel")
        await page.wait_for_function("!window.__items.has('kava') && !window.__items.has('keksi')")
        ok(await page.evaluate("document.body.classList.contains('sel')") is False, "delete removes the picked items and leaves selection mode")
        await page.click("#tb")
        await page.wait_for_function("window.__items.has('kava') && window.__items.has('keksi')")
        ok(True, "Poništi brings them back")

        # backup file
        await page.click("#setb")
        async with page.expect_download() as dl:
            await page.click("#bkup")
        path = await (await dl.value).path()
        data = json.loads(open(path, encoding="utf-8").read())
        saved = [k for k in data.get("docs", {}) if k.startswith("items/")]
        ok(data.get("app") == "popis-za-kupovinu" and len(saved) == n, "backup file holds every item", f"{len(saved)} of {n}")
        await page.keyboard.press("Escape")

        # no network at all: the page and the prices come from the service worker, the list from storage
        await ctx.set_offline(True)
        await page.reload()
        await page.click("#tilem")
        await page.wait_for_function(PRICES, timeout=30000)
        ok(await page.evaluate("window.__items.size") == n, "list survives a reload")
        ok(await page.evaluate("[...window.__items.values()].some(d => d.name === 'Jaja')"), "the added item is still there")
        ok(await page.evaluate("document.querySelector('#list').textContent.includes('Jaja')"), "and it is drawn")
        await page.screenshot(path=str(OUT / "pwa-offline.png"))

        # delete the bought item, then restore from the backup: only the missing one comes back
        jid = await page.evaluate("[...window.__items.entries()].find(e => e[1].name === 'Jaja')[0]")
        await page.click(f"li[data-id='{jid}'] .tk")
        await page.wait_for_function(f"window.__items.get('{jid}').done === true")
        await page.click("#delb")
        await page.click("#delb")
        await page.wait_for_function(f"window.__items.size === {n - 1}")
        await page.click("#setb")
        await page.set_input_files("#bkfile", path)
        await page.wait_for_function("document.querySelector('#tt').textContent.startsWith('Vraćeno iz kopije')")
        ok(await page.evaluate("window.__items.size") == n, "restore adds back only the missing item")
        ok(await page.evaluate("[...window.__items.values()].filter(d => d.name === 'Jaja').length") == 1, "no duplicate after restore")

        # every item bought: "Gotovo s kupnjom" appears, asks once, clears the list, undo brings it back
        ok(await page.is_hidden("#doneb"), "done button hidden while something is left")
        await page.evaluate("[...window.__items.entries()].filter(e => !e[1].done).forEach(e => document.querySelector(`li[data-id='${e[0]}'] .tk`).click())")
        await page.wait_for_selector("#doneb:visible")
        await page.click("#doneb"); ok("Dodirni opet" in await page.text_content("#doneb"), "done button asks first")
        await page.click("#doneb")
        await page.wait_for_function("window.__items.size === 0")
        ok(await page.is_hidden("#doneb"), "done button gone with the list")
        await page.click("#tb")
        await page.wait_for_function(f"window.__items.size === {n}")
        ok(True, "undo restores the whole list")
        ok(not errors, "no script errors", str(errors)[:300])
        await ctx.close()
        await b.close()
    return fails


if __name__ == "__main__":
    raise SystemExit(run_standalone(main))
