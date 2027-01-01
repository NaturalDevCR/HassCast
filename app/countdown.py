"""Original New Year animation, rendered locally for the Ingress preview and HLS."""

import asyncio
import io
import logging
import random
import secrets
import tempfile
import time
from datetime import UTC, datetime
from functools import lru_cache
from math import ceil, cos, exp, pi, sin
from pathlib import Path
from zoneinfo import ZoneInfo, available_timezones

from PIL import Image, ImageDraw, ImageFont, ImageOps

WIDTH, HEIGHT, FPS = 1280, 720, 24
# Independent one-second GOPs. Keep a published window plus a private render reserve.
PREFILL, RESERVE, WINDOW = 5, 5, 16
PROFILES = ((1280, 720, FPS, 1800), (960, 540, 15, 1050), (640, 360, 10, 580))
CELEBRATION = 120
FONTS = Path(__file__).parent / "fonts"
ZONES = sorted(
    z
    for z in available_timezones()
    if not z.startswith(("posix/", "right/")) and z != "localtime"
)


def settings(d, images):
    zone = d["zone"]
    if zone and zone not in ZONES:
        raise ValueError("Zona horaria desconocida.")
    if d["background"] and d["background"] not in images:
        raise ValueError("Elige un fondo de la biblioteca.")
    advance = d["advance"]
    if type(advance) is not int or not 0 <= advance <= 30:
        raise ValueError("El adelanto debe estar entre 0 y 30 segundos.")
    headline = " ".join(d["headline"].split())
    if not 1 <= len(headline) <= 42:
        raise ValueError("Escribe un saludo de hasta 42 caracteres.")
    return {
        "zone": zone or "",
        "headline": headline,
        "background": d["background"] or "",
        "advance": advance,
    }


def target(config, ha_zone, wall):
    zone = ZoneInfo(config["zone"]) if config["zone"] else ha_zone
    if not zone:
        raise ValueError("Selecciona una zona horaria.")
    now = datetime.fromtimestamp(wall, zone)
    year = now.year + 1
    if now.month == 1 and now.day == 1 and now.hour == 0 and now.minute < 2:
        year = now.year
    return dict(
        zone=zone.key, year=year, midnight=datetime(year, 1, 1, tzinfo=zone).timestamp()
    )


def schedule(d, cfg, ha_zone, wall):
    """Pin both instants to the zone shown when the user confirmed the start."""
    plan = cfg["countdown_schedule"]
    event = plan["event"] if plan else target(cfg["countdown"], ha_zone, wall)
    if event["zone"] != d["zone"]:
        raise ValueError("La zona horaria cambió. Vuelve a abrir el formulario.")
    targets = d["targets"]
    if (
        not isinstance(targets, list)
        or not targets
        or any(e not in cfg["screens"] for e in targets)
    ):
        raise ValueError("Elige al menos una pantalla configurada.")
    value = f"{d['date']} {d['time']}"
    try:
        local = datetime.strptime(value, "%Y-%m-%d %H:%M")
    except ValueError:
        raise ValueError("Elige una fecha y una hora válidas.") from None
    zone = ZoneInfo(event["zone"])
    start = local.replace(tzinfo=zone).timestamp()
    if datetime.fromtimestamp(start, zone).strftime("%Y-%m-%d %H:%M") != value:
        raise ValueError("La hora indicada no existe en esta zona.")
    if local.replace(tzinfo=zone, fold=1).timestamp() != start:
        raise ValueError("La hora se repite por el cambio de horario. Elige otra.")
    if not wall < start < event["midnight"]:
        raise ValueError("Elige una hora futura anterior a la medianoche de Año Nuevo.")
    return dict(
        id=secrets.token_hex(12),
        start=start,
        event=event,
        date=d["date"],
        time=d["time"],
        targets=list(dict.fromkeys(targets)),
        started=False,
    )


@lru_cache(maxsize=48)
def font(size, serif=False, weight=500):
    face = ImageFont.truetype(
        str(FONTS / ("Cinzel.ttf" if serif else "Montserrat.ttf")), size
    )
    face.set_variation_by_axes([weight])
    return face


@lru_cache(maxsize=1)
def sky():
    image = Image.new("RGB", (320, 180))
    pixels = image.load()
    for y in range(180):
        for x in range(320):
            blue = exp(-((x - 75) ** 2 + (y - 8) ** 2) / 10000)
            glow = exp(-((x - 235) ** 2 + (y - 176) ** 2) / 6800)
            edge = exp(-((x - 310) ** 2 + (y - 20) ** 2) / 5400)
            pixels[x, y] = (
                int(6 + 7 * blue + 65 * glow + 25 * edge),
                int(9 + 28 * blue + 17 * glow + 8 * edge),
                int(28 + 57 * blue + 50 * glow + 35 * edge),
            )
    return image.resize((WIDTH, HEIGHT), Image.Resampling.BICUBIC)


class Scene:
    def __init__(self, config, event, background=None):
        self.config = config
        self.event = event
        self._layer = None
        self._second = None
        self.size = (WIDTH, HEIGHT)
        if background:
            with Image.open(io.BytesIO(background)) as image:
                photo = ImageOps.fit(
                    image.convert("RGB"), (WIDTH, HEIGHT), Image.Resampling.LANCZOS
                )
            self.base = Image.blend(photo, sky(), 0.52)
        else:
            self.base = sky()
        rng = random.Random(2027)
        self.stars = [
            (
                rng.randrange(WIDTH),
                rng.randrange(HEIGHT),
                rng.random() * 6,
                rng.random() * 1.6 + 0.3,
            )
            for _ in range(225)
        ]
        self.bursts = []
        for i in range(8):
            x = rng.randint(20, 260) if i % 2 == 0 else rng.randint(1020, 1260)
            y = rng.randint(65, 230) if i % 4 < 2 else rng.randint(500, 665)
            self.bursts.append(
                (
                    x,
                    y,
                    [(rng.uniform(0, 2 * pi), rng.uniform(50, 210)) for _ in range(68)],
                )
            )

    def particles(self, d, t, final):
        gold = (255, 211, 132)
        scale = self.size[0] / WIDTH
        step = 2 if scale < 1 else 1
        for x, y, a, r in self.stars[::step]:
            px = x + 9 * sin(a + t * 0.33)
            py = (y - t * (6 + 3 * r)) % HEIGHT
            power = (0.5 + 0.5 * sin(t * 1.5 + a * 7)) ** 2
            if 270 < px < 1010 and 125 < py < 565:
                power *= 0.25
            px, py, r = px * scale, py * scale, r * scale
            if r > 1.7:
                d.ellipse(
                    (px - 5, py - 5, px + 5, py + 5), fill=(*gold, int(25 * power))
                )
            d.ellipse((px - r, py - r, px + r, py + r), fill=(*gold, int(210 * power)))
        for k, (x, y, rays) in enumerate(self.bursts):
            x, y = x * scale, y * scale
            period = 3.8 if final else 6.2
            age = (t + k * 1.63) % period
            if age > 2.45:
                continue
            color = [gold, (160, 218, 255), (255, 168, 156), gold][k % 4]
            if age < 0.58:
                h = (0.58 - age) * 920 * scale
                d.line((x, y + h, x, y + h + 48 * scale), fill=(*color, 180), width=2)
                continue
            age -= 0.58
            for i, (angle, speed) in enumerate(rays[::step]):
                speed *= scale
                dx = speed * cos(angle)
                dy = speed * sin(angle)

                def point(t):
                    m = 1.1 * (1 - exp(-1.7 * t))
                    return (x + dx * m, y + dy * m + 50 * t * t * scale)

                p = point(age)
                alpha = int(245 * (1 - age / 1.9) ** 1.6)
                d.line(
                    (point(max(0, age - 0.18)), p), fill=(*color, alpha // 2), width=2
                )
                if i % 3 == 0:
                    d.ellipse(
                        (p[0] - 3, p[1] - 3, p[0] + 3, p[1] + 3),
                        fill=(*color, alpha // 4),
                    )
                d.line((point(max(0, age - 0.055)), p), fill=(*color, alpha), width=2)

    def frame(self, wall):
        t = wall - self.event["midnight"]
        # Reuse the static lettering for an entire second. Render moving elements
        # separately so slow frames never determine which number comes next.
        key = (min(0, int(t // 1)), self.size)
        if self._second != key:
            layer = self.lettering(t)
            if self.size != (WIDTH, HEIGHT):
                layer = layer.resize(self.size, Image.Resampling.BILINEAR)
            self._layer = layer
            self._second = key
        picture = self._layer.copy()
        d = ImageDraw.Draw(picture, "RGBA")
        self.particles(d, t, t >= 0)
        scale = self.size[0] / WIDTH
        gold = (255, 218, 155)
        if t < -10:
            d.line(
                (413 * scale, 610 * scale, (413 + 454 * (t % 1)) * scale, 610 * scale),
                fill=gold,
                width=max(1, round(2 * scale)),
            )
        elif t < 0:
            d.arc(
                tuple(v * scale for v in (441, 160, 839, 558)),
                -90,
                -90 + max(1, 360 * (t % 1)),
                fill=gold,
                width=round(6 * scale),
            )
        return picture

    def lettering(self, t):
        year = str(self.event["year"])
        picture = self.base.copy()
        d = ImageDraw.Draw(picture, "RGBA")
        gold = (255, 218, 155)
        white = (255, 249, 233)

        def title(text, y, size, serif=False, weight=500, color=white, x=640):
            face = font(size, serif, weight)
            length = face.getlength(text)
            if length > 1080:
                face = font(max(18, int(size * 1080 / length)), serif, weight)
            d.text(
                (x, y),
                text,
                font=face,
                anchor="mm",
                fill=color,
                stroke_width=1,
                stroke_fill=(8, 10, 24, 100),
            )

        def ornament(y):
            for direction in (-1, 1):
                d.line(
                    (640 + direction * 20, y, 640 + direction * 165, y),
                    fill=(*gold, 140),
                    width=1,
                )
            d.polygon([(640, y - 6), (646, y), (640, y + 6), (634, y)], fill=gold)

        if t >= 0:
            ornament(139)
            title(self.config["headline"], 245, 81, True, 500)
            title(year, 423, 204, True, 600, gold)
            ornament(585)
        elif t >= -10:
            title("R U M B O   A   " + year, 112, 25, color=gold)
            d.ellipse((441, 160, 839, 558), outline=(*gold, 60), width=2)
            title(str(ceil(-t)), 348, 235, False, 600)
            ornament(613)
        else:
            title("C U E N T A    A T R Á S", 112, 23, weight=600, color=gold)
            title(year, 223, 126, True, 500, white)
            ornament(326)
            total = ceil(-t)
            values = [
                (total // 86400, "D Í A S"),
                (total // 3600 % 24, "H O R A S"),
                (total // 60 % 60, "M I N U T O S"),
                (total % 60, "S E G U N D O S"),
            ]
            if total < 86400:
                values = values[1:]
            step = 277 if len(values) == 3 else 253
            for k, (value, label) in enumerate(values):
                x = 640 + int((k - (len(values) - 1) / 2) * step)
                if k:
                    for y in (410, 448):
                        px = x - step // 2
                        d.ellipse((px - 4, y - 4, px + 4, y + 4), fill=gold)
                title(
                    f"{value:02d}",
                    421,
                    117 if value < 100 else 94,
                    False,
                    500,
                    white,
                    x,
                )
                title(label, 527, 18, False, 600, gold, x)
            d.line((413, 610, 867, 610), fill=(*gold, 55), width=2)
        return picture

    def jpeg(self, wall):
        buf = io.BytesIO()
        self.frame(wall).save(buf, "JPEG", quality=87)
        return buf.getvalue()


class Live:
    """One silent H.264 stream for every active TV. No encoder when idle."""

    def __init__(self):
        self.task = None
        self.folder = None
        self.config = None
        self.event = None
        self.lock = asyncio.Lock()
        self.ready = asyncio.Event()
        self.sequence = 0
        self.profile = PROFILES[0]
        self.origin = 0.0
        self.wall = 0.0
        self.complete = 0

    @property
    def running(self):
        return bool(self.task and not self.task.done() and self.ready.is_set())

    async def start(self, config, event, background):
        async with self.lock:
            if self.running and self.event == event and self.config == config:
                return
            if self.task:
                await self.close()
            self.config = config
            self.event = event
            self.ready.clear()
            self.sequence += 1
            scene = await asyncio.to_thread(Scene, config, event, background)
            self.task = asyncio.create_task(self.encode(scene))
            try:
                await asyncio.wait_for(self.ready.wait(), 15)
                if not self.running:
                    raise TimeoutError
            except TimeoutError:
                await self.close()
                raise ValueError("No se pudo iniciar el vídeo de fin de año.") from None

    async def close(self):
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None
        self.event = None
        self.ready.clear()

    def edge(self):
        return min(self.complete, max(0, int(time.monotonic() - self.origin)))

    def manifest(self):
        # Publish by elapsed time, even when the encoder is temporarily busy.
        end = self.edge()
        first = max(0, end - WINDOW)
        header = (
            "#EXTM3U\n#EXT-X-VERSION:6\n#EXT-X-TARGETDURATION:1\n"
            f"#EXT-X-MEDIA-SEQUENCE:{first}\n#EXT-X-INDEPENDENT-SEGMENTS\n"
        )
        return (
            header
            + "".join(f"#EXTINF:1.000000,\npart{i:09d}.ts\n" for i in range(first, end))
        ).encode()

    def timed(self, shift=0.0):
        """Include the reserve and the instant each segment belongs to.

        The Google TV app uses them to show every second on time. The shift adds
        the difference between its clock and this one.
        """
        end = self.complete
        # The advance for Cast moves the present away from the newest segment.
        first = max(0, end - RESERVE - self.config["advance"] - 4)
        lines = [
            "#EXTM3U\n#EXT-X-VERSION:6\n#EXT-X-TARGETDURATION:1",
            f"#EXT-X-MEDIA-SEQUENCE:{first}\n#EXT-X-INDEPENDENT-SEGMENTS",
        ]
        for i in range(first, end):
            moment = datetime.fromtimestamp(self.wall + i + shift, UTC)
            lines.append(
                f"#EXT-X-PROGRAM-DATE-TIME:{moment.isoformat(timespec='milliseconds')}"
                f"\n#EXTINF:1.000000,\npart{i:09d}.ts"
            )
        return ("\n".join(lines) + "\n").encode()

    def stats(self):
        w, h, fps, _ = self.profile
        return dict(
            width=w,
            height=h,
            fps=fps,
            reserve=self.complete - self.edge(),
            late=max(0, int(time.monotonic() - self.origin) - self.complete),
        )

    async def encode(self, scene):
        try:
            import imageio_ffmpeg

            binary = await asyncio.to_thread(imageio_ffmpeg.get_ffmpeg_exe)
            with tempfile.TemporaryDirectory(
                prefix="hc-", dir="/dev/shm" if Path("/dev/shm").is_dir() else None
            ) as tmp:
                self.folder = Path(tmp)
                profile = 0
                while True:
                    self.profile = PROFILES[profile]
                    profile = await self.render(binary, scene, profile)
        except Exception:
            logging.getLogger(__name__).exception(
                "Error en el codificador de fin de año"
            )
        finally:
            self.folder = None
            self.ready.set()

    async def render(self, binary, scene, profile):
        w, h, fps, rate = self.profile
        scene.size = (w, h)
        self.complete = 0
        process = await asyncio.create_subprocess_exec(
            binary,
            "-v",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{w}x{h}",
            "-r",
            str(fps),
            "-i",
            "pipe:0",
            "-an",
            "-filter_threads",
            "1",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-tune",
            "zerolatency",
            "-pix_fmt",
            "yuv420p",
            "-threads",
            "2",
            "-crf",
            "24",
            "-maxrate",
            f"{rate}k",
            "-bufsize",
            f"{rate}k",
            "-g",
            str(fps),
            "-sc_threshold",
            "0",
            "-f",
            "hls",
            "-hls_time",
            "1",
            "-hls_list_size",
            str(WINDOW + RESERVE + 2),
            "-hls_flags",
            "delete_segments+independent_segments+temp_file",
            "-hls_delete_threshold",
            str(WINDOW + 2),
            "-hls_segment_filename",
            "part%09d.ts",
            "private.m3u8",
            cwd=self.folder,
            stdin=asyncio.subprocess.PIPE,
        )
        try:
            start = time.monotonic()
            self.origin = start - PREFILL
            self.wall = time.time() - PREFILL + scene.config["advance"]
            frame = 0
            while True:
                # The next frame always represents one exact video tick. Never
                # reset the clock on a late write or skip a second to catch up.
                delay = self.origin + frame / fps - RESERVE - 1 / fps - time.monotonic()
                if delay > 0:
                    await asyncio.sleep(delay)
                timestamp = self.wall + frame / fps
                raw = await asyncio.to_thread(lambda: scene.frame(timestamp).tobytes())
                process.stdin.write(raw)
                await asyncio.wait_for(process.stdin.drain(), 4)
                frame += 1
                # Probe actual throughput before exposing any media to Cast.
                if frame == 12 and profile == 0:
                    elapsed = time.monotonic() - start
                    if elapsed > 0.32:
                        return 2 if elapsed > 0.72 else 1
                if (
                    frame >= (self.complete + 1) * fps
                    and (self.folder / f"part{self.complete:09d}.ts").is_file()
                ):
                    self.complete += 1
                    if self.complete == PREFILL:
                        self.ready.set()
        finally:
            if process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
            await process.wait()
