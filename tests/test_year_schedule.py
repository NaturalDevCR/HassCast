"""One-shot scheduling, using local clocks and simulated Cast only."""

from datetime import datetime
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest
from library import Library
from playback import Engine
from test_hasscast import HEAD, A, B, FakeCast, prepare
from test_schedule import at


@pytest.fixture
async def calendar(tmp_path, aiohttp_client):
    lib = Library(tmp_path / "calendar.db")
    engine = Engine(lib, FakeCast())
    await engine.discover()
    client = await prepare(engine, aiohttp_client)
    now = [at("31T19:00")]
    engine.clock = lambda: now[0]
    yield engine, client, now
    await engine.live.close()
    lib.db.close()


async def plan(client, **opts):
    d = dict(
        action="schedule_countdown",
        date="2026-12-31",
        time="23:50",
        targets=[A],
        zone="America/Costa_Rica",
        id=None,
    )
    return await client.post("/command", headers=HEAD, json={**d, **opts})


@pytest.mark.parametrize(
    "invalid",
    [
        {"targets": []},
        {"targets": ["media_player.fake"]},
        {"targets": A},
        {"time": "24:00"},
        {"date": "2025-12-31"},
        {"date": "2027-01-01"},
        {"time": "19:00"},
        {"zone": "UTC"},
        {"id": "stale"},
        {"date": "2026-12-32"},
    ],
)
async def test_invalid(calendar, invalid):
    e, c, _ = calendar
    assert (await plan(c, **invalid)).status == 400
    assert not e.player.calls and e.lib.config["countdown_schedule"] is None


async def test_edit_cancel_and_protection(calendar):
    e, c, now = calendar
    assert (await plan(c)).status == 200
    original = e.lib.config["countdown_schedule"]
    assert (await plan(c, targets=[B])).status == 400
    assert (
        await plan(c, id=original["id"], time="23:45", targets=[B, B])
    ).status == 200
    edited = e.lib.config["countdown_schedule"]
    assert edited["targets"] == [B]
    for d in [
        dict(action="remove", id=B),
        dict(
            action="save_countdown",
            **{**e.lib.config["countdown"], "zone": "Europe/Madrid"},
        ),
        dict(action="cancel_countdown", id=original["id"]),
    ]:
        assert (await c.post("/command", json=d, headers=HEAD)).status == 400
    assert (
        await c.post(
            "/command",
            json=dict(action="cancel_countdown", id=edited["id"]),
            headers=HEAD,
        )
    ).status == 200
    now[0] = at("31T23:51")
    for screen in (A, B):
        await e.tick(screen)
    assert not e.player.calls and not e.lib.config["countdown_schedule"]


async def test_one_shot_with_custom_zone(calendar):
    e, c, now = calendar
    zone = "America/New_York"
    e.lib.save(countdown={**e.lib.config["countdown"], "zone": zone})
    assert (await plan(c, zone=zone)).status == 200
    start = datetime(2026, 12, 31, 23, 50, tzinfo=ZoneInfo(zone)).timestamp()
    assert not e.lib.config["automatic"]
    now[0] = start - 1
    await e.tick(A)
    assert not e.player.calls
    now[0] = start
    await e.tick(A)
    await e.tick(B)
    await e.tick(A)
    assert list(e.sessions) == [A] and len(e.player.calls) == 1
    assert e.player.calls[0][1].endswith("index.m3u8")
    assert e.current_event()["zone"] == zone
    await e.control(dict(command="return", targets=[A]))
    await e.tick(A)
    assert not e.sessions and not e.lib.config["countdown_schedule"]
    assert e.player.calls[-1] == (A, "stop")


async def test_restart_group_and_busy(calendar, tmp_path):
    e, c, now = calendar
    assert (await plan(c, targets=[A, B])).status == 200
    assert not e.player.calls
    db = Library(tmp_path / "calendar.db")
    try:
        engine = Engine(db, e.player)
        engine.live.start = AsyncMock()
        await engine.discover()
        now[0] = at("31T23:51")
        engine.clock = e.clock
        e.player.states[B].update(state="playing", app="other", content="external")
        for screen in (A, B, B):
            await engine.tick(screen)
        assert [call[0] for call in e.player.calls] == [A]
        assert db.config["countdown_schedule"]["targets"] == [A]
        now[0] = at("31T23:59") + 181
        await engine.tick(A)
        assert not engine.sessions and not db.config["countdown_schedule"]
        assert e.player.calls[-1] == (A, "stop")
    finally:
        db.db.close()


async def test_missed_midnight(calendar):
    e, c, now = calendar
    assert (await plan(c)).status == 200
    now[0] = at("31T23:59") + 61
    await e.tick(A)
    assert not e.player.calls and not e.lib.config["countdown_schedule"]


async def test_recovery_and_manual_stop(calendar):
    e, c, now = calendar
    assert (await plan(c, targets=[A, B])).status == 200
    now[0] = at("31T23:50")
    e.player.states[B]["state"] = "unavailable"
    await e.tick(B)
    await e.tick(A)
    assert e.live.running and len(e.player.calls) == 1
    await e.control(dict(command="stop", targets=[A]))
    await e.tick(A)
    assert e.lib.config["countdown_schedule"]["targets"] == [B]
    e.player.states[B]["state"] = "off"
    now[0] = at("31T23:59") + 60
    await e.tick(B)
    assert not e.sessions and [call[0] for call in e.player.calls] == [A, A]


async def test_group_restore(calendar):
    e, c, now = calendar
    assert (await plan(c, targets=[A, B])).status == 200
    await e.control(dict(command="play", targets=[A]))
    prior = e.sessions[A]
    now[0] = at("31T23:50")
    await e.tick(A)
    await e.tick(B)
    assert e.live.sequence == 1 and all(e.last[t].endswith(".m3u8") for t in (A, B))
    now[0] = at("31T23:59") + 180
    await e.tick(A)
    await e.tick(B)
    assert e.sessions == {A: prior}
    assert e.last[A].endswith(".jpg")
    assert not e.lib.config["countdown_schedule"]
