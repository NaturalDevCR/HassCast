"""Content sent from Home Assistant for a moment, without storing it in the library."""

import asyncio
import contextlib
import hashlib
import ipaddress
import logging
import re
import socket
from pathlib import PurePosixPath
from urllib.parse import unquote, urljoin, urlsplit

from aiohttp import ClientError, ClientSession, ClientTimeout, TCPConnector
from aiohttp.abc import AbstractResolver
from aiohttp.resolver import ThreadedResolver
from library import TRANSITION, TRANSITIONS, label, render, seconds, uid
from media import (
    LIMIT,
    PICTURE,
    SAFE,
    TRACKS,
    copying,
    encoding,
    probe,
    still,
    universal,
)
from yarl import URL

CACHE = 5 * 1024**3
HLS = "application/x-mpegURL"
DASH = "application/dash+xml"
STREAMS = {
    "application/x-mpegurl": HLS,
    "application/vnd.apple.mpegurl": HLS,
    "audio/mpegurl": HLS,
    "audio/x-mpegurl": HLS,
    "application/dash+xml": DASH,
    ".m3u8": HLS,
    ".mpd": DASH,
}
# Other apps and Supervisor live in this network. Only Home Assistant is a source.
INTERNAL = ipaddress.IPv4Network("172.30.32.0/23")
HOUSE = ipaddress.IPv4Address("172.30.32.1")
UNREACHABLE = "The content could not be read from its address."


def allowed(address):
    ip = ipaddress.ip_address(address.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    if ip == HOUSE:
        return True
    return not (
        ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_unspecified
        or ip.is_reserved
        or ip in INTERNAL
    )


def check(url):
    """Names are checked again when they resolve, after every redirection."""
    parts = urlsplit(url)
    if len(url) > 4000 or parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("Use an http or https address.")
    try:
        literal = str(ipaddress.ip_address(parts.hostname))
    except ValueError:
        return url
    if not allowed(literal):
        raise ValueError("That address is not allowed.")
    return url


class Guard(AbstractResolver):
    def __init__(self):
        self.inner = ThreadedResolver()

    async def resolve(self, host, port=0, family=socket.AF_INET):
        found = [
            row
            for row in await self.inner.resolve(host, port, family)
            if allowed(row["host"])
        ]
        if not found:
            raise OSError("Address not allowed")
        return found

    async def close(self):
        await self.inner.close()


def session():
    """Never the session of Supervisor, whose token must not leave."""
    return ClientSession(
        connector=TCPConnector(resolver=Guard()),
        timeout=ClientTimeout(total=None, connect=10, sock_read=30),
    )


def stream(url, mime=""):
    """The kind of a live or adaptive stream, which the television opens itself."""
    end = PurePosixPath(urlsplit(url).path).suffix.lower()
    return STREAMS.get((mime or "").split(";")[0].strip().lower()) or STREAMS.get(end)


def title(d, name):
    return label(d["title"]) if d.get("title") else name[:100] or "Content"


class Dropped(Exception):
    """Every screen has something else to show now."""


class Outside:
    def __init__(self, engine, tv, studio, mutex, http):
        self.engine = engine
        self.lib = engine.lib
        self.tv = tv
        self.studio = studio
        self.mutex = mutex
        self.http = http
        self.folder = studio.folder / "sent"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.encoding = asyncio.Lock()
        self.jobs = set()
        # Prepared content that no screen shows yet.
        self.fresh = set()
        for f in [*self.folder.glob("once-*"), *self.folder.glob("*.part")]:
            f.unlink(missing_ok=True)

    # Options

    @staticmethod
    def options(d):
        name = d.get("transition") or TRANSITION["type"]
        if name not in TRANSITIONS:
            raise ValueError("Choose a transition from the list.")
        for key in ("loop", "sound"):
            if type(d.get(key, True)) is not bool:
                raise ValueError("Use true or false for loop and sound.")
        return dict(
            loop=d.get("loop", False),
            sound=d.get("sound", True),
            duration=None if d.get("duration") is None else seconds(d["duration"]),
            transition={**TRANSITION, "type": name},
        )

    # Sending

    async def send(self, d):
        """Answer at once when ready. Long preparations go on in the background."""
        options = self.options(d)
        targets = self.engine.reachable(d["targets"])
        token = object()
        for e in targets:
            self.engine.preparing[e] = token
        job = asyncio.create_task(self.work(d, targets, options, token))
        self.jobs.add(job)
        job.add_done_callback(self.jobs.discard)
        await asyncio.wait({job}, timeout=10)
        if job.done():
            job.result()
        else:
            job.add_done_callback(lambda job: self.late(job, targets))

    def late(self, job, targets):
        """Nobody waits for the answer any more, so the history keeps the reason."""
        if job.cancelled() or not job.exception():
            return
        error = job.exception()
        if type(error) is not ValueError:
            logging.getLogger(__name__).error("Error while preparing", exc_info=error)
        for e in targets:
            self.engine.event(
                e,
                "error",
                str(error)
                if type(error) is ValueError
                else "The sent content could not be prepared.",
            )

    async def work(self, d, targets, options, token):
        def waiting():
            return [e for e in targets if self.engine.preparing.get(e) is token]

        i = None
        try:
            i = await self.prepare(d, targets, waiting)
            async with self.mutex:
                left = waiting()
                if left:
                    self.require(left, i)
                    await self.engine.present(left, i, **options)
        except Dropped:
            pass
        finally:
            for e in waiting():
                del self.engine.preparing[e]
            self.fresh.discard(i)
            self.clean()

    def require(self, targets, i):
        if "stream" in self.lib.asset(i) and any(
            self.tv.links[e].video is None for e in targets if e in self.tv.links
        ):
            raise ValueError("Update the HassCast app on the TV to watch videos.")

    def files(self):
        """What the televisions may be reading."""
        return {
            v["file"]
            for row in self.lib.sent.values()
            for v in row.get("media", {}).get("variants", {}).values()
        }

    def clean(self):
        """Forget what no screen shows. Keep the latest conversions for next time."""
        used = self.engine.assets() | self.fresh
        for i in self.lib.sent.keys() - used:
            del self.lib.sent[i]
        files = self.files()
        rest = []
        for f in self.folder.iterdir():
            if str(f) in files or f.suffix == ".part" or self.engine.preparing:
                continue
            if f.name.startswith("once-"):
                f.unlink(missing_ok=True)
            else:
                rest.append((f.stat().st_mtime, f.stat().st_size, f))
        total = 0
        for _, size, f in sorted(rest, reverse=True):
            total += size
            if total > CACHE:
                f.unlink(missing_ok=True)

    # Preparation

    async def prepare(self, d, targets, waiting):
        if d.get("item"):
            i = d["item"]
            row = self.lib.images.get(i)
            if not row or not row.get("video", {"ready": True})["ready"]:
                raise ValueError("That content is not available in the library.")
            return i
        if d.get("path"):
            path = self.studio.find(d["path"])
            if not path.is_file():
                raise ValueError("Choose a file, not a folder.")
            facts = path.stat()
            if facts.st_size > LIMIT:
                raise ValueError("The file is larger than 4 GB.")
            name = path.stem
            mark = f"{path}:{facts.st_mtime_ns}:{facts.st_size}"
            key = hashlib.sha256(mark.encode()).hexdigest()[:32]
        else:
            url = check(d["url"])
            kind = stream(url, d.get("mime"))
            if not kind:
                url, kind, path = await self.fetch(url, waiting)
            name = unquote(PurePosixPath(urlsplit(url).path).stem)
            if kind:
                return self.add(
                    d, title(d, name), stream=dict(url=url, mime=kind), media={}
                )
            key = path.name
        name = title(d, name)
        if path.stat().st_size <= PICTURE:
            data = await asyncio.to_thread(path.read_bytes)
            with contextlib.suppress(ValueError):
                files = await asyncio.to_thread(render, data)
                return self.add(d, name, files=files)
        info = await probe(path)
        files = await still(path, info, 0)
        whole = dict(
            file=str(path),
            codec=info["codec"] + ("10" if info["depth"] > 8 else ""),
            width=info["width"],
            height=info["height"],
        )
        variants = {"original": whole}
        duration = info["duration"]
        if not all(self.tv.plays(e, info) for e in targets):
            path, duration = await self.convert(path, info, key, waiting)
            variants["compatible"] = dict(whole, file=str(path), codec="h264")
            if not self.tv.safe(info):
                del variants["original"]
        media = dict(variants=variants, duration=duration, hdr=bool(info["hdr"]))
        video = dict(duration=duration, width=info["width"], height=info["height"])
        return self.add(d, name, files=files, media=media, video=video)

    def add(self, d, name, **row):
        i = uid()
        self.lib.sent[i] = dict(name=name, rev=uid(), uri=d.get("uri", ""), **row)
        self.fresh.add(i)
        return i

    async def fetch(self, url, waiting=None):
        """Copy a file from its address. Streams come back as they are."""
        part = self.folder / f"once-{uid()}.part"
        try:
            for _ in range(6):
                async with self.http.get(
                    URL(check(url), encoded=True), allow_redirects=False
                ) as r:
                    if r.status in (301, 302, 303, 307, 308):
                        url = urljoin(url, r.headers["Location"])
                        continue
                    if r.status != 200:
                        raise ValueError(f"{UNREACHABLE} It answered {r.status}.")
                    kind = stream(url, r.content_type)
                    if kind:
                        return url, kind, None
                    if r.content_type.startswith(("multipart/", "text/html")):
                        raise ValueError("That address does not contain a file.")
                    path = self.folder / self.identity(url, r)
                    if path.exists():
                        path.touch()
                        return url, None, path
                    await self.copy(r, part, waiting)
                    part.rename(path)
                    return url, None, path
            raise ValueError("The address redirects too many times.")
        except (ClientError, TimeoutError, OSError, KeyError):
            # The details could contain keys of the address.
            raise ValueError(UNREACHABLE) from None
        finally:
            part.unlink(missing_ok=True)

    @staticmethod
    def identity(url, r):
        """Only a server that tells versions apart lets a copy be used again."""
        version = r.headers.get("ETag") or r.headers.get("Last-Modified")
        if not version or not r.content_length:
            return f"once-{uid()}"
        plain = re.sub(r"authSig=[^&]*", "", url)
        mark = f"{plain}:{version}:{r.content_length}"
        return hashlib.sha256(mark.encode()).hexdigest()[:32]

    async def copy(self, r, part, waiting):
        self.studio.need(r.content_length or 0)
        size = 0
        with part.open("wb") as f:
            async for data in r.content.iter_chunked(1024 * 1024):
                size += len(data)
                if size > LIMIT:
                    raise ValueError("The file is larger than 4 GB.")
                if waiting and not waiting():
                    raise Dropped
                self.studio.need(len(data))
                await asyncio.to_thread(f.write, data)

    async def convert(self, path, info, key, waiting):
        target = self.folder / f"{key}-compatible.mp4"

        def report(_=None):
            if not waiting():
                raise Dropped

        async with self.encoding:
            report()
            if not target.exists():
                self.studio.need(path.stat().st_size)
                part = target.with_suffix(".part")
                codec = copying(info) if universal(info) else encoding(info)
                args = [*SAFE, "-i", str(path), *TRACKS, *codec]
                try:
                    await self.studio.encode(args, part, info["duration"], report)
                    part.rename(target)
                finally:
                    part.unlink(missing_ok=True)
        target.touch()
        made = await probe(target)
        if made["duration"] < 0.5:
            raise ValueError("The video is shorter than half a second.")
        return target, made["duration"]

    # Library

    async def store(self, d):
        """Keep the content in the library. Return its identifier."""
        join = d.get("playlist") or ""
        if join:
            if join not in self.lib.config["lists"]:
                raise ValueError("Unknown playlist.")
            if len(self.lib.config["lists"][join]["items"]) >= 500:
                raise ValueError("That playlist already has 500 items.")
        category = d.get("category") or ""
        name = label(d["name"]) if d.get("name") else ""
        if d.get("path"):
            return await self.studio.import_local(d["path"], category, name, join)
        url, kind, path = await self.fetch(check(d["url"]))
        if kind:
            raise ValueError("A stream cannot be saved in the library.")
        # The copy moves to the folder of uploads, which deletes it once converted.
        # A screen that shows the same file keeps its own name for it.
        part = self.studio.parts / uid()
        if str(path) in self.files():
            part.hardlink_to(path)
        else:
            path.rename(part)
        try:
            name = name or unquote(PurePosixPath(urlsplit(url).path).stem)[:100]
            return await self.studio.ingest(
                part, name or "Content", category, join=join
            )
        except BaseException:
            part.unlink(missing_ok=True)
            raise

    async def close(self):
        for job in self.jobs:
            job.cancel()
        await asyncio.gather(*self.jobs, return_exceptions=True)
