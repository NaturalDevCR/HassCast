"""Google TV screens. Each television pairs once, then obeys one WebSocket."""

import asyncio
import contextlib
import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from aiohttp import web
from cast import television
from library import TRANSITION, uid

API = {"min": 1, "max": 1}
COMMANDS = {"play", "pause", "resume", "next", "previous", "stop", "auto"}
STATES = {"idle", "playing", "paused", "error"}
PAIRING = 300
PENDING = 5
MISTAKES = 10
LEFTOVER = 3


@dataclass
class Request:
    code: str
    model: str
    expires: float
    screen: str | None = None


@dataclass
class Link:
    ws: web.WebSocketResponse
    since: float
    state: str = "idle"
    content: str = ""
    token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    status: dict | None = None

    def report(self, data):
        state, content = data["state"], data["content"]
        if state not in STATES or not isinstance(content, str) or len(content) > 500:
            raise ValueError("Estado no válido.")
        self.state, self.content = state, content

    async def send(self, **message):
        try:
            async with asyncio.timeout(5):
                await self.ws.send_json(message)
        except (ConnectionError, RuntimeError) as exc:
            raise ValueError("Televisor sin conexión.") from exc


class Router:
    """A Player that sends each screen to its own kind of receiver."""

    def __init__(self, cast, tv):
        self.cast = cast
        self.tv = tv

    def pick(self, entity):
        return self.tv if television(entity) else self.cast

    async def api(self, *args):
        return await self.cast.api(*args)

    async def timezone(self):
        return await self.cast.timezone()

    async def local_ip(self):
        return await self.cast.local_ip()

    async def discover(self):
        return [*await self.cast.discover(), *self.tv.lib.televisions]

    async def state(self, entity):
        return await self.pick(entity).state(entity)

    async def show(self, entity, url):
        await self.pick(entity).show(entity, url)

    async def stop(self, entity):
        await self.pick(entity).stop(entity)


class TvHub:
    def __init__(self, lib):
        self.lib = lib
        self.engine = None
        self.mutex = None
        self.monotonic = time.monotonic
        self.links = {}
        self.requests = {}
        self.mistakes = []
        self.tasks = set()

    # Pairing

    def prune(self):
        now = self.monotonic()
        self.requests = {i: r for i, r in self.requests.items() if r.expires > now}
        self.mistakes = [t for t in self.mistakes if t > now - 60]

    def request(self, model):
        self.prune()
        if sum(not r.screen for r in self.requests.values()) >= PENDING:
            return None
        used = {r.code for r in self.requests.values()}
        while (code := f"{secrets.randbelow(10**6):06d}") in used:
            pass
        i = secrets.token_urlsafe(32)
        self.requests[i] = Request(code, model.strip()[:60], self.monotonic() + PAIRING)
        return {"id": i, "code": code, "expires_in": PAIRING}

    def approve(self, code):
        self.prune()
        if len(self.mistakes) >= MISTAKES:
            raise ValueError("Demasiados códigos incorrectos. Espera un minuto.")
        for r in self.requests.values():
            if r.code == code and not r.screen:
                r.screen = "tv:" + uid()
                self.lib.pair(r.screen, secrets.token_urlsafe(32), r.model)
                return r.screen
        self.mistakes.append(self.monotonic())
        raise ValueError("Código incorrecto o caducado. Revisa el televisor.")

    async def revoke(self, screen):
        self.lib.unpair(screen)
        self.requests = {i: r for i, r in self.requests.items() if r.screen != screen}
        self.engine.devices.pop(screen, None)
        link = self.links.pop(screen, None)
        if link:
            with contextlib.suppress(ValueError, TimeoutError):
                await link.send(type="revoked")
            self.close(link)

    def background(self, work):
        task = asyncio.create_task(work)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    def close(self, link):
        # A television that lost power never answers. Do not wait for it.
        self.background(link.ws.close())

    # Player

    def known(self, screen, content):
        return content in self.engine.known_urls(screen, {"content": content})

    async def state(self, screen):
        link = self.links.get(screen)
        row = dict(
            name=self.lib.config["screens"].get(screen, {}).get("name", "Google TV"),
            state="unavailable",
            app=None,
            content="",
        )
        if link:
            # Only HassCast draws in this app, so unknown content is a leftover.
            shown = link.state != "error" and self.known(screen, link.content)
            row.update(
                state=link.state if shown else "idle",
                content=link.content if shown else "",
            )
        return row

    def link(self, screen):
        if screen not in self.links:
            raise ValueError("Televisor sin conexión.")
        return self.links[screen]

    def picture(self, screen, image):
        if not image:
            return None
        rev = self.lib.images[image]["rev"]
        quality = self.lib.config["screens"][screen]["quality"]
        return dict(id=image, revision=rev, path=f"/tv/image/{image}/{quality}?v={rev}")

    async def show(self, screen, url):
        link = self.link(screen)
        ticket = self.engine.tickets[url]
        if ticket.live:
            await link.send(type="countdown", content=url, path=urlsplit(url).path)
            return
        session = self.engine.sessions.get(screen)
        upcoming = session.upcoming(self.engine.monotonic()) if session else None
        await link.send(
            type="show",
            content=url,
            image=self.picture(screen, ticket.image),
            next=self.picture(screen, upcoming),
            transition=session.playlist.get("transition", TRANSITION)
            if session
            else TRANSITION,
        )

    async def stop(self, screen):
        link = self.link(screen)
        await link.send(type="stop")
        link.state, link.content = "idle", ""

    # Connections

    def status(self, screen):
        cfg = self.lib.config
        row = cfg["screens"][screen]
        session = self.engine.sessions.get(screen)
        # Two separate permissions, set for each television in the panel.
        control, choose = row.get("control", True), row.get("choose", True)
        current = session.playlist["id"] if session else None
        mode = "stopped"
        if session:
            mode = "playing" if session.paused is None else "paused"
        return dict(
            type="status",
            name=row["name"],
            mode=mode,
            playlist=current,
            playlists=[
                dict(id=i, name=p["name"])
                for i, p in cfg["lists"].items()
                if choose or i == current
            ],
            control=control,
            choose=choose,
            assigned=row["playlist"] in cfg["lists"],
            automatic=cfg["automatic"],
            held=screen in cfg["holds"],
            temporary=screen in self.engine.temporary,
            countdown=bool(session and session.playlist.get("live")),
        )

    async def push(self, screen, link):
        if screen in self.lib.config["screens"]:
            status = self.status(screen)
            if status != link.status:
                link.status = status
                await link.send(**status)

    async def watch(self, screen, link):
        """Report changes and clear a picture that no session owns any more."""
        with contextlib.suppress(ValueError, TimeoutError):
            while self.links.get(screen) is link:
                await self.push(screen, link)
                if (
                    link.content
                    and screen not in self.engine.sessions
                    and self.monotonic() > link.since + LEFTOVER
                    and not self.known(screen, link.content)
                ):
                    await self.stop(screen)
                await asyncio.sleep(0.5)

    async def reported(self, screen, link):
        ticket = self.engine.tickets.get(link.content)
        if (
            ticket
            and ticket.entity == screen
            and not ticket.live
            and link.state in ("playing", "paused")
        ):
            # It may come from the television's own cache.
            self.engine.fetched(ticket)
        await self.engine.refresh(screen)

    async def command(self, screen, link, data):
        try:
            action = data.get("command")
            choosing = action == "play" and data.get("playlist")
            permission = "choose" if choosing else "control"
            if not self.lib.config["screens"][screen].get(permission, True):
                await link.send(
                    type="error",
                    code="disabled",
                    message="Esta acción está desactivada para este televisor.",
                )
                return
            if not isinstance(action, str) or action not in COMMANDS:
                raise ValueError("Acción no válida.")
            # The identity comes from the connection, never from the message.
            order = {"command": action, "targets": [screen]}
            if choosing:
                order["playlist"] = data["playlist"]
            async with self.mutex:
                await self.engine.control(order)
            await self.push(screen, link)
        except (KeyError, TypeError, ValueError) as exc:
            await link.send(
                type="error",
                code="rejected",
                message=str(exc) if type(exc) is ValueError else "Solicitud no válida.",
            )

    def authenticate(self, data, nonce):
        """Return an error code, or None for a valid television."""
        if data.get("type") != "auth" or type(data.get("api")) is not int:
            return "auth"
        if not API["min"] <= data["api"] <= API["max"]:
            return "version"
        row = self.lib.televisions.get(data["screen"])
        if not row or data["screen"] not in self.lib.config["screens"]:
            return "auth"
        proof = hmac.new(
            row["secret"].encode(),
            f"{nonce}:{data['screen']}".encode(),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(proof.encode(), str(data["proof"]).encode()):
            return "auth"
        return None

    async def socket(self, request):
        ws = web.WebSocketResponse(
            heartbeat=10, timeout=2, max_msg_size=4096, compress=False
        )
        await ws.prepare(request)
        nonce = secrets.token_urlsafe(32)
        link = Link(ws, self.monotonic())
        try:
            await link.send(type="challenge", nonce=nonce, api=API)
            try:
                data = await ws.receive_json(timeout=10)
                failure = self.authenticate(data, nonce)
                if not failure:
                    link.report(data)
            except (TimeoutError, TypeError, KeyError, AttributeError, ValueError):
                failure = "auth"
            if failure:
                await link.send(
                    type="error",
                    code=failure,
                    message="Actualiza HassCast para conectar este televisor."
                    if failure == "version"
                    else "Vuelve a emparejar este televisor.",
                )
                return ws
            await self.serve(data["screen"], link)
        except (TimeoutError, ValueError):
            pass
        finally:
            await ws.close()
        return ws

    async def serve(self, screen, link):
        old = self.links.get(screen)
        self.links[screen] = link
        if old:
            self.close(old)
        self.requests = {i: r for i, r in self.requests.items() if r.screen != screen}
        watcher = None
        try:
            await link.send(
                type="welcome",
                session=link.token,
                name=self.lib.config["screens"][screen]["name"],
                time=time.time(),
            )
            await self.reported(screen, link)
            self.engine.wake(screen)
            watcher = asyncio.create_task(self.watch(screen, link))
            async for message in link.ws:
                if self.links.get(screen) is not link:
                    break
                data = message.json()
                if data["type"] == "state":
                    link.report(data)
                    await self.reported(screen, link)
                elif data["type"] == "command":
                    await self.command(screen, link, data)
        except (TypeError, KeyError, AttributeError):
            pass  # A malformed message ends the connection.
        finally:
            # aiohttp may cancel this handler at any await. Forget the link first.
            if watcher:
                watcher.cancel()
            if self.links.get(screen) is link:
                del self.links[screen]
                self.background(self.engine.refresh(screen))

    # HTTP

    async def hello(self, request):
        return web.json_response({"app": "hasscast", "api": API})

    async def ask(self, request):
        try:
            model = (await request.json())["model"].strip()
        except (TypeError, KeyError, AttributeError, ValueError):
            raise web.HTTPBadRequest() from None
        row = self.request(model)
        if not row:
            raise web.HTTPTooManyRequests()
        return web.json_response(row, headers={"Cache-Control": "no-store"})

    async def poll(self, request):
        self.prune()
        row = self.requests.get(request.match_info["id"])
        if not row:
            raise web.HTTPNotFound()
        data = {"status": "pending"}
        if row.screen:
            data = {
                "status": "approved",
                "screen": row.screen,
                "secret": self.lib.televisions[row.screen]["secret"],
            }
        return web.json_response(data, headers={"Cache-Control": "no-store"})

    async def image(self, request):
        token = request.headers.get("X-HassCast-Session", "").encode()
        screen = next(
            (
                e
                for e, link in self.links.items()
                if hmac.compare_digest(link.token.encode(), token)
            ),
            None,
        )
        session = self.engine.sessions.get(screen)
        i, quality = request.match_info["id"], request.match_info["quality"]
        if (
            not session
            or session.playlist.get("live")
            or all(item["id"] != i for item in session.playlist["items"])
            or self.lib.images.get(i, {}).get("rev") != request.query.get("v")
        ):
            raise web.HTTPNotFound()
        return web.Response(
            body=self.lib.file(i, quality),
            content_type="image/jpeg",
            headers={
                "Cache-Control": "private, max-age=86400",
                "X-Content-Type-Options": "nosniff",
            },
        )

    async def shutdown(self, app):
        # Forget the links first. Their handlers must not touch a closing database.
        links, self.links = list(self.links.values()), {}
        await asyncio.gather(
            *(link.ws.close() for link in links), return_exceptions=True
        )
        await asyncio.gather(*self.tasks, return_exceptions=True)

    def attach(self, engine, mutex):
        """Join the engine and return this hub for the LAN server."""
        self.engine = engine
        self.mutex = mutex
        return self

    def routes(self):
        return [
            web.get("/tv/hello", self.hello),
            web.post("/tv/pair", self.ask),
            web.get("/tv/pair/{id}", self.poll),
            web.get("/tv/ws", self.socket),
            web.get("/tv/image/{id}/{quality:hd|uhd}", self.image),
        ]
