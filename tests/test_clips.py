"""Videos inside playlists: time, loops, single passes and delivery to a television."""

import asyncio
import json

import pytest
from media import Studio
from playback import MARGIN, Timeline
from server import management
from test_hasscast import HEAD, A
from test_media import samples, settle  # noqa: F401
from test_tv import PROTOCOL, expect, house, until  # noqa: F401


def timeline(items, now=0, **playlist):
    clips = {"v": 2.5, "w": 4.0}
    cut = {"type": "cut", "duration": 800}
    playlist = {
        "duration": 10,
        "shuffle": False,
        "items": items,
        "transition": cut,
        **playlist,
    }
    return Timeline(playlist, now, clips=clips)


def test_videos_use_their_own_length():
    t = timeline(
        [
            {"id": "v", "duration": None},
            {"id": "a", "duration": None},
            {"id": "w", "duration": 9},
        ]
    )
    assert t.lengths == [2.5 + MARGIN, 10, 9]
    assert [t.loops(k) for k in range(3)] == [False, False, True]
    assert t.current(3) == (1, "a", 10) and t.current(22) == (0, "v", 3)


def test_a_video_waits_for_its_transition():
    fade = {"type": "fade", "duration": 1500}
    items = [{"id": "v", "duration": None}, {"id": "a", "duration": None}]
    assert timeline(items, transition=fade).lengths == [2.5 + 1.5 + MARGIN, 10]


def test_a_single_video_loops_without_orders():
    t = timeline([{"id": "v", "duration": None}])
    assert t.lengths == [2.5] and t.loops(0) and t.upcoming(1) is None
    turn = t.turn
    t.move("pause", 1)
    t.move("resume", 5)
    assert t.turn == turn
    t.move("restart", 6)
    assert t.turn != turn and t.current(6)[2] == 2.5


def test_single_pass():
    items = [{"id": "a", "duration": None}, {"id": "v", "duration": None}]
    t = timeline(items, repeat=False)
    assert t.upcoming(1) == 1 and t.upcoming(11) is None
    assert not t.finished(12.9) and t.finished(13)
    assert t.current(500) == (1, "v", 0)
    t.move("previous", 11)
    t.move("previous", 11)
    assert t.current(11) == (0, "a", 10)
    t.move("next", 11)
    assert t.current(11)[1] == "v" and not t.finished(11)
    t.move("next", 11)
    assert t.finished(11)
    assert not timeline([{"id": "v", "duration": None}], repeat=False).loops(0)


@pytest.fixture
async def cinema(house, samples, aiohttp_client):  # noqa: F811
    studio = Studio(house.engine.lib, done=house.engine.renew)
    studio.local = samples
    house.panel = await aiohttp_client(
        management(house.engine, "127.0.0.1", tv=house.hub, studio=studio)
    )
    house.studio = studio

    async def video(name):
        r = await house.panel.post("/local", headers=HEAD, json={"path": name})
        assert r.status == 200, await r.text()
        return next(iter(house.engine.lib.images))

    async def playlist(items, **options):
        d = dict(action="playlist", name="Cine", duration=10, items=items, **options)
        assert (await house.command(**d)).status == 200
        return list(house.engine.lib.config["lists"])[-1]

    house.video, house.playlist = video, playlist
    return house


async def pair(house, decoders=None):  # noqa: F811
    screen, secret = await house.pair()
    ws = await house.connect(screen, secret, video=decoders)
    session = (await expect(ws, "welcome"))["session"]
    return screen, ws, {"X-HassCast-Session": session}


async def test_playlist_waits_for_the_video(cinema):
    i = await cinema.video("web.webm")
    d = dict(action="playlist", name="x", duration=10, items=[{"id": i}])
    r = await cinema.command(**d)
    assert r.status == 400 and "preparado" in (await r.json())["error"]
    r = await cinema.command(action="delete_image", id=i)
    assert r.status == 400 and "Cancela" in (await r.json())["error"]
    assert (await cinema.command(action="cancel_video", id=i)).status == 200
    assert i not in cinema.engine.lib.images


async def test_mixed_playlist_reaches_the_television(cinema):
    e = cinema.engine
    photo = next(iter(e.lib.images))
    i = await cinema.video("plain.mp4")
    await settle(cinema.studio)
    pid = await cinema.playlist(
        [{"id": i, "sound": True}, {"id": i}, {"id": photo}, {"id": i, "duration": 6}]
    )
    saved = e.lib.config["lists"][pid]["items"]
    assert [x.get("sound") for x in saved] == [True, False, None, False]
    screen, ws, headers = await pair(cinema, {"h264": 2160})
    assert e.devices[screen]["video"] is True
    await e.control(dict(command="play", targets=[screen], playlist=pid))
    first = await expect(ws, "show")
    video = first["image"]["video"]
    assert video.keys() == PROTOCOL["server"]["show"]["image"]["video"].keys()
    assert video["sound"] and not video["loop"] and video["position"] == 0
    assert video["sources"] == [first["next"]["video"]["sources"][0]]
    path = video["sources"][0]
    assert (await cinema.lan.get(path)).status == 404
    r = await cinema.lan.get(path, headers={**headers, "Range": "bytes=4-7"})
    assert r.status == 206 and await r.read() == b"ftyp"
    for bad in (path.replace("original", "compatible"), path.split("?")[0]):
        assert (await cinema.lan.get(bad, headers=headers)).status == 404
    await ws.send_json(
        {"type": "state", "state": "playing", "content": first["content"]}
    )
    await until(lambda: e.snapshot()["status"][screen]["confirmed"])
    # The same video comes twice, so it must play twice.
    cinema.now[0] += video["duration"] + 0.8 + MARGIN + 0.01
    await e.tick(screen)
    second = await expect(ws, "show")
    assert second["image"]["id"] == i and second["content"] != first["content"]
    assert "video" not in second["next"]
    cinema.now[0] += video["duration"] + 0.8 + MARGIN + 10
    await e.tick(screen)
    last = (await expect(ws, "show"))["image"]["video"]
    assert last["loop"] and not last["sound"]


async def test_reconnection_enters_at_the_present(cinema):
    e = cinema.engine
    i = await cinema.video("plain.mp4")
    await settle(cinema.studio)
    pid = await cinema.playlist([{"id": i}])
    screen, secret = await cinema.pair()
    await e.control(dict(command="play", targets=[screen], playlist=pid))
    length = e.lib.images[i]["video"]["duration"]
    cinema.now[0] += 10 * length + 1.5 + 0.8
    ws = await cinema.connect(screen, secret, video={})
    await expect(ws, "welcome")
    await e.tick(screen)
    video = (await expect(ws, "show"))["image"]["video"]
    assert video["loop"] and abs(video["position"] - 1.5) < 0.1


async def test_each_television_gets_what_it_can_play(cinema):
    e = cinema.engine
    i = await cinema.video("hdr.mkv")
    await settle(cinema.studio)
    pid = await cinema.playlist([{"id": i}])

    async def sources(decoders, quality):
        screen, ws, _ = await pair(cinema, decoders)
        row = {**e.lib.config["screens"][screen], "quality": quality}
        e.lib.save(screens={**e.lib.config["screens"], screen: row})
        await e.control(dict(command="play", targets=[screen], playlist=pid))
        found = (await expect(ws, "show"))["image"]["video"]["sources"]
        return [s.split("/")[-1].split("?")[0] for s in found]

    both = ["original", "compatible"]
    assert await sources({"hevc10": 2160, "hdr": 1}, "uhd") == both
    assert await sources({"hevc10": 2160}, "uhd") == both[1:]
    assert await sources({"hevc10": 2160, "hdr": 1}, "hd") == both[1:]
    assert await sources({"hevc": 2160, "hevc10": 1080, "hdr": 1}, "uhd") == both[1:]
    assert await sources(None, "uhd") == both[1:]
    assert e.snapshot()["devices"][list(e.devices)[-1]]["video"] is False


async def test_video_trouble_is_recorded_once(cinema):
    e = cinema.engine
    i = await cinema.video("plain.mp4")
    await settle(cinema.studio)
    pid = await cinema.playlist([{"id": i}])
    screen, ws, _ = await pair(cinema, {})
    await e.control(dict(command="play", targets=[screen], playlist=pid))
    show = await expect(ws, "show")
    report = dict(type="state", state="playing", content=show["content"], problem=True)
    await ws.send_json(report)
    await ws.send_json(report)
    await until(lambda: e.lib.history.last_error(screen))
    await asyncio.sleep(0.05)
    rows = e.lib.history.query(screen, "error")["events"]
    assert len(rows) == 1 and "no pudo reproducir" in rows[0]["detail"]
    assert e.snapshot()["status"][screen]["confirmed"]


async def test_single_pass_returns_to_the_schedule(cinema):
    e = cinema.engine
    photo = next(iter(e.lib.images))
    pid = await cinema.playlist([{"id": photo}], repeat=False)
    await e.control(dict(command="play", targets=[A], playlist=pid))
    cinema.now[0] += 9
    await e.tick(A)
    assert A in e.sessions
    cinema.now[0] += 1
    await e.tick(A)
    assert A not in e.sessions
    # It suspends the schedule only while it plays.
    e.lib.save(automatic=True)
    await e.control(dict(command="play", targets=[A], playlist=pid))
    assert e.lib.config["holds"] == [A]
    cinema.now[0] += 11
    await e.tick(A)
    assert e.lib.config["holds"] == [] and A not in e.sessions
    # A screen that was already suspended stays so.
    e.hold([A], True)
    await e.control(dict(command="play", targets=[A], playlist=pid))
    cinema.now[0] += 11
    await e.tick(A)
    assert e.lib.config["holds"] == [A]


async def test_replaced_video_restarts_with_its_new_length(cinema, samples):  # noqa: F811
    e = cinema.engine
    i = await cinema.video("plain.mp4")
    await settle(cinema.studio)
    pid = await cinema.playlist([{"id": i}])
    await e.control(dict(command="play", targets=[A], playlist=pid))
    before = e.sessions[A]
    await cinema.studio.ingest(samples / "old.avi", "old", replace=i)
    await settle(cinema.studio)
    assert e.sessions[A] is not before
    assert e.sessions[A].lengths == [e.lib.images[i]["video"]["duration"]]


async def test_panel_uploads_in_pieces(cinema, samples):  # noqa: F811
    data = (samples / "plain.mp4").read_bytes()

    async def post(path, body):
        return await cinema.panel.post(path, headers=HEAD, data=body)

    r = await post("/media", json.dumps(dict(name="Uno", size=len(data))))
    ticket = (await r.json())["id"]
    assert (await cinema.panel.post(f"/media/{ticket}?offset=0")).status == 403
    assert (await post(f"/media/{ticket}?offset=0", data)).status == 200
    r = await post(f"/media/{ticket}/finish", b"")
    images = (await r.json())["images"]
    i = next(k for k, v in images.items() if v["name"] == "Uno")
    assert images[i]["video"]["pending"]
    assert (await cinema.panel.get(f"/video/{i}")).status == 404
    await settle(cinema.studio)
    r = await cinema.panel.get(f"/video/{i}", headers={"Range": "bytes=0-9"})
    assert r.status == 206 and r.content_type == "video/mp4"
    usage = await (await cinema.panel.get("/storage")).json()
    assert usage["used"] > 0 and usage["free"] > 0
    assert (await cinema.command(action="delete_image", id=i)).status == 200
    assert not list(cinema.studio.folder.glob("*.mp4"))
    rows = (await (await cinema.panel.get("/local")).json())["entries"]
    assert "web.webm" in [r["name"] for r in rows]
