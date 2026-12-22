import asyncio

from app import scheduler
from app.config import FEED_COLORS


def test_feed_colors_are_unique():
    assert len(FEED_COLORS) == len(set(FEED_COLORS))


def test_disable_scheduler_does_not_start_poll_loop(monkeypatch):
    started = {"poll": 0, "startup": 0}

    async def fake_poll():
        started["poll"] += 1

    async def fake_startup():
        started["startup"] += 1

    monkeypatch.setattr(scheduler, "poll_loop", fake_poll)
    monkeypatch.setattr(scheduler, "_startup_fetch", fake_startup)

    async def run():
        await scheduler.start_background(startup_fetch=True, poll=False)
        await asyncio.sleep(0)
        assert scheduler._poll_task is None
        assert scheduler._startup_task is not None
        await scheduler.stop_background()
        assert scheduler._startup_task is None
        assert scheduler._poll_task is None

    asyncio.run(run())
    assert started["poll"] == 0
