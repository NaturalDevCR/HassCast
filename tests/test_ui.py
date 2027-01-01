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
        await snap("inicio")
        await press("Biblioteca")
        await page.locator("#files").set_input_files(
            [
                dict(name=f"Slide{i}.png", mimeType="image/png", buffer=picture())
                for i in [1, 2]
            ]
        )
        await page.locator(".photo").nth(1).wait_for()
        await press("Playlists")
        await press("Nueva playlist")
        await page.locator("[name=name]").fill("Presentación")
        for i in range(2):
            await page.locator("[data-add]").nth(i).click()
        await page.locator("[name=type]").select_option(label="Deslizar")
        await page.locator("[name=pace]").select_option(label="Lenta")
        await page.wait_for_function(
            "document.querySelector('#transition').getAnimations({subtree:true}).length===2"
        )
        await snap("transicion")
        await press("Subir")
        await press("Guardar")
        await page.locator("#modal").wait_for(state="hidden")
        saved = next(iter(engine.lib.config["lists"].values()))
        assert saved["transition"] == {"type": "slide", "duration": 1500}
        assert saved["repeat"] is True
        await press("Fin de año")
        await press("Configurar pantallas")
        assert not await page.locator("[data-e]:checked").count()
        await press("Cancelar")
        # Two televisions and one Cast screen kept from an earlier version.
        blank = dict(playlist="", quality="hd", group="")
        names = {e: d["name"] for e, d in engine.devices.items()}
        names["media_player.old"] = "Terraza"
        engine.lib.save(screens={e: {"name": n, **blank} for e, n in names.items()})
        await page.reload()
        await press("Resumen")
        await page.get_by_text("Terraza").wait_for()
        await press("Pantallas")
        await page.get_by_text("Google Cast · Ya no funciona").wait_for()
        await press("Pasar a Google TV")
        assert await page.locator("[name=name]").input_value() == "Terraza"
        await press("Cancelar")
        await press("Quitar Terraza")
        await press("Confirmar")
        await page.locator("#modal").wait_for(state="hidden")
        await press("Configurar varias")
        await page.locator("#common").select_option(label="Presentación")
        for check in await page.locator("[data-e]").all():
            await check.check()
        await snap("asignar")
        await press("Guardar selección")
        await page.locator("#modal").wait_for(state="hidden")
        assert len(engine.lib.config["screens"]) == 2 and not engine.player.calls
        assert all(row["playlist"] for row in engine.lib.config["screens"].values())
        await press("Fin de año")
        await page.locator("[name=zone]").select_option("Asia/Tokyo")
        await page.wait_for_function(
            "document.querySelector('#eventTime').innerText.includes('Asia/Tokyo') && document.querySelector('#animation').naturalWidth>0"
        )
        await snap("contador")
        await page.locator("[name=background]").select_option(index=1)
        await press("Guardar cuenta atrás")
        await page.wait_for_function(
            "data.countdown.zone==='Asia/Tokyo' && !!data.countdown.background"
        )
        await press("Simular medianoche")
        await page.wait_for_function(
            "document.querySelector('#eventTime').innerText.includes('Simulación')"
        )
        await press("Elegir pantallas")
        assert await page.locator("[name=target]:checked").count() == 0
        await press("Cancelar")
        assert not engine.player.calls
        await press("Ver hora real")
        await press("Programar inicio")
        assert await page.locator("[name=target]:checked").count() == 0
        await page.locator("[name=time]").fill("23:55")
        await page.locator("[name=target]").last.check()
        await snap("programar")
        await press("Confirmar programación")
        await page.locator("#modal").wait_for(state="hidden")
        plan = engine.lib.config["countdown_schedule"]
        assert (
            len(plan["targets"]) == 1
            and plan["time"] == "23:55"
            and plan["event"]["zone"] == "Asia/Tokyo"
        )
        await snap("programado")
        await press("Editar inicio")
        assert await page.locator("[name=target]:checked").count() == 1
        await page.locator("[name=target]").first.check()
        await press("Guardar cambios")
        await page.locator("#modal").wait_for(state="hidden")
        assert len(engine.lib.config["countdown_schedule"]["targets"]) == 2
        await press("Programación")
        await press("Ver cuenta atrás")
        await press("Cancelar inicio")
        await press("Sí, cancelar inicio")
        await page.locator("#modal").wait_for(state="hidden")
        assert (
            engine.lib.config["countdown_schedule"] is None and not engine.player.calls
        )
        await press("Programación")
        await press("Nuevo horario")
        await page.locator("[name=name]").fill("Desayuno")
        await page.locator("[name=playlist]").select_option(label="Presentación")
        for check in await page.locator("[name=targets]").all():
            await check.check()
        await page.locator("[name=enabled]").check()
        await snap("horario")
        await press("Guardar horario")
        await page.locator("#modal").wait_for(state="hidden")
        assert not engine.lib.config["automatic"] and not engine.player.calls
        assert await page.locator(".slot").count() == 5
        await snap("agenda")
        await press("Semana siguiente")
        await press("Hoy")
        await press("Editar horario")
        await page.locator("[name=kind]").select_option("date")
        await page.locator("[name=start]").fill("22:00")
        await page.locator("[name=end]").fill("02:00")
        await press("Guardar horario")
        await page.locator("#modal").wait_for(state="hidden")
        await press("Habilitado")
        await press("Confirmar")
        await page.locator("#modal").wait_for(state="hidden")
        assert not next(iter(engine.lib.config["rules"].values()))["enabled"]
        assert not engine.player.calls
        await press("Resumen")
        await snap("resumen")
        await press("Controlar selección")
        for check in await page.locator("[name=target]").all():
            await check.check()
        await press("Aplicar")
        await page.locator("#modal").wait_for(state="hidden")
        await press("Pausar")
        await press("Reanudar")
        await press("Siguiente")
        await press("Detener")
        await page.locator("[aria-label=Reproducir]").wait_for()
        assert len(engine.sessions) == 1
        await press("Monitoreo")
        await page.locator(".event").first.wait_for()
        await snap("historial")
        await page.locator("#hKind").select_option("error")
        await page.get_by_text("No hay eventos para estos filtros.").wait_for()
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
        await snap("tv-inicio")
        code = hub.request("Chromecast <b>")["code"]
        await press("Añadir Google TV")
        await page.locator("[name=name]").fill("Recepción")
        await page.locator("[name=code]").fill(
            "111111" if code != "111111" else "222222"
        )
        await press("Emparejar")
        await page.get_by_text("Código incorrecto o caducado").wait_for()
        await page.locator("[name=code]").fill(f"{code[:3]} {code[3:]}")
        await snap("tv-codigo")
        await press("Emparejar")
        await page.locator("#modal").wait_for(state="hidden")
        await page.get_by_text("Google TV · Chromecast <b>").wait_for()
        screen = next(iter(engine.lib.config["screens"]))
        await press("Permisos del mando")
        await page.locator("[name=choose]").uncheck()
        await snap("tv-permisos")
        await press("Guardar")
        await page.get_by_text("El mando no elige playlists").wait_for()
        row = engine.lib.config["screens"][screen]
        assert row["control"] is True and row["choose"] is False
        await snap("tv-pantallas")
        await press("Editar")
        await press("Guardar selección")
        await page.locator("#modal").wait_for(state="hidden")
        await press("Monitoreo")
        await page.locator(".diagnostic").wait_for()
        await snap("tv-monitoreo")
        await press("Pantallas")
        await press("Quitar")
        await page.get_by_text("tendrás que emparejarlo otra vez").wait_for()
        await press("Confirmar")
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

        await press("Biblioteca")
        await page.locator("#files").set_input_files(samples / "plain.mp4")
        await page.get_by_text("Preparando · 0 %").wait_for()
        await snap("preparando")
        await settle(studio)
        await page.get_by_text("Preparando").wait_for(state="detached")
        await press("Añadir desde Home Assistant")
        await page.get_by_label("hdr.mkv").check()
        await snap("origen")
        await press("Añadir")
        await page.locator("#modal").wait_for(state="hidden")
        await settle(studio)
        await page.locator(".mark").nth(1).wait_for()
        await snap("videos")
        await page.locator(".photo").last.click()
        await page.wait_for_function(
            "document.querySelector('#preview video').currentTime > 0.1"
        )
        await press("Cerrar vista previa")
        await page.locator("#preview video").wait_for(state="detached")
        await press("Playlists")
        await press("Nueva playlist")
        await page.locator("[name=name]").fill("Cine")
        for i in range(2):
            await page.locator("[data-add]").nth(i).click()
        await page.locator("[data-loop]").first.select_option("1")
        assert await page.locator(".track input").input_value() == "60"
        await page.locator("[data-act=sound]").last.click()
        await page.locator("[name=repeat]").select_option(label="Una sola pasada")
        await page.locator("#sequence").scroll_into_view_if_needed()
        await snap("cine")
        await press("Guardar")
        await page.locator("#modal").wait_for(state="hidden")
        saved = next(iter(lib.config["lists"].values()))
        assert saved["repeat"] is False
        assert [(x["duration"], x["sound"]) for x in saved["items"]] == [
            (60, False),
            (None, True),
        ]
        await page.get_by_text("1:02 · En orden · Una sola pasada").wait_for()
        await press("Configuración")
        await page.get_by_text("disponibles").wait_for()
        assert not errors
        await browser.close()
    lib.db.close()
