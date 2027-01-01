from datetime import UTC, datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import pytest
import test_hasscast
from countdown import settings, target
from library import Library
from server import receiver
from test_hasscast import HEAD, A, B, prepare

engine = test_hasscast.engine


def test_independent_zones():
    ha = ZoneInfo("America/Costa_Rica")
    t = datetime(2026, 12, 31, 23, 30, tzinfo=UTC).timestamp()
    assert target(dict(zone=""), ha, t)["midnight"] == t + 6.5 * 3600
    assert target(dict(zone="Europe/Madrid"), ha, t)["year"] == 2028
    assert target(dict(zone="UTC"), ha, t + 1800 + 119)["year"] == 2027
    assert target(dict(zone="UTC"), ha, t + 1800 + 120)["year"] == 2028
    with pytest.raises(ValueError):
        settings(dict(zone="Unknown/City"), {})


async def test_evidence(engine, aiohttp_client, tmp_path):
    client = await prepare(engine, aiohttp_client)
    public = await aiohttp_client(receiver(engine))
    pid = next(iter(engine.lib.config["lists"]))
    await engine.control(dict(command="play", targets=[A, B], playlist=pid))
    assert engine.snapshot()["status"][A]["sync"] == "aligned"
    await public.get(urlsplit(engine.last[A]).path)
    for e in (A, B):
        await engine.refresh(e)
    assert engine.snapshot()["status"][B]["sync"] == "confirmed"
    engine.sessions[A].epoch += 1.2
    s = engine.snapshot()["status"][A]
    assert s["sync"] == "offset" and s["offset_ms"] == -1200
    await engine.control(dict(command="sync", targets=[B, A]))
    assert engine.snapshot()["status"][A]["offset_ms"] == 0
    engine.player.states[A]["state"] = "unavailable"
    await engine.refresh(A)
    assert engine.snapshot()["status"][A]["last_error"]
    assert engine.snapshot()["status"][B]["sync"] == "waiting"
    engine.player.states[A]["state"] = "playing"
    await engine.refresh(A)
    history = await (
        await client.get("/history", params={"screen": A, "kind": "playback"})
    ).json()
    row = history["events"][0]
    assert (
        row["requested"]
        and row["confirmed"]
        and row["playlist"] == "Principal"
        and row["image"]
    )
    assert "/cast/" not in str(row)
    assert (await public.get("/history")).status == 404
    reopened = Library(tmp_path / "test.db")
    assert reopened.history.last_error(A)["detail"] == "Entidad Cast sin conexión"
    assert reopened.history.query(A)["events"][0]["kind"] == "recovery"
    reopened.db.close()


async def test_preview(engine, aiohttp_client):
    client = await prepare(engine, aiohttp_client)
    config = dict(
        zone="Asia/Tokyo",
        background=next(iter(engine.lib.images)),
        advance=5,
        headline="Feliz año",
    )
    assert "Asia/Tokyo" in await (await client.get("/zones")).json()
    r = await client.post(
        "/command", headers=HEAD, json=dict(action="save_countdown", **config)
    )
    data = await r.json()
    assert (
        data["new_year"]["zone"] == "Asia/Tokyo"
        and data["timezone"] == "America/Costa_Rica"
    )
    async with client.ws_connect("/preview") as ws:
        await ws.send_json({**config, "demo": True})
        assert (await ws.receive_json())["zone"] == "Asia/Tokyo"
        first = await ws.receive_bytes()
        assert first.startswith(b"\xff\xd8") and first != await ws.receive_bytes()
    assert not engine.player.calls and not engine.live.task
    assert (
        await client.post(
            "/command",
            headers=HEAD,
            json=dict(action="delete_image", id=config["background"]),
        )
    ).status == 400


async def test_group_live(engine, aiohttp_client):
    await prepare(engine, aiohttp_client)
    public = await aiohttp_client(receiver(engine))
    await engine.control(dict(command="play", targets=[A]))
    previous = engine.sessions[A]
    try:
        await engine.control(dict(command="countdown", targets=[A, B]))
        assert engine.live.running and engine.live.sequence == 1
        assert engine.snapshot()["status"][A]["sync"] == "live"
        path = urlsplit(engine.last[A]).path
        assert path != urlsplit(engine.last[B]).path and path.endswith("/index.m3u8")
        index = await public.get(path)
        assert index.headers["Access-Control-Allow-Origin"] == "*"
        segment = (await index.text()).strip().splitlines()[-1]
        assert segment.endswith(".ts")
        part = await public.get(path.replace("index.m3u8", segment))
        assert part.content_type == "video/mp2t" and (await part.read())[0] == 0x47
        assert (
            await public.get(path.replace("index.m3u8", "part999999999.ts"))
        ).status == 404
        await engine.refresh(A)
        st = engine.snapshot()["status"][A]
        assert st["video"]["requests"] == 1 and st["video"]["last_request"] == 0
        assert st["fetched"] and st["confirmed"]
        with pytest.raises(ValueError):
            await engine.control(dict(command="pause", targets=[A]))
        await engine.control(dict(command="return", targets=[A]))
        assert engine.sessions[A] is previous and engine.last[A].endswith(".jpg")
        assert (await public.get(path)).status == 404
        end = engine.temporary[B][0]
        engine.monotonic = lambda: end + 1
        await engine.tick(B)
        assert B not in engine.sessions and engine.player.calls[-1] == (B, "stop")
    finally:
        await engine.live.close()


def test_pagination_and_retention(monkeypatch):
    import monitor

    monkeypatch.setattr(monitor, "LIMIT", 55)
    lib = Library(":memory:")
    log = lib.history
    log.record(1, A, "Prueba", "error", "Sin conexión")
    assert log.last_error(A)
    for i in range(55):
        log.record(i + 2, A, "Prueba", "session", "Inicio")
    page = log.query(before="0")
    assert page["more"] and len(page["events"]) == 50
    assert len(log.query(before=page["events"][-1]["id"])["events"]) == 5
    assert not log.last_error(A)
    lib.db.close()
