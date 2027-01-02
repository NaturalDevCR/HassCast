import asyncio
import contextlib
import json
import os
import secrets
import signal
import time
from pathlib import Path

import bridge
import countdown
import outside
import words
from aiohttp import ClientSession, ClientTimeout, web
from house import HomeAssistant, private_host, television
from library import Library, label, render
from media import Studio
from playback import Engine
from schedule import validate
from tv import TvHub, percent, turn

STATIC = Path(__file__).parent / "static"
MAX = 20 * 1024 * 1024


def management(engine, trusted="172.30.32.2", mutex=None, tv=None, studio=None):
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
                else "Invalid data."
            )
            return web.json_response({"error": msg}, status=400)
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    async def static(request):
        filename = request.match_info.get("file", "index.html")
        return web.FileResponse(STATIC / filename)

    async def spanish(request):
        return web.Response(
            text=f"const ES = {words.CATALOG};", content_type="text/javascript"
        )

    async def state(request):
        return web.json_response(engine.snapshot())

    async def history(request):
        q = request.query
        return web.json_response(
            lib.history.query(
                q.get("screen", ""), q.get("kind", ""), q.get("before", 0)
            )
        )

    async def zones(request):
        return web.json_response(countdown.ZONES)

    previews = asyncio.Semaphore(3)

    async def preview(request):
        socket = web.WebSocketResponse(heartbeat=20, max_msg_size=4096, compress=False)
        await socket.prepare(request)
        try:
            data = await socket.receive_json(timeout=10)
            config = countdown.settings(data, lib.images)
            event = (
                engine.countdown_event()
                if config["zone"] == lib.config["countdown"]["zone"]
                else countdown.target(config, engine.zone, engine.clock())
            )
            if previews.locked():
                raise ValueError("Three previews are already open.")
            async with previews:
                scene = await asyncio.to_thread(
                    countdown.Scene, config, event, engine.background(config)
                )
                await socket.send_json(event)
                start = time.monotonic()

                async def animate():
                    while not socket.closed:
                        tick = time.monotonic()
                        wall = (
                            event["midnight"] - 13 + (tick - start) % 22
                            if data.get("demo")
                            else engine.clock()
                        )
                        await socket.send_bytes(
                            await asyncio.to_thread(scene.jpeg, wall)
                        )
                        interval = 0.25 if engine.live.task else 0.1
                        scene.size = (
                            (640, 360)
                            if engine.live.task
                            else (countdown.WIDTH, countdown.HEIGHT)
                        )
                        await asyncio.sleep(
                            max(0, interval - (time.monotonic() - tick))
                        )

                task = asyncio.create_task(animate())
                task.add_done_callback(lambda _: asyncio.create_task(socket.close()))
                try:
                    async for _ in socket:
                        break
                finally:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
        except (TimeoutError, TypeError, KeyError, AttributeError, ValueError) as exc:
            if not socket.closed:
                await socket.send_json(
                    {
                        "error": str(exc)
                        if type(exc) is ValueError
                        else "The preview could not open."
                    }
                )
        finally:
            await socket.close()
        return socket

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
        i = request.match_info["id"]
        data = lib.file(i, request.match_info["kind"])
        if not data:
            raise web.HTTPNotFound()
        response = web.Response(body=data, content_type="image/jpeg")
        if request.query.get("v") == lib.asset(i)["rev"]:
            # A new picture has a new address, so the browser never asks twice.
            response.headers["Cache-Control"] = "private, max-age=31536000, immutable"
        return response

    async def upload(request):
        async with processing:
            data = await request.read()
            files = await asyncio.to_thread(render, data)
            q = request.query
            async with mutex:
                protect(q.get("replace"))
                lib.upload(
                    q.get("name", "Image"),
                    q.get("category", ""),
                    files,
                    q.get("replace"),
                )
        return await state(request)

    def protect(replace):
        if (
            replace
            and engine.current_event()
            and replace == lib.config["countdown"]["background"]
        ):
            raise ValueError("The background is in use.")

    async def start(request):
        d = await request.json()
        label(d["name"])
        protect(d.get("replace"))
        return web.json_response(studio.start(d))

    async def piece(request):
        offset = int(request.query["offset"])
        await studio.piece(request.match_info["id"], offset, await request.read())
        return web.json_response({})

    async def finish(request):
        async with processing:
            await studio.finish(request.match_info["id"])
        return await state(request)

    async def drop(request):
        studio.drop(request.match_info["id"])
        return web.json_response({})

    async def local(request):
        return web.json_response(
            await asyncio.to_thread(studio.browse, request.query.get("path", ""))
        )

    async def storage(request):
        return web.json_response(await asyncio.to_thread(studio.usage))

    async def video(request):
        variants = lib.videos.get(request.match_info["id"], {}).get("variants")
        if not variants:
            raise web.HTTPNotFound()
        row = variants.get("compatible") or variants["original"]
        return web.FileResponse(lib.folder / row["file"])

    async def import_local(request):
        d = await request.json()
        async with processing:
            await studio.import_local(d["path"], d.get("category", ""))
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
            elif action in ("schedule_countdown", "cancel_countdown"):
                old = cfg["countdown_schedule"]
                if i != (old["id"] if old else None):
                    raise ValueError("The schedule changed. Reload the panel.")
                if old and old["started"]:
                    raise ValueError("The show already started. Use Finish.")
                if action == "schedule_countdown":
                    if engine.current_event():
                        raise ValueError("A countdown is already running.")
                    plan = countdown.schedule(d, cfg, engine.zone, engine.clock())
                else:
                    plan = None
                lib.save(countdown_schedule=plan)
            elif action == "save_countdown":
                config = countdown.settings(d, lib.images)
                if engine.current_event() and config != cfg["countdown"]:
                    raise ValueError("End the countdown before changing it.")
                if (
                    cfg["countdown_schedule"]
                    and config["zone"] != cfg["countdown"]["zone"]
                ):
                    raise ValueError(
                        "Cancel the scheduled start before changing the time zone."
                    )
                countdown.target(config, engine.zone, engine.clock())
                lib.save(countdown=config)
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
                    raise ValueError("Stop playback before changing the network.")
                port = int(d["port"])
                if not 1 <= port <= 65535:
                    raise ValueError("Invalid port.")
                lib.save(host=private_host(d["host"]), port=port)
            elif action in ("edit_image", "delete_image"):
                if (
                    action == "delete_image"
                    and i
                    and i == cfg["countdown"]["background"]
                ):
                    raise ValueError(
                        "Change the New Year background before deleting this image."
                    )
                if action == "delete_image" and any(
                    e in engine.sessions
                    and engine.sessions[e].playlist["items"][0]["id"] == i
                    for e in engine.temporary
                ):
                    raise ValueError("It is being shown temporarily.")
                lib.edit(d)
                if studio:
                    studio.sweep()
            elif action == "cancel_video":
                await studio.cancel(i)
            elif action == "playlist":
                if i and i not in lists:
                    raise ValueError("This playlist no longer exists.")
                engine.edited(lib.playlist(d))
            elif action == "delete_playlist":
                if any(r["playlist"] == i for r in cfg["rules"].values()):
                    raise ValueError(
                        "Remove the playlist from the schedules before deleting it."
                    )
                if any(t.playlist["id"] == i for t in engine.sessions.values()) or any(
                    t and t.playlist["id"] == i for _, t in engine.temporary.values()
                ):
                    raise ValueError("Stop this playlist before deleting it.")
                del lists[i]
                screens = {
                    e: ({**s, "playlist": ""} if s["playlist"] == i else s)
                    for e, s in screens.items()
                }
                lib.save(screens=screens, lists=lists)
            elif action == "assign":
                if not d["screens"]:
                    raise ValueError("Select at least one TV.")
                for i, row in d["screens"].items():
                    if i not in screens or not television(i):
                        raise ValueError(
                            "Install HassCast on the TV and add it as Google TV."
                        )
                    if row["playlist"] and row["playlist"] not in lists:
                        raise ValueError("Invalid playlist.")
                    if (
                        i in engine.sessions
                        and screens[i]["playlist"] != row["playlist"]
                    ):
                        raise ValueError("Stop playback or use Change playlist.")
                    screens[i] = {
                        "control": True,
                        "choose": True,
                        **screens[i],
                        "name": label(row["name"]),
                        "playlist": row["playlist"],
                        "quality": "uhd" if row.get("quality") == "uhd" else "hd",
                        "group": row.get("group", "").strip()[:60],
                    }
                lib.save(screens=screens)
            elif action == "pair_tv":
                name = label(d["name"])
                old = d.get("replace")
                if old and old not in screens:
                    raise ValueError("That screen no longer exists.")
                i = tv.approve(d["code"])
                row = screens.get(old, {})
                new = {
                    "name": name,
                    "playlist": row.get("playlist", ""),
                    "quality": row.get("quality", "hd"),
                    "group": row.get("group", ""),
                    "control": row.get("control", True),
                    "choose": row.get("choose", True),
                    "rotation": row.get("rotation", 0),
                    "volume": row.get("volume", 100),
                }
                if old:
                    # The television inherits everything that the other one had.
                    new["replaces"] = old
                    screens = {
                        i if e == old else e: new if e == old else s
                        for e, s in screens.items()
                    }

                    def swap(targets):
                        return [i if e == old else e for e in targets]

                    plan = cfg["countdown_schedule"]
                    lib.save(
                        rules={
                            k: {**r, "targets": swap(r["targets"])}
                            for k, r in cfg["rules"].items()
                        },
                        holds=sorted(swap(cfg["holds"])),
                        countdown_schedule=plan
                        and {**plan, "targets": swap(plan["targets"])},
                    )
                else:
                    screens[i] = new
                lib.save(screens=screens)
                if old:
                    engine.expire(old)
                    lib.history.rename(old, i)
                    if television(old):
                        await tv.revoke(old)
                # It connects next. Do not record its first wait as an error.
                engine.devices[i] = {"name": name, "state": "unavailable"}
            elif action == "tv_access":
                access = {k: d[k] for k in ("control", "choose")}
                if i not in lib.televisions or any(
                    type(v) is not bool for v in access.values()
                ):
                    raise ValueError("Select a paired Google TV.")
                screens[i] = {**screens[i], **access}
                lib.save(screens=screens)
            elif action == "tv_display":
                tv.display(
                    [i], rotation=turn(d["rotation"]), volume=percent(d["volume"])
                )
            elif action == "identify":
                await tv.identify([i] if i else filter(television, screens))
            elif action == "remove":
                if (
                    cfg["countdown_schedule"]
                    and i in cfg["countdown_schedule"]["targets"]
                ):
                    raise ValueError(
                        "Remove the screen from the New Year start before deleting it."
                    )
                if any(i in r["targets"] for r in cfg["rules"].values()):
                    raise ValueError(
                        "Remove the screen from the schedules before deleting it."
                    )
                # A stop that waits for a lost television does not count. Without
                # its pairing, the television clears the screen by itself.
                if i in engine.sessions:
                    raise ValueError("Stop playback before removing the screen.")
                del screens[i]
                lib.save(screens=screens, holds=[e for e in cfg["holds"] if e != i])
                engine.expire(i)
                if i in lib.televisions:
                    await tv.revoke(i)
            elif action == "control":
                await engine.control(d)
            else:
                raise ValueError("Invalid action.")
        return await state(request)

    app = web.Application(middlewares=[guard], client_max_size=MAX + 1)
    app.add_routes(
        [
            web.get("/", static),
            web.get("/es.js", spanish),
            web.get("/{file:app[.]js|style[.]css|icons[.]svg}", static),
            web.get("/state", state),
            web.get("/history", history),
            web.get("/zones", zones),
            web.get("/preview", preview),
            web.get("/ws", ws),
            web.get("/image/{id}/{kind}", image),
            web.post("/upload", upload),
            web.post("/command", command),
            web.get("/video/{id}", video),
            web.get("/local", local),
            web.post("/local", import_local),
            web.get("/storage", storage),
            web.post("/media", start),
            web.post("/media/{id}", piece),
            web.post("/media/{id}/finish", finish),
            web.post("/media/{id}/drop", drop),
        ]
    )
    return app


def receiver(engine, tv=None):
    async def stream(request):
        part = request.match_info["part"]
        index = part == "index.m3u8"
        url = engine.base + request.path.rsplit("/", 1)[0] + "/index.m3u8"
        ticket = engine.tickets.get(url)
        live = engine.live
        if (
            not ticket
            or not ticket.live
            or not live.running
            or ticket.revision != str(live.sequence)
        ):
            raise web.HTTPNotFound()
        session = engine.sessions.get(ticket.entity)
        if (
            not session
            or not session.playlist.get("live")
            or (
                engine.last.get(ticket.entity) != url
                and engine.monotonic() > ticket.created + 15
            )
        ):
            raise web.HTTPNotFound()
        try:
            if index:
                try:
                    shift = float(request.query.get("shift", 0))
                    data = live.timed(shift)
                except (ValueError, OverflowError, OSError):
                    raise web.HTTPBadRequest() from None
            else:
                if len(part) != 16 or int(part[4:-3]) >= live.complete:
                    raise web.HTTPNotFound()
                data = await asyncio.to_thread((live.folder / part).read_bytes)
        except FileNotFoundError:
            raise web.HTTPNotFound() from None
        if not index and request.method == "GET":
            engine.fetched(ticket)
        return web.Response(
            body=data,
            content_type="application/vnd.apple.mpegurl" if index else "video/mp2t",
            headers={"Cache-Control": "no-store"},
        )

    app = web.Application(client_max_size=4096)
    if tv:
        app.add_routes(tv.routes())
        app.on_shutdown.append(tv.shutdown)
    app.router.add_get("/show/{secret}/{part:index[.]m3u8|part[0-9]+[.]ts}", stream)
    return app


async def main():
    # As the first process of its container, Python ignores this signal by default.
    asyncio.get_running_loop().add_signal_handler(
        signal.SIGTERM, asyncio.current_task().cancel
    )
    path = Path("/data")
    path.mkdir(exist_ok=True)
    lib = Library(path / "hasscast.db")
    async with (
        ClientSession(
            headers={"Authorization": "Bearer " + os.environ["SUPERVISOR_TOKEN"]},
            timeout=ClientTimeout(total=12),
        ) as http,
        outside.session() as web_http,
    ):
        house = HomeAssistant(http)
        tv = TvHub(lib, house)
        engine = Engine(lib, tv)
        runners = []
        mutex = asyncio.Lock()
        tv.attach(engine, mutex)
        studio = Studio(lib, mutex, engine.current_event, engine.renew, engine.edited)
        sender = outside.Outside(engine, tv, studio, mutex, web_http)
        key = secrets.token_urlsafe(32)
        for app, port in [
            (management(engine, mutex=mutex, tv=tv, studio=studio), 8099),
            (receiver(engine, tv), 8786),
            (bridge.integration(engine, mutex, key, sender), bridge.PORT),
        ]:
            # Open panels must not hold the app for a minute when it stops.
            runner = web.AppRunner(app, access_log=None, shutdown_timeout=2)
            await runner.setup()
            await web.TCPSite(runner, "0.0.0.0", port).start()
            runners.append(runner)
        print("HassCast is ready. The panel and the media server are running.")
        await engine.discover()
        try:
            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(engine.run())
                tasks.create_task(studio.run())
                tasks.create_task(bridge.announce(house, key))
                while True:
                    await asyncio.sleep(180)
                    await engine.discover()
        finally:
            await sender.close()
            for runner in runners:
                await runner.cleanup()
            lib.db.close()


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt, asyncio.CancelledError):
        asyncio.run(main())
