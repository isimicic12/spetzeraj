"""Live camera scanning: Chromium is started with a fake camera that shows the Dorina barcode photo
(an .mjpeg file is just JPEG frames one after another). The scanner must read it by itself, keep
running for the next product, not count the same barcode twice while it stays in view, and release
the camera on "Gotovo".

    python tests/test_scan.py
"""
from helpers import FIX, OUT, async_playwright, launch, run_standalone, seed_items, storage_mock


async def main(URL):
    fails = []

    def ok(c, name, extra=""):
        print(("PASS " if c else "FAIL ") + name + (f"  {extra}" if extra else ""), flush=True)
        if not c:
            fails.append(name)

    feed = OUT / "camera.mjpeg"
    feed.write_bytes((FIX / "dorina.jpg").read_bytes() * 2)
    async with async_playwright() as p:
        b = await launch(p, ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
                             f"--use-file-for-fake-video-capture={feed}"])
        ctx = await b.new_context(viewport={"width": 360, "height": 780}, permissions=["camera"], service_workers="block")
        page = await ctx.new_page()
        await page.add_init_script(storage_mock(seed_items()))
        await page.add_init_script("window.__buzz = []; navigator.vibrate = ms => (window.__buzz.push(ms), true);")
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.goto(URL)
        await page.click("#tilem")  # the home screen: open the private list
        await page.wait_for_function("document.querySelector('#datab').textContent.startsWith('Cijene od')", timeout=60000)

        await page.click("#scanb")
        await page.wait_for_selector("#livd[open]", timeout=15000)
        ok(await page.evaluate("!!document.querySelector('#livv').srcObject"), "camera stream attached to the video")
        ok(await page.evaluate("getComputedStyle(document.querySelector('.dock')).display === 'none' && document.querySelector('#livd').getBoundingClientRect().height >= innerHeight - 1"), "scanner fills the screen and the scan buttons are gone")
        await page.wait_for_selector("#scd[open]", timeout=40000)
        await page.screenshot(path=str(OUT / "scan-live.png"))
        btns = await page.eval_on_selector_all("#scb button", "els => els.map(e => e.textContent)")
        ok(any("Čokolada za kuhanje" in x for x in btns), "live scan read the barcode and asks which item it is", str(btns)[:120])
        await page.click("#scb button:first-child")
        await page.wait_for_function("window.__items.get('cokolada-za-kuhanje').done === true")
        ok(await page.evaluate("window.__items.get('cokolada-za-kuhanje').ean") == "3850102113613", "the item is ticked with its barcode")
        ok(await page.evaluate("document.querySelector('#livd').open"), "scanner stays open for the next product")
        ok(await page.evaluate("window.__buzz.length >= 1 && window.__buzz.every(ms => ms > 0)"), "the phone vibrates on the hit")
        await page.wait_for_timeout(4000)
        ok((await page.evaluate("window.__items.get('cokolada-za-kuhanje').n || 1")) == 1 and not await page.evaluate("document.querySelector('#scd').open"),
           "the same barcode still in view is not counted again")
        await page.click("#livx")
        ok(not await page.evaluate("document.querySelector('#livd').open") and not await page.evaluate("!!document.querySelector('#livv').srcObject"),
           "Gotovo closes the scanner and releases the camera")
        ok(await page.evaluate("getComputedStyle(document.querySelector('.dock')).display !== 'none'"), "scan buttons are back")

        # two photos from the gallery in one go
        await page.click("#scanb")
        await page.wait_for_selector("#livd[open]", timeout=15000)
        await page.set_input_files("#gal", [str(FIX / "aperol.jpg"), str(FIX / "squish.jpg")])
        await page.wait_for_function("[...window.__items.values()].filter(d => d.ean === '8002230000302' || d.ean === '0191726887959').length === 2", timeout=90000)
        await page.wait_for_function("document.querySelector('#tt').textContent.startsWith('Pročitano: 2 barkoda')", timeout=15000)
        ok(not await page.evaluate("document.querySelector('#livd').open"), "gallery import: both barcodes added as taken, camera closed, one summary")
        await page.go_back()
        await page.wait_for_function("!document.querySelector('#home').hidden", timeout=5000)
        ok(True, "browser back returns from the list to the home screen")
        ok(not errors, "no script errors", str(errors)[:300])
        await ctx.close()
        await b.close()
    return fails


if __name__ == "__main__":
    raise SystemExit(run_standalone(main))
