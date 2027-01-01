"""Small authenticated API on Supervisor's internal network, separate from Ingress."""

import asyncio
import logging
import secrets

from aiohttp import ClientError, web
from house import television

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
                "Descubrimiento de HassCast pendiente. Se reintentará."
            )
            await asyncio.sleep(30)


def summary(engine):
    data = engine.snapshot()
    screens = {e: s for e, s in data["screens"].items() if television(e)}
    return {
        "api": 1,
        "automatic": data["automatic"],
        "holds": data["holds"],
        "screens": screens,
        "kinds": dict.fromkeys(screens, "tv"),
        "status": {e: data["status"][e] for e in screens},
        "cast": {
            e: data["devices"].get(e, {}).get("state", "unavailable") for e in screens
        },
        "lists": {i: p["name"] for i, p in data["lists"].items()},
        "images": {i: r["name"] for i, r in data["images"].items()},
    }


def integration(engine, mutex, key):
    @web.middleware
    async def auth(request, handler):
        provided = request.headers.get("Authorization", "").encode()
        if not secrets.compare_digest(provided, ("Bearer " + key).encode()):
            raise web.HTTPUnauthorized()
        try:
            return await handler(request)
        except ValueError as err:
            return web.json_response({"error": str(err)}, status=400)
        except (TypeError, KeyError, AttributeError):
            return web.json_response({"error": "Solicitud no válida."}, status=400)

    async def get_state(request):
        return web.json_response(summary(engine))

    async def post(request):
        d = await request.json()
        async with mutex:
            if d["command"] == "automatic":
                engine.set_automatic(d["enabled"])
            elif d["command"] in ACTIONS and isinstance(d["targets"], list):
                await engine.control(d)
            else:
                raise ValueError("Acción desconocida.")
            return await get_state(request)

    app = web.Application(middlewares=[auth], client_max_size=65536)
    app.add_routes([web.get("/state", get_state), web.post("/control", post)])
    return app
