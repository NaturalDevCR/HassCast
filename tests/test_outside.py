"""Content from files, addresses and streams, with the way back to the schedule."""

import asyncio
import shutil

import pytest
from aiohttp import ClientSession, web
from bridge import integration
from media import Studio
from outside import Outside, allowed, check, stream
from test_clips import pair
from test_hasscast import A, B, picture
from test_media import samples, settle  # noqa: F401
from test_tv import expect, house, until  # noqa: F401

URI = "media-source://media_source/local/clips/plain.mp4"
LOCAL = "http://elsewhere.test"


@pytest.fixture
async def sender(house, samples, tmp_path, aiohttp_client, aiohttp_server):  # noqa: F811
    e, mutex = house.engine, asyncio.Lock()
    studio = Studio(e.lib, mutex, done=e.renew, joined=e.edited)
    studio.local = tmp_path / "house"
    shutil.copytree(samples, studio.local / "clips")
    (studio.local / "foto.jpg").write_bytes(picture())
    visits = []

    async def file(request):
        visits.append(request.path)
        return web.FileResponse(studio.local / request.match_info["path"])

    async def jump(_):
        raise web.HTTPFound("http://127.0.0.1:9/secret")

    async def page(_):
        return web.Response(text="<html>", content_type="text/html")

    async def hls(_):
        return web.Response(body=b"#EXTM3U", content_type="application/x-mpegURL")

    app = web.Application()
    app.router.add_get("/files/{path:.+}", file)
    app.router.add_get("/jump", jump)
    app.router.add_get("/page", page)
    app.router.add_get("/live", hls)
    server = await aiohttp_server(app)

    class Near:
        """Reaches the test server, whose real address is not allowed."""

        def __init__(self, http):
            self.http = http

        def get(self, url, **options):
            url = str(url).replace(LOCAL, str(server.make_url("")).rstrip("/"))
            return self.http.get(url, **options)

    async with ClientSession() as http:
        house.outside = Outside(e, house.hub, studio, mutex, Near(http))
        client = await aiohttp_client(integration(e, mutex, "k" * 32, house.outside))
        house.studio, house.visits = studio, visits

        async def send(targets, status=200, to="control", **d):
            r = await client.post(
                "/" + to,
                json=dict(command="media", targets=targets, **d),
                headers={"Authorization": "Bearer " + "k" * 32},
            )
            body = await r.json()
            assert r.status == status, body
            return body

        house.send = send
        yield house
        await house.outside.close()


def test_addresses():
    for bad in ("127.0.0.1", "::1", "169.254.1.1", "172.30.32.2", "172.30.33.5"):
        assert not allowed(bad)
    assert not allowed("::ffff:127.0.0.1") and not allowed("0.0.0.0")
    for good in ("172.30.32.1", "192.168.1.5", "8.8.8.8", "fd00::1"):
        assert allowed(good)
    for bad in ("file:///etc/passwd", "ftp://x/y", "http://", "http://127.0.0.1/x"):
        with pytest.raises(ValueError):
            check(bad)
    assert check("https://example.org/a.mp4?authSig=x")
    assert stream("http://x/a.M3U8?k=1") and stream(
        "http://x/a", "application/dash+xml"
    )
    assert not stream("http://x/a.mp4", "video/mp4")


async def test_local_file_plays_at_once_and_returns(sender):
    e = sender.engine
    before = list(e.lib.images)
    screen, ws, headers = await pair(sender, {"h264": 2160})
    pid = next(iter(e.lib.config["lists"]))
    await e.control(dict(command="play", targets=[screen], playlist=pid))
    await expect(ws, "show")
    body = await sender.send([screen], uri=URI, path="clips/plain.mp4")
    status = body["status"][screen]
    assert status["temporary"] and not status["preparing"]
    assert status["content"] == URI and status["title"] == "plain"
    assert status["kind"] == "video" and status["duration"] == 2 and status["started"]
    show = await expect(ws, "show")
    video = show["image"]["video"]
    assert video["sound"] and not video["loop"] and show["next"] is None
    r = await sender.lan.get(video["sources"][0], headers=headers)
    assert r.status == 200
    assert await r.read() == (sender.studio.local / "clips/plain.mp4").read_bytes()
    r = await sender.lan.get(show["image"]["path"], headers=headers)
    assert r.status == 200 and r.content_type == "image/jpeg"
    await ws.send_json(dict(type="state", state="playing", content=show["content"]))
    await until(lambda: e.snapshot()["status"][screen]["confirmed"])
    # Nothing stays in the library, and the address stays out of the panel.
    assert list(e.lib.images) == before and URI not in str(e.snapshot())
    sender.now[0] += 2 + 0.8 + 0.5 + 0.1
    await e.tick(screen)
    assert screen not in e.temporary and e.sessions[screen].playlist["id"] == pid
    assert (await expect(ws, "show"))["image"]["id"] in before
    sender.outside.clean()
    assert not e.lib.sent


async def test_converts_only_when_needed_and_reuses_it(sender, monkeypatch):
    e = sender.engine
    screen, ws, _ = await pair(sender, {"h264": 1080})
    runs = []
    encode = sender.studio.encode

    async def count(*args):
        runs.append(1)
        await encode(*args)

    monkeypatch.setattr(sender.studio, "encode", count)
    for _ in range(2):
        await sender.send([screen], url=f"{LOCAL}/files/clips/old.avi")
        show = await expect(ws, "show")
        assert "/compatible?" in show["image"]["video"]["sources"][0]
    assert len(runs) == 1
    await sender.send([screen], item=next(iter(e.lib.images)), duration=5)
    await expect(ws, "show")
    assert e.temporary[screen][0] == sender.now[0] + 5


async def test_loop_pause_and_next(sender):
    e = sender.engine
    await sender.send([A, B], url=f"{LOCAL}/files/clips/plain.mp4", loop=True)
    assert e.sessions[A].epoch == e.sessions[B].epoch
    sender.now[0] += 500
    await e.tick(A)
    assert A in e.temporary
    await e.control(dict(command="next", targets=[A]))
    assert A not in e.temporary and A not in e.sessions
    await sender.send([A], url=f"{LOCAL}/files/clips/plain.mp4", duration=5, loop=True)
    await e.control(dict(command="pause", targets=[A]))
    sender.now[0] += 100
    await e.tick(A)
    assert A in e.temporary
    await e.control(dict(command="resume", targets=[A]))
    sender.now[0] += 4
    await e.tick(A)
    assert A in e.temporary
    sender.now[0] += 1.1
    await e.tick(A)
    assert A not in e.temporary


async def test_picture_lasts_a_minute(sender):
    e = sender.engine
    await sender.send([A], url=f"{LOCAL}/files/foto.jpg")
    assert e.temporary[A][0] == sender.now[0] + 60


async def test_stream_opens_in_the_television(sender):
    e = sender.engine
    screen, ws, _ = await pair(sender, {"h264": 2160})
    old, _, _ = await pair(sender, None)
    url = "http://192.168.1.9/cam/index.m3u8?token=abc"
    body = await sender.send([old], 400, url=url)
    assert "Update" in body["error"]
    await sender.send([screen], url=url, title="Entrada", sound=False)
    show = await expect(ws, "show")
    assert show["image"]["path"] == ""
    video = show["image"]["video"]
    assert video["sources"] == [url] and video["live"] and not video["sound"]
    assert video["mime"] == "application/x-mpegURL"
    assert "token=abc" not in str(e.snapshot())
    rows = e.lib.history.query(screen, "")["events"]
    assert "token=abc" not in str(rows)
    # After half a minute of trouble, the screen returns to its own.
    report = dict(type="state", state="playing", content=show["content"], problem=True)
    await ws.send_json(report)
    await until(lambda: e.lib.history.last_error(screen))
    sender.now[0] += 20
    await e.tick(screen)
    assert screen in e.temporary
    sender.now[0] += 11
    await e.tick(screen)
    assert screen not in e.temporary
    # The type of the answer also tells.
    await sender.send([screen], url=f"{LOCAL}/live")
    assert (await expect(ws, "show"))["image"]["video"]["live"]


async def test_errors_leave_the_screen_alone(sender):
    e = sender.engine
    for d, text in (
        (dict(url=f"{LOCAL}/page"), "does not contain"),
        (dict(url=f"{LOCAL}/jump"), "not allowed"),
        (dict(url=f"{LOCAL}/files/missing.mp4"), "404"),
        (dict(url="http://127.0.0.1/x.m3u8"), "not allowed"),
        (dict(path="../media.db"), "does not exist"),
        (dict(path="clips"), "folder"),
        (dict(item="nope"), "not available"),
        (dict(url=f"{LOCAL}/files/foto.jpg", duration=1), "duration"),
        (dict(url=f"{LOCAL}/files/foto.jpg", transition="spin"), "transition"),
        (dict(url=f"{LOCAL}/files/foto.jpg", loop="yes"), "loop"),
    ):
        body = await sender.send([A], 400, **d)
        assert text in body["error"], body
    assert A not in e.sessions and not e.preparing and not e.lib.sent
    assert (await sender.send(["tv:absent"], 400, path="foto.jpg"))["error"]
    assert not list(sender.outside.folder.iterdir())


async def test_a_later_order_wins(sender, monkeypatch):
    e = sender.engine
    started, go = asyncio.Event(), asyncio.Event()
    fetch = sender.outside.fetch

    async def slow(*args):
        started.set()
        await go.wait()
        return await fetch(*args)

    monkeypatch.setattr(sender.outside, "fetch", slow)
    task = asyncio.create_task(sender.send([A, B], url=f"{LOCAL}/files/foto.jpg"))
    await started.wait()
    assert e.snapshot()["status"][A]["preparing"]
    await e.control(dict(command="stop", targets=[A]))
    go.set()
    await task
    assert A not in e.sessions and B in e.temporary


async def test_import_joins_a_playlist_when_ready(sender):
    e = sender.engine
    pid = next(iter(e.lib.config["lists"]))
    count = len(e.lib.config["lists"][pid]["items"])
    body = await sender.send(
        [],
        to="library",
        url=f"{LOCAL}/files/clips/web.webm",
        name="Promo",
        playlist=pid,
    )
    i = body["id"]
    assert not body["ready"] and e.lib.images[i]["name"] == "Promo"
    assert len(e.lib.config["lists"][pid]["items"]) == count
    await settle(sender.studio)
    assert e.lib.config["lists"][pid]["items"][-1]["id"] == i
    assert not list(sender.studio.parts.iterdir())
    body = await sender.send([], to="library", url=f"{LOCAL}/files/foto.jpg")
    assert body["ready"] and e.lib.images[body["id"]]["name"] == "foto"
    await sender.send([], 400, to="library", url=f"{LOCAL}/live")


async def test_next_ends_paused_content(sender):
    e = sender.engine
    await sender.send([A], path="clips/plain.mp4", loop=True)
    await e.control(dict(command="pause", targets=[A]))
    await e.control(dict(command="next", targets=[A]))
    assert A not in e.temporary and A not in e.sessions


async def test_a_finished_job_does_not_forget_the_next(sender):
    """One screen waits for its turn while the work of another ends."""
    e = sender.engine
    async with sender.outside.mutex:
        task = asyncio.create_task(sender.send([A], path="foto.jpg"))
        await until(lambda: e.lib.sent)
        sender.outside.clean()
        assert e.lib.sent
    await task
    assert A in e.temporary
    await e.control(dict(command="stop", targets=[A]))
    sender.outside.clean()
    assert not e.lib.sent


async def test_saving_what_a_screen_shows_keeps_its_file(sender):
    e = sender.engine
    url = f"{LOCAL}/files/clips/plain.mp4"
    await sender.send([A], url=url, loop=True)
    i = e.sessions[A].playlist["items"][0]["id"]
    file = e.lib.sent[i]["media"]["variants"]["original"]["file"]
    await sender.send([], to="library", url=url)
    await settle(sender.studio)
    assert (sender.outside.folder / file).exists()
    await e.control(dict(command="stop", targets=[A]))
    await sender.send([], to="library", url=f"{LOCAL}/files/foto.jpg")
    assert not list(sender.studio.parts.iterdir())
