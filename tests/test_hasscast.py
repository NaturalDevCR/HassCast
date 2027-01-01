import io
from urllib.parse import urlsplit

import pytest
from cast import private_host
from library import Library, render
from PIL import Image
from playback import Engine, Timeline
from server import management, receiver

A, B = "media_player.uno", "media_player.dos"
HEAD = {"X-HassCast": "1"}
SPLASH = "https://www.home-assistant.io/images/cast/splash.png"


class FakeCast:
    def __init__(self):
        self.states = {
            e: dict(state="off", content="", app=None, name=e.split(".")[1].title())
            for e in (A, B)
        }
        self.calls = []

    async def timezone(self):
        return "America/Costa_Rica"

    async def local_ip(self):
        return "192.168.1.2"

    async def discover(self):
        return [A, B]

    async def state(self, e):
        return self.states[e].copy()

    async def show(self, e, url):
        self.calls.append((e, url))
        self.states[e].update(state="playing", content=url, app="CC1AD845")

    async def stop(self, e):
        self.calls.append((e, "stop"))
        self.states[e].update(state="off", content="", app=None)


def picture(fmt="PNG"):
    buf = io.BytesIO()
    Image.new("RGB", (2048, 1200), "red").save(buf, fmt)
    return buf.getvalue()


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP"])
def test_image(fmt):
    imgs = render(picture(fmt))
    for raw, limit in zip(imgs, [2160, 1080, 315], strict=True):
        with Image.open(io.BytesIO(raw)) as image:
            assert image.format == "JPEG"
            assert image.height <= limit


def test_invalid():
    with pytest.raises(ValueError):
        render(b"invalid")
    with pytest.raises(ValueError):
        private_host("8.8.8.8")
    assert private_host("10.0.0.1") == "10.0.0.1"


def test_loop():
    t = Timeline(
        {
            "duration": 9,
            "shuffle": False,
            "items": [{"id": "a", "duration": 5}, {"id": "b", "duration": None}],
        },
        1,
    )
    assert t.current(6) == (1, "b", 9)
    assert t.current(15) == (0, "a", 5)
    t.move("pause", 17)
    assert t.current(55) == (0, "a", 3)
    t.move("previous", 56)
    assert t.current(99) == (1, "b", 9)
    t.move("resume", 109)
    assert t.current(118) == (0, "a", 5)
    t.move("next", 119)
    t.move("restart", 120)
    assert t.current(120) == (0, "a", 5)


@pytest.fixture
async def engine(tmp_path):
    lib = Library(tmp_path / "test.db")
    e = Engine(lib, FakeCast())
    await e.discover()
    yield e
    lib.db.close()


async def prepare(engine, aiohttp_client):
    client = await aiohttp_client(management(engine, "127.0.0.1"))
    for n in ["a", "b"]:
        r = await client.post("/upload?name=" + n, headers=HEAD, data=picture())
        assert r.status == 200
    items = [{"id": i} for i in engine.lib.images]
    for name in ["Principal", "Alterna"]:
        r = await client.post(
            "/command",
            headers=HEAD,
            json={"action": "playlist", "name": name, "duration": 12, "items": items},
        )
        assert r.status == 200
    screens = {
        e: dict(name=e, playlist=pid)
        for e, pid in zip([A, B], engine.lib.config["lists"], strict=True)
    }
    command = dict(headers=HEAD, json={"action": "assign", "screens": screens})
    # New televisions need the app. Cast screens from earlier versions still work.
    assert (await client.post("/command", **command)).status == 400
    cast = dict(playlist="", quality="hd", group="")
    engine.lib.save(screens={e: {"name": e, **cast} for e in screens})
    r = await client.post("/command", **command)
    assert r.status == 200
    assert not engine.player.calls
    return client


async def test_access(engine, aiohttp_client):
    private = await aiohttp_client(management(engine))
    assert (await private.get("/state")).status == 403
    client = await aiohttp_client(management(engine, "127.0.0.1"))
    assert (await client.post("/command", json={})).status == 403
    assert (await client.post("/upload", headers=HEAD, data=b"fake")).status == 400
    async with client.ws_connect("/ws") as ws:
        assert len((await ws.receive_json())["devices"]) == 2
    public = await aiohttp_client(receiver(engine))
    for url in ("/state", "/", "/cast/fake.jpg", "/image/1/hd"):
        assert (await public.get(url)).status == 404


async def test_group_and_media(engine, aiohttp_client):
    client = await prepare(engine, aiohttp_client)
    public = await aiohttp_client(receiver(engine))
    pid = next(iter(engine.lib.config["lists"]))
    await engine.control(dict(command="play", targets=[A, B], playlist=pid))
    assert engine.sessions[A].epoch == engine.sessions[B].epoch
    assert len(engine.player.calls) == 2
    path = urlsplit(engine.last[A]).path
    assert (await public.get(path)).content_type == "image/jpeg"
    assert engine.snapshot()["status"][A]["fetched"]
    await engine.refresh(A)
    assert engine.snapshot()["status"][A]["confirmed"]
    await engine.control(dict(command="next", targets=[A, B]))
    assert len(engine.player.calls) == 4
    engine.player.states[A].update(content="external", app="other")
    await engine.control(dict(command="stop", targets=[A, B]))
    assert engine.player.calls[-1] == (B, "stop") and len(engine.player.calls) == 5
    assert (await public.get(path)).status == 404
    i = next(iter(engine.lib.images))
    r = await client.post(
        "/command", headers=HEAD, json={"action": "delete_image", "id": i}
    )
    assert r.status == 400


async def test_assignment_and_persistence(engine, aiohttp_client, tmp_path):
    client = await prepare(engine, aiohttp_client)
    r = await client.post(
        "/command",
        headers=HEAD,
        json={
            "action": "assign",
            "screens": {"media_player.invalid": {"name": "test", "playlist": ""}},
        },
    )
    assert r.status == 400
    await engine.control(dict(command="play", targets=[A, B]))
    assert engine.sessions[A].playlist["id"] != engine.sessions[B].playlist["id"]
    await engine.control(dict(command="pause", targets=[A]))
    assert engine.sessions[A].paused and not engine.sessions[B].paused
    lib = Library(tmp_path / "test.db")
    assert lib.config == engine.lib.config
    assert lib.images == engine.lib.images
    assert not Engine(lib, FakeCast()).sessions
    lib.db.close()


async def test_busy_receiver(engine, aiohttp_client):
    await prepare(engine, aiohttp_client)
    engine.player.states[A].update(state="paused", content="external")
    await engine.control(dict(command="play", targets=[A]))
    assert not engine.player.calls
    assert A not in engine.sessions
    assert engine.errors[A]


async def test_home_assistant_splash_is_free(engine, aiohttp_client):
    await prepare(engine, aiohttp_client)
    # Home Assistant casts its logo when media_player.turn_on targets a receiver.
    engine.player.states[A].update(state="paused", content=SPLASH, app="CC1AD845")
    await engine.control(dict(command="play", targets=[A]))
    assert len(engine.player.calls) == 1
    assert A in engine.sessions
    assert not engine.errors.get(A)


async def test_splash_url_in_another_app_is_busy(engine, aiohttp_client):
    await prepare(engine, aiohttp_client)
    engine.player.states[A].update(state="paused", content=SPLASH, app="other")
    await engine.control(dict(command="play", targets=[A]))
    assert not engine.player.calls
    assert engine.errors[A]
