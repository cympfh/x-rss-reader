"""Feed refresh, OGP backfill, and background polling."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from app import db
from app.config import (
    FEED_MAX_BYTES,
    FEED_TIMEOUT_SECONDS,
    OGP_CONCURRENCY,
    OGP_MAX_BYTES,
    OGP_TIMEOUT_SECONDS,
)
from app.fetch import FetchError, fetch_bytes
from app.ogp import extract_ogp
from app.parser import FeedParseError, parse_feed
from app.urls import InvalidURL, is_http_url

log = logging.getLogger("x-rss-reader")

_refresh_lock = asyncio.Lock()
_ogp_task: asyncio.Task | None = None
_poll_task: asyncio.Task | None = None
_startup_task: asyncio.Task | None = None
_stop = asyncio.Event()


async def refresh_feed(feed_id: int) -> dict[str, Any]:
    feed = db.get_feed(feed_id)
    if feed is None:
        raise KeyError(feed_id)
    try:
        body, _ctype, _final = await fetch_bytes(
            feed["url"],
            timeout=FEED_TIMEOUT_SECONDS,
            max_bytes=FEED_MAX_BYTES,
            accept="application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
        )
        parsed = parse_feed(body)
        db.update_feed(
            feed_id,
            title=parsed.title or feed["title"],
            last_fetched_at=db.utcnow(),
            last_error=None,
        )
        inserted = db.upsert_items(feed_id, parsed.items)
        schedule_ogp()
        updated = db.get_feed(feed_id)
        if updated is None:
            return {"id": feed_id, "inserted": inserted}
        updated["inserted"] = inserted
        return updated
    except (FetchError, FeedParseError, InvalidURL) as exc:
        db.update_feed(feed_id, last_fetched_at=db.utcnow(), last_error=str(exc)[:500])
        updated = db.get_feed(feed_id)
        if updated is None:
            return {"id": feed_id, "inserted": 0}
        updated["inserted"] = 0
        return updated


async def refresh_all_enabled() -> list[dict[str, Any]]:
    async with _refresh_lock:
        results = []
        for feed in db.list_feeds():
            if feed["enabled"]:
                results.append(await refresh_feed(feed["id"]))
        return results


async def fetch_ogp_for_item(item_id: int, link: str) -> None:
    if not is_http_url(link):
        db.mark_ogp_failed(item_id)
        return
    try:
        body, content_type, final_url = await fetch_bytes(
            link,
            timeout=OGP_TIMEOUT_SECONDS,
            max_bytes=OGP_MAX_BYTES,
            accept="text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
        )
        if "html" not in (content_type or "").lower() and not body.lstrip()[:32].lower().startswith(
            (b"<!doctype", b"<html", b"<head")
        ):
            db.mark_ogp_failed(item_id)
            return
        ogp = extract_ogp(body, final_url)
        db.save_ogp(item_id, ogp["og_title"], ogp["og_description"], ogp["og_image"])
    except (FetchError, InvalidURL):
        db.mark_ogp_failed(item_id)


async def backfill_ogp(limit: int = 40) -> None:
    rows = db.pending_ogp_items(limit)
    if not rows:
        return
    sem = asyncio.Semaphore(OGP_CONCURRENCY)

    async def worker(row) -> None:
        async with sem:
            await fetch_ogp_for_item(int(row["id"]), row["link"])

    await asyncio.gather(*(worker(row) for row in rows))


def schedule_ogp() -> None:
    global _ogp_task
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    if _ogp_task is None or _ogp_task.done():
        _ogp_task = loop.create_task(_ogp_loop())


async def _ogp_loop() -> None:
    try:
        while True:
            pending = db.pending_ogp_items(1)
            if not pending:
                return
            await backfill_ogp()
    except asyncio.CancelledError:
        raise
    except Exception:
        log.exception("OGP backfill failed")


async def poll_loop() -> None:
    # Initial delay so startup fetch can finish first.
    try:
        await asyncio.wait_for(_stop.wait(), timeout=2)
        return
    except asyncio.TimeoutError:
        pass
    while not _stop.is_set():
        settings = db.get_settings()
        interval = int(settings["poll_interval_seconds"])
        try:
            await asyncio.wait_for(_stop.wait(), timeout=interval)
            return
        except asyncio.TimeoutError:
            pass
        if _stop.is_set():
            return
        try:
            await refresh_all_enabled()
        except Exception:
            log.exception("scheduled refresh failed")


async def start_background(*, startup_fetch: bool, poll: bool) -> None:
    global _poll_task, _startup_task
    _stop.clear()
    if startup_fetch:
        _startup_task = asyncio.create_task(_startup_fetch())
    if poll:
        _poll_task = asyncio.create_task(poll_loop())


async def _startup_fetch() -> None:
    try:
        await refresh_all_enabled()
    except Exception:
        log.exception("startup fetch failed")


async def stop_background() -> None:
    global _poll_task, _ogp_task, _startup_task
    _stop.set()
    tasks = [t for t in (_poll_task, _ogp_task, _startup_task) if t is not None]
    for task in tasks:
        task.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)
    _poll_task = None
    _ogp_task = None
    _startup_task = None
