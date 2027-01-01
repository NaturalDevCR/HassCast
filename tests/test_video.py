"""Regression coverage for smooth video, including encoder stalls."""

import asyncio
import time
from unittest.mock import patch

from countdown import PREFILL, WINDOW, Live, Scene


def test_manifest_hides_future_and_missing_segments():
    live = Live()
    live.complete = 38
    live.origin = time.monotonic() - 32.1
    before = live.manifest()
    assert before.count(b"#EXTINF:") == WINDOW
    assert b"part000000031.ts" in before and b"part000000032.ts" not in before
    assert live.stats()["reserve"] == 6
    # The encoder can stop for several seconds without starving the player.
    live.origin -= 4
    assert b"part000000035.ts" in live.manifest()
    assert live.stats()["reserve"] == 2
    live.origin -= 4
    assert b"part000000038.ts" not in live.manifest()
    assert live.stats()["late"] == 2


async def test_encoder_holds_clock_through_delay():
    live = Live()
    config = {"zone": "UTC", "advance": 0, "headline": "Feliz Año Nuevo"}
    actual = Scene.frame
    times = {}

    def frame(scene, wall):
        seen = times.setdefault(scene.size, [])
        if len(seen) == 14:
            time.sleep(0.35)
        seen.append(wall)
        return actual(scene, wall)

    try:
        with patch.object(Scene, "frame", frame):
            await live.start(
                config, {"midnight": time.time() + 1, "year": 2027, "zone": "UTC"}, None
            )
            w, h, fps, _ = live.profile
            ticks = times[(w, h)]
            assert len(ticks) >= fps * PREFILL
            assert all(abs(b - a - 1 / fps) < 1e-5 for a, b in zip(ticks, ticks[1:]))
            assert live.manifest().count(b"#EXTINF:") >= PREFILL
            await asyncio.sleep(0.05)
    finally:
        await live.close()
    assert not live.running and live.folder is None


def test_cached_clock_switches_at_midnight():
    scene = Scene({"headline": "Feliz Año Nuevo"}, {"year": 2027, "midnight": 0})
    scene.frame(-1)
    layer = scene._layer
    scene.frame(-0.01)
    assert scene._layer is layer
    scene.frame(0)
    assert scene._layer is not layer
    assert scene.frame(1).size == (1280, 720)
