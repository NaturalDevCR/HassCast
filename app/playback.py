"""One monotonic timeline per screen. Group commands use the same start and order."""

import asyncio
import logging
import math
import random
import secrets
import time
from copy import copy
from dataclasses import dataclass, field
from datetime import datetime
from itertools import count
from zoneinfo import ZoneInfo

from aiohttp import ClientError
from countdown import CELEBRATION, Live, target
from house import Player, television
from library import TRANSITION
from monitor import ACTIONS, synchronization
from schedule import Window, resolve

# A television holds the last frame meanwhile, so a late start never cuts the end.
MARGIN = 0.5
# Seconds that a television may retry sent content before returning to its own.
PATIENCE = 30
TURNS = count()


@dataclass
class Timeline:
    playlist: dict
    epoch: float
    order: list = field(default_factory=list)
    paused: float | None = None
    window: Window | None = None
    adjusted: bool = False
    # Real length of every video, by its identifier.
    clips: dict = field(default_factory=dict)
    # Whether this presentation suspended the schedule of its screen.
    held: bool = False
    # Changes when a video must start again at another point.
    turn: int = field(default_factory=lambda: next(TURNS))

    @classmethod
    def scheduled(cls, playlist, window, epoch, clips=None):
        order = list(range(len(playlist["items"])))
        if playlist["shuffle"]:
            random.Random(f"{window.playlist}/{window.start}").shuffle(order)
        return cls(playlist, epoch, order, window=window, clips=clips or {})

    def __post_init__(self):
        if not self.order:
            self.order = list(range(len(self.playlist["items"])))
            if self.playlist["shuffle"]:
                random.shuffle(self.order)
        self.repeat = self.playlist.get("repeat", True)
        self.lengths = [self.length(pos) for pos in range(len(self.order))]

    def item(self, pos):
        return self.playlist["items"][self.order[pos]]

    def loops(self, pos):
        """Whether the television repeats this video without new orders."""
        return bool(self.item(pos)["duration"]) or (
            self.repeat and len(self.order) == 1
        )

    def length(self, pos):
        item = self.item(pos)
        if item["duration"] or item["id"] not in self.clips:
            return item["duration"] or self.playlist["duration"]
        return self.clips[item["id"]] + (
            0 if self.loops(pos) else self.entrance + MARGIN
        )

    @property
    def entrance(self):
        """A video starts when its transition ends."""
        transition = self.playlist.get("transition", TRANSITION)
        return 0 if transition["type"] == "cut" else transition["duration"] / 1000

    def elapsed(self, now):
        return (self.paused if self.paused is not None else now) - self.epoch

    def shown(self, now):
        """Seconds since the current element appeared. A lone video never leaves."""
        if self.repeat and len(self.order) == 1:
            return self.elapsed(now)
        pos, _, left = self.current(now)
        return self.lengths[pos] - left

    def finished(self, now):
        return not self.repeat and self.elapsed(now) >= sum(self.lengths)

    def current(self, now):
        t = self.elapsed(now)
        total = sum(self.lengths)
        t = t % total if self.repeat else max(0, t)
        for pos, length in enumerate(self.lengths):
            if t < length:
                return pos, self.item(pos)["id"], length - t
            t -= length
        # The last element stays after a single pass.
        return pos, self.item(pos)["id"], 0

    def upcoming(self, now):
        """The next position, or None when the same element stays on screen."""
        pos = self.current(now)[0] + 1
        if len(self.order) == 1 or (pos == len(self.order) and not self.repeat):
            return None
        return pos % len(self.order)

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
            pos = pos + delta if delta else 0
            if self.repeat:
                pos %= len(self.order)
            self.turn = next(TURNS)
            # After the last element, a single pass ends.
            pos = max(0, pos)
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
    slot: tuple | None = None
    problem: bool = False
    # When the television began to have trouble with a video.
    trouble: float | None = None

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
        # The reason already in the history, for each screen that fails.
        self.reasons = {}
        for e in lib.leases():
            if not television(e):
                lib.lease(e)
        self.leases = lib.leases()
        self._cache_key = None
        self._cached_rules = None
        self._windows = {}
        self.clock = time.time
        self.monotonic = time.monotonic
        self.devices = {}
        self.sessions = {}
        self.temporary = {}
        # Screens that wait for content that is being prepared.
        self.preparing = {}
        self.tickets = {}
        self.last = {}
        self.errors = {}
        self.checked = {}
        self.locks = {}
        self.observed = {}
        self.history = lib.history
        self.live = Live()

    def clips(self, playlist):
        found = {}
        for x in playlist["items"]:
            video = self.lib.asset(x["id"]).get("video")
            if video and video.get("duration"):
                found[x["id"]] = video["duration"]
        return found

    def timeline(self, playlist, now, *args, **options):
        return Timeline(playlist, now, *args, clips=self.clips(playlist), **options)

    def edited(self, pid):
        """Restart the manual presentations of a changed playlist together."""
        start = self.monotonic()
        order = []
        for e, t in list(self.sessions.items()):
            if t.playlist["id"] == pid and not t.window:
                self.sessions[e] = self.timeline(
                    self.lib.config["lists"][pid],
                    start,
                    order,
                    start if t.paused is not None else None,
                    held=t.held,
                )
                order = self.sessions[e].order

    def renew(self, i):
        """A replaced video may have another length."""
        lists = self.lib.config["lists"]
        changed = {
            pid: dict(p)
            for pid, p in lists.items()
            if any(x["id"] == i for x in p["items"])
        }
        if changed:
            self.lib.save(lists={**lists, **changed})
            for pid in changed:
                self.edited(pid)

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
        ids = await self.player.discover()
        self.devices = {
            e: self.devices.get(e, dict(name=e, state="unknown")) for e in ids
        }
        await asyncio.gather(*(self.refresh(e) for e in ids))
        try:
            # Without an address for a moment, the last one is still the best guess.
            self.ip = await self.player.local_ip() or self.ip
        except (ClientError, TimeoutError, ValueError, KeyError, TypeError):
            return

    def event(self, e, kind, detail, item=None):
        screen = self.lib.config["screens"].get(e)
        if not screen:
            return None
        t = self.sessions.get(e)
        playlist = t.playlist.get("name", "") if t else ""
        image = self.lib.asset(item).get("name", "")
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
                content="",
            )
        prior = self.devices.get(e, {}).get("state")
        offline = ("unavailable", "unknown")
        self.observed[e] = self.clock()
        if s["state"] in offline and prior not in offline:
            self.event(e, "error", "TV offline")
        elif prior in offline and s["state"] not in offline:
            self.event(e, "recovery", "TV available")
        ticket = self.tickets.get(s["content"])
        if (
            ticket
            and ticket.entity == e
            and not ticket.confirmed
            and s["state"] in ("playing", "paused")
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
                        and ticket.revision == self.lib.asset(item).get("rev")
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
                preparing=e in self.preparing,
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
            # Never the address it came from, which could contain keys.
            sent={
                i: dict(name=r["name"], rev=r["rev"], picture=bool(r.get("files")))
                for i, r in self.lib.sent.items()
            },
            televisions={e: t["model"] for e, t in self.lib.televisions.items()},
            status=status,
            base=self.base,
            devices={
                e: dict(
                    name=d["name"],
                    state=d["state"],
                    video=d.get("video", True),
                    app=d.get("app"),
                )
                for e, d in self.devices.items()
            },
            timezone=self.zone.key if self.zone else "",
            today=datetime.fromtimestamp(self.clock(), self.zone).date().isoformat()
            if self.zone
            else None,
        )

    def clear_retry(self, e):
        self.retry.pop(e, None)
        self.failures.pop(e, None)
        self.errors.pop(e, None)
        self.reasons.pop(e, None)

    def defer(self, e, message):
        n = self.failures.get(e, 0) + 1
        delay = min(60, 5 * 2 ** min(n - 1, 4))
        self.failures[e] = n
        self.retry[e] = self.monotonic() + delay
        self.errors[e] = f"{message} Next attempt in {delay} s."
        # A television that is off all night must not fill the history.
        if self.reasons.get(e) != message:
            self.reasons[e] = message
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
            raise ValueError("Invalid state.")
        if enabled and not self.zone:
            raise ValueError("The time zone of Home Assistant could not be verified.")
        self.lib.save(automatic=enabled)

    def assets(self):
        """Identifiers of everything that the screens show or will show again."""
        previous = [t[1] for t in self.temporary.values() if t[1]]
        return {
            x["id"]
            for s in [*self.sessions.values(), *previous]
            for x in s.playlist["items"]
        }

    def reachable(self, targets):
        """Screens that can start something new."""
        targets = list(dict.fromkeys(targets))
        if not targets or any(
            e not in self.lib.config["screens"] or not television(e) for e in targets
        ):
            raise ValueError("Select a configured screen.")
        if not self.base:
            raise ValueError("Set the local IP address of Home Assistant.")
        if any(e not in self.devices for e in targets):
            raise ValueError("Refresh the list of devices.")
        return targets

    async def present(self, targets, i, loop, duration, sound, transition):
        """Show something at once on every screen. Then each returns to its own."""
        now = self.monotonic()
        asset = self.lib.asset(i)
        clip = asset.get("video")
        if not clip and "stream" not in asset:
            duration = duration or 60
        playlist = dict(
            id=None,
            name="Sent content",
            sent=True,
            live=None,
            shuffle=False,
            repeat=loop,
            duration=duration or math.inf,
            transition=transition,
            items=[dict(id=i, duration=None, sound=sound)],
        )
        for e in targets:
            self.clear_retry(e)
            self.retire_countdown(e)
            session = self.timeline(playlist, now)
            end = duration or math.inf
            if clip and not loop:
                end = min(end, session.lengths[0])
            self.begin_temporary(e, now, end, session)
            self.event(e, "command", ACTIONS["media"], i)
        await asyncio.gather(*(self.tick(e) for e in targets))

    def begin_temporary(self, e, now, duration, session):
        previous = self.temporary[e][1] if e in self.temporary else self.sessions.get(e)
        self.temporary[e] = (now + duration, previous)
        self.sessions[e] = session
        self.last.pop(e, None)

    def moment(self, now, duration, live_event, image=None):
        return self.timeline(
            {
                "id": None,
                "shuffle": False,
                "duration": duration,
                "live": live_event,
                "name": f"New Year · {live_event['year']}"
                if live_event
                else "Temporary content",
                "items": [
                    {
                        "id": image,
                        "duration": duration,
                    }
                ],
            },
            now,
        )

    def retire_countdown(self, e):
        """Manual overrides must never be automatically reclaimed."""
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
                    self.event(screen, "session", "Start skipped after midnight")
            return
        if not plan["started"]:
            self.lib.save(countdown_schedule={**plan, "started": True})
        current = self.sessions.get(e)
        if current and current.playlist.get("live") == event:
            return
        self.clear_retry(e)
        now = self.monotonic()
        duration = event["midnight"] + CELEBRATION - wall
        self.begin_temporary(e, now, duration, self.moment(now, duration, event))
        self.sessions[e].playlist["scheduled"] = True
        self.event(e, "session", "Scheduled New Year start")

    async def control(self, d):
        targets = list(dict.fromkeys(d["targets"]))
        cfg = self.lib.config
        screens = cfg["screens"].copy()
        lists = cfg["lists"]
        action = d["command"]
        if action in ("play", "stop", "image", "countdown", "auto", "return"):
            # The latest order wins over content that is still being prepared.
            for e in targets:
                self.preparing.pop(e, None)
        if not targets or any(e not in screens for e in targets):
            raise ValueError("Select a configured screen.")
        if any(not television(e) for e in targets):
            raise ValueError(
                "That screen used Google Cast. Install HassCast on the TV and "
                "add it as Google TV."
            )
        if action == "select":
            pid = d["playlist"]
            if pid not in lists:
                raise ValueError("Unknown playlist.")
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
                raise ValueError("Set the local IP address of Home Assistant.")
            if any(e not in self.devices for e in targets):
                raise ValueError("Refresh the list of devices.")
        live_event = None
        if action == "countdown":
            live_event = self.countdown_event()
            duration = live_event["midnight"] + CELEBRATION - self.clock()
            if duration <= 0:
                raise ValueError("The celebration is over.")
        elif action == "return":
            if any(
                e not in self.sessions or not self.sessions[e].playlist.get("live")
                for e in targets
            ):
                raise ValueError("Select screens with an active countdown.")
        elif action == "image":
            duration = d["duration"]
            if (
                d["image"] not in self.lib.images
                or not self.lib.images[d["image"]].get("video", {"ready": True})[
                    "ready"
                ]
                or type(duration) is not int
                or not 5 <= duration <= 86400
            ):
                raise ValueError("Choose an available item and 5 to 86400 seconds.")
        elif action == "play":
            for e in targets:
                pid = d.get("playlist") or screens[e]["playlist"]
                if pid not in lists:
                    raise ValueError("Select a playlist.")
                screens[e] = {**screens[e], "playlist": pid}
            self.lib.save(screens=screens)
        elif action == "auto":
            if not cfg["automatic"] or not self.zone:
                raise ValueError("Turn scheduling on with a valid time zone.")
            self.hold(targets, False)
        elif action != "stop" and (
            action not in ("pause", "resume", "next", "previous", "restart", "sync")
            or any(e not in self.sessions for e in targets)
        ):
            raise ValueError("Start playback on the selected screens.")
        if action in ("pause", "resume", "next", "previous", "restart", "sync") and any(
            self.sessions[e].playlist.get("live") for e in targets
        ):
            raise ValueError("End the countdown before using this control.")
        if action == "sync":
            if any(e in self.temporary for e in targets):
                raise ValueError("Temporary content cannot be synchronized.")
            leader = self.sessions[targets[0]]
            if len(targets) < 2 or any(
                self.sessions[e].playlist["id"] != leader.playlist["id"]
                for e in targets
            ):
                raise ValueError(
                    "Select two or more screens with the same active playlist."
                )
        # A single pass gives back only the schedule that it suspended itself.
        held = {
            e
            for e in targets
            if action == "play"
            and cfg["automatic"]
            and (
                e not in cfg["holds"] or (e in self.sessions and self.sessions[e].held)
            )
        }
        if action in ("play", "stop") and cfg["automatic"]:
            self.hold(targets, True)
        now = self.monotonic()
        orders = {}
        for e in targets:
            self.clear_retry(e)
            if action in ("return", "stop", "image", "play", "auto"):
                self.retire_countdown(e)
            if action in ("play", "stop", "auto"):
                self.temporary.pop(e, None)
            if action == "return":
                self.temporary[e] = (now, self.temporary[e][1])
            elif action in ("image", "countdown"):
                image = d.get("image") if action == "image" else None
                session = self.moment(now, duration, live_event, image)
                self.begin_temporary(e, now, duration, session)
            elif action == "play":
                pid = screens[e]["playlist"]
                session = self.timeline(
                    lists[pid], now, orders.get(pid, []), held=e in held
                )
                orders[pid] = session.order
                self.sessions[e] = session
                self.last.pop(e, None)
            elif action == "sync":
                other = copy(leader)
                other.window = self.sessions[e].window
                other.adjusted = True
                other.held = self.sessions[e].held
                other.turn = next(TURNS)
                self.sessions[e] = other
            elif action not in ("stop", "auto"):
                session = self.sessions[e]
                if e in self.temporary and action != "pause":
                    end, previous = self.temporary[e]
                    if action == "next":
                        end = now
                    elif action != "resume":
                        end += session.elapsed(now)
                    elif session.paused is not None:
                        end += now - session.paused
                    self.temporary[e] = (end, previous)
                session.move(action, now)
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
            self.event(e, "session", "End of presentation")
        self.sessions.pop(e, None)
        if self.urls(e) or e in self.leases:
            state = await self.refresh(e)
            if state["state"] in ("unavailable", "unknown"):
                self.defer(e, "Stop pending because the TV is offline.")
                return
            if state["content"] in self.known_urls(e, state):
                try:
                    await self.player.stop(e)
                    self.checked.pop(e, None)
                except (TimeoutError, ClientError, ValueError):
                    self.defer(e, "The stop was not confirmed.")
                    return
        self.expire(e)

    async def reconcile(self, e, follow=False):
        if e in self.temporary:
            end, previous = self.temporary[e]
            session = self.sessions.get(e)
            ticket = self.tickets.get(self.last.get(e))
            if (
                session
                and session.playlist.get("sent")
                and ticket
                and ticket.trouble
                and self.monotonic() - ticket.trouble > PATIENCE
            ):
                self.event(e, "error", "The sent content stopped responding.")
                end = 0
            elif session and session.paused is not None and end > session.paused:
                return
            if self.monotonic() < end:
                live = session and session.playlist.get("live")
                if not live or self.clock() < live["midnight"] + CELEBRATION:
                    return
            self.event(e, "session", "End of temporary content")
            self.temporary.pop(e)
            self.clear_retry(e)
            if previous and not previous.window:
                latest = self.lib.config["lists"].get(previous.playlist["id"])
                if latest:
                    self.sessions[e] = (
                        previous
                        if previous.playlist is latest
                        else self.timeline(latest, self.monotonic(), held=previous.held)
                    )
                    return
            follow = True
        session = self.sessions.get(e)
        if (
            session
            and not session.window
            and e not in self.temporary
            and session.finished(self.monotonic())
        ):
            if session.held:
                self.hold([e], False)
            follow = True
        window = self.planned(e)
        if session and not session.window and not follow:
            return
        if not window:
            if not self.zone and self.lib.config["automatic"] and not follow:
                return
            if session or (
                e in self.leases and self.monotonic() >= self.retry.get(e, 0)
            ):
                await self.finish(e)
            return
        epoch = self.monotonic() - (self.clock() - window.start)
        playlist = self.lib.config["lists"][window.playlist]
        if (
            not session
            or follow
            or session.window != window
            or session.playlist is not playlist
            or (not session.adjusted and abs(session.epoch - epoch) > 1)
        ):
            self.sessions[e] = Timeline.scheduled(
                playlist, window, epoch, self.clips(playlist)
            )
            self.event(
                e,
                "session",
                "Schedule started · " + self.lib.config["rules"][window.rule]["name"],
            )
            self.clear_retry(e)

    async def tick(self, e, follow=False):
        async with self.locks.setdefault(e, asyncio.Lock()):
            if e not in self.lib.config["screens"] or not television(e):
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

            def slot(pos):
                # The same video twice in a row must play twice.
                clip = session.item(pos)["id"] in session.clips
                return (session.turn, pos) if clip else None

            def changed(at):
                if event:
                    return (
                        not previous
                        or not previous.live
                        or not self.live.running
                        or previous.revision != str(self.live.sequence)
                    )
                pos, item, _ = session.current(at)
                return not previous or (
                    previous.image,
                    previous.revision,
                    previous.quality,
                    previous.slot,
                ) != (
                    item,
                    self.lib.asset(item)["rev"],
                    self.lib.config["screens"][e]["quality"],
                    slot(pos),
                )

            if (
                not changed(now)
                and now - self.checked.get(e, 0) < 5
                and not self.failures.get(e)
            ):
                return
            if not self.base or e not in self.devices:
                self.defer(e, "No local address or device available.")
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
                self.defer(e, "No connection.")
                self.last.pop(e, None)
                return
            # Re-read the timeline after the round trip, even after a long outage.
            if previous and state["content"] not in self.known_urls(e, state):
                if now < previous.created + 10:
                    return
                if not self.failures.get(e):
                    self.defer(e, "Session interrupted.")
                    return
            elif not changed(now):
                stale = state["content"] != self.last.get(e)
                # A television may pause the countdown on its own.
                local_pause = state["state"] == "paused"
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
                        "No recent requests for the video."
                        if event
                        else "Content not confirmed. Check the network.",
                    )
                    return
            pos, item, _ = session.current(now)
            if event:
                config = self.lib.config["countdown"]
                try:
                    await self.live.start(
                        config,
                        event,
                        self.background(config),
                    )
                except (ValueError, OSError):
                    self.defer(e, "The New Year video could not start.")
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
                revision = self.lib.asset(item)["rev"]
                quality = self.lib.config["screens"][e]["quality"]
            if (session.window or e in self.temporary) and (
                e not in self.leases
                or not self.leases[e].startswith(self.base + "/show/")
            ):
                prefix = f"{self.base}/show/{secrets.token_urlsafe(18)}-"
                self.lib.lease(e, prefix)
                self.leases[e] = prefix
            if not session.window and e not in self.temporary and e in self.leases:
                self.lib.lease(e)
                del self.leases[e]
            prefix = self.leases.get(e, f"{self.base}/show/")
            suffix = "/index.m3u8" if event else ".jpg"
            url = f"{prefix}{secrets.token_urlsafe(24)}{suffix}"
            ticket = self.tickets[url] = Ticket(
                e,
                item,
                revision,
                quality,
                now,
                live=bool(event),
                slot=None if event else slot(pos),
            )
            ticket.event = self.event(
                e,
                "playback",
                f"New Year stream · {self.live.profile[1]}p · {self.live.profile[2]} fps"
                if event
                else "Video sent"
                if ticket.slot
                else "Image sent",
                item,
            )
            try:
                await self.player.show(e, url)
                self.last[e] = url
                # Check delivery soon enough to observe short slides.
                self.checked[e] = self.monotonic() - 3
                if e in self.failures:
                    self.event(e, "recovery", "Delivery recovered", item)
                self.clear_retry(e)
            except (ClientError, TimeoutError, ValueError):
                self.defer(e, "The TV did not receive the content.")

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
                                "Error while updating a screen"
                            )
                            self.defer(e, "Playback error.")
                for e in filter(television, self.lib.config["screens"]):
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
