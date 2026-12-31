"""One monotonic timeline per screen. Group commands use the same start and order."""

import asyncio
import logging
import random
import secrets
import time
from dataclasses import dataclass, field

from aiohttp import ClientError
from cast import Player, busy, owned


@dataclass
class Timeline:
    playlist: dict
    epoch: float
    order: list = field(default_factory=list)
    paused: float | None = None

    def __post_init__(self):
        if not self.order:
            self.order = list(range(len(self.playlist["items"])))
            if self.playlist["shuffle"]:
                random.shuffle(self.order)
        self.lengths = [
            self.playlist["items"][i]["duration"] or self.playlist["duration"]
            for i in self.order
        ]

    def current(self, now):
        t = ((self.paused if self.paused is not None else now) - self.epoch) % sum(
            self.lengths
        )
        for pos, length in enumerate(self.lengths):
            if t < length:
                return pos, self.playlist["items"][self.order[pos]]["id"], length - t
            t -= length
        raise RuntimeError("Tiempo de reproducción inválido")

    def move(self, action, now):
        if action == "pause":
            if self.paused is None:
                self.paused = now
        elif action == "resume":
            if self.paused is not None:
                self.epoch += now - self.paused
                self.paused = None
        else:
            pos = self.current(now)[0]
            delta = {"next": 1, "previous": -1, "restart": 0}[action]
            pos = (pos + delta) % len(self.order) if delta else 0
            self.epoch = now - sum(self.lengths[:pos])
            if self.paused is not None:
                self.paused = now


@dataclass
class Ticket:
    entity: str
    image: str
    revision: str
    quality: str
    expires: float
    fetched: bool = False


class Engine:
    def __init__(self, lib, player: Player):
        self.lib = lib
        self.player = player
        self.ip = ""
        self.devices = {}
        self.sessions = {}
        self.tickets = {}
        self.last = {}
        self.errors = {}
        self.checked = {}
        self.locks = {}
        self.discovery_error = ""

    @property
    def base(self):
        ip = self.lib.config["host"] or self.ip
        return f"http://{ip}:{self.lib.config['port']}" if ip else ""

    def urls(self, e):
        return {url for url, t in self.tickets.items() if t.entity == e}

    async def discover(self):
        try:
            ids = await self.player.discover()
            self.devices = {
                e: self.devices.get(e, dict(name=e, state="unknown")) for e in ids
            }
            await asyncio.gather(*(self.refresh(e) for e in ids))
            self.discovery_error = ""
        except (ClientError, TimeoutError, ValueError, KeyError):
            self.discovery_error = "No se pudo consultar Google Cast en Home Assistant."
        try:
            self.ip = await self.player.local_ip()
        except (ClientError, TimeoutError, ValueError, KeyError):
            return

    async def refresh(self, e):
        try:
            s = await self.player.state(e)
        except (ClientError, TimeoutError, ValueError, KeyError):
            s = dict(
                name=self.devices.get(e, {}).get("name", e),
                state="unavailable",
                app=None,
                content="",
            )
        self.devices[e] = s
        self.checked[e] = time.monotonic()
        return s

    def snapshot(self):
        now = time.monotonic()
        status = {}
        for e in self.lib.config["screens"]:
            session = self.sessions.get(e)
            item = session.current(now)[1] if session else None
            state = self.devices.get(e, {})
            url = self.last.get(e)
            ticket = self.tickets.get(url)
            current = bool(
                ticket
                and ticket.image == item
                and ticket.revision == self.lib.images[item]["rev"]
            )
            status[e] = dict(
                mode=("paused" if session.paused is not None else "playing")
                if session
                else "stopped",
                image=item,
                confirmed=current
                and state.get("content") == url
                and state.get("state") in ("playing", "paused"),
                fetched=current and ticket.fetched,
                error=self.errors.get(e, ""),
            )
        return dict(
            **self.lib.config,
            images=self.lib.images,
            status=status,
            base=self.base,
            devices={
                e: dict(name=d["name"], state=d["state"])
                for e, d in self.devices.items()
            },
            warning=self.discovery_error,
        )

    def expire(self, e):
        self.sessions.pop(e, None)
        self.last.pop(e, None)
        self.tickets = {u: t for u, t in self.tickets.items() if t.entity != e}

    async def control(self, d):
        targets = list(dict.fromkeys(d["targets"]))
        screens = self.lib.config["screens"].copy()
        lists = self.lib.config["lists"]
        action = d["command"]
        if not targets or any(e not in screens for e in targets):
            raise ValueError("Selecciona una pantalla configurada.")
        if action == "play":
            if not self.base:
                raise ValueError("Configura la IP local de Home Assistant.")
            if any(e not in self.devices for e in targets):
                raise ValueError("Actualiza los dispositivos Cast.")
            for e in targets:
                pid = d.get("playlist") or screens[e]["playlist"]
                if pid not in lists:
                    raise ValueError("Selecciona una playlist.")
                screens[e] = {**screens[e], "playlist": pid}
            self.lib.save(screens=screens)
        elif action != "stop" and (
            action not in ("pause", "resume", "next", "previous", "restart")
            or any(e not in self.sessions for e in targets)
        ):
            raise ValueError("Inicia la reproducción en las pantallas seleccionadas.")
        now = time.monotonic()
        orders = {}
        for e in targets:
            self.errors.pop(e, None)
            if action == "play":
                pid = screens[e]["playlist"]
                session = Timeline(lists[pid], now, orders.get(pid, []))
                orders[pid] = session.order
                self.sessions[e] = session
                self.last.pop(e, None)
            elif action != "stop":
                self.sessions[e].move(action, now)
        if action == "stop":
            await asyncio.gather(*(self.stop(e) for e in targets))
        else:
            await asyncio.gather(*(self.tick(e) for e in targets))

    async def stop(self, e):
        self.sessions.pop(e, None)
        async with self.locks.setdefault(e, asyncio.Lock()):
            try:
                if self.urls(e) and owned(await self.refresh(e), self.urls(e)):
                    await self.player.stop(e)
            except (TimeoutError, ClientError, ValueError):
                self.errors[e] = "No se pudo confirmar la parada en el receptor."
            finally:
                self.expire(e)

    async def tick(self, e):
        async with self.locks.setdefault(e, asyncio.Lock()):
            now = time.monotonic()
            session = self.sessions.get(e)
            if not session:
                if e in self.devices and now - self.checked.get(e, 0) > 20:
                    await self.refresh(e)
                return
            item = session.current(now)[1]
            revision = self.lib.images[item]["rev"]
            quality = self.lib.config["screens"][e]["quality"]
            previous = self.tickets.get(self.last.get(e))
            changed = not previous or (
                previous.image,
                previous.revision,
                previous.quality,
            ) != (item, revision, quality)
            if not changed and now - self.checked.get(e, 0) < 5:
                return
            if self.errors.get(e) and now - self.checked.get(e, 0) < 10:
                return
            if not self.base:
                self.errors[e] = "Configura la IP local de Home Assistant."
                return
            if e not in self.devices:
                self.errors[e] = "Entidad Cast no disponible."
                return
            state = await self.refresh(e)
            if self.sessions.get(e) is not session:
                return
            if state["state"] in ("unavailable", "unknown"):
                self.errors[e] = "Sin conexión. Se volverá a comprobar."
                self.last.pop(e, None)
                return
            if busy(state, self.urls(e)):
                self.expire(e)
                self.errors[e] = "Otro contenido activo. HassCast se detuvo."
                return
            if previous and state["state"] == "off" and not owned(state, self.urls(e)):
                self.expire(e)
                self.errors[e] = "Sesión Cast cerrada. Pulsa reproducir para volver."
                return
            if not changed:
                if not previous.fetched and now > previous.expires - 280:
                    self.errors[e] = (
                        "Descarga sin confirmar. Revisa la IP y el puerto entre redes."
                    )
                return
            url = f"{self.base}/cast/{secrets.token_urlsafe(24)}.jpg"
            self.tickets[url] = Ticket(e, item, revision, quality, now + 300)
            try:
                await self.player.show(e, url)
                self.last[e] = url
                self.errors.pop(e, None)
            except (ClientError, TimeoutError, ValueError):
                self.errors[e] = "Home Assistant no confirmó el envío. Reintentando."

    async def run(self):
        tasks = {}
        while True:
            now = time.monotonic()
            self.tickets = {
                u: t
                for u, t in self.tickets.items()
                if t.expires > now or u in self.last.values()
            }
            for e in list(tasks):
                if tasks[e].done():
                    try:
                        tasks.pop(e).result()
                    except Exception:
                        logging.getLogger(__name__).exception(
                            "Error al actualizar una pantalla"
                        )
                        self.expire(e)
                        self.errors[e] = "Error de reproducción."
            for e in self.lib.config["screens"]:
                if e not in tasks:
                    tasks[e] = asyncio.create_task(self.tick(e))
            await asyncio.sleep(0.5)
