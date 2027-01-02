from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from library import Library
from playback import Engine
from schedule import resolve, validate
from test_hasscast import HEAD, A, B, FakePlayer, prepare

ZONE = ZoneInfo("America/Costa_Rica")


def at(value):
    return datetime.fromisoformat("2026-12-" + value).replace(tzinfo=ZONE).timestamp()


def rule(i="r", **kwargs):
    return {
        **dict(
            id=i,
            name="Turno",
            kind="weekly",
            days=[0],
            targets=[A, B],
            start="08:00",
            end="10:00",
            playlist="uno",
            enabled=True,
            priority=0,
        ),
        **kwargs,
    }


def test_week_and_priority():
    rules = {
        "normal": rule(),
        "fallback": rule("f", kind="default", priority=100),
        "event": rule(
            "x",
            kind="date",
            date="2026-12-28",
            start="09:00",
            end="09:30",
            priority=10,
            targets=[A],
        ),
        "off": rule("off", priority=99, enabled=False),
    }
    for hour, winner in [
        ("07:59", "f"),
        ("08:00", "r"),
        ("09:00", "x"),
        ("09:30", "r"),
        ("10:00", "f"),
    ]:
        result = resolve(rules, ZONE, at("28T" + hour))
        assert result[A].rule == winner
    assert resolve(rules, ZONE, at("28T09:22"))[B].rule == "r"
    assert resolve(rules, ZONE, at("21T09:22"))[A].rule == "r"


@pytest.mark.parametrize("kind", ["weekly", "date"])
def test_overnight(kind):
    rules = {
        "x": rule(
            "x", kind=kind, days=[6], date="2026-12-27", start="21:00", end="02:00"
        )
    }
    assert resolve(rules, ZONE, at("28T01:59"))[A].start == at("27T21:00")
    assert resolve(rules, ZONE, at("28T02:00")) == {}
    assert resolve(rules, ZONE, at("28T22:00")) == {}


def test_dst_uses_elapsed_seconds():
    zone = ZoneInfo("America/New_York")
    rules = {"x": rule("x", days=[6], start="01:00", end="04:00")}
    result = resolve(rules, zone, datetime(2026, 3, 8, 3, 30, tzinfo=zone).timestamp())
    assert result[A].end - result[A].start == 7200


@pytest.mark.parametrize(
    "values",
    [
        {"days": []},
        {"days": [7]},
        {"start": "27:60"},
        {"end": "08:00"},
        {"targets": []},
        {"priority": 101},
        {"kind": "date", "date": "2026-02-30"},
        {"playlist": "absent"},
    ],
)
def test_invalid(values):
    with pytest.raises(ValueError):
        validate(rule("", **values), {"screens": {A: {}, B: {}}, "lists": {"uno": {}}})


@pytest.fixture
async def setup(tmp_path, aiohttp_client):
    lib = Library(tmp_path / "phase.db")
    engine = Engine(lib, FakePlayer())
    await engine.discover()
    client = await prepare(engine, aiohttp_client)
    now = [at("28T08:00")]
    engine.clock = lambda: now[0]
    engine.monotonic = lambda: now[0] - at("28T00:00")
    pid = next(iter(engine.lib.config["lists"]))
    lib.save(rules={"r": rule(playlist=pid)})
    yield engine, client, now
    lib.db.close()


async def test_opt_in_and_references(setup):
    e, client, now = setup
    pid = next(iter(e.lib.config["lists"]))

    async def send(**d):
        return await client.post("/command", headers=HEAD, json=d)

    for command in [
        dict(action="remove", id=A),
        dict(action="delete_playlist", id=pid),
    ]:
        assert (await send(**command)).status == 400
    assert (
        await send(action="rule", **rule("", playlist=pid, enabled=False))
    ).status == 200
    await e.tick(A)
    assert not e.player.calls
    assert (await send(action="automatic", enabled=True)).status == 200
    await e.tick(A)
    assert len(e.player.calls) == 1
    assert (await send(action="toggle_rule", id="r", enabled=False)).status == 200
    await e.tick(A)
    assert e.player.calls[-1] == (A, "stop")
    assert (await send(action="delete_rule", id="r")).status == 200


async def test_reconnect_and_stop(setup):
    e, client, now = setup
    e.lib.save(automatic=True)
    e.player.states[B]["state"] = "unavailable"
    await e.tick(A)
    await e.tick(B)
    assert e.failures[B] == 1
    now[0] += 4
    await e.tick(B)
    assert e.failures[B] == 1
    now[0] += 1
    await e.tick(B)
    assert e.failures[B] == 2
    now[0] += 10
    e.player.states[B]["state"] = "off"
    await e.tick(B)
    await e.tick(A)
    assert e.tickets[e.last[B]].image == e.tickets[e.last[A]].image
    assert e.sessions[B].epoch == e.sessions[A].epoch
    assert B not in e.failures
    now[0] = at("28T10:00")
    await e.tick(B)
    assert e.player.calls[-1] == (B, "stop")


async def test_manual_hold_and_resume(setup):
    e, client, now = setup
    e.lib.save(automatic=True)
    await e.tick(A)
    await e.control(dict(command="stop", targets=[A]))
    now[0] += 3600
    await e.tick(A)
    assert len(e.player.calls) == 2 and A in e.lib.config["holds"]
    await e.control(dict(command="auto", targets=[A]))
    assert e.sessions[A].window and e.lib.config["holds"] == []
    await e.control(dict(command="play", targets=[A]))
    now[0] += 3600
    await e.tick(A)
    assert not e.sessions[A].window
    assert e.player.calls[-1] != (A, "stop")


async def test_rejoin_after_restart_and_preemption(setup, tmp_path):
    e, client, now = setup
    playlist, other = e.lib.config["lists"].values()
    playlist["shuffle"] = True
    e.lib.save(
        automatic=True,
        lists=e.lib.config["lists"],
        rules={
            **e.lib.config["rules"],
            "x": rule(
                "x",
                targets=[A],
                playlist=other["id"],
                start="08:10",
                end="08:20",
                priority=10,
            ),
        },
    )
    await e.tick(A)
    await e.tick(B)
    now[0] += 615
    await e.tick(A)
    assert e.sessions[A].playlist["id"] == other["id"]
    now[0] += 600
    reopened = Library(tmp_path / "phase.db")
    restored = Engine(reopened, e.player)
    restored.clock = e.clock
    restored.monotonic = e.monotonic
    await restored.discover()
    await restored.tick(A)
    await e.tick(B)
    assert restored.sessions[A].order == e.sessions[B].order
    assert restored.tickets[restored.last[A]].image == e.tickets[e.last[B]].image
    reopened.db.close()


async def test_interrupted(setup):
    e, client, now = setup
    e.lib.save(automatic=True)
    await e.tick(A)
    e.player.states[A].update(state="idle", content="")
    now[0] += 15
    await e.tick(A)
    assert e.failures[A] == 1
    now[0] += 5
    await e.tick(A)
    assert len(e.player.calls) == 2
    assert e.sessions[A].window and not e.failures


async def test_slow_refresh_skips_stale_slide(setup):
    e, client, now = setup
    e.lib.save(automatic=True)
    state = e.player.state

    async def slow(entity):
        now[0] += 14
        return await state(entity)

    e.player.state = slow
    await e.tick(A)
    assert e.tickets[e.last[A]].image == e.sessions[A].playlist["items"][1]["id"]
    now[0] = at("28T09:59:58")
    await e.tick(A)
    assert len(e.player.calls) == 1


async def test_sync_and_independent_pause(setup):
    e, client, now = setup
    await e.control(
        dict(command="play", targets=[A, B], playlist=next(iter(e.lib.config["lists"])))
    )
    now[0] += 14
    await e.control(dict(command="pause", targets=[A]))
    now[0] += 13
    await e.control(dict(command="sync", targets=[A, B]))
    assert e.sessions[A].paused == e.sessions[B].paused
    assert e.tickets[e.last[A]].image == e.tickets[e.last[B]].image
    await e.control(dict(command="resume", targets=[A]))
    assert e.sessions[B].paused is not None


async def test_offline_at_end_cannot_restart_or_stop_other_content(setup):
    e, client, now = setup
    e.lib.save(automatic=True)
    for entity in (A, B):
        await e.tick(entity)
        e.player.states[entity]["state"] = "unavailable"
    now[0] = at("28T10:00")
    for entity in (A, B):
        await e.tick(entity)
    assert not e.sessions and len(e.player.calls) == 2
    now[0] += 6
    e.player.states[A].update(state="playing", content="film", app="external")
    e.player.states[B].update(state="playing")
    for entity in (A, B):
        await e.tick(entity)
    assert e.player.calls[2:] == [(B, "stop")]
    assert not e.leases and not e.failures


async def test_upgrade_and_live_worker(setup, tmp_path):
    import asyncio

    e, client, now = setup
    path = tmp_path / "phase.db"
    # Reproduce the settings rows and tables available in 0.1.0.
    lib = e.lib
    lib.db.executescript(
        "DROP TABLE leases; DELETE FROM settings WHERE key IN ('rules','automatic','holds');"
    )
    migrated = Library(path)
    assert not migrated.config["automatic"] and not migrated.config["rules"]
    assert (
        migrated.images == lib.images
        and migrated.config["screens"] == lib.config["screens"]
    )
    worker = Engine(migrated, e.player)
    worker.clock = e.clock
    await worker.discover()
    task = asyncio.create_task(worker.run())
    try:
        await asyncio.sleep(0.4)
        assert not worker.sessions and not e.player.calls
        migrated.save(rules=lib.config["rules"])
        await asyncio.sleep(0.4)
        assert not e.player.calls
        migrated.save(automatic=True)
        await asyncio.sleep(0.5)
        assert len(e.player.calls) == 2
        migrated.save(automatic=False)
        await asyncio.sleep(0.5)
        assert sorted(e.player.calls[2:]) == sorted([(A, "stop"), (B, "stop")])
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        migrated.db.close()


async def test_no_timezone_no_start(setup):
    e, client, now = setup
    e.zone = None
    r = await client.post(
        "/command", headers=HEAD, json={"action": "automatic", "enabled": True}
    )
    assert r.status == 400
    e.lib.save(automatic=True)
    await e.tick(A)
    assert not e.player.calls


async def test_timed_out_show_retries_current_slide(setup):
    e, client, now = setup
    e.lib.save(automatic=True)
    real = e.player.show

    async def fail(entity, url):
        raise TimeoutError

    e.player.show = fail
    for delay in [5, 10, 20, 40, 60, 60]:
        await e.tick(A)
        assert e.retry[A] - e.monotonic() == delay
        now[0] += delay
    e.player.show = real
    await e.tick(A)
    assert len(e.player.calls) == 1 and not e.failures
    assert e.tickets[e.last[A]].image == e.sessions[A].current(e.monotonic())[1]


def test_weekly_rules_for_a_season(tmp_path):
    days = list(range(7))
    season = rule(
        days=days, start="22:00", end="02:00", since="2026-12-20", until="2026-12-27"
    )
    for moment, active in (
        ("19T23:00", False),
        ("20T01:00", False),
        ("20T23:00", True),
        ("27T23:00", True),
        # The last night ends on the next day.
        ("28T01:00", True),
        ("28T23:00", False),
    ):
        assert bool(resolve({"r": season}, ZONE, at(moment))) is active, moment
    cfg = dict(rules={}, screens={A: {}, B: {}}, lists={"uno": {}})
    saved = validate({**season, "id": ""}, cfg)
    assert (saved["since"], saved["until"]) == ("2026-12-20", "2026-12-27")
    open_ended = validate({**season, "id": "", "since": "", "until": None}, cfg)
    assert "since" not in open_ended and "until" not in open_ended
    for bad in (dict(since="2026-12-28"), dict(until="soon")):
        with pytest.raises(ValueError):
            validate({**season, "id": "", **bad}, cfg)
