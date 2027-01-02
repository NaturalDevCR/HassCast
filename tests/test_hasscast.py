import io
from urllib.parse import urlsplit

import pytest
from bridge import summary
from house import private_host
from library import Library, render
from PIL import Image, ImageCms
from playback import Engine, Timeline
from server import management, receiver

A, B = "tv:reception", "tv:lobby"
HEAD = {"X-HassCast": "1"}


class FakePlayer:
    def __init__(self):
        self.states = {
            e: dict(state="idle", content="", name=e.split(":")[1].title())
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
        self.states[e].update(state="playing", content=url)

    async def stop(self, e):
        self.calls.append((e, "stop"))
        self.states[e].update(state="idle", content="")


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


def test_upright_images_keep_their_long_side():
    buf = io.BytesIO()
    Image.new("RGB", (2400, 4000), "red").save(buf, "JPEG")
    sizes = [Image.open(io.BytesIO(raw)).size for raw in render(buf.getvalue())]
    assert sizes == [(2160, 3600), (1080, 1800), (189, 315)]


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
    e = Engine(lib, FakePlayer())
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
    # A television must be paired first.
    assert (await client.post("/command", **command)).status == 400
    blank = dict(playlist="", quality="hd", group="")
    engine.lib.save(screens={e: {"name": e, **blank} for e in screens})
    r = await client.post("/command", **command)
    assert r.status == 200
    assert not engine.sessions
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
    for url in ("/state", "/", "/show/fake.jpg", "/image/1/hd"):
        assert (await public.get(url)).status == 404


async def test_group_and_media(engine, aiohttp_client):
    client = await prepare(engine, aiohttp_client)
    public = await aiohttp_client(receiver(engine))
    pid = next(iter(engine.lib.config["lists"]))
    await engine.control(dict(command="play", targets=[A, B], playlist=pid))
    assert engine.sessions[A].epoch == engine.sessions[B].epoch
    assert len(engine.player.calls) == 2
    # Pictures only travel through the authenticated route of each television.
    assert (await public.get(urlsplit(engine.last[A]).path)).status == 404
    await engine.refresh(A)
    assert engine.snapshot()["status"][A]["confirmed"]
    await engine.control(dict(command="next", targets=[A, B]))
    assert len(engine.player.calls) == 4
    engine.player.states[A].update(content="external")
    await engine.control(dict(command="stop", targets=[A, B]))
    assert engine.player.calls[-1] == (B, "stop") and len(engine.player.calls) == 5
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
    assert not Engine(lib, FakePlayer()).sessions
    lib.db.close()


async def test_cast_screens_wait_for_the_app(tmp_path):
    lib = Library(tmp_path / "old.db")
    old = "media_player.sala"
    lib.save(
        screens={old: dict(name="Sala", playlist="", quality="hd", group="")},
        countdown={"zone": "", "background": "", "headline": "Hola", "advance": 4},
    )
    lib.lease(old, "http://192.168.1.2:8786/show/x")
    lib.db.close()
    lib = Library(tmp_path / "old.db")
    engine = Engine(lib, FakePlayer())
    await engine.discover()
    assert not lib.leases() and "advance" not in lib.config["countdown"]
    with pytest.raises(ValueError, match="Google Cast"):
        await engine.control(dict(command="stop", targets=[old]))
    await engine.tick(old)
    assert engine.snapshot()["status"][old]["mode"] == "stopped"
    assert old not in summary(engine)["screens"]
    lib.db.close()


def test_photos_from_phones():
    """A second embedded picture, large sensors and wide colours are common."""
    buf = io.BytesIO()
    Image.new("RGB", (800, 600), "red").save(
        buf, "MPO", save_all=True, append_images=[Image.new("RGB", (80, 60), "blue")]
    )
    with Image.open(io.BytesIO(render(buf.getvalue())[0])) as image:
        assert image.size == (800, 600)
        assert image.getpixel((9, 9))[0] > 200
    buf = io.BytesIO()
    Image.new("RGB", (8064, 6048), "red").save(buf, "JPEG")
    with Image.open(io.BytesIO(render(buf.getvalue())[0])) as image:
        assert image.size == (2880, 2160)
    buf = io.BytesIO()
    frames = [Image.new("RGB", (80, 60), c) for c in ("red", "blue")]
    frames[0].save(buf, "WEBP", save_all=True, append_images=frames[1:])
    with pytest.raises(ValueError, match="still"):
        render(buf.getvalue())


def test_colours_become_srgb():
    def centre(profile):
        buf = io.BytesIO()
        Image.new("RGB", (64, 64), (200, 60, 60)).save(
            buf, "JPEG", quality=95, icc_profile=profile
        )
        with Image.open(io.BytesIO(render(buf.getvalue())[0])) as image:
            assert "icc_profile" not in image.info
            return image.getpixel((30, 30))

    plain = centre(b"")
    # LAB has other channels, so this profile does not describe the picture.
    lab = ImageCms.ImageCmsProfile(ImageCms.createProfile("LAB")).tobytes()
    assert centre(lab) == centre(b"damaged") == plain
    srgb = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    assert max(abs(a - b) for a, b in zip(centre(srgb), plain, strict=True)) <= 3
    # The same profile with the red and green primaries exchanged.
    data = bytearray(srgb)
    tags = {bytes(data[k : k + 4]): k for k in range(132, 132 + 12 * data[131], 12)}
    red, green = tags[b"rXYZ"] + 4, tags[b"gXYZ"] + 4
    data[red : red + 8], data[green : green + 8] = (
        data[green : green + 8],
        data[red : red + 8],
    )
    r, g, _ = centre(bytes(data))
    assert g > 180 and r < 90


async def test_pictures_stay_in_the_browser(engine, aiohttp_client):
    client = await prepare(engine, aiohttp_client)
    i, row = next(iter(engine.lib.images.items()))
    r = await client.get(f"/image/{i}/thumb?v={row['rev']}")
    assert "immutable" in r.headers["Cache-Control"]
    for path in (f"/image/{i}/thumb", f"/image/{i}/thumb?v=old", "/state"):
        r = await client.get(path)
        assert r.headers["Cache-Control"] == "no-store"


async def test_a_lost_address_is_remembered(engine):
    async def nothing():
        return ""

    base = engine.base
    engine.player.local_ip = nothing
    await engine.discover()
    assert base and engine.base == base
