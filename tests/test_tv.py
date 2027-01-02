import asyncio
import hashlib
import hmac
import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from aiohttp import ClientError, WSMsgType
from library import Library
from playback import Engine
from server import management, receiver
from test_hasscast import HEAD, A, B, FakePlayer, prepare
from tv import TvHub

PROTOCOL = json.loads(Path(__file__).with_name("tv_protocol.json").read_text())


class House:
    """One HassCast app with its private panel and its LAN port."""

    def __init__(self, engine, hub, panel, lan, now):
        self.engine, self.hub, self.panel, self.lan, self.now = (
            engine,
            hub,
            panel,
            lan,
            now,
        )

    async def command(self, **data):
        return await self.panel.post("/command", headers=HEAD, json=data)

    async def pair(self, name="Sala"):
        ask = await (await self.lan.post("/tv/pair", json={"model": "Test TV"})).json()
        res = await self.command(action="pair_tv", code=ask["code"], name=name)
        assert res.status == 200
        got = await (await self.lan.get("/tv/pair/" + ask["id"])).json()
        assert got["status"] == "approved"
        return got["screen"], got["secret"]

    async def connect(
        self, screen, secret, state="idle", content="", api=1, video=None, **more
    ):
        ws = await self.lan.ws_connect("/tv/ws")
        nonce = (await ws.receive_json())["nonce"]
        proof = hmac.new(
            secret.encode(), f"{nonce}:{screen}".encode(), hashlib.sha256
        ).hexdigest()
        await ws.send_json(
            dict(
                type="auth",
                api=api,
                screen=screen,
                proof=proof,
                state=state,
                content=content,
                video=video,
                **more,
            )
        )
        return ws


async def expect(ws, kind):
    async with asyncio.timeout(4):
        while True:
            data = await ws.receive_json()
            if data["type"] == kind:
                assert data.keys() == PROTOCOL["server"][kind].keys()
                return data


async def closed(ws):
    async with asyncio.timeout(4):
        while (await ws.receive()).type not in (
            WSMsgType.CLOSE,
            WSMsgType.CLOSING,
            WSMsgType.CLOSED,
        ):
            pass


async def until(condition):
    async with asyncio.timeout(4):
        while not condition():
            await asyncio.sleep(0.01)


@pytest.fixture
async def house(tmp_path, aiohttp_client):
    lib = Library(tmp_path / "tv.db")
    hub = TvHub(lib, FakePlayer())
    engine = Engine(lib, hub)
    now = [1000.0]
    engine.monotonic = hub.monotonic = lambda: now[0]
    lan = await aiohttp_client(receiver(engine, hub.attach(engine, asyncio.Lock())))
    for e in (A, B):
        lib.televisions[e] = dict(secret="unused", model="Absent")
    await engine.discover()
    await prepare(engine, aiohttp_client)
    panel = await aiohttp_client(management(engine, "127.0.0.1", tv=hub))
    yield House(engine, hub, panel, lan, now)
    lib.db.close()


async def test_pairing_requires_code_from_the_panel(house):
    hello = await (await house.lan.get("/tv/hello")).json()
    assert hello == {"app": "hasscast", "api": {"min": 1, "max": 1}}
    ask = await (await house.lan.post("/tv/pair", json={"model": "X"})).json()
    assert len(ask["code"]) == 6 and ask["expires_in"] == 300
    path = "/tv/pair/" + ask["id"]
    assert await (await house.lan.get(path)).json() == {"status": "pending"}
    wrong = "000000" if ask["code"] != "000000" else "111111"
    assert (
        await house.command(action="pair_tv", code=wrong, name="Sala")
    ).status == 400
    # An invalid name must not consume the code.
    assert (
        await house.command(action="pair_tv", code=ask["code"], name="")
    ).status == 400
    res = await house.command(action="pair_tv", code=ask["code"], name="Sala")
    data = await res.json()
    first = await (await house.lan.get(path)).json()
    # A lost response can be repeated until the television connects.
    assert first == await (await house.lan.get(path)).json()
    screen = first["screen"]
    assert data["screens"][screen]["name"] == "Sala"
    assert screen in data["devices"] and data["status"][screen]["mode"] == "stopped"
    assert first["secret"] not in json.dumps(data)
    assert data["status"][screen]["last_error"] is None
    assert (
        await house.command(action="pair_tv", code=ask["code"], name="Otra")
    ).status == 400
    await expect(await house.connect(screen, first["secret"]), "welcome")
    assert (await house.lan.get(path)).status == 404


async def test_pairing_limits_and_expiry(house):
    asks = [
        await (await house.lan.post("/tv/pair", json={"model": "X"})).json()
        for _ in range(5)
    ]
    assert len({a["code"] for a in asks}) == 5
    assert (await house.lan.post("/tv/pair", json={"model": "X"})).status == 429
    house.now[0] += 301
    assert (await house.lan.get("/tv/pair/" + asks[0]["id"])).status == 404
    assert (
        await house.command(action="pair_tv", code=asks[0]["code"], name="Sala")
    ).status == 400
    ask = await (await house.lan.post("/tv/pair", json={"model": "X"})).json()
    wrong = "000000" if ask["code"] != "000000" else "111111"
    for _ in range(10):
        await house.command(action="pair_tv", code=wrong, name="Sala")
    # Even the right code waits after too many mistakes.
    assert (
        await house.command(action="pair_tv", code=ask["code"], name="Sala")
    ).status == 400
    house.now[0] += 61
    assert (
        await house.command(action="pair_tv", code=ask["code"], name="Sala")
    ).status == 200


async def test_bad_pairing_requests(house):
    assert (await house.lan.post("/tv/pair", data=b"{")).status == 400
    assert (await house.lan.post("/tv/pair", json=[])).status == 400
    assert (await house.lan.post("/tv/pair", data=b"x" * 9000)).status == 413
    assert (await house.lan.get("/tv/pair/unknown")).status == 404


async def test_authentication(house):
    screen, secret = await house.pair()
    for args in (
        (screen, "wrong"),
        ("tv:unknown", secret),
        (A, secret),
    ):
        ws = await house.connect(*args)
        assert (await expect(ws, "error"))["code"] == "auth"
        await closed(ws)
    ws = await house.connect(screen, secret, api=99)
    assert (await expect(ws, "error"))["code"] == "version"
    ws = await house.lan.ws_connect("/tv/ws")
    await ws.receive_json()
    await ws.send_str("not json")
    await closed(ws)
    assert not house.hub.links
    old = await house.connect(screen, secret)
    await expect(old, "welcome")
    new = await house.connect(screen, secret)
    await expect(new, "welcome")
    await closed(old)
    await asyncio.sleep(0.05)
    assert screen in house.hub.links


async def test_two_televisions_share_a_playlist(house):
    e = house.engine
    screen, secret = await house.pair()
    ws = await house.connect(screen, secret)
    session = (await expect(ws, "welcome"))["session"]
    pid = next(iter(e.lib.config["lists"]))
    await e.control(dict(command="play", targets=[A, screen], playlist=pid))
    assert e.sessions[A].epoch == e.sessions[screen].epoch
    show = await expect(ws, "show")
    items = [i["id"] for i in e.lib.config["lists"][pid]["items"]]
    assert [show["image"]["id"], show["next"]["id"]] == items
    for row in (show["image"], show["next"]):
        assert (await house.lan.get(row["path"])).status == 404
        r = await house.lan.get(row["path"], headers={"X-HassCast-Session": session})
        assert r.status == 200 and r.content_type == "image/jpeg"
    assert not e.snapshot()["status"][screen]["confirmed"]
    await ws.send_json(
        {"type": "state", "state": "playing", "content": show["content"]}
    )
    await until(lambda: e.snapshot()["status"][screen]["confirmed"])
    house.now[0] += 12
    await e.tick(screen)
    after = await expect(ws, "show")
    assert after["image"] == show["next"] and after["next"] == show["image"]
    await e.control(dict(command="stop", targets=[screen]))
    await expect(ws, "stop")
    assert screen not in e.sessions and A in e.sessions
    r = await house.lan.get(
        show["image"]["path"], headers={"X-HassCast-Session": session}
    )
    assert r.status == 404


async def test_images_outside_the_session_are_private(house):
    e = house.engine
    screen, secret = await house.pair()
    ws = await house.connect(screen, secret)
    headers = {"X-HassCast-Session": (await expect(ws, "welcome"))["session"]}
    one, two = e.lib.images
    await e.control(
        dict(command="image", targets=[screen], image=one, duration=60),
    )
    show = await expect(ws, "show")
    assert show["next"] is None
    rev = e.lib.images[two]["rev"]
    for path in (
        f"/tv/image/{two}/hd?v={rev}",
        f"/tv/image/{one}/hd?v=old",
        f"/tv/image/{one}/raw?v={e.lib.images[one]['rev']}",
    ):
        assert (await house.lan.get(path, headers=headers)).status == 404


async def test_offline_television_resumes_on_reconnect(house):
    e = house.engine
    screen, secret = await house.pair()
    pid = next(iter(e.lib.config["lists"]))
    await e.control(dict(command="play", targets=[screen], playlist=pid))
    assert e.errors[screen] and screen in e.retry
    ws = await house.connect(screen, secret)
    await expect(ws, "welcome")
    await e.tick(screen)
    show = await expect(ws, "show")
    assert screen not in e.errors
    await ws.send_json(
        {"type": "state", "state": "playing", "content": show["content"]}
    )
    await until(lambda: e.devices[screen]["content"])
    await ws.close()
    await until(lambda: e.devices[screen]["state"] == "unavailable")
    # A short drop keeps the picture. The server must not send it again.
    ws = await house.connect(screen, secret, "playing", show["content"])
    await expect(ws, "welcome")
    await e.tick(screen)
    assert e.last[screen] == show["content"]


async def test_picture_from_a_previous_run_is_cleared(house):
    screen, secret = await house.pair()
    ws = await house.connect(screen, secret, "playing", "http://old/show/x.jpg")
    await expect(ws, "welcome")
    # It is a leftover, not foreign content that should block HassCast.
    assert house.engine.devices[screen]["state"] == "idle"
    await asyncio.sleep(1.2)
    assert house.hub.links[screen].content
    house.now[0] += 4
    await expect(ws, "stop")


async def test_countdown_and_local_pause(house, monkeypatch):
    e = house.engine
    screen, secret = await house.pair()
    ws = await house.connect(screen, secret)
    await expect(ws, "welcome")
    wall = [e.countdown_event()["midnight"] - 60]
    e.clock = lambda: wall[0]

    async def start(*args):
        e.live.sequence = 1

    monkeypatch.setattr(e.live, "start", start)
    monkeypatch.setattr(type(e.live), "running", True)
    await e.control(dict(command="countdown", targets=[screen]))
    live = await expect(ws, "countdown")
    assert live["path"] == urlsplit(live["content"]).path
    assert live["path"].endswith("/index.m3u8")
    await ws.send_json({"type": "state", "state": "paused", "content": live["content"]})
    await until(lambda: e.devices[screen]["state"] == "paused")
    house.now[0] += 40
    await e.tick(screen)
    assert e.last[screen] == live["content"] and screen not in e.errors


async def test_local_control_only_affects_its_own_screen(house):
    e = house.engine
    screen, secret = await house.pair()
    ws = await house.connect(screen, secret)
    pid = next(iter(e.lib.config["lists"]))
    status = await expect(ws, "status")
    assert status["control"] and len(status["playlists"]) == 2
    await e.control(dict(command="play", targets=[A]))
    await ws.send_json(
        {"type": "command", "command": "play", "playlist": pid, "targets": [A]}
    )
    await expect(ws, "show")
    await ws.send_json({"type": "command", "command": "pause", "targets": [A]})
    await until(lambda: e.sessions[screen].paused is not None)
    assert e.sessions[A].paused is None
    for bad in ("image", "countdown", "sync", "select", "suspend", "delete", None, []):
        await ws.send_json({"type": "command", "command": bad})
        assert (await expect(ws, "error"))["code"] == "rejected"
    await ws.send_json({"type": "command", "command": "play", "playlist": "nope"})
    assert (await expect(ws, "error"))["message"] == "Select a playlist."


async def test_panel_sets_each_permission_on_its_own(house):
    e = house.engine
    screen, secret = await house.pair()
    other, _ = await house.pair("Cocina")
    ws = await house.connect(screen, secret)
    status = await expect(ws, "status")
    assert status["control"] and status["choose"] and not status["assigned"]
    pid = next(iter(e.lib.config["lists"]))

    async def allow(control, choose):
        r = await house.command(
            action="tv_access", id=screen, control=control, choose=choose
        )
        assert r.status == 200
        while True:
            # Earlier commands may have left older reports in the queue.
            status = await expect(ws, "status")
            if (status["control"], status["choose"]) == (control, choose):
                return status

    async def order(command, **data):
        await ws.send_json({"type": "command", "command": command, **data})

    # Choose a playlist, but not pause it.
    await allow(False, True)
    await order("play", playlist=pid)
    await expect(ws, "show")
    await order("pause")
    assert (await expect(ws, "error"))["code"] == "disabled"
    assert e.sessions[screen].paused is None
    # Pause it, but not choose another one. Only the current name is shared.
    status = await allow(True, False)
    assert [p["id"] for p in status["playlists"]] == [pid] and status["assigned"]
    await order("pause")
    await until(lambda: e.sessions[screen].paused is not None)
    await order("play", playlist=pid)
    assert (await expect(ws, "error"))["code"] == "disabled"
    await order("stop")
    await until(lambda: screen not in e.sessions)
    await order("play")
    await until(lambda: screen in e.sessions)
    await allow(False, False)
    await order("stop")
    assert (await expect(ws, "error"))["code"] == "disabled"
    # Editing the screen in the panel must not silently restore a permission.
    row = {"name": "Entrada", "playlist": pid, "quality": "hd", "group": ""}
    await house.command(action="assign", screens={screen: row})
    saved = e.lib.config["screens"]
    assert saved[screen]["control"] is saved[screen]["choose"] is False
    assert saved[other]["control"] is saved[other]["choose"] is True
    for bad in (
        dict(id="tv:absent", control=True, choose=True),
        dict(id=screen, control=1),
    ):
        bad = {"choose": True, **bad}
        assert (await house.command(action="tv_access", **bad)).status == 400


async def test_restarted_app_continues_at_once(house):
    e = house.engine
    screen, secret = await house.pair()
    ws = await house.connect(screen, secret)
    await expect(ws, "welcome")
    pid = next(iter(e.lib.config["lists"]))
    await e.control(dict(command="play", targets=[screen], playlist=pid))
    show = await expect(ws, "show")
    await ws.send_json(
        {"type": "state", "state": "playing", "content": show["content"]}
    )
    await until(lambda: e.devices[screen]["state"] == "playing")
    house.now[0] += 11
    # The app starts again before the server notices that it was gone.
    ws = await house.connect(screen, secret)
    await expect(ws, "welcome")
    await until(lambda: e.devices[screen]["state"] == "idle")
    await e.tick(screen)
    await expect(ws, "show")
    assert screen not in e.errors


async def test_transition_belongs_to_the_playlist(house):
    e = house.engine
    screen, secret = await house.pair()
    ws = await house.connect(screen, secret)
    pid, old = next(iter(e.lib.config["lists"].items()))
    change = {"type": "wipe", "duration": 1500}
    data = {**old, "action": "playlist"}
    for bad in (
        {"type": "spin", "duration": 800},
        {"type": "fade", "duration": 9000},
        {"type": "fade", "duration": True},
        "fade",
    ):
        assert (await house.command(**{**data, "transition": bad})).status == 400
    assert (await house.command(**{**data, "transition": change})).status == 200
    await e.control(dict(command="play", targets=[screen], playlist=pid))
    assert (await expect(ws, "show"))["transition"] == change
    # Playlists saved by earlier versions have no transition.
    lists = e.lib.config["lists"]
    del lists[pid]["transition"]
    e.lib.save(lists=lists)
    await e.control(dict(command="play", targets=[screen], playlist=pid))
    assert (await expect(ws, "show"))["transition"]["type"] == "fade"


async def test_remove_revokes_access(house):
    e = house.engine
    screen, secret = await house.pair()
    ws = await house.connect(screen, secret)
    await expect(ws, "welcome")
    assert (await house.command(action="remove", id=screen)).status == 200
    await expect(ws, "revoked")
    await closed(ws)
    assert screen not in e.lib.televisions and screen not in e.devices
    ws = await house.connect(screen, secret)
    assert (await expect(ws, "error"))["code"] == "auth"


async def test_credentials_persist(house, tmp_path):
    screen, secret = await house.pair()
    lib = Library(tmp_path / "tv.db")
    assert lib.televisions[screen]["secret"] == secret
    lib.db.close()


async def test_home_assistant_outage_does_not_hide_televisions(house):
    e = house.engine
    screen, secret = await house.pair()

    async def fail():
        raise ClientError

    house.hub.house.timezone = house.hub.house.local_ip = fail
    e.devices.clear()
    ws = await house.connect(screen, secret)
    await expect(ws, "welcome")
    await e.discover()
    assert e.devices[screen]["state"] == "idle"


async def test_television_takes_the_place_of_a_cast_screen(house):
    lib = house.engine.lib
    old = "media_player.sala"
    pid = next(iter(lib.config["lists"]))
    row = dict(name="Sala", playlist=pid, quality="uhd", group="Planta 1")
    rule = dict(id="r", name="Day", playlist=pid, targets=[A, old])
    lib.save(
        screens={old: row, **lib.config["screens"]}, rules={"r": rule}, holds=[old]
    )
    ask = await (await house.lan.post("/tv/pair", json={"model": "TV"})).json()
    command = dict(action="pair_tv", code=ask["code"], name="Sala")
    assert (await house.command(**command, replace="tv:absent")).status == 400
    assert (await house.command(**command, replace=old)).status == 200
    screen = next(iter(lib.config["screens"]))
    new = lib.config["screens"][screen]
    assert screen.startswith("tv:") and old not in lib.config["screens"]
    assert {**new, **row} == new and new["replaces"] == old and new["control"]
    assert lib.config["rules"]["r"]["targets"] == [A, screen]
    assert lib.config["holds"] == [screen]


async def test_running_engine_survives_a_television_restart(house):
    """The whole loop, without calling tick by hand."""
    e = house.engine
    screen, secret = await house.pair()
    loop = asyncio.create_task(e.run())
    try:
        ws = await house.connect(screen, secret)
        pid = next(iter(e.lib.config["lists"]))
        await e.control(dict(command="play", targets=[screen], playlist=pid))
        first = await expect(ws, "show")
        for _ in range(3):
            await ws.send_json(
                {"type": "state", "state": "playing", "content": first["content"]}
            )
            await until(lambda: e.snapshot()["status"][screen]["confirmed"])
            house.now[0] += 12
            second = await expect(ws, "show")
            assert second["image"] == first["next"]
            first = second
        await ws.close()
        await until(lambda: e.devices[screen]["state"] == "unavailable")
        house.now[0] += 6
        await until(lambda: screen in e.retry)
        # The app starts again with a blank screen, well before the retry is due.
        ws = await house.connect(screen, secret)
        again = await expect(ws, "show")
        assert again["content"] != first["content"]
        assert screen not in e.errors
    finally:
        loop.cancel()
        await asyncio.gather(loop, return_exceptions=True)


async def test_a_broken_television_can_be_removed(house):
    """Its stop can never be confirmed, and that must not keep it forever."""
    e = house.engine
    screen, secret = await house.pair()
    ws = await house.connect(screen, secret)
    await expect(ws, "welcome")
    pid = next(iter(e.lib.config["lists"]))
    await e.control(dict(command="play", targets=[screen], playlist=pid))
    await expect(ws, "show")
    await ws.close()
    await until(lambda: e.devices[screen]["state"] == "unavailable")
    assert (await house.command(action="remove", id=screen)).status == 400
    await e.control(dict(command="stop", targets=[screen]))
    assert screen in e.retry
    assert (await house.command(action="remove", id=screen)).status == 200
    assert screen not in e.retry and screen not in e.lib.config["screens"]
    assert screen not in e.lib.televisions and not e.urls(screen)


async def test_a_new_television_replaces_another(house):
    e, lib = house.engine, house.engine.lib
    old, secret = await house.pair("Lobby")
    ws = await house.connect(old, secret)
    await expect(ws, "welcome")
    pid = next(iter(lib.config["lists"]))
    row = dict(playlist=pid, quality="uhd", group="Floor 1", control=False)
    lib.save(
        screens={**lib.config["screens"], old: {**lib.config["screens"][old], **row}},
        rules={"r": dict(id="r", name="Day", playlist=pid, targets=[A, old])},
        holds=[old],
    )
    await e.control(dict(command="play", targets=[old]))
    await expect(ws, "show")
    place = list(lib.config["screens"]).index(old)
    ask = await (await house.lan.post("/tv/pair", json={"model": "TV"})).json()
    command = dict(action="pair_tv", code=ask["code"], name="Lobby", replace=old)
    assert (await house.command(**command)).status == 200
    await expect(ws, "revoked")
    screen = list(lib.config["screens"])[place]
    new = lib.config["screens"][screen]
    assert screen != old and {**new, **row} == new and new["replaces"] == old
    assert lib.config["rules"]["r"]["targets"] == [A, screen]
    assert lib.config["holds"] == [screen]
    assert old not in lib.televisions and old not in e.devices
    assert old not in e.sessions and screen not in e.sessions
    assert lib.history.query(screen)["events"] and not lib.history.query(old)["events"]


async def test_settings_keep_the_origin_of_a_screen(house):
    """Home Assistant may look for it days after the move."""
    lib = house.engine.lib
    screen, _ = await house.pair()
    row = {**lib.config["screens"][screen], "replaces": "media_player.old"}
    lib.save(screens={**lib.config["screens"], screen: row})
    edit = dict(name="Lobby", playlist="", group="", quality="uhd")
    res = await house.command(action="assign", screens={screen: edit})
    assert res.status == 200
    assert lib.config["screens"][screen]["replaces"] == "media_player.old"


async def test_a_long_absence_is_recorded_once(house):
    e = house.engine
    screen, _ = await house.pair()
    pid = next(iter(e.lib.config["lists"]))
    await e.control(dict(command="play", targets=[screen], playlist=pid))
    for _ in range(20):
        house.now[0] += 61
        await e.tick(screen)
    assert e.failures[screen] == 21 and "60 s" in e.errors[screen]
    assert len(e.lib.history.query(screen, "error")["events"]) == 1


async def test_old_apps_do_not_receive_what_they_cannot_show(house):
    e, hub = house.engine, house.hub
    screen, secret = await house.pair()
    assert (await house.command(action="identify", id=screen)).status == 400
    ws = await house.connect(screen, secret)
    await expect(ws, "welcome")
    pid = next(iter(e.lib.config["lists"]))
    await e.control(dict(command="play", targets=[screen], playlist=pid))
    await expect(ws, "show")
    assert hub.links[screen].playlist is None
    await e.refresh(screen)
    assert e.snapshot()["devices"][screen]["app"] == {"version": None, "old": True}
    res = await house.command(action="identify", id=screen)
    assert "Update the HassCast app" in (await res.json())["error"]
    with pytest.raises(ValueError, match="Update the HassCast app"):
        hub.write([screen], {"text": "Hello"})


async def test_identify_rotation_and_volume(house):
    lib = house.engine.lib
    screen, secret = await house.pair()
    ws = await house.connect(screen, secret, version="1.2.0")
    first = await expect(ws, "status")
    assert (first["rotation"], first["volume"], first["overlay"]) == (0, 100, None)
    assert (await house.command(action="identify")).status == 200
    assert (await expect(ws, "identify"))["seconds"] == 10
    order = dict(action="tv_display", id=screen)
    for bad in (
        dict(rotation=45, volume=50),
        dict(rotation=90, volume=101),
        dict(rotation=True, volume=50),
        dict(rotation=90, volume="50"),
    ):
        assert (await house.command(**order, **bad)).status == 400
    res = await house.command(**{**order, "id": "tv:absent"}, rotation=90, volume=50)
    assert res.status == 400
    assert (await house.command(**order, rotation=270, volume=35)).status == 200
    status = await expect(ws, "status")
    assert (status["rotation"], status["volume"]) == (270, 35)
    # Editing the screen or changing the television keeps both.
    row = {"name": "Entrada", "playlist": "", "quality": "hd", "group": ""}
    await house.command(action="assign", screens={screen: row})
    ask = await (await house.lan.post("/tv/pair", json={"model": "TV"})).json()
    await house.command(
        action="pair_tv", code=ask["code"], name="Entrada", replace=screen
    )
    new = next(s for s in lib.config["screens"].values() if s["name"] == "Entrada")
    assert (new["rotation"], new["volume"]) == (270, 35)


async def test_text_over_the_presentation(house):
    e, hub = house.engine, house.hub
    screen, secret = await house.pair()
    ws = await house.connect(screen, secret, version="1.2.0")
    await expect(ws, "status")
    for bad in (
        {"text": " "},
        {"text": "x" * 501},
        {"text": 5},
        {"text": "x", "style": "other"},
        {"text": "x", "position": "left"},
        {"text": "x", "duration": 2},
    ):
        with pytest.raises(ValueError):
            hub.write([screen], bad)
    hub.write([screen], {"text": " Hello ", "duration": 30})
    shown = (await expect(ws, "status"))["overlay"]
    assert shown == {"style": "message", "text": "Hello", "position": "bottom"}
    # A television that connects again receives it again.
    ws = await house.connect(screen, secret, version="1.2.0")
    assert (await expect(ws, "status"))["overlay"] == shown
    house.now[0] += 31
    assert (await expect(ws, "status"))["overlay"] is None
    hub.write([screen], {"style": "clock", "position": "top"})
    shown = (await expect(ws, "status"))["overlay"]
    assert shown["zone"] == e.zone.key == "America/Costa_Rica"
    hub.erase([screen])
    assert (await expect(ws, "status"))["overlay"] is None


async def test_television_receives_the_playlist_to_repeat_it_alone(house):
    e = house.engine
    screen, secret = await house.pair()
    ws = await house.connect(screen, secret, version="1.2.0")
    session = (await expect(ws, "welcome"))["session"]
    pid, old = next(iter(e.lib.config["lists"].items()))
    await e.control(dict(command="play", targets=[screen], playlist=pid))
    show = await expect(ws, "show")
    saved = await expect(ws, "playlist")
    assert saved["items"][0]["image"] == show["image"]
    assert [x["seconds"] for x in saved["items"]] == e.sessions[screen].lengths
    for row in saved["items"]:
        r = await house.lan.get(
            row["image"]["path"], headers={"X-HassCast-Session": session}
        )
        assert r.status == 200
    # It travels once, not with every picture.
    sent = house.hub.links[screen].playlist
    await ws.send_json(
        {"type": "state", "state": "playing", "content": show["content"]}
    )
    await until(lambda: e.snapshot()["status"][screen]["confirmed"])
    house.now[0] += 12
    await e.tick(screen)
    await expect(ws, "show")
    assert house.hub.links[screen].playlist is sent
    # Temporary content is not worth repeating.
    image = old["items"][0]["id"]
    await e.control(dict(command="image", targets=[screen], image=image, duration=60))
    await expect(ws, "show")
    assert house.hub.links[screen].playlist is sent
    # Neither is a playlist that plays once.
    await house.command(**{**old, "action": "playlist", "repeat": False})
    await e.control(dict(command="play", targets=[screen], playlist=pid))
    assert (await expect(ws, "playlist"))["items"] == []


async def test_health_and_errors_in_the_language_of_the_television(house):
    e = house.engine
    screen, secret = await house.pair()
    ws = await house.connect(screen, secret, version="1.3.0", language="es-419")
    await expect(ws, "welcome")
    await ws.send_json({"type": "health", "free": 5, "total": 9, "heat": None})
    await until(lambda: house.hub.links[screen].health)
    await e.refresh(screen)
    assert e.snapshot()["devices"][screen]["app"] == dict(
        version="1.3.0", old=False, free=5, total=9, heat=None
    )
    await ws.send_json({"type": "command", "command": "play", "playlist": "nope"})
    error = await expect(ws, "error")
    assert error["message"] == "Selecciona una playlist." and error["language"]
    await ws.send_json({"type": "health", "free": "much"})
    await closed(ws)
