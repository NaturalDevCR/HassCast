import asyncio
import os

import pytest
from library import Library
from media import Studio
from playback import Engine
from server import management
from test_hasscast import FakePlayer, picture
from test_media import samples, settle  # noqa: F401
from test_schedule import at
from tv import TvHub

playwright = pytest.importorskip("playwright.async_api")


@pytest.mark.parametrize("width", [390, 1280])
async def test_interface(tmp_path, width, aiohttp_server):
    engine = Engine(Library(tmp_path / "ui.db"), FakePlayer())
    engine.clock = lambda: at("30T09:00")
    await engine.discover()
    server = await aiohttp_server(management(engine, "127.0.0.1"))
    async with playwright.async_playwright() as pw:
        browser = await pw.chromium.launch(channel=os.getenv("CHROME_CHANNEL"))
        page = await browser.new_page(viewport={"width": width, "height": 860})
        page.set_default_timeout(3500)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.goto(str(server.make_url("/")))

        async def press(name):
            await page.get_by_role("button", name=name, exact=True).first.click()

        async def snap(title):
            await page.screenshot(
                path=tmp_path / f"{title}-{width}.png", full_page=True
            )
            assert await page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            )

        await page.locator(".welcome").wait_for()
        await snap("home")
        await press("Library")
        await page.locator("#files").set_input_files(
            [
                dict(name=f"Slide{i}.png", mimeType="image/png", buffer=picture())
                for i in [1, 2]
            ]
        )
        await page.locator(".photo").nth(1).wait_for()
        await page.locator("#search").fill("SLÍDE2")
        assert await page.locator(".photo:visible").count() == 1
        # New content arrives while someone types. The search and its focus stay.
        engine.lib.upload("Other", "", [b"x"] * 3)
        await page.locator(".photo").nth(2).wait_for(state="attached")
        assert await page.locator(".photo:visible").count() == 1
        assert await page.evaluate("document.activeElement.id") == "search"
        await page.locator("#search").fill("nothing")
        await page.get_by_text("Nothing matches this search.").wait_for()
        await snap("search")
        await page.locator("#search").fill("")
        assert await page.locator(".photo:visible").count() == 3
        other = next(i for i, x in engine.lib.images.items() if x["name"] == "Other")
        engine.lib.edit(dict(action="delete_image", id=other))
        await page.locator(".photo").nth(2).wait_for(state="detached")
        # What the page does not show must not draw it again.
        await page.evaluate("document.querySelector('.photos').mark = 1")
        await engine.discover()
        engine.observed["tv:reception"] = 5
        await asyncio.sleep(1.5)
        assert await page.evaluate("document.querySelector('.photos').mark") == 1
        await press("Playlists")
        await press("New playlist")
        await page.locator("[name=name]").fill("Welcome loop")
        for i in range(2):
            await page.locator("[data-add]").nth(i).click()
        await page.locator("[name=type]").select_option(label="Slide")
        await page.locator("[name=pace]").select_option(label="Slow")
        await page.wait_for_function(
            "document.querySelector('#transition').getAnimations({subtree:true}).length===2"
        )
        await snap("transition")
        await press("Move up")
        await press("Save")
        await page.locator("#modal").wait_for(state="hidden")
        saved = next(iter(engine.lib.config["lists"].values()))
        assert saved["transition"] == {"type": "slide", "duration": 1500}
        assert saved["repeat"] is True
        await press("New Year")
        await press("Configure screens")
        assert not await page.locator("[data-e]:checked").count()
        await press("Cancel")
        # Two televisions and one Cast screen kept from an earlier version.
        blank = dict(playlist="", quality="hd", group="")
        names = {e: d["name"] for e, d in engine.devices.items()}
        names["media_player.old"] = "Terrace"
        engine.lib.save(screens={e: {"name": n, **blank} for e, n in names.items()})
        await page.reload()
        await press("Overview")
        await page.get_by_text("Terrace").wait_for()
        await snap("retired")
        # Labels must fit inside their buttons, not spill out of a round one.
        assert not await page.evaluate(
            "[...document.querySelectorAll('.controls button')]"
            ".filter(b=>b.scrollWidth>b.clientWidth||b.scrollHeight>b.clientHeight)"
            ".map(b=>b.innerText||b.title)"
        )
        await press("Screens")
        await page.get_by_text("Google Cast · No longer works").wait_for()
        await press("Move to Google TV")
        assert await page.locator("[name=name]").input_value() == "Terrace"
        await press("Cancel")
        await press("Remove Terrace")
        await press("Confirm")
        await page.locator("#modal").wait_for(state="hidden")
        await press("Configure several")
        await page.locator("#common").select_option(label="Welcome loop")
        for check in await page.locator("[data-e]").all():
            await check.check()
        await snap("assign")
        await press("Save selection")
        await page.locator("#modal").wait_for(state="hidden")
        assert len(engine.lib.config["screens"]) == 2 and not engine.player.calls
        assert all(row["playlist"] for row in engine.lib.config["screens"].values())
        await press("New Year")
        await page.locator("[name=zone]").select_option("Asia/Tokyo")
        await page.wait_for_function(
            "document.querySelector('#eventTime').innerText.includes('Asia/Tokyo') && document.querySelector('#animation').naturalWidth>0"
        )
        await snap("countdown")
        await page.locator("[name=background]").select_option(index=1)
        await press("Save countdown")
        await page.wait_for_function(
            "data.countdown.zone==='Asia/Tokyo' && !!data.countdown.background"
        )
        await press("Simulate midnight")
        await page.wait_for_function(
            "document.querySelector('#eventTime').innerText.includes('Simulation')"
        )
        await press("Choose screens")
        assert await page.locator("[name=target]:checked").count() == 0
        await press("Cancel")
        assert not engine.player.calls
        await press("View real time")
        await press("Schedule start")
        assert await page.locator("[name=target]:checked").count() == 0
        await page.locator("[name=time]").fill("23:55")
        await page.locator("[name=target]").last.check()
        await snap("schedule-start")
        await press("Confirm schedule")
        await page.locator("#modal").wait_for(state="hidden")
        plan = engine.lib.config["countdown_schedule"]
        assert (
            len(plan["targets"]) == 1
            and plan["time"] == "23:55"
            and plan["event"]["zone"] == "Asia/Tokyo"
        )
        await snap("scheduled")
        await press("Edit start")
        assert await page.locator("[name=target]:checked").count() == 1
        await page.locator("[name=target]").first.check()
        await press("Save changes")
        await page.locator("#modal").wait_for(state="hidden")
        assert len(engine.lib.config["countdown_schedule"]["targets"]) == 2
        await press("Schedule")
        await press("View countdown")
        await press("Cancel start")
        await press("Yes, cancel start")
        await page.locator("#modal").wait_for(state="hidden")
        assert (
            engine.lib.config["countdown_schedule"] is None and not engine.player.calls
        )
        await press("Schedule")
        await press("New schedule")
        await page.locator("[name=name]").fill("Breakfast")
        await page.locator("[name=playlist]").select_option(label="Welcome loop")
        for check in await page.locator("[name=targets]").all():
            await check.check()
        await page.locator("[name=enabled]").check()
        await page.locator("[name=since]").fill("2026-12-30")
        await page.locator("[name=until]").fill("2027-01-05")
        await snap("rule")
        await press("Save schedule")
        await page.locator("#modal").wait_for(state="hidden")
        assert not engine.lib.config["automatic"] and not engine.player.calls
        # Wednesday to Friday of this week, Monday and Tuesday of the next one.
        assert await page.locator(".slot").count() == 3
        await page.get_by_text("from 2026-12-30 until 2027-01-05").wait_for()
        await snap("schedule")
        await press("Next week")
        assert await page.locator(".slot").count() == 2
        await press("Today")
        await press("Edit schedule")
        await page.locator("[name=kind]").select_option("date")
        await page.locator("[name=start]").fill("22:00")
        await page.locator("[name=end]").fill("02:00")
        await press("Save schedule")
        await page.locator("#modal").wait_for(state="hidden")
        await press("Enabled")
        await press("Confirm")
        await page.locator("#modal").wait_for(state="hidden")
        assert not next(iter(engine.lib.config["rules"].values()))["enabled"]
        assert not engine.player.calls
        await press("Overview")
        await snap("overview")
        await press("Control selection")
        for check in await page.locator("[name=target]").all():
            await check.check()
        await press("Apply")
        await page.locator("#modal").wait_for(state="hidden")
        await press("Pause")
        await press("Resume")
        await press("Next")
        await press("Stop")
        await page.locator("[aria-label=Play]").wait_for()
        assert len(engine.sessions) == 1
        await press("Monitoring")
        await page.locator(".event").first.wait_for()
        await snap("history")
        await page.locator("#hKind").select_option("error")
        await page.get_by_text("No events match these filters.").wait_for()
        assert not errors
        await browser.close()
    engine.lib.db.close()


@pytest.mark.parametrize("width", [390, 1280])
async def test_google_tv(tmp_path, width, aiohttp_server):
    lib = Library(tmp_path / "tv.db")
    hub = TvHub(lib, FakePlayer())
    engine = Engine(lib, hub)
    hub.attach(engine, asyncio.Lock())
    await engine.discover()
    server = await aiohttp_server(management(engine, "127.0.0.1", tv=hub))
    async with playwright.async_playwright() as pw:
        browser = await pw.chromium.launch(channel=os.getenv("CHROME_CHANNEL"))
        page = await browser.new_page(viewport={"width": width, "height": 860})
        page.set_default_timeout(3500)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.goto(str(server.make_url("/")))

        async def press(name):
            await page.get_by_role("button", name=name, exact=True).first.click()

        async def snap(title):
            await page.screenshot(
                path=tmp_path / f"{title}-{width}.png", full_page=True
            )
            assert await page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            )

        await page.locator(".welcome").wait_for()
        await snap("tv-home")
        code = hub.request("Chromecast <b>")["code"]
        await press("Add Google TV")
        await page.locator("[name=name]").fill("Reception")
        await page.locator("[name=code]").fill(
            "111111" if code != "111111" else "222222"
        )
        await press("Pair")
        await page.get_by_text("Wrong or expired code").wait_for()
        await page.locator("[name=code]").fill(f"{code[:3]} {code[3:]}")
        await snap("tv-code")
        await press("Pair")
        await page.locator("#modal").wait_for(state="hidden")
        await page.get_by_text("Google TV · Chromecast <b>").wait_for()
        screen = next(iter(engine.lib.config["screens"]))
        await press("Remote permissions")
        await page.locator("[name=choose]").uncheck()
        await snap("tv-permissions")
        await press("Save")
        await page.get_by_text("The remote cannot choose playlists").wait_for()
        row = engine.lib.config["screens"][screen]
        assert row["control"] is True and row["choose"] is False
        await snap("tv-screens")
        await press("Rotation and volume")
        await page.locator("[name=rotation]").select_option("90")
        await page.locator("[name=volume]").fill("40")
        assert await page.locator("#modal output").inner_text() == "40"
        await snap("tv-display")
        await press("Save")
        await page.locator("#modal").wait_for(state="hidden")
        row = engine.lib.config["screens"][screen]
        assert (row["rotation"], row["volume"]) == (90, 40)
        await press("Show the name on each TV")
        await page.get_by_text("The TV is offline.").wait_for()
        await press("Replace the TV")
        assert await page.locator("[name=name]").input_value() == "Reception"
        await page.locator("[name=code]").fill(hub.request("New TV")["code"])
        await snap("tv-replace")
        await press("Pair")
        await page.locator("#modal").wait_for(state="hidden")
        await page.get_by_text("Google TV · New TV").wait_for()
        new = next(iter(engine.lib.config["screens"]))
        assert new != screen and list(lib.televisions) == [new]
        assert engine.lib.config["screens"][new]["choose"] is False
        await press("Edit")
        await press("Save selection")
        await page.locator("#modal").wait_for(state="hidden")
        await press("Monitoring")
        await page.locator(".diagnostic").wait_for()
        health = dict(free=6 * 10**9, total=16 * 10**9, heat=3)
        engine.devices[new] = dict(
            name="TV",
            state="idle",
            content="",
            app=dict(version="1.1.0", old=True, **health),
        )
        await page.get_by_text("App 1.1.0 · 6.0 GB free of 16.0 GB").wait_for()
        await page.get_by_text("Update the HassCast app on this TV").wait_for()
        await page.get_by_text("Check its ventilation").wait_for()
        await snap("tv-monitoring")
        await press("Screens")
        await press("Remove")
        await page.get_by_text("you will have to pair it once more").wait_for()
        await press("Confirm")
        await page.locator("#modal").wait_for(state="hidden")
        assert not lib.televisions and not engine.lib.config["screens"]
        assert not errors
        await browser.close()
    lib.db.close()


@pytest.mark.parametrize("width", [390, 1280])
async def test_videos(tmp_path, width, aiohttp_server, samples):  # noqa: F811
    lib = Library(tmp_path / "videos.db")
    engine = Engine(lib, FakePlayer())
    await engine.discover()
    studio = Studio(lib, done=engine.renew)
    studio.local = samples
    server = await aiohttp_server(management(engine, "127.0.0.1", studio=studio))
    async with playwright.async_playwright() as pw:
        browser = await pw.chromium.launch(channel=os.getenv("CHROME_CHANNEL"))
        page = await browser.new_page(viewport={"width": width, "height": 860})
        page.set_default_timeout(5000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.goto(str(server.make_url("/")))

        async def press(name):
            await page.get_by_role("button", name=name, exact=True).first.click()

        async def snap(title):
            await page.screenshot(path=tmp_path / f"{title}-{width}.png")
            assert await page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            )

        await press("Library")
        await page.locator("#files").set_input_files(samples / "plain.mp4")
        await page.get_by_text("Preparing · 0%").wait_for()
        await snap("preparing")
        await settle(studio)
        await page.get_by_text("Preparing").wait_for(state="detached")
        await press("Add from Home Assistant")
        await page.get_by_label("hdr.mkv").check()
        await snap("source")
        await press("Add")
        await page.locator("#modal").wait_for(state="hidden")
        await settle(studio)
        await page.locator(".mark").nth(1).wait_for()
        await page.get_by_text("Preparing").wait_for(state="detached")
        await snap("videos")
        await page.locator(".photo").last.click()
        await page.wait_for_function(
            "document.querySelector('#preview video').currentTime > 0.1"
        )
        await press("Close preview")
        await page.locator("#preview video").wait_for(state="detached")
        await press("Playlists")
        await press("New playlist")
        await page.locator("[name=name]").fill("Cinema")
        for i in range(2):
            await page.locator("[data-add]").nth(i).click()
        await page.locator("[data-loop]").first.select_option("1")
        assert await page.locator(".track input").input_value() == "60"
        await page.locator("[data-act=sound]").last.click()
        await page.locator("[name=repeat]").select_option(label="Play once")
        await page.locator("#sequence").scroll_into_view_if_needed()
        await snap("cinema")
        await press("Save")
        await page.locator("#modal").wait_for(state="hidden")
        saved = next(iter(lib.config["lists"].values()))
        assert saved["repeat"] is False
        assert [(x["duration"], x["sound"]) for x in saved["items"]] == [
            (60, False),
            (None, True),
        ]
        await page.get_by_text("1:02 · In order · Play once").wait_for()
        await press("Settings")
        await page.get_by_text("available").wait_for()
        assert not errors
        await browser.close()
    lib.db.close()


async def test_language(aiohttp_server):
    engine = Engine(Library(":memory:"), None)
    server = await aiohttp_server(management(engine, "127.0.0.1"))
    engine.lib.history.record(1, "tv:a", "Lobby", "error", "Sin conexión.")
    async with playwright.async_playwright() as pw:
        browser = await pw.chromium.launch(channel=os.getenv("CHROME_CHANNEL"))
        page = await browser.new_page(locale="es-CR")
        page.set_default_timeout(3500)
        await page.goto(str(server.make_url("/")))
        button = page.get_by_role("button", name="Biblioteca", exact=True)
        await button.wait_for()
        assert await page.locator("html").get_attribute("lang") == "es"
        await page.locator("#language").select_option("en")
        await page.get_by_role("button", name="Library", exact=True).wait_for()
        # The choice stays, and covers what older versions wrote in Spanish.
        await page.reload()
        await page.get_by_role("button", name="Monitoring", exact=True).click()
        await page.get_by_text("No connection.").wait_for()
        await page.locator("#language").select_option("es")
        await button.wait_for()
        await browser.close()
