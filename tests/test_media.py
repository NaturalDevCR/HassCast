"""Real conversions of tiny samples. FFmpeg writes them once per run."""

import asyncio
import shutil
import subprocess

import media
import pytest
from library import Library
from media import CHUNK, Studio, parse, probe
from test_hasscast import picture

TONE = ["-f", "lavfi", "-i", "sine=440:d=2"]


def pattern(size="320x180", rate=10):
    return ["-f", "lavfi", "-i", f"testsrc2=s={size}:r={rate}:d=2"]


SAMPLES = {
    "plain.mp4": [*pattern(), *TONE, "-c:v", "libx264", "-pix_fmt", "yuv420p"],
    "web.webm": [*pattern(), *TONE, "-c:v", "libvpx-vp9", "-c:a", "libopus"],
    "old.avi": [*pattern(), *TONE, "-c:v", "mpeg4", "-c:a", "mp3"],
    "disc.mpg": [*pattern(rate=25), "-c:v", "mpeg2video"],
    "moving.gif": pattern(),
    "hdr.mkv": [
        *pattern("2560x1440", 5),
        *("-vf", "setparams=color_primaries=bt2020:color_trc=smpte2084"),
        *("-c:v", "libx265", "-pix_fmt", "yuv420p10le", "-preset", "ultrafast"),
        *("-x265-params", "log-level=error:colorprim=bt2020:transfer=smpte2084"),
    ],
}


@pytest.fixture(scope="session")
def samples(tmp_path_factory):
    folder = tmp_path_factory.mktemp("samples")
    run = [media.binary(), "-v", "error", "-y"]
    for name, args in SAMPLES.items():
        subprocess.run([*run, *args, folder / name], check=True)
    subprocess.run(
        [*run, "-display_rotation", "90", "-i", folder / "plain.mp4"]
        + ["-c", "copy", folder / "phone.mov"],
        check=True,
    )
    return folder


@pytest.fixture
async def studio(tmp_path):
    lib = Library(tmp_path / "media.db")
    studio = Studio(lib)
    yield studio
    lib.db.close()


async def settle(studio):
    """Run the queue until nothing is pending."""
    task = asyncio.create_task(studio.run())
    try:
        async with asyncio.timeout(60):
            while studio.lib.next_video() or studio.current:
                await asyncio.sleep(0.02)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def add(studio, path, **options):
    studio.local = path.parent
    return await studio.ingest(path, path.stem, **options)


@pytest.mark.parametrize(
    "name,variants",
    [
        ("plain.mp4", {"original": "h264"}),
        ("web.webm", {"original": "vp9", "compatible": "h264"}),
        ("old.avi", {"compatible": "h264"}),
        ("disc.mpg", {"original": None, "compatible": "h264"}),
        ("moving.gif", {"compatible": "h264"}),
        ("hdr.mkv", {"original": "hevc10", "compatible": "h264"}),
        ("phone.mov", {"compatible": "h264"}),
    ],
)
async def test_formats(studio, samples, name, variants):
    if name == "disc.mpg":
        variants = {"compatible": "h264"}
    i = await add(studio, samples / name)
    card = studio.lib.images[i]["video"]
    assert card["pending"] and not card["ready"] and studio.lib.file(i, "thumb")
    await settle(studio)
    card = studio.lib.images[i]["video"]
    assert card["ready"] and not card["pending"] and not card["error"]
    assert abs(card["duration"] - 2) < 0.25
    made = studio.lib.videos[i]["variants"]
    assert {k: v["codec"] for k, v in made.items()} == variants
    for v in made.values():
        info = await probe(studio.folder / v["file"])
        assert info["width"] <= (1920 if v["codec"] == "h264" else 2560)
        if v["codec"] == "h264":
            assert not info["hdr"] and info["depth"] == 8
    if name == "phone.mov":
        assert (card["width"], card["height"]) == (180, 320)
    # Files that belong to the user stay where they were.
    assert (samples / name).exists()


async def test_pictures_take_the_same_door(studio, tmp_path):
    path = tmp_path / "foto.bin"
    path.write_bytes(picture())
    i = await add(studio, path)
    assert "video" not in studio.lib.images[i] and not studio.lib.next_video()


async def test_rejects_scripts_and_damage(studio, samples, tmp_path):
    playlist = tmp_path / "list.mp4"
    playlist.write_text(
        f"#EXTM3U\n#EXT-X-TARGETDURATION:3\n#EXTINF:3,\n{samples / 'plain.mp4'}\n"
    )
    cut = tmp_path / "cut.mp4"
    cut.write_bytes((samples / "plain.mp4").read_bytes()[:3000])
    for path in (playlist, cut):
        with pytest.raises(ValueError, match="Invalid file"):
            await add(studio, path)
    assert not studio.lib.images


async def test_upload_in_pieces(studio, samples):
    data = (samples / "plain.mp4").read_bytes()
    ticket = studio.start(dict(name="Lobby", size=len(data)))
    assert ticket["chunk"] == CHUNK
    half = len(data) // 2
    await studio.piece(ticket["id"], 0, data[:half])
    with pytest.raises(ValueError, match="incomplete"):
        await studio.finish(ticket["id"])
    # A repeated piece is harmless. A gap is not.
    await studio.piece(ticket["id"], 0, data[:half])
    for offset, piece in ((half + 1, b"x"), (half, data[half:] + b"x")):
        with pytest.raises(ValueError, match="interrupted"):
            await studio.piece(ticket["id"], offset, piece)
    await studio.piece(ticket["id"], half, data[half:])
    i = await studio.finish(ticket["id"])
    await settle(studio)
    assert studio.lib.images[i]["video"]["ready"]
    assert not list(studio.parts.iterdir()) and not studio.uploads


async def test_space_and_size(studio, monkeypatch):
    for size in (0, 5 * 1024**3, "1"):
        with pytest.raises(ValueError, match="4 GB"):
            studio.start(dict(name="x", size=size))
    usage = shutil.disk_usage(studio.folder)
    monkeypatch.setattr(
        media.shutil, "disk_usage", lambda _: usage._replace(free=media.RESERVE + 10)
    )
    with pytest.raises(ValueError, match="enough space"):
        studio.start(dict(name="x", size=6))
    studio.start(dict(name="x", size=5))


async def test_local_files_stay_inside_the_folder(studio, samples, tmp_path):
    root = tmp_path / "house"
    (root / "sub").mkdir(parents=True)
    shutil.copy(samples / "plain.mp4", root / "sub" / "uno.mp4")
    (root / "notes.txt").write_text("no")
    (root / "out").symlink_to(tmp_path)
    studio.local = root
    top = studio.browse()
    assert [r["name"] for r in top["entries"]] == ["out", "sub"]
    inside = studio.browse("sub")
    assert inside["parent"] == "" and inside["entries"][0]["path"] == "sub/uno.mp4"
    for path in ("../media.db", "out", "out/media.db", "missing.mp4"):
        with pytest.raises(ValueError, match="does not exist"):
            studio.browse(path)
    i = await studio.import_local("sub/uno.mp4", "Fiesta")
    assert studio.lib.images[i]["name"] == "uno"
    await settle(studio)
    (root / "sub" / "uno.mp4").unlink()
    studio.lib.reload()
    assert studio.lib.images[i]["video"]["ready"]


async def test_replace_keeps_the_old_version_until_ready(studio, samples):
    i = await add(studio, samples / "plain.mp4")
    with pytest.raises(ValueError, match="still being"):
        await add(studio, samples / "web.webm", replace=i)
    await settle(studio)
    before = studio.lib.videos[i]["variants"]["original"]["file"]
    rev = studio.lib.images[i]["rev"]
    await add(studio, samples / "web.webm", replace=i)
    assert studio.lib.images[i]["video"]["pending"]
    assert studio.lib.videos[i]["variants"]["original"]["file"] == before
    assert (studio.folder / before).exists()
    await settle(studio)
    assert not (studio.folder / before).exists()
    assert studio.lib.images[i]["rev"] != rev and len(studio.lib.images) == 1


async def test_restart_resumes_and_cancel_forgets(studio, samples, tmp_path):
    first = await add(studio, samples / "web.webm")
    second = await add(studio, samples / "old.avi")
    lib = Library(tmp_path / "media.db")
    again = Studio(lib)
    await again.cancel(second)
    assert second not in lib.images
    await settle(again)
    assert lib.images[first]["video"]["ready"]
    lib.db.close()


async def test_cancel_stops_the_running_conversion(studio, samples, monkeypatch):
    started = asyncio.Event()

    async def forever(*_):
        started.set()
        await asyncio.sleep(60)

    monkeypatch.setattr(studio, "encode", forever)
    i = await add(studio, samples / "old.avi")
    queue = asyncio.create_task(studio.run())
    await asyncio.wait_for(started.wait(), 20)
    await studio.cancel(i)
    await asyncio.sleep(0.05)
    assert i not in studio.lib.images and not queue.done()
    queue.cancel()
    await asyncio.gather(queue, return_exceptions=True)


async def test_missing_file_keeps_its_place(studio, samples, tmp_path):
    i = await add(studio, samples / "plain.mp4")
    await settle(studio)
    # The same as restoring a backup, which leaves the videos out.
    for f in studio.folder.glob("*.mp4"):
        f.unlink()
    lib = Library(tmp_path / "media.db")
    card = lib.images[i]["video"]
    assert card["missing"] and card["ready"] and card["duration"] and not lib.videos[i]
    lib.db.close()


def test_description_of_streams():
    log = (
        "  Duration: 01:02:03.50, start: 0\n"
        "  Stream #0:0: Video: mjpeg, yuvj420p, 500x500 (attached pic)\n"
        "  Stream #0:1: Video: hevc (Main 10) (hvc1 / 0x31637668), yuv420p10le"
        "(tv, bt2020nc/bt2020/arib-std-b67), 3840x2160 [SAR 1:1 DAR 16:9], 59.94 fps\n"
        "  Stream #0:2: Audio: aac\n"
    )
    info = parse(log)
    assert info["duration"] == 3723.5 and info["hdr"] and info["depth"] == 10
    assert info["codec"] == "hevc" and info["simple"] and info["audio"]
    wide = log.replace("SAR 1:1", "SAR 4:3")
    assert not parse(wide)["simple"]


async def test_restart_keeps_an_upload_that_was_waiting(studio, samples, tmp_path):
    data = (samples / "plain.mp4").read_bytes()
    ticket = studio.start(dict(name="Lobby", size=len(data)))
    await studio.piece(ticket["id"], 0, data)
    i = await studio.finish(ticket["id"])
    studio.start(dict(name="Unfinished", size=10))
    lib = Library(tmp_path / "media.db")
    again = Studio(lib)
    assert len(list(again.parts.iterdir())) == 1
    await settle(again)
    card = lib.images[i]["video"]
    assert card["ready"] and not card["error"]
    assert not list(again.parts.iterdir())
    lib.db.close()


async def test_cancel_at_the_last_moment_leaves_no_files(studio, samples):
    i = await add(studio, samples / "plain.mp4")
    queue = asyncio.create_task(studio.run())
    async with asyncio.timeout(20):
        async with studio.mutex:
            # Converted, and waiting for the mutex that the panel holds.
            while not any(studio.folder.glob("*.mp4")) or studio.making == set():
                await asyncio.sleep(0.02)
            await asyncio.sleep(0.5)
            await studio.cancel(i)
    assert not list(studio.folder.glob("*.mp4")) and not studio.making
    queue.cancel()
    await asyncio.gather(queue, return_exceptions=True)


async def test_a_full_playlist_does_not_spoil_the_video(studio, samples):
    photo = studio.lib.upload("x", "", [b"x"] * 3)
    pid = studio.lib.playlist(dict(name="Full", duration=5, items=[dict(id=photo)]))
    i = await add(studio, samples / "plain.mp4", join=pid)
    row = studio.lib.config["lists"][pid]
    studio.lib.save(lists={pid: {**row, "items": row["items"] * 500}})
    await settle(studio)
    card = studio.lib.images[i]["video"]
    assert card["ready"] and not card["error"]


async def test_a_dropped_upload_cannot_break_its_end(studio, samples, monkeypatch):
    data = (samples / "plain.mp4").read_bytes()
    ticket = studio.start(dict(name="Lobby", size=len(data)))
    await studio.piece(ticket["id"], 0, data)
    ingest = studio.ingest

    async def late(*args, **options):
        studio.drop(ticket["id"])
        return await ingest(*args, **options)

    monkeypatch.setattr(studio, "ingest", late)
    assert await studio.finish(ticket["id"]) in studio.lib.images


async def test_broken_links_do_not_hide_a_folder(studio, tmp_path):
    root = tmp_path / "house"
    root.mkdir()
    (root / "gone.mp4").symlink_to(tmp_path / "nothing.mp4")
    (root / "foto.jpg").write_bytes(picture())
    studio.local = root
    assert [r["name"] for r in studio.browse()["entries"]] == ["foto.jpg"]
    with pytest.raises(ValueError, match="does not exist"):
        studio.browse("foto.jpg")
