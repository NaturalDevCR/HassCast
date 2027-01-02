"""Persistent catalog and TV renditions. Video files live next to the database."""

import io
import json
import sqlite3
import time
import uuid
from pathlib import Path

import pillow_heif
from monitor import History
from PIL import Image, ImageCms, ImageOps, UnidentifiedImageError

pillow_heif.register_heif_opener()
FORMATS = ["JPEG", "PNG", "WEBP", "AVIF", "HEIF"]
# Phones add more pictures to these files, such as a depth map. The first one counts.
STILL = ("JPEG", "MPO", "HEIF")


def uid():
    return uuid.uuid4().hex


def label(s):
    if not isinstance(s, str) or not 1 <= len(s.strip()) <= 100:
        raise ValueError("The name must have 1 to 100 characters.")
    return s.strip()


TRANSITIONS = ("cut", "fade", "slide", "wipe", "zoom")
TRANSITION = {"type": "fade", "duration": 800}


def seconds(n):
    if type(n) is not int or not 5 <= n <= 86400:
        raise ValueError("Choose a duration from 5 to 86400 seconds.")
    return n


def transition(d):
    """How the Google TV app replaces one picture with the next."""
    if d is None:
        return dict(TRANSITION)
    if (
        not isinstance(d, dict)
        or d.get("type") not in TRANSITIONS
        or type(d.get("duration")) is not int
        or not 200 <= d["duration"] <= 3000
    ):
        raise ValueError("Choose a transition from the list, from 0.2 to 3 seconds.")
    return dict(type=d["type"], duration=d["duration"])


def standard(img, profile):
    """Televisions expect sRGB. Other colours look washed out without this."""
    if not profile or img.mode not in ("RGB", "CMYK", "L"):
        return img
    try:
        return ImageCms.profileToProfile(
            img,
            ImageCms.ImageCmsProfile(io.BytesIO(profile)),
            ImageCms.createProfile("sRGB"),
            outputMode="RGB",
        )
    except (ImageCms.PyCMSError, OSError, ValueError, TypeError):
        # A damaged or unsuitable profile. Show the numbers as they are.
        return img


def render(data):
    try:
        with Image.open(io.BytesIO(data), formats=FORMATS) as src:
            # A JPEG opens at a fraction of its size, so large sensors fit too.
            src.draft("RGB", (3840, 2160))
            if src.width * src.height > 32_000_000 or (
                src.format not in STILL and getattr(src, "is_animated", False)
            ):
                raise ValueError("Use a still image of up to 32 megapixels.")
            profile = src.info.get("icc_profile")
            img = ImageOps.exif_transpose(src)
            if img.has_transparency_data:
                bg = Image.new("RGB", img.size)
                img = img.convert("RGBA")
                bg.paste(img, mask=img.getchannel("A"))
                img = bg
            img = standard(img, profile).convert("RGB")
            img.info.clear()
            out = []
            for size in [(3840, 2160), (1920, 1080), (560, 315)]:
                if img.height > img.width and size[0] > 560:
                    # Screens that hang upright need the long side.
                    size = size[::-1]
                img.thumbnail(size, Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                img.save(buf, "JPEG", quality=90, optimize=True)
                out.append(buf.getvalue())
            return out
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        OSError,
        SyntaxError,
    ) as exc:
        raise ValueError("Invalid file. Use JPG, PNG, WebP, AVIF or HEIC.") from exc


class Library:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.folder = Path(path).parent / "media"
        self.videos = {}
        self.progress = {}
        # Content from Home Assistant that the library does not keep.
        self.sent = {}
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS images(
            id TEXT PRIMARY KEY, name TEXT, category TEXT, revision TEXT,
            uhd BLOB, hd BLOB, thumb BLOB
        );
        CREATE TABLE IF NOT EXISTS leases(entity TEXT PRIMARY KEY, prefix TEXT);
        CREATE TABLE IF NOT EXISTS televisions(
            id TEXT PRIMARY KEY, secret TEXT NOT NULL, model TEXT, created REAL
        );
        CREATE TABLE IF NOT EXISTS videos(
            id TEXT PRIMARY KEY, info TEXT, source TEXT, error TEXT
        );
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, val TEXT);
        """)
        self.history = History(self.db)
        self.config = {
            "lists": {},
            "screens": {},
            "host": "",
            "port": 8786,
            "rules": {},
            "automatic": False,
            "holds": [],
            "countdown_schedule": None,
            "countdown": {
                "language": "en",
                "zone": "",
                "background": "",
                "headline": "Happy New Year",
            },
        }
        self.config.update(
            {k: json.loads(v) for k, v in self.db.execute("SELECT * FROM settings")}
        )
        # Only Google Cast needed it.
        self.config["countdown"].pop("advance", None)
        self.televisions = {
            i: dict(secret=s, model=m)
            for i, s, m in self.db.execute("SELECT id,secret,model FROM televisions")
        }
        self.reload()

    def reload(self):
        self.images = {
            i: dict(id=i, name=n, category=c, rev=r)
            for i, n, c, r in self.db.execute(
                "SELECT id,name,category,revision FROM images ORDER BY rowid DESC"
            )
        }
        self.videos = {}
        for i, info, source, error in self.db.execute("SELECT * FROM videos"):
            info = json.loads(info)
            files = [v["file"] for v in info.get("variants", {}).values()]
            missing = not all((self.folder / f).is_file() for f in files)
            self.videos[i] = {} if missing else info
            # The panel never learns the names of the files.
            self.images[i]["video"] = dict(
                {k: v for k, v in info.items() if k not in ("variants", "join")},
                ready=bool(files),
                missing=missing,
                pending=bool(source),
                progress=self.progress.get(i, 0),
                error=error,
                uhd=not missing and "original" in info.get("variants", {}),
            )

    def leases(self):
        return dict(self.db.execute("SELECT entity,prefix FROM leases"))

    def lease(self, entity, prefix=None):
        with self.db:
            if prefix:
                self.db.execute(
                    "INSERT OR REPLACE INTO leases VALUES (?,?)", (entity, prefix)
                )
            else:
                self.db.execute("DELETE FROM leases WHERE entity=?", (entity,))

    def pair(self, entity, secret, model):
        with self.db:
            self.db.execute(
                "INSERT INTO televisions VALUES (?,?,?,?)",
                (entity, secret, model, time.time()),
            )
        self.televisions[entity] = dict(secret=secret, model=model)

    def unpair(self, entity):
        with self.db:
            self.db.execute("DELETE FROM televisions WHERE id=?", (entity,))
        self.televisions.pop(entity, None)

    def save(self, **kwargs):
        with self.db:
            self.db.executemany(
                "INSERT OR REPLACE INTO settings VALUES (?,?)",
                [(k, json.dumps(v)) for k, v in kwargs.items()],
            )
        self.config.update(kwargs)

    def upload(self, name, category, files, replace=None, video=False):
        i = replace or uid()
        with self.db:
            if replace:
                if replace not in self.images:
                    raise ValueError("The image no longer exists.")
                if "video" in self.images[replace] and not video:
                    raise ValueError("Replace a video with another video.")
                self.db.execute(
                    "UPDATE images SET revision=?,uhd=?,hd=?,thumb=? WHERE id=?",
                    (uid(), *files, replace),
                )
            else:
                self.db.execute(
                    "INSERT INTO images VALUES (?,?,?,?,?,?,?)",
                    (i, label(name), category.strip()[:60], uid(), *files),
                )
        self.reload()
        return i

    # Videos share the identity, name and pictures of an image.

    def asset(self, i):
        return self.images.get(i) or self.sent.get(i) or {}

    def media(self, i):
        """Files and details of a video, wherever it comes from."""
        return self.videos.get(i) or self.sent.get(i, {}).get("media", {})

    def append(self, pid, i):
        p = self.config["lists"][pid]
        self.playlist({**p, "id": pid, "items": [*p["items"], dict(id=i)]})

    def advance(self, i, percent):
        self.progress[i] = percent
        if i in self.images:
            self.images[i]["video"]["progress"] = percent

    def video_files(self):
        return {
            v["file"]
            for (info,) in self.db.execute("SELECT info FROM videos")
            for v in json.loads(info).get("variants", {}).values()
        }

    def next_video(self):
        return self.db.execute(
            "SELECT id,source FROM videos WHERE source!='' ORDER BY rowid LIMIT 1"
        ).fetchone()

    def queue_video(self, name, category, files, source, replace="", join=""):
        if replace:
            if "video" not in self.images.get(replace, {}):
                raise ValueError("Replace a video with another video.")
            if self.images[replace]["video"]["pending"]:
                raise ValueError("This video is still being prepared.")
            i = replace
        else:
            i = self.upload(name, category, files)
        with self.db:
            self.db.execute(
                "INSERT INTO videos VALUES (?,?,?,'') "
                "ON CONFLICT(id) DO UPDATE SET source=excluded.source,error=''",
                (i, json.dumps(dict(join=join) if join else {}), source),
            )
        self.progress.pop(i, None)
        self.reload()
        return i

    def finish_video(self, i, files, info):
        """Return the playlist that was waiting for this video."""
        row = self.db.execute("SELECT info FROM videos WHERE id=?", (i,)).fetchone()
        with self.db:
            self.db.execute(
                "UPDATE videos SET info=?,source='',error='' WHERE id=?",
                (json.dumps(info), i),
            )
        self.progress.pop(i, None)
        self.upload("", "", files, i, video=True)
        return json.loads(row[0]).get("join")

    def sources(self):
        """Files that wait for their conversion."""
        rows = self.db.execute("SELECT source FROM videos WHERE source!=''")
        return {source for (source,) in rows}

    def fail_video(self, i, error):
        with self.db:
            self.db.execute(
                "UPDATE videos SET source='',error=? WHERE id=?", (error, i)
            )
        self.progress.pop(i, None)
        self.reload()

    def cancel_video(self, i):
        row = self.db.execute("SELECT source FROM videos WHERE id=?", (i,)).fetchone()
        if not row or not row[0]:
            raise ValueError("This video is no longer being prepared.")
        self.fail_video(i, "")
        if not self.images[i]["video"]["ready"]:
            self.edit(dict(action="delete_image", id=i))
        return row[0]

    def file(self, i, kind):
        if kind not in ("hd", "uhd", "thumb"):
            raise ValueError("Unknown resolution.")
        if i in self.sent:
            files = self.sent[i].get("files")
            return files[("uhd", "hd", "thumb").index(kind)] if files else None
        row = self.db.execute(f"SELECT {kind} FROM images WHERE id=?", (i,)).fetchone()
        return row[0] if row else None

    def edit(self, d):
        i = d["id"]
        if i not in self.images:
            raise ValueError("The image does not exist.")
        with self.db:
            if d["action"] == "delete_image":
                if any(
                    x["id"] == i
                    for p in self.config["lists"].values()
                    for x in p["items"]
                ):
                    raise ValueError("Remove it from its playlists before deleting it.")
                if self.images[i].get("video", {}).get("pending"):
                    raise ValueError("Cancel the preparation before deleting it.")
                self.db.execute("DELETE FROM videos WHERE id=?", (i,))
                self.db.execute("DELETE FROM images WHERE id=?", (i,))
            else:
                self.db.execute(
                    "UPDATE images SET name=?,category=? WHERE id=?",
                    (label(d["name"]), d["category"].strip()[:60], i),
                )
        self.reload()

    def playlist(self, d):
        i = d.get("id") or uid()
        items = d["items"]
        if not 1 <= len(items) <= 500 or any(x["id"] not in self.images for x in items):
            raise ValueError("Add between 1 and 500 available items.")
        if any(
            not self.images[x["id"]].get("video", {"ready": True})["ready"]
            for x in items
        ):
            raise ValueError("Wait until the video is ready.")
        p = dict(
            id=i,
            name=label(d["name"]),
            duration=seconds(d["duration"]),
            shuffle=bool(d.get("shuffle")),
            repeat=d.get("repeat") is not False,
            transition=transition(d.get("transition")),
            items=[
                dict(
                    id=x["id"],
                    duration=seconds(x["duration"])
                    if x.get("duration") is not None
                    else None,
                    # A video without its own time plays once, otherwise it loops.
                    **(
                        {"sound": x.get("sound") is True}
                        if "video" in self.images[x["id"]]
                        else {}
                    ),
                )
                for x in items
            ],
        )
        self.save(lists={**self.config["lists"], i: p})
        return i
