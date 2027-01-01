"""Run the real HassCast server with sample pictures.

For trying the Google TV app without Home Assistant. From android/:

    python tools/server.py [folder] [folder that acts as /media]

The panel listens on http://127.0.0.1:8099 and the television port on 8786.
The interface of the integration listens on 127.0.0.1:8100, with the key that is
written to the folder.
Inside the Android emulator, the address of this computer is 10.0.2.2.
"""

import asyncio
import secrets
import socket
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app"))

import bridge  # noqa: E402
import outside  # noqa: E402
from aiohttp import web  # noqa: E402
from library import Library, render  # noqa: E402
from media import Studio  # noqa: E402
from playback import Engine  # noqa: E402
from server import management, receiver  # noqa: E402
from tv import TvHub  # noqa: E402

DEMO = ROOT / "android/app/src/main/assets/demo"


class House:
    async def timezone(self):
        return "UTC"

    async def local_ip(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]


async def main():
    folder = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp())
    folder.mkdir(exist_ok=True)
    lib = Library(folder / "hasscast.db")
    if not lib.images:
        for name, n in (("Montañas", 0), ("Mar", 1), ("Noche", 2)):
            lib.upload(name, "", render((DEMO / f"{n}.jpg").read_bytes()))
        ids = list(lib.images)[::-1]
        for name, items in (("Bienvenida", ids), ("Noche", ids[1:])):
            lib.playlist(dict(name=name, duration=8, items=[dict(id=i) for i in items]))
    tv = TvHub(lib, House())
    engine = Engine(lib, tv)
    mutex = asyncio.Lock()
    tv.attach(engine, mutex)
    studio = Studio(lib, mutex, engine.current_event, engine.renew, engine.edited)
    if len(sys.argv) > 2:
        studio.local = Path(sys.argv[2])
    http = outside.session()
    sender = outside.Outside(engine, tv, studio, mutex, http)
    key = secrets.token_urlsafe(32)
    (folder / "key").write_text(key)
    await engine.discover()
    runners = []
    for app, host, port in (
        (management(engine, "127.0.0.1", mutex, tv, studio), "127.0.0.1", 8099),
        (receiver(engine, tv), "0.0.0.0", 8786),
        (bridge.integration(engine, mutex, key, sender), "127.0.0.1", bridge.PORT),
    ):
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        await web.TCPSite(runner, host, port).start()
        runners.append(runner)
    print("Panel http://127.0.0.1:8099", flush=True)
    try:
        await asyncio.gather(engine.run(), studio.run())
    finally:
        await sender.close()
        await http.close()
        for runner in runners:
            await runner.cleanup()
        lib.db.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
