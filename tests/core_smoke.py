"""Offline end-to-end test using real Home Assistant Core and the app HTTP API."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from aiohttp import ThreadedResolver, web
from bridge import integration
from homeassistant import bootstrap, core, loader
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry, service
from homeassistant.helpers.service_info.hassio import HassioServiceInfo
from library import Library
from playback import Engine


class Cast:
    def __init__(self):
        self.calls = []
        self.states = {
            e: {"name": e, "state": "off", "app": None, "content": ""}
            for e in ("media_player.a", "media_player.b")
        }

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
        self.states[e].update(state="playing", app="CC1AD845", content=url)

    async def stop(self, e):
        self.calls.append("stop")
        self.states[e].update(state="off", app=None, content="")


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
    lib = Library(":memory:")
    cast = Cast()
    engine = Engine(lib, cast)
    await engine.discover()
    key = "test" * 10
    runner = web.AppRunner(integration(engine, asyncio.Lock(), key))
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
                    name="Bienvenida",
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
                {"entity_id": selects, "option": "Bienvenida"},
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

            await send("play_playlist", playlist="Bienvenida")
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
                    hass.states.get("sensor.hasscast_lobby_sincronizacion").state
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
                {"entity_id": "switch.hasscast_programacion"},
                blocking=True,
            )
            assert lib.config["automatic"]
            await send("resume_schedule")
            assert not lib.config["holds"]
            descriptions = await service.async_get_all_descriptions(hass)
            assert "hasscast" in descriptions and len(descriptions["hasscast"]) == 13
            attributes = hass.states.get("media_player.hasscast_lobby").attributes
            assert attributes["cast_entity"] == "media_player.b"
            # A Google TV screen gets the same entities, without a Cast entity.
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
        await runner.cleanup()
        await hass.async_stop()
        lib.db.close()


with patch(
    "homeassistant.helpers.aiohttp_client._async_make_resolver",
    side_effect=lambda hass: OfflineResolver(),
):
    asyncio.run(main())
