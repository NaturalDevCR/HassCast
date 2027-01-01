"""One monotonic timeline per screen. Group commands use the same start and order."""

import asyncio
import logging
import random
import secrets
import time
from copy import copy
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

from aiohttp import ClientError
from cast import Player, busy, owned, television
from countdown import CELEBRATION, Live, target
from monitor import ACTIONS, synchronization
from schedule import Window, resolve


@dataclass
class Timeline:
    playlist: dict
    epoch: float
    order: list = field(default_factory=list)
    paused: float | None = None
    window: Window | None = None
    adjusted: bool = False

    @classmethod
    def scheduled(cls, playlist, window, epoch):
        order = list(range(len(playlist["items"])))
        if playlist["shuffle"]:
            random.Random(f"{window.playlist}/{window.start}").shuffle(order)
        return cls(playlist, epoch, order, window=window)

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

    def upcoming(self, now):
        """The next picture, or None when the same one stays on screen."""
        pos = (self.current(now)[0] + 1) % len(self.order)
        item = self.playlist["items"][self.order[pos]]["id"]
        return item if len(self.order) > 1 else None

    def move(self, action, now):
        self.adjusted = True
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
    image: str | None
    revision: str
    quality: str
    created: float
    fetched: bool = False
    event: int = 0
    confirmed: bool = False
    last_fetch: float | None = None
    live: bool = False
    max_gap: float = 0
    requests: int = 0

    @property
    def expires(self):
        return self.created + 300


class Engine:
    def __init__(self, lib, player: Player):
        self.lib = lib
        self.player = player
        self.ip = ""
        self.zone = None
        self.retry = {}
        self.failures = {}
        self.blocked = {}
        self.leases = lib.leases()
        self._cache_key = None
        self._cached_rules = None
        self._windows = {}
        self.clock = time.time
        self.monotonic = time.monotonic
        self.devices = {}
        self.sessions = {}
        self.temporary = {}
        self.tickets = {}
        self.last = {}
        self.errors = {}
        self.checked = {}
        self.locks = {}
        self.discovery_error = ""
        self.observed = {}
        self.history = lib.history
        self.live = Live()

    def current_event(self):
        return next(
            (
                s.playlist["live"]
                for s in self.sessions.values()
                if s.playlist.get("live")
            ),
            None,
        )

    def countdown_event(self):
        plan = self.lib.config["countdown_schedule"]
        if plan:
            return plan["event"]
        return self.current_event() or target(
            self.lib.config["countdown"], self.zone, self.clock()
        )

    def background(self, config):
        return (
            self.lib.file(config["background"], "hd") if config["background"] else None
        )

    @property
    def base(self):
        ip = self.lib.config["host"] or self.ip
        return f"http://{ip}:{self.lib.config['port']}" if ip else ""

    def urls(self, e):
        return {url for url, t in self.tickets.items() if t.entity == e}

    def planned(self, e):
        cfg = self.lib.config
        if not cfg["automatic"] or not self.zone or e in cfg["holds"]:
            return None
        wall = self.clock()
        key = (int(wall), self.zone)
        if self._cache_key != key or self._cached_rules is not cfg["rules"]:
            self._cached_rules = cfg["rules"]
            self._windows = resolve(cfg["rules"], self.zone, wall)
            self._cache_key = key
        return self._windows.get(e)

    async def discover(self):
        try:
            self.zone = ZoneInfo(await self.player.timezone())
        except (ClientError, TimeoutError, ValueError, KeyError, TypeError):
            # Retain the last verified timezone through brief HA outages.
            pass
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

    def event(self, e, kind, detail, item=None):
        screen = self.lib.config["screens"].get(e)
        if not screen:
            return None
        t = self.sessions.get(e)
        playlist = t.playlist.get("name", "") if t else ""
        image = self.lib.images.get(item, {}).get("name", "")
        return self.history.record(
            self.clock(), e, screen["name"], kind, detail, playlist, image
        )

    def fetched(self, ticket):
        now = self.monotonic()
        if ticket.live:
            if ticket.last_fetch is not None:
                ticket.max_gap = max(ticket.max_gap, now - ticket.last_fetch)
            ticket.requests += 1
        ticket.last_fetch = now
        if not ticket.fetched:
            ticket.fetched = True
            self.history.mark(ticket.event, self.clock())

    def kind(self, e):
        return "Televisor" if television(e) else "Entidad Cast"

    def wake(self, e):
        """A receiver is back. Retry now instead of waiting for the next attempt."""
        if e in self.retry:
            self.retry[e] = self.monotonic()
        if self.devices.get(e, {}).get("content") != self.last.get(e):
            # It restarted without the picture, nobody interrupted the session.
            self.last.pop(e, None)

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
        prior = self.devices.get(e, {}).get("state")
        offline = ("unavailable", "unknown")
        self.observed[e] = self.clock()
        if s["state"] in offline and prior not in offline:
            self.event(e, "error", self.kind(e) + " sin conexión")
        elif prior in offline and s["state"] not in offline:
            self.event(e, "recovery", self.kind(e) + " disponible")
        ticket = self.tickets.get(s["content"])
        if (
            ticket
            and ticket.entity == e
            and not ticket.confirmed
            and s["state"] in ("playing", "paused")
            and owned(s, {s["content"]})
        ):
            ticket.confirmed = True
            self.history.mark(ticket.event, self.clock(), True)
        self.devices[e] = s
        self.checked[e] = self.monotonic()
        return s

    def snapshot(self):
        now = self.monotonic()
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
                and (
                    (
                        ticket.live
                        and session
                        and session.playlist.get("live")
                        and self.live.running
                        and ticket.revision == str(self.live.sequence)
                    )
                    or (
                        not ticket.live
                        and ticket.revision == self.lib.images.get(item, {}).get("rev")
                    )
                )
            )
            video = None
            if current and ticket.live:
                video = dict(
                    **self.live.stats(),
                    requests=ticket.requests,
                    last_request=int(now - ticket.last_fetch)
                    if ticket.last_fetch is not None
                    else None,
                    max_gap=round(ticket.max_gap, 1),
                )
            status[e] = dict(
                video=video,
                mode=("paused" if session.paused is not None else "playing")
                if session
                else "stopped",
                image=item,
                temporary=e in self.temporary,
                countdown=bool(session and session.playlist.get("live")),
                checked=self.observed.get(e),
                last_error=self.history.last_error(e),
                playlist=session.playlist["id"] if session else None,
                rule=session.window.rule if session and session.window else None,
                retries=self.failures.get(e, 0),
                confirmed=current
                and state.get("content") == url
                and state.get("state") in ("playing", "paused"),
                fetched=current and ticket.fetched,
                error=self.errors.get(e, ""),
            )
        synchronization(self.sessions, status, self.devices, now)
        return dict(
            new_year=self.countdown_event()
            if self.zone
            or self.lib.config["countdown"]["zone"]
            or self.lib.config["countdown_schedule"]
            else None,
            history_version=self.history.version,
            **self.lib.config,
            images=self.lib.images,
            televisions={e: t["model"] for e, t in self.lib.televisions.items()},
            status=status,
            base=self.base,
            devices={
                e: dict(name=d["name"], state=d["state"])
                for e, d in self.devices.items()
            },
            warning=self.discovery_error,
            timezone=self.zone.key if self.zone else "",
            today=datetime.fromtimestamp(self.clock(), self.zone).date().isoformat()
            if self.zone
            else None,
        )

    def clear_retry(self, e):
        self.retry.pop(e, None)
        self.failures.pop(e, None)
        self.errors.pop(e, None)

    def defer(self, e, message):
        n = self.failures.get(e, 0) + 1
        delay = min(60, 5 * 2 ** min(n - 1, 4))
        self.failures[e] = n
        self.retry[e] = self.monotonic() + delay
        self.errors[e] = f"{message} Nuevo intento en {delay} s."
        self.event(e, "error", self.errors[e])

    def expire(self, e):
        self.retire_countdown(e)
        self.temporary.pop(e, None)
        self.sessions.pop(e, None)
        self.last.pop(e, None)
        self.tickets = {u: t for u, t in self.tickets.items() if t.entity != e}
        self.clear_retry(e)
        if e in self.leases:
            self.lib.lease(e)
            del self.leases[e]

    def known_urls(self, e, state):
        urls = self.urls(e)
        prefix = self.leases.get(e)
        if prefix and state["content"].startswith(prefix):
            urls.add(state["content"])
        return urls

    def hold(self, targets, enabled):
        cfg = self.lib.config
        holds = set(cfg["holds"])
        if enabled:
            holds.update(targets)
        else:
            holds.difference_update(targets)
        if holds != set(cfg["holds"]):
            self.lib.save(holds=sorted(holds))

    def set_automatic(self, enabled):
        if type(enabled) is not bool:
            raise ValueError("Estado no válido.")
        if enabled and not self.zone:
            raise ValueError("No se pudo verificar la zona horaria de Home Assistant.")
        self.lib.save(automatic=enabled)

    def begin_temporary(self, e, now, duration, live_event, image=None):
        previous = self.temporary[e][1] if e in self.temporary else self.sessions.get(e)
        self.temporary[e] = (now + duration, previous)
        self.sessions[e] = Timeline(
            {
                "id": None,
                "shuffle": False,
                "duration": duration,
                "live": live_event,
                "name": f"Fin de año · {live_event['year']}"
                if live_event
                else "Imagen temporal",
                "items": [
                    {
                        "id": image,
                        "duration": duration,
                    }
                ],
            },
            now,
        )
        self.last.pop(e, None)

    def retire_countdown(self, e):
        """Manual overrides and busy receivers must never be automatically reclaimed."""
        plan = self.lib.config["countdown_schedule"]
        if not plan or not plan["started"] or e not in plan["targets"]:
            return
        remaining = [screen for screen in plan["targets"] if screen != e]
        self.lib.save(
            countdown_schedule={**plan, "targets": remaining} if remaining else None
        )

    def scheduled_countdown(self, e):
        plan = self.lib.config["countdown_schedule"]
        if not plan or e not in plan["targets"]:
            return
        wall = self.clock()
        if wall < plan["start"]:
            return
        event = plan["event"]
        if wall >= event["midnight"]:
            self.lib.save(countdown_schedule=None)
            if not plan["started"]:
                for screen in plan["targets"]:
                    self.event(
                        screen, "session", "Inicio omitido al pasar la medianoche"
                    )
            return
        if not plan["started"]:
            self.lib.save(countdown_schedule={**plan, "started": True})
        current = self.sessions.get(e)
        if current and current.playlist.get("live") == event:
            return
        self.clear_retry(e)
        self.blocked.pop(e, None)
        self.begin_temporary(
            e, self.monotonic(), event["midnight"] + CELEBRATION - wall, event
        )
        self.sessions[e].playlist["scheduled"] = True
        self.event(e, "session", "Inicio programado de fin de año")

    async def control(self, d):
        targets = list(dict.fromkeys(d["targets"]))
        cfg = self.lib.config
        screens = cfg["screens"].copy()
        lists = cfg["lists"]
        action = d["command"]
        if not targets or any(e not in screens for e in targets):
            raise ValueError("Selecciona una pantalla configurada.")
        if action == "select":
            pid = d["playlist"]
            if pid not in lists:
                raise ValueError("Playlist desconocida.")
            for e in targets:
                screens[e] = {**screens[e], "playlist": pid}
            self.lib.save(screens=screens)
            for e in targets:
                self.event(e, "command", ACTIONS[action])
            return
        if action == "suspend":
            self.hold(targets, True)
            for e in targets:
                self.event(e, "command", ACTIONS[action])
                if e in self.sessions and self.sessions[e].window:
                    await self.stop(e)
            return
        if action in ("play", "image", "countdown"):
            if not self.base:
                raise ValueError("Configura la IP local de Home Assistant.")
            if any(e not in self.devices for e in targets):
                raise ValueError("Actualiza la lista de dispositivos.")
        live_event = None
        if action == "countdown":
            live_event = self.countdown_event()
            duration = live_event["midnight"] + CELEBRATION - self.clock()
            if duration <= 0:
                raise ValueError("La celebración ya terminó.")
        elif action == "return":
            if any(
                e not in self.sessions or not self.sessions[e].playlist.get("live")
                for e in targets
            ):
                raise ValueError("Selecciona pantallas con una cuenta atrás activa.")
        elif action == "image":
            duration = d["duration"]
            if (
                d["image"] not in self.lib.images
                or type(duration) is not int
                or not 5 <= duration <= 86400
            ):
                raise ValueError(
                    "Elige una imagen existente y entre 5 y 86400 segundos."
                )
        elif action == "play":
            for e in targets:
                pid = d.get("playlist") or screens[e]["playlist"]
                if pid not in lists:
                    raise ValueError("Selecciona una playlist.")
                screens[e] = {**screens[e], "playlist": pid}
            self.lib.save(screens=screens)
        elif action == "auto":
            if not cfg["automatic"] or not self.zone:
                raise ValueError("Activa la programación con una zona horaria válida.")
            self.hold(targets, False)
        elif action != "stop" and (
            action not in ("pause", "resume", "next", "previous", "restart", "sync")
            or any(e not in self.sessions for e in targets)
        ):
            raise ValueError("Inicia la reproducción en las pantallas seleccionadas.")
        if action in ("pause", "resume", "next", "previous", "restart", "sync") and any(
            self.sessions[e].playlist.get("live") for e in targets
        ):
            raise ValueError("Finaliza la cuenta atrás antes de usar este control.")
        if action == "sync":
            if any(e in self.temporary for e in targets):
                raise ValueError("No se pueden sincronizar imágenes temporales.")
            leader = self.sessions[targets[0]]
            if len(targets) < 2 or any(
                self.sessions[e].playlist["id"] != leader.playlist["id"]
                for e in targets
            ):
                raise ValueError(
                    "Selecciona dos o más pantallas con la misma playlist activa."
                )
        if action in ("play", "stop") and cfg["automatic"]:
            self.hold(targets, True)
        now = self.monotonic()
        orders = {}
        for e in targets:
            self.clear_retry(e)
            self.blocked.pop(e, None)
            if action in ("return", "stop", "image", "play", "auto"):
                self.retire_countdown(e)
            if action in ("play", "stop", "auto"):
                self.temporary.pop(e, None)
            if action == "return":
                self.temporary[e] = (now, self.temporary[e][1])
            elif action in ("image", "countdown"):
                self.begin_temporary(
                    e,
                    now,
                    duration,
                    live_event,
                    d.get("image") if action == "image" else None,
                )
            elif action == "play":
                pid = screens[e]["playlist"]
                session = Timeline(lists[pid], now, orders.get(pid, []))
                orders[pid] = session.order
                self.sessions[e] = session
                self.last.pop(e, None)
            elif action == "sync":
                other = copy(leader)
                other.window = self.sessions[e].window
                other.adjusted = True
                self.sessions[e] = other
            elif action not in ("stop", "auto"):
                self.sessions[e].move(action, now)
        for e in targets:
            self.event(e, "command", ACTIONS[action])
        if action == "stop":
            await asyncio.gather(*(self.stop(e) for e in targets))
        else:
            await asyncio.gather(
                *(self.tick(e, follow=action == "auto") for e in targets)
            )

    async def stop(self, e):
        self.sessions.pop(e, None)
        async with self.locks.setdefault(e, asyncio.Lock()):
            await self.finish(e)

    async def finish(self, e):
        """Stop only a session attributable to this screen. Retry a lost connection."""
        if self.sessions.get(e):
            self.event(e, "session", "Fin de presentación")
        self.sessions.pop(e, None)
        if self.urls(e) or e in self.leases:
            state = await self.refresh(e)
            if state["state"] in ("unavailable", "unknown"):
                self.defer(e, "Parada pendiente por desconexión.")
                return
            if owned(state, self.known_urls(e, state)):
                try:
                    await self.player.stop(e)
                    self.checked.pop(e, None)
                except (TimeoutError, ClientError, ValueError):
                    self.defer(e, "No se confirmó la parada.")
                    return
        self.expire(e)

    async def reconcile(self, e, follow=False):
        if e in self.temporary:
            end, previous = self.temporary[e]
            if self.monotonic() < end:
                session = self.sessions.get(e)
                live = session and session.playlist.get("live")
                if not live or self.clock() < live["midnight"] + CELEBRATION:
                    return
            self.event(e, "session", "Fin del contenido temporal")
            self.temporary.pop(e)
            self.clear_retry(e)
            if previous and not previous.window:
                latest = self.lib.config["lists"].get(previous.playlist["id"])
                if latest:
                    self.sessions[e] = (
                        previous
                        if previous.playlist is latest
                        else Timeline(latest, self.monotonic())
                    )
                    return
            follow = True
        window = self.planned(e)
        session = self.sessions.get(e)
        if session and not session.window and not follow:
            return
        if not window:
            if not self.zone and self.lib.config["automatic"] and not follow:
                return
            self.blocked.pop(e, None)
            if session or (
                e in self.leases and self.monotonic() >= self.retry.get(e, 0)
            ):
                await self.finish(e)
            return
        if self.blocked.get(e) == window.key and not follow:
            return
        self.blocked.pop(e, None)
        epoch = self.monotonic() - (self.clock() - window.start)
        playlist = self.lib.config["lists"][window.playlist]
        if (
            not session
            or follow
            or session.window != window
            or session.playlist is not playlist
            or (not session.adjusted and abs(session.epoch - epoch) > 1)
        ):
            self.sessions[e] = Timeline.scheduled(playlist, window, epoch)
            self.event(
                e,
                "session",
                "Inicio de horario · " + self.lib.config["rules"][window.rule]["name"],
            )
            self.clear_retry(e)

    async def tick(self, e, follow=False):
        async with self.locks.setdefault(e, asyncio.Lock()):
            if e not in self.lib.config["screens"]:
                return
            self.scheduled_countdown(e)
            current = self.sessions.get(e)
            if (
                current
                and current.playlist.get("scheduled")
                and e not in self.last
                and self.clock() >= current.playlist["live"]["midnight"]
            ):
                # Do not wake a late receiver for a countdown that it missed.
                self.temporary[e] = (self.monotonic(), self.temporary[e][1])
            await self.reconcile(e, follow)
            now = self.monotonic()
            if now < self.retry.get(e, 0):
                return
            session = self.sessions.get(e)
            if not session:
                if e in self.retry:
                    await self.finish(e)
                elif e in self.devices and now - self.checked.get(e, 0) > 20:
                    await self.refresh(e)
                return
            previous = self.tickets.get(self.last.get(e))

            event = session.playlist.get("live")

            def changed(at):
                if event:
                    return (
                        not previous
                        or not previous.live
                        or not self.live.running
                        or previous.revision != str(self.live.sequence)
                    )
                item = session.current(at)[1]
                return not previous or (
                    previous.image,
                    previous.revision,
                    previous.quality,
                ) != (
                    item,
                    self.lib.images[item]["rev"],
                    self.lib.config["screens"][e]["quality"],
                )

            if (
                not changed(now)
                and now - self.checked.get(e, 0) < 5
                and not self.failures.get(e)
            ):
                return
            if not self.base or e not in self.devices:
                self.defer(e, "Sin dirección local o dispositivo disponible.")
                return
            state = await self.refresh(e)
            if self.sessions.get(e) is not session:
                return
            if e in self.temporary and self.monotonic() >= self.temporary[e][0]:
                return
            if session.window and session.window != self.planned(e):
                return
            now = self.monotonic()
            if state["state"] in ("unavailable", "unknown"):
                self.defer(e, "Sin conexión.")
                self.last.pop(e, None)
                return
            urls = self.known_urls(e, state)
            if busy(state, urls):
                if session.window:
                    self.blocked[e] = session.window.key
                self.event(
                    e, "error", "Otro contenido activo. HassCast cedió la pantalla."
                )
                self.expire(e)
                self.errors[e] = "Otro contenido activo. HassCast cedió la pantalla."
                return
            # Re-read the timeline after the HA round trip, even after a long outage.
            if previous and not owned(state, urls):
                if now < previous.created + 10:
                    return
                if not self.failures.get(e):
                    self.defer(e, "Sesión interrumpida.")
                    return
            elif not changed(now):
                stale = state["content"] != self.last.get(e)
                # A television may pause the countdown on its own.
                local_pause = television(e) and state["state"] == "paused"
                if (
                    event
                    and not local_pause
                    and (not previous.last_fetch or now - previous.last_fetch > 25)
                ):
                    stale = True
                if not stale and (
                    previous.fetched or state["state"] in ("playing", "paused")
                ):
                    self.clear_retry(e)
                    return
                if now < previous.created + 20:
                    return
                if not self.failures.get(e):
                    self.defer(
                        e,
                        "Vídeo sin solicitudes recientes."
                        if event
                        else "Imagen sin confirmar. Revisa la red.",
                    )
                    return
            item = session.current(now)[1]
            if event:
                config = self.lib.config["countdown"]
                try:
                    await self.live.start(
                        config,
                        event,
                        self.background(config),
                    )
                except (ValueError, OSError):
                    self.defer(e, "No se pudo iniciar el vídeo de fin de año.")
                    return
                now = self.monotonic()
                if self.sessions.get(e) is not session or now >= self.temporary[e][0]:
                    return
                if (
                    session.playlist.get("scheduled")
                    and e not in self.last
                    and self.clock() >= event["midnight"]
                ):
                    return
                revision = str(self.live.sequence)
                quality = "live"
            else:
                revision = self.lib.images[item]["rev"]
                quality = self.lib.config["screens"][e]["quality"]
            if (session.window or e in self.temporary) and (
                e not in self.leases
                or not self.leases[e].startswith(self.base + "/cast/")
            ):
                prefix = f"{self.base}/cast/{secrets.token_urlsafe(18)}-"
                self.lib.lease(e, prefix)
                self.leases[e] = prefix
            if not session.window and e not in self.temporary and e in self.leases:
                self.lib.lease(e)
                del self.leases[e]
            prefix = self.leases.get(e, f"{self.base}/cast/")
            suffix = "/index.m3u8" if event else ".jpg"
            url = f"{prefix}{secrets.token_urlsafe(24)}{suffix}"
            ticket = self.tickets[url] = Ticket(
                e, item, revision, quality, now, live=bool(event)
            )
            ticket.event = self.event(
                e,
                "playback",
                f"Emisión de fin de año · {self.live.profile[1]}p · {self.live.profile[2]} fps"
                if event
                else "Envío de imagen",
                item,
            )
            try:
                await self.player.show(e, url)
                self.last[e] = url
                # Check delivery soon enough to observe short slides.
                self.checked[e] = self.monotonic() - 3
                if e in self.failures:
                    self.event(e, "recovery", "Envío recuperado", item)
                self.clear_retry(e)
            except (ClientError, TimeoutError, ValueError):
                self.defer(
                    e,
                    "El televisor no recibió el envío."
                    if television(e)
                    else "Home Assistant no confirmó el envío.",
                )

    async def run(self):
        tasks = {}
        try:
            while True:
                now = self.monotonic()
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
                            self.defer(e, "Error de reproducción.")
                for e in self.lib.config["screens"]:
                    if e not in tasks:
                        tasks[e] = asyncio.create_task(self.tick(e))
                if (
                    self.live.task
                    and not self.current_event()
                    and not self.live.lock.locked()
                ):
                    async with self.live.lock:
                        await self.live.close()
                await asyncio.sleep(0.25)
        finally:
            for task in tasks.values():
                task.cancel()
            await asyncio.gather(*tasks.values(), return_exceptions=True)
            await self.live.close()
