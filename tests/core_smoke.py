"""Offline end-to-end test using real Home Assistant Core and the app HTTP API."""

import asyncio
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

# Packages of the app that the image of Home Assistant does not have.
sys.modules["pillow_heif"] = SimpleNamespace(register_heif_opener=lambda: None)
sys.modules["imageio_ffmpeg"] = SimpleNamespace(get_ffmpeg_exe=lambda: "ffmpeg")

from aiohttp import ThreadedResolver, web
from bridge import integration
from homeassistant import bootstrap, core, loader
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry, entity_registry, service
from homeassistant.helpers.service_info.hassio import HassioServiceInfo
from library import FORMATS, Library
from media import Studio
from outside import Outside
from playback import Engine
from tv import TvHub

A, B = "tv:a", "tv:b"
FORMATS.remove("HEIF")


class Player:
    def __init__(self):
        self.calls = []
        self.states = {e: {"name": e, "state": "idle", "content": ""} for e in (A, B)}

    async def timezone(self):
        return "America/Costa_Rica"

    async def local_ip(self):
        return "192.168.1.20"

    async def discover(self):
        return list(self.states)

    async def state(self, e):
        return dict(self.states[e])

    async def show(self, e, url):
        self.calls.append("show")
        self.states[e].update(state="playing", content=url)

    async def stop(self, e):
        self.calls.append("stop")
        self.states[e].update(state="idle", content="")


class OfflineResolver(ThreadedResolver):
    async def resolve(self, host, port=0, family=0):
        if host != "localhost":
            raise OSError("Offline test")
        return await super().resolve(host, port, family)

    async def real_close(self):
        await self.close()


async def main():
    hass = core.HomeAssistant("/config")
    loader.async_setup(hass)
    hass.config.skip_pip = True
    await bootstrap.async_from_config_dict(
        {
            "homeassistant": {
                "time_zone": "America/Costa_Rica",
                "country": "CR",
                "unit_system": "metric",
            }
        },
        hass,
    )
    await hass.async_start()
    Path("/media/clips").mkdir(parents=True)
    clip = "/media/clips/abc123.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:r=10:d=2"]
        + ["-c:v", "libx264", "-pix_fmt", "yuv420p", clip],
        check=True,
    )
    Path("/tmp/data").mkdir()
    lib = Library("/tmp/data/hasscast.db")
    cast = Player()
    engine = Engine(lib, cast)
    await engine.discover()
    key = "test" * 10
    mutex = asyncio.Lock()
    studio = Studio(lib, mutex, done=engine.renew, joined=engine.edited)
    outside = Outside(engine, TvHub(lib, cast), studio, mutex, None)
    queue = asyncio.create_task(studio.run())
    runner = web.AppRunner(integration(engine, mutex, key, outside))
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 8100).start()
    try:
        row = SimpleNamespace(
            service="hasscast",
            addon="test_hasscast",
            config={"host": "localhost", "token": key},
        )
        supervisor = SimpleNamespace(
            discovery=SimpleNamespace(list=AsyncMock(return_value=[row]))
        )
        with patch(
            "custom_components.hasscast.coordinator.get_supervisor_client",
            return_value=supervisor,
        ):
            flow = await hass.config_entries.flow.async_init(
                "hasscast", context={"source": "user"}
            )
            print("FLOW", flow["type"], flow.get("step_id"))
            assert flow["step_id"] == "user"
            hass.config_entries.flow.async_abort(flow["flow_id"])
            discovery = HassioServiceInfo(
                config=row.config, name="HassCast", slug=row.addon, uuid="01" * 16
            )
            flow = await hass.config_entries.flow.async_init(
                "hasscast", context={"source": "hassio"}, data=discovery
            )
            assert flow["step_id"] == "confirm"
            result = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
            assert result["type"] == "create_entry", result.get("errors")
            await hass.async_block_till_done()
            entry = result["result"]
            assert entry.state == ConfigEntryState.LOADED, entry.state

            def ids():
                return sorted(
                    e for e in hass.states.async_entity_ids() if "hasscast" in e
                )

            print("ROOT", ids())
            assert len(ids()) == 5 and not cast.calls
            assert dict(entry.data) == {"slug": row.addon}
            entry.runtime_data.client.token = "obsolete"
            await entry.runtime_data.async_refresh()
            assert entry.runtime_data.last_update_success and not cast.calls
            catalog = await hass.services.async_call(
                "hasscast", "catalog", {}, blocking=True, return_response=True
            )
            assert catalog == {"playlists": {}, "images": {}}
            lib.upload("Saludo", "", [b"x"] * 3)
            lib.upload("Evento", "", [b"y"] * 3)
            pid = lib.playlist(
                dict(
                    name="Welcome",
                    duration=10,
                    items=[dict(id=i) for i in lib.images],
                )
            )
            lib.save(
                screens={
                    e: dict(name=n, playlist="", group="", quality="hd")
                    for e, n in zip(cast.states, ["Recepcion", "Lobby"], strict=True)
                }
            )
            await entry.runtime_data.async_refresh()
            await hass.async_block_till_done()
            print("WITH SCREENS", ids())
            assert len(ids()) == 19 and not cast.calls
            players = [e for e in ids() if e.startswith("media_player.")]
            selects = [e for e in ids() if e.startswith("select.")]
            await hass.services.async_call(
                "select",
                "select_option",
                {"entity_id": selects, "option": "Welcome"},
                blocking=True,
            )
            assert (
                all(s["playlist"] == pid for s in lib.config["screens"].values())
                and not cast.calls
            )

            async def send(name, **params):
                await hass.services.async_call(
                    "hasscast", name, {"entity_id": players, **params}, blocking=True
                )

            await send("play_playlist", playlist="Welcome")
            assert len(cast.calls) == 2
            assert all(hass.states.get(e).state == "playing" for e in players)
            for command in (
                "pause",
                "resume",
                "next",
                "previous",
                "restart",
                "sync_group",
            ):
                await send(command)
            with patch.object(engine.live, "start", new_callable=AsyncMock):
                await send("countdown")
                assert all(hass.states.get(e).attributes["countdown"] for e in players)
                assert (
                    hass.states.get("sensor.hasscast_lobby_synchronization").state
                    == "live"
                )
                await send("end_countdown")
                assert not engine.temporary
            await send("show_image", image="Saludo", duration=10)
            assert len(engine.temporary) == 2
            await send("stop")
            assert not engine.sessions
            await hass.services.async_call(
                "switch",
                "turn_on",
                {"entity_id": "switch.hasscast_schedule"},
                blocking=True,
            )
            assert lib.config["automatic"]
            await send("resume_schedule")
            assert not lib.config["holds"]
            descriptions = await service.async_get_all_descriptions(hass)
            assert "hasscast" in descriptions and len(descriptions["hasscast"]) == 17
            # What only the app shows. The tests of tv.py check its effect.
            hub = TvHub(lib, cast)
            hub.capable = hub.chosen = lambda targets: targets
            cast.capable, cast.display = hub.capable, hub.display
            cast.identify, cast.write, cast.erase = AsyncMock(), Mock(), Mock()
            await send("identify")
            assert cast.identify.await_count == 1
            await send("show_text", text="Hola", style="ticker", duration=30)
            targets, text = cast.write.call_args.args
            assert set(targets) == {A, B}
            assert (text["text"], text["style"], text["duration"]) == (
                "Hola",
                "ticker",
                30,
            )
            await send("clear_text")
            assert set(cast.erase.call_args.args[0]) == {A, B}
            await hass.services.async_call(
                "media_player",
                "volume_set",
                {"entity_id": players, "volume_level": 0.35},
                blocking=True,
            )
            assert [s["volume"] for s in lib.config["screens"].values()] == [35, 35]
            assert all(
                hass.states.get(e).attributes["volume_level"] == 0.35 for e in players
            )
            lobby = "media_player.hasscast_lobby"

            async def media(target, media_id, kind="video", **extra):
                await hass.services.async_call(
                    "media_player",
                    "play_media",
                    {
                        "entity_id": target,
                        "media": {
                            "media_content_id": media_id,
                            "media_content_type": kind,
                        },
                        "extra": extra,
                    },
                    blocking=True,
                )

            # What Cinema Studio returns: a file of Home Assistant, by its source.
            uri = "media-source://media_source/local/clips/abc123.mp4"
            lib.save(automatic=False)
            await send("play_playlist", playlist="Welcome")
            shows = cast.calls.count("show")
            await media(players, uri, loop=True, sound=False, title="Clip")
            assert cast.calls.count("show") == shows + 2
            assert engine.sessions[A].epoch == engine.sessions[B].epoch
            for e in players:
                state = hass.states.get(e)
                assert state.state == "playing", state
                assert state.attributes["media_content_id"] == uri
                assert state.attributes["media_title"] == "Clip"
                assert state.attributes["media_duration"] == 2
                assert state.attributes["media_position"] == 0
            await send("next")
            assert not engine.temporary
            image = next(iter(lib.images))
            await media(lobby, f"hasscast/item/{image}", duration=10)
            assert engine.sessions[B].current(engine.monotonic())[1] == image
            await media(lobby, f"hasscast/playlist/{pid}")
            assert engine.sessions[B].playlist["id"] == pid
            for bad in ("ftp://x/y", "media-source://media_source/local/no.mp4"):
                try:
                    await media(lobby, bad)
                except HomeAssistantError as exc:
                    print("REJECTED", exc)
                else:
                    raise AssertionError(bad)
            player = hass.data["entity_components"]["media_player"].get_entity(lobby)
            top = await player.async_browse_media()
            print("BROWSE", [c.title for c in top.children])
            assert [c.title for c in top.children][:2] == ["Playlists", "HassCast"]
            for child in top.children[:2]:
                await player.async_browse_media(
                    child.media_content_type, child.media_content_id
                )
            # Cards and the browser show the pictures of the library.
            items = await player.async_browse_media("", "hasscast/item/")
            assert all("browse_media" in c.thumbnail for c in items.children)
            for child in items.children:
                got = await player.async_get_browse_image(
                    "hasscast", child.media_content_id
                )
                assert got[0] in (b"x", b"y") and got[1] == "image/jpeg", got
            lists = await player.async_browse_media("", "hasscast/playlist/")
            got = await player.async_get_browse_image(
                "hasscast", lists.children[0].media_content_id
            )
            assert got[1] == "image/jpeg"
            assert await player.async_get_browse_image("hasscast", "../state") == (
                None,
                None,
            )
            assert "&cache=" in hass.states.get(lobby).attributes["entity_picture"]
            assert (await player.async_get_media_image())[0] in (b"x", b"y")
            found = await player.async_browse_media(
                "", "media-source://media_source/local/clips"
            )
            assert [c.title for c in found.children] == ["abc123.mp4"]
            result = await hass.services.async_call(
                "hasscast",
                "import_media",
                {
                    "media": {"media_content_id": uri, "media_content_type": "video"},
                    "name": "Saved",
                    "playlist": "Welcome",
                },
                blocking=True,
                return_response=True,
            )
            assert not result["ready"]
            async with asyncio.timeout(60):
                while lib.next_video():
                    await asyncio.sleep(0.05)
            saved = lib.config["lists"][pid]["items"][-1]
            assert saved["id"] == result["id"]
            assert lib.images[saved["id"]]["name"] == "Saved"
            assert Path(clip).exists()
            # A new Google TV screen gets the same entities.
            lib.save(
                screens={
                    **lib.config["screens"],
                    "tv:1": dict(name="Entrada", playlist="", group="", quality="hd"),
                }
            )
            await entry.runtime_data.async_refresh()
            await hass.async_block_till_done()
            assert len(ids()) == 26
            attributes = hass.states.get("media_player.hasscast_entrada").attributes
            assert "cast_entity" not in attributes
            # A television that replaces a Cast screen keeps its entities.
            registry = entity_registry.async_get(hass)
            before = registry.async_get(lobby)
            screens = dict(lib.config["screens"])
            row = screens.pop(B)
            lib.save(screens={**screens, "tv:new": {**row, "replaces": B}})
            cast.states["tv:new"] = dict(cast.states[B])
            await entry.runtime_data.async_refresh()
            await hass.async_block_till_done()
            after = registry.async_get(lobby)
            assert after.unique_id == f"{entry.entry_id}:tv:new:player"
            assert after.device_id == before.device_id
            assert hass.states.get(lobby).state != "unavailable"
            device = device_registry.async_get(hass).async_get_device_by_identifier(
                ("hasscast", f"{entry.entry_id}:tv:1"), entry.entry_id
            )
            assert device.model == "Google TV"
            calls = list(cast.calls)
            assert await hass.config_entries.async_reload(entry.entry_id)
            await hass.async_block_till_done()
            assert len(ids()) == 26 and cast.calls == calls
            assert await hass.config_entries.async_unload(entry.entry_id)
            print("HASSCAST CORE SMOKE OK")
    finally:
        queue.cancel()
        await outside.close()
        await runner.cleanup()
        await hass.async_stop()
        lib.db.close()


with patch(
    "homeassistant.helpers.aiohttp_client._async_make_resolver",
    side_effect=lambda hass: OfflineResolver(),
):
    asyncio.run(main())
