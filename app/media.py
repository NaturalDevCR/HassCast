"""Video files: resumable uploads, inspection and background conversion."""

import asyncio
import contextlib
import logging
import re
import shutil
import signal
import time
from dataclasses import dataclass, field
from pathlib import Path

from library import render, uid

CHUNK = 8 * 1024 * 1024
LIMIT = 4 * 1024**3
PICTURE = 20 * 1024 * 1024
RESERVE = 2 * 1024**3
STALE = 86400
VIDEOS = set(
    ".mp4 .m4v .mov .mkv .webm .avi .mpg .mpeg .ts .m2ts .3gp .wmv .gif".split()
)
PICTURES = set(".jpg .jpeg .png .webp .avif .heic .heif".split())
# Playlists and scripts could point FFmpeg to other files. Only real containers open.
CONTAINERS = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpeg,mpegts,mpegvideo,asf,gif"
SAFE = ["-protocol_whitelist", "file,pipe", "-format_whitelist", CONTAINERS]
# Every television decodes these sounds. An empty name is a silent video.
VOICES = {"", "aac", "mp3", "opus", "vorbis", "flac"}
DIRECT = {"h264", "hevc", "vp9", "av1"}
INVALID = "Invalid file. Use an MP4, MOV, MKV, WebM, AVI, MPEG or WMV video."
FULL = "Home Assistant does not have enough space for this video."
# HDR needs a tone curve, or ordinary televisions show washed-out colours.
TONEMAP = (
    "zscale=t=linear:npl=100:tin={}:min=bt2020nc:pin=bt2020:rin=tv,"
    "format=gbrpf32le,zscale=p=bt709,"
    "tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv"
)


def binary():
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


async def output(*args, limit=120):
    """Run FFmpeg once and return its exit code, standard output and log."""
    process = await asyncio.create_subprocess_exec(
        await asyncio.to_thread(binary),
        "-hide_banner",
        "-nostdin",
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, log = await asyncio.wait_for(process.communicate(), limit)
    except TimeoutError:
        raise ValueError(INVALID) from None
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    return process.returncode, out, log.decode(errors="replace")


def parse(log):
    """Read the description that FFmpeg prints. Its wheel has no ffprobe."""
    stream = next(
        (
            line
            for line in log.splitlines()
            if ": Video: " in line and "attached pic" not in line
        ),
        "",
    )
    size = re.search(r", (\d{2,5})x(\d{2,5})", stream)
    if not size:
        raise ValueError(INVALID)
    width, height = map(int, size.groups())
    clock = re.search(r"Duration: (\d+):(\d\d):(\d\d\.\d+)", log)
    hours, minutes, secs = clock.groups() if clock else (0, 0, 0)
    fps = re.search(r"([\d.]+) fps", stream)
    shape = re.search(r"SAR (\d+):(\d+)", stream)
    turned = re.search(r"rotation of (-?[\d.]+)", log)
    quarter = bool(turned) and round(float(turned[1])) % 180 == 90
    return dict(
        codec=re.search(r"Video: (\w+)", stream)[1],
        depth=10 if re.search(r"yuv\w*p1\d", stream) else 8,
        simple=bool(re.search(r", yuvj?420p(10le)?\b", stream))
        and "top" not in stream
        and "bottom" not in stream
        and not (turned and round(float(turned[1])) % 360)
        and not (shape and shape[1] != shape[2]),
        width=height if quarter else width,
        height=width if quarter else height,
        fps=float(fps[1]) if fps else 0,
        hdr=next((t for t in ("smpte2084", "arib-std-b67") if t in stream), ""),
        audio=": Audio: " in log,
        track=(re.findall(r": Audio: (\w+)", log) or [""])[0],
        duration=int(hours) * 3600 + int(minutes) * 60 + float(secs),
    )


async def probe(path):
    _, _, log = await output(*SAFE, "-i", str(path), limit=60)
    return parse(log)


def direct(info):
    """Whether a television may decode the picture as it is."""
    return (
        info["simple"]
        and info["codec"] in DIRECT
        and info["width"] <= 4096
        and info["height"] <= 2160
    )


def universal(info):
    """Every Google TV plays this, so no second version is needed."""
    return (
        direct(info)
        and info["codec"] == "h264"
        and info["depth"] == 8
        and not info["hdr"]
        and info["width"] <= 1920
        and info["height"] <= 1080
        and info["fps"] <= 60.5
    )


TRACKS = ["-map", "0:V:0", "-map", "0:a:0?"]
SOUND = ["-c:a", "aac", "-b:a", "192k", "-ac", "2"]


def copying(info):
    """Keep the picture as it is, in a container that starts at once."""
    tag = ["-tag:v", "hvc1"] if info["codec"] == "hevc" else []
    return ["-c:v", "copy", *tag, *SOUND]


def encoding(info):
    """A version that every Google TV plays."""
    chain = [
        "bwdif=mode=send_frame:deint=interlaced",
        "scale=iw*sar:ih",
        "scale='min(1920,iw)':'min(1080,ih)'"
        ":force_original_aspect_ratio=decrease:force_divisible_by=2",
        "setsar=1",
        *([TONEMAP.format(info["hdr"])] if info["hdr"] else []),
        "format=yuv420p",
    ]
    return [
        *("-vf", ",".join(chain), "-fpsmax", "60"),
        *("-c:v", "libx264", "-preset", "veryfast", "-crf", "20"),
        *("-profile:v", "high", "-level:v", "4.2"),
        *("-maxrate", "16M", "-bufsize", "32M", "-g", "60"),
        *SOUND,
    ]


async def still(path, info, at):
    """One frame as the three renditions of the library."""
    chain = ["scale=iw*sar:ih", "scale='min(3840,iw)':-2"]
    if info["hdr"]:
        chain.append(TONEMAP.format(info["hdr"]))
    code, png, _ = await output(
        "-v",
        "error",
        *SAFE,
        "-ss",
        f"{at:.2f}",
        "-i",
        str(path),
        "-map",
        "0:V:0",
        "-frames:v",
        "1",
        "-vf",
        ",".join([*chain, "format=rgb24"]),
        "-f",
        "image2pipe",
        "-c:v",
        "png",
        "pipe:1",
    )
    if code or not png:
        raise ValueError(INVALID)
    return await asyncio.to_thread(render, png)


async def poster(path, info):
    """The first frame starts the video. A later one identifies it in the panel."""
    uhd, hd, thumb = await still(path, info, 0)
    if info["duration"] > 2:
        with contextlib.suppress(ValueError):
            thumb = (await still(path, info, min(3, info["duration"] / 3)))[2]
    return uhd, hd, thumb


@dataclass
class Upload:
    path: Path
    size: int
    name: str
    category: str
    replace: str
    touched: float = field(default_factory=time.monotonic)


class Studio:
    """One conversion at a time, so Home Assistant keeps its resources."""

    def __init__(
        self,
        lib,
        mutex=None,
        busy=lambda: False,
        done=lambda i: None,
        joined=lambda pid: None,
    ):
        self.lib = lib
        self.folder = lib.folder
        self.parts = self.folder / "parts"
        self.local = Path("/media")
        self.mutex = mutex or asyncio.Lock()
        self.busy = busy
        self.done = done
        self.joined = joined
        self.uploads = {}
        self.making = set()
        self.wake = asyncio.Event()
        self.current = None
        self.job = None
        self.parts.mkdir(parents=True, exist_ok=True)
        # Unfinished uploads start again. Finished ones still wait for their turn.
        waiting = lib.sources()
        for f in self.parts.iterdir():
            if str(f) not in waiting:
                f.unlink(missing_ok=True)
        self.sweep()

    # Space

    def free(self):
        return max(0, shutil.disk_usage(self.folder).free - RESERVE)

    def need(self, size):
        if size > self.free():
            raise ValueError(FULL)

    def usage(self):
        used = sum(f.stat().st_size for f in self.folder.glob("*.mp4"))
        return dict(used=used, free=self.free())

    def sweep(self):
        keep = self.lib.video_files()
        for f in self.folder.glob("*.mp4"):
            if f.name not in keep and not f.name.startswith(tuple(self.making)):
                f.unlink(missing_ok=True)

    def discard(self, source):
        """Originals in the user's own folders are never touched."""
        if source and Path(source).parent == self.parts:
            Path(source).unlink(missing_ok=True)

    # Uploads in pieces

    def expire(self):
        for i, u in list(self.uploads.items()):
            if time.monotonic() - u.touched > STALE:
                self.drop(i)

    def drop(self, i):
        upload = self.uploads.pop(i, None)
        if upload:
            upload.path.unlink(missing_ok=True)

    def start(self, d):
        self.expire()
        size = d["size"]
        if type(size) is not int or not 0 < size <= LIMIT:
            raise ValueError("The file is larger than 4 GB.")
        # The upload and its converted version exist at the same time.
        self.need(size * 2 + sum(u.size * 2 for u in self.uploads.values()))
        i = uid()
        self.uploads[i] = Upload(
            self.parts / i, size, d["name"], d.get("category", ""), d.get("replace", "")
        )
        self.uploads[i].path.touch()
        return dict(id=i, chunk=CHUNK)

    async def piece(self, i, offset, data):
        upload = self.uploads.get(i)
        if not upload:
            raise ValueError("The upload expired. Start again.")
        have = upload.path.stat().st_size
        # A repeated piece overwrites itself after a lost answer.
        if not 0 <= offset <= have or offset + len(data) > upload.size:
            raise ValueError("The upload was interrupted. Start again.")
        upload.touched = time.monotonic()

        def write():
            with upload.path.open("r+b") as f:
                f.seek(offset)
                f.write(data)

        await asyncio.to_thread(write)

    async def finish(self, i):
        upload = self.uploads.get(i)
        if not upload or upload.path.stat().st_size != upload.size:
            raise ValueError("The upload is incomplete. Start again.")
        # From now on, a late order to drop it cannot delete the file.
        del self.uploads[i]
        try:
            return await self.ingest(
                upload.path, upload.name, upload.category, upload.replace
            )
        except BaseException:
            upload.path.unlink(missing_ok=True)
            raise

    # Files that Home Assistant already has

    def find(self, path):
        root = self.local.resolve()
        target = (root / path.lstrip("/")).resolve()
        if not target.is_relative_to(root) or not target.exists():
            raise ValueError("That file does not exist in Home Assistant.")
        return target

    def browse(self, path=""):
        root = self.local.resolve()
        if not root.is_dir():
            return dict(path="", parent=None, entries=[])
        target = self.find(path)
        if not target.is_dir():
            raise ValueError("That folder does not exist in Home Assistant.")
        rows = []
        for f in sorted(target.iterdir(), key=lambda f: f.name.lower()):
            kind = f.suffix.lower()
            if f.name.startswith("."):
                continue
            try:
                folder = f.is_dir()
                if not folder and kind not in VIDEOS and kind not in PICTURES:
                    continue
                size = None if folder else f.stat().st_size
            except OSError:
                # A broken link, or a network share that is offline.
                continue
            rows.append(
                dict(
                    name=f.name,
                    path=str(target.relative_to(root) / f.name),
                    folder=folder,
                    size=size,
                )
            )
        rows.sort(key=lambda r: not r["folder"])
        return dict(
            path="" if target == root else str(target.relative_to(root)),
            parent=None
            if target == root
            else str(target.parent.relative_to(root)).removeprefix("."),
            entries=rows[:500],
            more=max(0, len(rows) - 500),
        )

    async def import_local(self, path, category="", name="", join=""):
        target = self.find(path)
        size = target.stat().st_size
        if size > LIMIT:
            raise ValueError("The file is larger than 4 GB.")
        self.need(size)
        return await self.ingest(target, name or target.stem, category, join=join)

    # Conversion

    async def ingest(self, path, name, category="", replace="", join=""):
        """The content decides the type. Pictures are ready at once."""
        if path.stat().st_size <= PICTURE:
            data = await asyncio.to_thread(path.read_bytes)
            files = None
            with contextlib.suppress(ValueError):
                files = await asyncio.to_thread(render, data)
            if files:
                async with self.mutex:
                    i = self.lib.upload(name, category, files, replace)
                    if join:
                        self.lib.append(join, i)
                        self.joined(join)
                self.discard(path)
                return i
        info = await probe(path)
        files = await poster(path, info)
        async with self.mutex:
            i = self.lib.queue_video(name, category, files, str(path), replace, join)
        self.wake.set()
        return i

    async def cancel(self, i):
        """Forget a pending conversion. An earlier version stays available."""
        source = self.lib.cancel_video(i)
        if self.current == i and self.job:
            self.job.cancel()
            await asyncio.gather(self.job, return_exceptions=True)
        self.discard(source)

    async def encode(self, args, target, total, report):
        """Run one conversion and publish its progress."""
        process = await asyncio.create_subprocess_exec(
            "nice",
            "-n",
            "15",
            await asyncio.to_thread(binary),
            "-v",
            "error",
            "-nostdin",
            "-y",
            *args,
            "-sn",
            "-dn",
            "-map_metadata",
            "-1",
            "-movflags",
            "+faststart",
            "-progress",
            "pipe:1",
            "-f",
            "mp4",
            str(target),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        log = asyncio.create_task(process.stderr.read())
        stopped = False
        try:
            quiet = 0
            while True:
                try:
                    line = await asyncio.wait_for(process.stdout.readline(), 2)
                except TimeoutError:
                    line = None
                    quiet += 0 if stopped else 2
                    if quiet > 300:
                        raise ValueError("The video conversion is stuck.") from None
                # The midnight countdown needs the processor.
                if stopped != bool(self.busy()):
                    stopped = not stopped
                    process.send_signal(signal.SIGSTOP if stopped else signal.SIGCONT)
                if line is None:
                    continue
                if not line:
                    break
                quiet = 0
                key, _, value = line.decode().strip().partition("=")
                if key == "out_time_us" and value.isdigit() and total:
                    report(min(1, int(value) / 1_000_000 / total))
                if shutil.disk_usage(self.folder).free < RESERVE / 4:
                    raise ValueError(FULL)
            if await process.wait():
                logging.getLogger(__name__).warning(
                    "FFmpeg: %s", (await log).decode(errors="replace")[-600:]
                )
                raise ValueError("This video could not be converted.")
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
            log.cancel()

    async def convert(self, source, report):
        """Create the versions that televisions can play. Return their details."""
        info = await probe(source)
        token = uid()
        self.making.add(token)
        plan = []
        if direct(info):
            plan.append(("original", copying(info)))
        if not universal(info):
            plan.append(("compatible", encoding(info)))
        variants = {}
        try:
            for k, (kind, codec) in enumerate(plan):
                target = self.folder / f"{token}-{kind}.mp4"
                args = [*SAFE, "-i", str(source), *TRACKS, *codec]
                await self.encode(
                    args,
                    target,
                    info["duration"],
                    lambda share, k=k: report(int(100 * (k + share) / len(plan))),
                )
                made = await probe(target)
                if made["duration"] < 0.5:
                    raise ValueError("The video is shorter than half a second.")
                variants[kind] = dict(
                    file=target.name,
                    codec=made["codec"] + ("10" if made["depth"] > 8 else ""),
                    width=made["width"],
                    height=made["height"],
                    size=target.stat().st_size,
                    duration=made["duration"],
                )
            files = await poster(source, info)
        except BaseException:
            for f in self.folder.glob(token + "*"):
                f.unlink(missing_ok=True)
            self.making.discard(token)
            raise
        # The longest version decides, so no television cuts the end.
        return files, dict(
            duration=max(v["duration"] for v in variants.values()),
            width=info["width"],
            height=info["height"],
            hdr=bool(info["hdr"]),
            audio=info["audio"],
            variants=variants,
        )

    def keep(self, info):
        """The database owns these files from now on."""
        for v in info["variants"].values():
            self.making.discard(v["file"].split("-")[0])

    async def work(self, i, source):
        try:
            files, info = await self.convert(
                source, lambda percent: self.lib.advance(i, percent)
            )
        except (ValueError, OSError) as exc:
            text = (
                str(exc) if type(exc) is ValueError else "The video could not be read."
            )
            async with self.mutex:
                self.lib.fail_video(i, text)
        else:
            try:
                async with self.mutex:
                    join = self.lib.finish_video(i, files, info)
                    self.done(i)
                    if join in self.lib.config["lists"]:
                        try:
                            self.lib.append(join, i)
                            self.joined(join)
                        except ValueError as exc:
                            # The video is ready, only its playlist is full.
                            logging.getLogger(__name__).warning("Playlist: %s", exc)
            finally:
                # Also without an owner, when it was cancelled at the last moment.
                self.keep(info)
                self.sweep()
        self.discard(source)

    async def run(self):
        try:
            while True:
                row = self.lib.next_video()
                if not row or self.busy():
                    self.wake.clear()
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(self.wake.wait(), 5)
                    self.expire()
                    continue
                self.current, source = row
                self.job = asyncio.create_task(self.work(*row))
                # A cancelled job must not end the queue.
                await asyncio.wait({self.job})
                if not self.job.cancelled() and self.job.exception():
                    logging.getLogger(__name__).error(
                        "Error while converting a video", exc_info=self.job.exception()
                    )
                    self.lib.fail_video(self.current, "The video conversion failed.")
                    self.discard(source)
                self.current = None
        finally:
            if self.job and not self.job.done():
                self.job.cancel()
                await asyncio.gather(self.job, return_exceptions=True)
