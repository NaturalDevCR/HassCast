"""Persistent catalog and TV renditions. Originals never leave the upload handler."""

import io
import json
import sqlite3
import time
import uuid

from monitor import History
from PIL import Image, ImageOps, UnidentifiedImageError


def uid():
    return uuid.uuid4().hex


def label(s):
    if not isinstance(s, str) or not 1 <= len(s.strip()) <= 100:
        raise ValueError("El nombre debe tener entre 1 y 100 caracteres.")
    return s.strip()


TRANSITIONS = ("cut", "fade", "slide", "wipe", "zoom")
TRANSITION = {"type": "fade", "duration": 800}


def seconds(n):
    if type(n) is not int or not 5 <= n <= 86400:
        raise ValueError("Elige una duración de 5 a 86400 segundos.")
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
        raise ValueError("Elige una transición de la lista, de 0,2 a 3 segundos.")
    return dict(type=d["type"], duration=d["duration"])


def render(data):
    try:
        with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as src:
            if src.width * src.height > 32_000_000 or getattr(
                src, "is_animated", False
            ):
                raise ValueError("Usa una imagen fija de hasta 32 megapíxeles.")
            src.draft("RGB", (3840, 2160))
            img = ImageOps.exif_transpose(src)
            if img.has_transparency_data:
                bg = Image.new("RGB", img.size)
                img = img.convert("RGBA")
                bg.paste(img, mask=img.getchannel("A"))
                img = bg
            img = img.convert("RGB")
            img.info.clear()
            out = []
            for size in [(3840, 2160), (1920, 1080), (560, 315)]:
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
        raise ValueError("Archivo no válido. Usa JPG, PNG o WebP.") from exc


class Library:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS images(
            id TEXT PRIMARY KEY, name TEXT, category TEXT, revision TEXT,
            uhd BLOB, hd BLOB, thumb BLOB
        );
        CREATE TABLE IF NOT EXISTS leases(entity TEXT PRIMARY KEY, prefix TEXT);
        CREATE TABLE IF NOT EXISTS televisions(
            id TEXT PRIMARY KEY, secret TEXT NOT NULL, model TEXT, created REAL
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
                "zone": "",
                "background": "",
                "headline": "Feliz Año Nuevo",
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

    def upload(self, name, category, files, replace=None):
        with self.db:
            if replace:
                if replace not in self.images:
                    raise ValueError("La imagen ya no existe.")
                self.db.execute(
                    "UPDATE images SET revision=?,uhd=?,hd=?,thumb=? WHERE id=?",
                    (uid(), *files, replace),
                )
            else:
                self.db.execute(
                    "INSERT INTO images VALUES (?,?,?,?,?,?,?)",
                    (uid(), label(name), category.strip()[:60], uid(), *files),
                )
        self.reload()

    def file(self, i, kind):
        if kind not in ("hd", "uhd", "thumb"):
            raise ValueError("Resolución desconocida.")
        row = self.db.execute(f"SELECT {kind} FROM images WHERE id=?", (i,)).fetchone()
        return row[0] if row else None

    def edit(self, d):
        i = d["id"]
        if i not in self.images:
            raise ValueError("No existe la imagen.")
        with self.db:
            if d["action"] == "delete_image":
                if any(
                    x["id"] == i
                    for p in self.config["lists"].values()
                    for x in p["items"]
                ):
                    raise ValueError(
                        "Quita la imagen de sus playlists antes de eliminarla."
                    )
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
            raise ValueError("Añade entre 1 y 500 imágenes disponibles.")
        p = dict(
            id=i,
            name=label(d["name"]),
            duration=seconds(d["duration"]),
            shuffle=bool(d.get("shuffle")),
            transition=transition(d.get("transition")),
            items=[
                dict(
                    id=x["id"],
                    duration=seconds(x["duration"])
                    if x.get("duration") is not None
                    else None,
                )
                for x in items
            ],
        )
        self.save(lists={**self.config["lists"], i: p})
        return i
