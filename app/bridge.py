"""Small authenticated API on Supervisor's internal network, separate from Ingress."""

import asyncio
import logging
import secrets

from aiohttp import ClientError, web
from house import television
from tv import percent
from words import translate

PORT = 8100
ACTIONS = {
    "countdown",
    "return",
    "play",
    "stop",
    "pause",
    "resume",
    "previous",
    "next",
    "restart",
    "auto",
    "sync",
    "image",
    "select",
    "suspend",
}


async def announce(player, key):
    """Send a fresh app-only key after each launch, never the Supervisor token."""
    while True:
        try:
            info = await player.api("addons/self/info")
            host = info["data"]["hostname"]
            await player.api(
                "discovery",
                {"service": "hasscast", "config": {"host": host, "token": key}},
            )
            return
        except (KeyError, ClientError, TimeoutError, ValueError):
            logging.getLogger(__name__).warning(
                "HassCast discovery is pending. It will be retried."
            )
            await asyncio.sleep(30)


def playing(engine, e, status):
    """What a media player of Home Assistant shows about a screen."""
    session = engine.sessions.get(e)
    if not session or status["countdown"]:
        return {}
    now = engine.monotonic()
    pos, item, _ = session.current(now)
    asset = engine.lib.asset(item)
    row = dict(
        title=asset.get("name", ""),
        content=asset.get("uri") or f"hasscast/item/{item}",
        kind="video" if "video" in asset or "stream" in asset else "image",
        # Its revision, which tells Home Assistant when to ask for it again.
        picture=None if "stream" in asset else asset.get("rev"),
    )
    duration = session.clips.get(item)
    if duration:
        at = max(0, session.shown(now) - session.entrance)
        at = at % duration if session.loops(pos) else min(at, duration)
        row["duration"] = round(duration)
        # A fixed instant, so Home Assistant does not record every second.
        if session.paused is None:
            row["started"] = round(engine.clock() - at)
        else:
            row["position"] = round(at)
    return row


def summary(engine):
    data = engine.snapshot()
    screens = {e: s for e, s in data["screens"].items() if television(e)}
    return {
        "api": 1,
        "automatic": data["automatic"],
        "holds": data["holds"],
        "screens": screens,
        "kinds": dict.fromkeys(screens, "tv"),
        "status": {
            e: {**data["status"][e], **playing(engine, e, data["status"][e])}
            for e in screens
        },
        "cast": {
            e: data["devices"].get(e, {}).get("state", "unavailable") for e in screens
        },
        "lists": {i: p["name"] for i, p in data["lists"].items()},
        "images": {i: r["name"] for i, r in data["images"].items()},
        "videos": [i for i, r in data["images"].items() if "video" in r],
        # This version has /picture. Earlier ones do not.
        "pictures": True,
        # It also has the volume, identify and text actions.
        "display": True,
    }


def integration(engine, mutex, key, outside=None):
    @web.middleware
    async def auth(request, handler):
        provided = request.headers.get("Authorization", "").encode()
        if not secrets.compare_digest(provided, ("Bearer " + key).encode()):
            raise web.HTTPUnauthorized()
        try:
            return await handler(request)
        except ValueError as err:
            message = translate(str(err), request.headers.get("Accept-Language"))
            return web.json_response({"error": message}, status=400)
        except (TypeError, KeyError, AttributeError):
            return web.json_response({"error": "Invalid request."}, status=400)

    async def get_state(request):
        return web.json_response(summary(engine))

    async def post(request):
        d = await request.json()
        if d["command"] == "media":
            # Preparing may take long and must not block the other commands.
            await outside.send(d)
            return await get_state(request)
        async with mutex:
            if d["command"] == "automatic":
                engine.set_automatic(d["enabled"])
            elif d["command"] == "volume":
                level = percent(d["level"])
                engine.player.display(engine.player.capable(d["targets"]), volume=level)
            elif d["command"] == "identify":
                await engine.player.identify(d["targets"])
            elif d["command"] == "text":
                engine.player.write(d["targets"], d)
            elif d["command"] == "clear_text":
                engine.player.erase(d["targets"])
            elif d["command"] in ACTIONS and isinstance(d["targets"], list):
                await engine.control(d)
            else:
                raise ValueError("Unknown action.")
            return await get_state(request)

    async def store(request):
        i = await outside.store(await request.json())
        ready = engine.lib.images[i].get("video", {"ready": True})["ready"]
        return web.json_response({"id": i, "ready": ready})

    async def picture(request):
        """What Home Assistant shows on its cards and in its media browser."""
        i = request.match_info["id"]
        playlist = engine.lib.config["lists"].get(i)
        if playlist:
            i = playlist["items"][0]["id"]
        data = engine.lib.file(i, request.match_info["kind"])
        if not data:
            raise web.HTTPNotFound()
        return web.Response(body=data, content_type="image/jpeg")

    app = web.Application(middlewares=[auth], client_max_size=65536)
    app.add_routes(
        [
            web.get("/state", get_state),
            web.get("/picture/{id}/{kind:hd|thumb}", picture),
            web.post("/control", post),
            web.post("/library", store),
        ]
    )
    return app
