"""Prijašnje kupnje (purchase history) and Trgovine u blizini (nearby stores).

A tick records a purchase; unticking soon after removes it; "Gotovo s kupnjom" clears the list and
keeps the history; suggestions rank what was bought before; the history screen lists days, puts a day
back on the list, deletes one entry or everything, with undo. The stores screen lists the nearest
stores of the chosen chains from a (fake) position, finds a city by name, and the chain chips filter.

    python tests/test_history.py
"""
from helpers import APP, OUT, async_playwright, launch, run_standalone, seed_items, storage_mock

PRICES = "document.querySelector('#datab').textContent.startsWith('Cijene od')"
HIST = "window.__cols.get('history') ? window.__cols.get('history').size : 0"


async def main(URL):
    fails = []

    def ok(c, name, extra=""):
        print(("PASS " if c else "FAIL ") + name + (f"  {extra}" if extra else ""), flush=True)
        if not c:
            fails.append(name)

    async with async_playwright() as p:
        b = await launch(p)
        ctx = await b.new_context(viewport={"width": 360, "height": 780}, service_workers="block",
                                  geolocation={"latitude": 45.815, "longitude": 15.98}, permissions=["geolocation"])
        page = await ctx.new_page()
        await page.add_init_script(storage_mock(seed_items()))
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.goto(URL)
        await page.click("#tilem")
        await page.wait_for_function(PRICES, timeout=60000)
        n = await page.evaluate("window.__items.size")
        ok(await page.text_content("#hists") == "Još ništa kupljeno", "history row says nothing bought yet")
        ok(await page.is_hidden("#doneb"), "finish button hidden while nothing is ticked")

        # tick = purchase, untick soon after = mistake
        await page.click("li[data-id='kava'] .tk")
        await page.wait_for_function(HIST + " === 1")
        h = await page.evaluate("[...window.__cols.get('history').values()][0]")
        ok(h["iid"] == "kava" and h["name"] == "Kava" and isinstance(h.get("u"), int) and h["at"] > 0, "tick writes one history entry with the item and its price", str({k: h[k] for k in ("iid", "name", "u")}))
        ok(await page.text_content("#doneb") == "Gotovo s kupnjom (1)", "finish button shows the ticked count")
        await page.click("li[data-id='kava'] .tk")
        await page.wait_for_function(HIST + " === 0")
        ok(True, "unticking within 10 minutes removes the entry")

        # finish: list cleared, history kept
        await page.click("li[data-id='kava'] .tk")
        await page.click("li[data-id='keksi'] .tk")
        await page.wait_for_function(HIST + " === 2")
        await page.click("#doneb"); ok("Dodirni opet" in await page.text_content("#doneb"), "finish asks first")
        await page.click("#doneb")
        await page.wait_for_function(f"window.__items.size === {n - 2}")
        ok(await page.evaluate(HIST) == 2 and (await page.text_content("#tt")).startswith("Kupnja spremljena: 2 artikla"), "finish clears the bought items, keeps the history, toast says saved")
        ok("Zadnja:" in await page.text_content("#hists") and "2 artikla" in await page.text_content("#hists"), "history row shows the last purchase", await page.text_content("#hists"))

        # suggestions rank what was bought before
        await page.fill("#nyt", "kav")
        await page.wait_for_selector("#sug:not([hidden]) li")
        first = await page.inner_text("#sug li:first-child")
        ok("kupljeno 1×" in first and "Kava" in first, "typing offers the item bought before, with its count", first.replace("\n", " | ")[:80])
        await page.click("#sug li:first-child button")
        await page.wait_for_function("[...window.__items.values()].some(d => d.name === 'Kava' && !d.done)")
        ok(True, "picking it puts Kava back on the list")

        # the history screen
        await page.click("#histb")
        await page.wait_for_selector("#hview:not([hidden])")
        ok(await page.text_content("#h1t") == "Prijašnje kupnje" and await page.is_hidden("#lview"), "history screen opens with its own title")
        ok("kupljeno" in await page.text_content("#hsum") and "ne što si platio" in await page.text_content("#hsum"), "month total with the honest label", (await page.inner_text("#hsum")).replace("\n", " | "))
        ok(await page.evaluate("document.querySelectorAll('#hbody .day').length") == 1 and await page.evaluate("document.querySelectorAll('#hbody .hr').length") == 2, "one day card with two rows")
        ok(await page.is_hidden("#hqf"), "no search box with a single day")
        await page.screenshot(path=str(OUT / "history.png"))
        await page.click("#hbody [data-all]")
        await page.wait_for_function("document.querySelector('#tt').textContent.startsWith('Iz prijašnjih kupnji: dodano 1')", timeout=15000)
        ok(await page.evaluate("[...window.__items.values()].filter(d => d.name === 'Keksi').length") == 1 and await page.evaluate("[...window.__items.values()].filter(d => d.name === 'Kava').length") == 1, "'Dodaj sve opet' adds only what is missing")
        # one row: sheet, delete, undo
        await page.click("#hbody .hr .tk")
        await page.wait_for_selector("#hrd[open]")
        await page.click("#hrdel"); ok("Dodirni opet" in await page.text_content("#hrdel"), "deleting one entry asks first")
        await page.click("#hrdel")
        await page.wait_for_function(HIST + " === 1")
        await page.click("#tb")
        await page.wait_for_function(HIST + " === 2")
        ok(True, "one entry deleted and brought back with Poništi")
        # everything
        await page.click("#hclr"); await page.click("#hclr")
        await page.wait_for_function(HIST + " === 0")
        ok(await page.evaluate("document.querySelector('#hbody').textContent.includes('Ovdje ostaje sve')"), "history cleared: empty-state text")
        await page.click("#tb")
        await page.wait_for_function(HIST + " === 2")
        ok(True, "Poništi restores the history")
        await page.click("#back")
        await page.wait_for_selector("#lview:not([hidden])")
        ok(await page.text_content("#h1t") == "Moj popis", "back from history returns to the list")

        # empty list after a finished purchase offers the last day again
        await page.evaluate("[...window.__items.entries()].filter(e => !e[1].done).forEach(e => document.querySelector(`li[data-id='${e[0]}'] .tk`).click())")
        await page.wait_for_function(f"window.__items.size > 0 && [...window.__items.values()].every(d => d.done)")
        await page.click("#doneb"); await page.click("#doneb")
        await page.wait_for_function("window.__items.size === 0")
        ok("Zadnja kupnja" in await page.text_content("#ph") and await page.is_visible("#hquick"), "empty list names the last purchase and offers 'Dodaj sve opet'", await page.text_content("#ph"))
        await page.click("#hquick")
        await page.wait_for_function(f"window.__items.size === {n}", timeout=30000)
        ok(await page.evaluate("[...window.__items.values()].every(d => !d.done)"), "the whole purchase is back on the list, unticked")

        # nearby stores
        await page.click("#back")
        await page.wait_for_selector("#home:not([hidden])")
        await page.click("#tilet")
        await page.wait_for_selector("#sview:not([hidden])")
        ok(await page.evaluate("document.querySelectorAll('#schips .chip.on').length") == 8, "all eight chains on")
        ok("Dopusti lokaciju" in await page.text_content("#snote"), "without a position the screen asks, no error")
        await page.click("#sloc")
        await page.wait_for_selector("#sbody li", timeout=20000)
        rows = await page.evaluate("[...document.querySelectorAll('#sbody li')].map(li => li.innerText.replace(/\\n/g, ' | '))")
        print("    nearest:", rows[:3])
        ok(0 < len(rows) <= 20 and " km" in rows[0], "nearest stores listed with distances")
        ok((await page.get_attribute("#sbody li a.go", "href")).startswith("https://www.google.com/maps/dir/"), "'Vodi me' opens directions")
        ok("Najbliže" in await page.text_content("#snote") and await page.is_visible("#smore"), "note says the radius; 'Prikaži više' offered")
        await page.click("#schips .chip[data-c='konzum']")
        await page.wait_for_timeout(300)
        ok(not await page.evaluate("[...document.querySelectorAll('#sbody li b')].some(b => b.textContent.startsWith('Konzum'))"), "chain chip off hides that chain")
        await page.click("#schips .chip[data-c='konzum']")
        await page.fill("#sq", "Split")
        await page.wait_for_function("document.querySelector('#snote').textContent.includes('Split')")
        ok(await page.evaluate("[...document.querySelectorAll('#sbody li')].every(li => li.textContent.includes('Split'))") and await page.evaluate("document.querySelectorAll('#sbody li').length") > 0, "typing a city lists its stores")
        await page.screenshot(path=str(OUT / "stores.png"))
        await page.click("#back")
        ok(await page.is_visible("#home"), "back from stores returns home")

        ok(not errors, "no script errors", str(errors)[:300])
        await ctx.close()
        await b.close()
    return fails


if __name__ == "__main__":
    raise SystemExit(run_standalone(main))
