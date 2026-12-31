import asyncio
import contextlib
import json
import os
import secrets
import time
from pathlib import Path

import bridge
from aiohttp import ClientSession, ClientTimeout, web
from cast import HomeAssistant, private_host
from library import Library, label, render
from playback import Engine, Timeline
from schedule import validate

STATIC = Path(__file__).parent / "static"
MAX = 20 * 1024 * 1024


def management(engine, trusted="172.30.32.2", mutex=None):
    lib = engine.lib
    mutex = mutex or asyncio.Lock()
    processing = asyncio.Semaphore(1)

    @web.middleware
    async def guard(request, handler):
        if request.remote != trusted:
            raise web.HTTPForbidden()
        if request.method == "POST" and request.headers.get("X-HassCast") != "1":
            raise web.HTTPForbidden()
        try:
            response = await handler(request)
        except (KeyError, TypeError, AttributeError, ValueError) as exc:
            msg = (
                str(exc)
                if type(exc) is ValueError and not isinstance(exc, json.JSONDecodeError)
                else "Datos no válidos."
            )
            return web.json_response({"error": msg}, status=400)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    async def static(request):
        filename = request.match_info.get("file", "index.html")
        return web.FileResponse(STATIC / filename)

    async def state(request):
        return web.json_response(engine.snapshot())

    async def ws(request):
        socket = web.WebSocketResponse(heartbeat=25)
        await socket.prepare(request)
        old = None

        async def send():
            nonlocal old
            while not socket.closed:
                data = json.dumps(engine.snapshot(), ensure_ascii=False)
                if old != data:
                    await socket.send_str(data)
                    old = data
                await asyncio.sleep(1)

        task = asyncio.create_task(send())
        try:
            async for _ in socket:
                pass
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        return socket

    async def image(request):
        data = lib.file(request.match_info["id"], request.match_info["kind"])
        if not data:
            raise web.HTTPNotFound()
        return web.Response(body=data, content_type="image/jpeg")

    async def upload(request):
        async with processing:
            data = await request.read()
            files = await asyncio.to_thread(render, data)
            q = request.query
            async with mutex:
                lib.upload(
                    q.get("name", "Imagen"),
                    q.get("category", ""),
                    files,
                    q.get("replace"),
                )
        return await state(request)

    async def command(request):
        d = await request.json()
        action = d["action"]
        i = d.get("id")
        cfg = lib.config
        async with mutex:
            screens = cfg["screens"].copy()
            lists = cfg["lists"].copy()
            if action == "discover":
                await engine.discover()
            elif action == "automatic":
                engine.set_automatic(d["enabled"])
            elif action in ("rule", "toggle_rule", "delete_rule"):
                rules = cfg["rules"].copy()
                if action == "rule":
                    rule = validate(d, cfg)
                    rules[rule["id"]] = rule
                elif action == "delete_rule":
                    del rules[i]
                else:
                    rules[i] = {**rules[i], "enabled": d["enabled"] is True}
                lib.save(rules=rules)
            elif action == "settings":
                if engine.sessions:
                    raise ValueError("Detén la reproducción antes de cambiar la red.")
                port = int(d["port"])
                if not 1 <= port <= 65535:
                    raise ValueError("Puerto no válido.")
                lib.save(host=private_host(d["host"]), port=port)
            elif action in ("edit_image", "delete_image"):
                if action == "delete_image" and any(
                    e in engine.sessions
                    and engine.sessions[e].playlist["items"][0]["id"] == i
                    for e in engine.temporary
                ):
                    raise ValueError("Esta imagen se está mostrando temporalmente.")
                lib.edit(d)
            elif action == "playlist":
                if i and i not in lists:
                    raise ValueError("Esta playlist ya no existe.")
                pid = lib.playlist(d)
                start = time.monotonic()
                order = []
                for e, t in list(engine.sessions.items()):
                    if t.playlist["id"] == pid and not t.window:
                        new = Timeline(
                            cfg["lists"][pid],
                            start,
                            order,
                            start if t.paused is not None else None,
                        )
                        engine.sessions[e] = new
                        order = new.order
            elif action == "delete_playlist":
                if any(r["playlist"] == i for r in cfg["rules"].values()):
                    raise ValueError(
                        "Retira la playlist de los horarios antes de eliminarla."
                    )
                if any(t.playlist["id"] == i for t in engine.sessions.values()) or any(
                    t and t.playlist["id"] == i for _, t in engine.temporary.values()
                ):
                    raise ValueError("Detén esta playlist antes de eliminarla.")
                del lists[i]
                screens = {
                    e: ({**s, "playlist": ""} if s["playlist"] == i else s)
                    for e, s in screens.items()
                }
                lib.save(screens=screens, lists=lists)
            elif action == "assign":
                if not d["screens"]:
                    raise ValueError("Selecciona al menos un televisor.")
                for i, row in d["screens"].items():
                    if i not in engine.devices and i not in screens:
                        raise ValueError("Selecciona una entidad Cast disponible.")
                    if row["playlist"] and row["playlist"] not in lists:
                        raise ValueError("Playlist no válida.")
                    if (
                        i in engine.sessions
                        and screens[i]["playlist"] != row["playlist"]
                    ):
                        raise ValueError(
                            "Detén la reproducción o usa Cambiar playlist."
                        )
                    screens[i] = {
                        "name": label(row["name"]),
                        "playlist": row["playlist"],
                        "quality": "uhd" if row.get("quality") == "uhd" else "hd",
                        "group": row.get("group", "").strip()[:60],
                    }
                lib.save(screens=screens)
            elif action == "remove":
                if any(i in r["targets"] for r in cfg["rules"].values()):
                    raise ValueError(
                        "Retira la pantalla de los horarios antes de quitarla."
                    )
                if i in engine.sessions or i in engine.leases or i in engine.retry:
                    raise ValueError(
                        "Detén la reproducción antes de quitar la pantalla."
                    )
                del screens[i]
                lib.save(screens=screens, holds=[e for e in cfg["holds"] if e != i])
                engine.expire(i)
            elif action == "control":
                await engine.control(d)
            else:
                raise ValueError("Acción no válida.")
        return await state(request)

    app = web.Application(middlewares=[guard], client_max_size=MAX + 1)
    app.add_routes(
        [
            web.get("/", static),
            web.get("/{file:app[.]js|style[.]css|icons[.]svg}", static),
            web.get("/state", state),
            web.get("/ws", ws),
            web.get("/image/{id}/{kind}", image),
            web.post("/upload", upload),
            web.post("/command", command),
        ]
    )
    return app


def receiver(engine):
    async def serve(request):
        ticket = engine.tickets.get(engine.base + request.path)
        if (
            not ticket
            or ticket.expires < time.monotonic()
            or engine.lib.images.get(ticket.image, {}).get("rev") != ticket.revision
        ):
            raise web.HTTPNotFound()
        data = engine.lib.file(ticket.image, ticket.quality)
        if request.method == "GET":
            ticket.fetched = True
        return web.Response(
            body=data,
            content_type="image/jpeg",
            headers={
                "Access-Control-Allow-Origin": "*",
                "Cache-Control": "private, max-age=60",
                "X-Content-Type-Options": "nosniff",
            },
        )

    app = web.Application()
    app.router.add_get("/cast/{name}", serve)
    return app


async def main():
    path = Path("/data")
    path.mkdir(exist_ok=True)
    lib = Library(path / "hasscast.db")
    async with ClientSession(
        headers={"Authorization": "Bearer " + os.environ["SUPERVISOR_TOKEN"]},
        timeout=ClientTimeout(total=12),
    ) as http:
        engine = Engine(lib, HomeAssistant(http))
        runners = []
        mutex = asyncio.Lock()
        key = secrets.token_urlsafe(32)
        for app, port in [
            (management(engine, mutex=mutex), 8099),
            (receiver(engine), 8786),
            (bridge.integration(engine, mutex, key), bridge.PORT),
        ]:
            runner = web.AppRunner(app, access_log=None)
            await runner.setup()
            await web.TCPSite(runner, "0.0.0.0", port).start()
            runners.append(runner)
        print("HassCast listo. Panel Ingress y servidor multimedia activos.")
        await engine.discover()
        try:
            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(engine.run())
                tasks.create_task(bridge.announce(engine.player, key))
                while True:
                    await asyncio.sleep(180)
                    await engine.discover()
        finally:
            for runner in runners:
                await runner.cleanup()
            lib.db.close()


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(main())
