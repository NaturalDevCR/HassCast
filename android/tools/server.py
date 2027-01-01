"""Run the real HassCast server with sample pictures and a simulated Cast device.

For trying the Google TV app without Home Assistant. From android/:

    python tools/server.py [database]

The panel listens on http://127.0.0.1:8099 and the television port on 8786.
Inside the Android emulator, the address of this computer is 10.0.2.2.
"""

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "tests")]

from aiohttp import web  # noqa: E402
from library import Library, render  # noqa: E402
from playback import Engine  # noqa: E402
from server import management, receiver  # noqa: E402
from test_hasscast import FakeCast  # noqa: E402
from tv import Router, TvHub  # noqa: E402

DEMO = ROOT / "android/app/src/main/assets/demo"


async def main():
    lib = Library(sys.argv[1] if len(sys.argv) > 1 else ":memory:")
    if not lib.images:
        for name, n in (("Montañas", 0), ("Mar", 1), ("Noche", 2)):
            lib.upload(name, "", render((DEMO / f"{n}.jpg").read_bytes()))
        ids = list(lib.images)[::-1]
        for name, items in (("Bienvenida", ids), ("Noche", ids[1:])):
            lib.playlist(dict(name=name, duration=8, items=[dict(id=i) for i in items]))
    tv = TvHub(lib)
    engine = Engine(lib, Router(FakeCast(), tv))
    mutex = asyncio.Lock()
    tv.attach(engine, mutex)
    await engine.discover()
    runners = []
    for app, host, port in (
        (management(engine, "127.0.0.1", mutex, tv), "127.0.0.1", 8099),
        (receiver(engine, tv), "0.0.0.0", 8786),
    ):
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        await web.TCPSite(runner, host, port).start()
        runners.append(runner)
    print("Panel http://127.0.0.1:8099", flush=True)
    try:
        await engine.run()
    finally:
        for runner in runners:
            await runner.cleanup()
        lib.db.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
