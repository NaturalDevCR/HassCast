import asyncio
from unittest.mock import AsyncMock

import pytest
from bridge import announce, integration
from library import Library
from playback import Engine
from test_hasscast import A, B, FakePlayer, prepare
from test_schedule import at, rule
from tv import TvHub

KEY = "private-test-key"
HEADERS = {"Authorization": "Bearer " + KEY}


@pytest.fixture
async def linked(tmp_path, aiohttp_client):
    engine = Engine(Library(tmp_path / "bridge.db"), FakePlayer())
    await engine.discover()
    await prepare(engine, aiohttp_client)
    client = await aiohttp_client(integration(engine, asyncio.Lock(), KEY))
    now = [at("28T08:00")]
    engine.monotonic = lambda: now[0]
    engine.clock = lambda: now[0]
    yield engine, client, now
    engine.lib.db.close()


async def test_discovery():
    api = AsyncMock()
    api.api.return_value = {"data": {"hostname": "test-hasscast"}}
    await announce(api, KEY)
    api.api.assert_awaited_with(
        "discovery",
        {"service": "hasscast", "config": {"host": "test-hasscast", "token": KEY}},
    )


async def test_bridge_permissions(linked):
    engine, client, _ = linked
    assert (await client.get("/state")).status == 401
    assert (
        await client.post("/control", json={"command": "play", "targets": [A]})
    ).status == 401
    assert (
        await client.get("/state", headers={"Authorization": "Bearer wrong"})
    ).status == 401
    state = await (await client.get("/state", headers=HEADERS)).json()
    assert "base" not in state and KEY not in str(state)
    assert set(state["screens"]) == {A, B}
    assert state["kinds"] == {A: "tv", B: "tv"}
    for data in (
        {"command": "delete_image", "targets": [A]},
        {"command": "play", "targets": ["media_player.other"]},
        {"command": "play", "targets": []},
        {"command": "image", "targets": [A], "image": "unknown", "duration": 60},
    ):
        assert (await client.post("/control", headers=HEADERS, json=data)).status == 400
    assert not engine.player.calls


async def test_select_does_not_play(linked):
    engine, client, _ = linked
    pid = next(iter(engine.lib.config["lists"]))
    res = await client.post(
        "/control",
        headers=HEADERS,
        json={"command": "select", "playlist": pid, "targets": [A, B]},
    )
    assert res.status == 200 and (await res.json())["screens"][B]["playlist"] == pid
    assert not engine.player.calls


async def test_show_image_interrupts_once_and_restores_manual(linked):
    engine, client, now = linked
    await engine.control({"command": "play", "targets": [A]})
    await engine.control({"command": "pause", "targets": [A]})
    prior = engine.sessions[A]
    i = list(engine.lib.images)[1]
    for target in (A, B):
        r = await client.post(
            "/control",
            headers=HEADERS,
            json={"command": "image", "targets": [target], "image": i, "duration": 8},
        )
        assert (await r.json())["status"][target]["temporary"]
    now[0] += 9
    await engine.tick(A)
    await engine.tick(B)
    assert engine.sessions[A] is prior and prior.paused
    assert B not in engine.sessions and not engine.temporary
    assert engine.player.calls[-1] == (B, "stop")


async def test_show_image_returns_to_current_schedule(linked):
    engine, client, now = linked
    p, q = engine.lib.config["lists"]
    engine.lib.save(
        automatic=True,
        rules={
            "r": rule(playlist=p),
            "event": rule("event", playlist=q, start="08:01", priority=10),
        },
    )
    await engine.tick(A)
    assert engine.sessions[A].playlist["id"] == p
    await engine.control(
        {
            "command": "image",
            "targets": [A],
            "image": next(iter(engine.lib.images)),
            "duration": 90,
        }
    )
    now[0] += 62
    await engine.tick(A)
    assert engine.snapshot()["status"][A]["temporary"]
    now[0] += 29
    await engine.tick(A)
    assert engine.sessions[A].playlist["id"] == q
    assert engine.sessions[A].window.rule == "event"
    await engine.control({"command": "suspend", "targets": [A]})
    await engine.tick(A)
    assert A not in engine.sessions and A in engine.lib.config["holds"]


async def test_stop_cancels_return(linked):
    engine, client, now = linked
    await engine.control({"command": "play", "targets": [A]})
    await engine.control(
        {
            "command": "image",
            "targets": [A],
            "image": next(iter(engine.lib.images)),
            "duration": 30,
        }
    )
    await engine.control({"command": "stop", "targets": [A]})
    now[0] += 60
    await engine.tick(A)
    assert (
        not engine.sessions
        and not engine.temporary
        and engine.player.calls[-1] == (A, "stop")
    )


async def test_pictures_for_home_assistant(linked):
    engine, client, _ = linked
    await engine.control({"command": "play", "targets": [A]})
    state = await (await client.get("/state", headers=HEADERS)).json()
    status = state["status"][A]
    image = status["image"]
    assert state["pictures"] and status["picture"] == engine.lib.images[image]["rev"]
    assert "picture" not in state["status"][B]
    path = f"/picture/{image}/thumb"
    assert (await client.get(path)).status == 401
    r = await client.get(path, headers=HEADERS)
    assert r.content_type == "image/jpeg"
    assert await r.read() == engine.lib.file(image, "thumb")
    # A playlist shows its first item.
    pid, row = next(iter(engine.lib.config["lists"].items()))
    r = await client.get(f"/picture/{pid}/thumb", headers=HEADERS)
    assert await r.read() == engine.lib.file(row["items"][0]["id"], "thumb")
    for bad in ("/picture/unknown/thumb", f"/picture/{image}/uhd"):
        assert (await client.get(bad, headers=HEADERS)).status == 404


async def test_volume_identify_and_text(tmp_path, aiohttp_client):
    engine = Engine(Library(tmp_path / "hub.db"), None)
    hub = TvHub(engine.lib, FakePlayer())
    hub.attach(engine, asyncio.Lock())
    engine.player = hub
    engine.lib.pair(A, "secret", "TV")
    engine.lib.save(screens={A: dict(name="Reception", playlist="", quality="hd")})
    client = await aiohttp_client(integration(engine, asyncio.Lock(), KEY))

    async def post(command, targets=(A,), **data):
        data = dict(command=command, targets=list(targets), **data)
        return await client.post("/control", headers=HEADERS, json=data)

    state = await (await post("volume", level=30)).json()
    assert state["screens"][A]["volume"] == 30 and state["display"]
    assert (await post("volume", level=300)).status == 400
    assert (await post("volume", ["tv:absent"], level=30)).status == 400
    assert (await post("text", text="Hello", style="ticker")).status == 200
    assert hub.overlay(A)["text"] == "Hello"
    assert (await post("text", text="")).status == 400
    assert (await post("clear_text")).status == 200
    assert hub.overlay(A) is None
    assert (await post("identify")).status == 400
    engine.lib.db.close()
