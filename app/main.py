"""FastAPI application: shared server-side RSS timeline."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.types import ASGIApp, Receive, Scope, Send

from app import db
from app.config import (
    disable_scheduler,
    disable_startup_fetch,
    root_path,
    static_dir,
)
from app.scheduler import refresh_all_enabled, refresh_feed, start_background, stop_background
from app.urls import InvalidURL, domain_of, ensure_public_http_url

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("x-rss-reader")

STATIC_DIR = static_dir()


class RootPathMiddleware:
    """Serve the app at `/` and, when ROOT_PATH=/x, also under `/x`."""

    def __init__(self, app: ASGIApp, prefix: str):
        self.app = app
        self.prefix = prefix.rstrip("/") if prefix else ""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not self.prefix or scope["type"] not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return
        path = scope.get("path") or ""
        if path == self.prefix:
            response = RedirectResponse(url=self.prefix + "/", status_code=307)
            await response(scope, receive, send)
            return
        if path.startswith(self.prefix + "/"):
            # Strip the prefix only. Do not also set root_path: Starlette
            # StaticFiles resolves files with path + root_path together, and
            # combining both makes /x/static/* miss the mounted files.
            scope = dict(scope)
            scope["path"] = path[len(self.prefix) :] or "/"
        await self.app(scope, receive, send)


class FeedCreate(BaseModel):
    url: str
    custom_title: str | None = None
    color: str | None = None


class FeedUpdate(BaseModel):
    custom_title: str | None = None
    color: str | None = None
    enabled: bool | None = None


class SettingsUpdate(BaseModel):
    theme: str | None = None
    poll_interval_seconds: int | None = Field(default=None)


def _normalize_color(color: str | None) -> str | None:
    if color is None or color == "":
        return None
    value = color.strip()
    if len(value) == 7 and value.startswith("#") and all(c in "0123456789abcdefABCDEF" for c in value[1:]):
        return value.lower()
    raise HTTPException(status_code=400, detail="color は #RRGGBB 形式です")


def _clean_title(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    if len(text) > 120:
        raise HTTPException(status_code=400, detail="名前が長すぎます")
    return text


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    poll = not disable_scheduler()
    startup_fetch = not disable_startup_fetch()
    if poll or startup_fetch:
        await start_background(startup_fetch=startup_fetch, poll=poll)
    yield
    await stop_background()
    db.close()


def create_app() -> FastAPI:
    application = FastAPI(title="x-rss-reader", lifespan=lifespan, docs_url=None, redoc_url=None)
    application.add_middleware(RootPathMiddleware, prefix=root_path())

    @application.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/api/bootstrap")
    async def bootstrap() -> dict[str, Any]:
        return {
            "feeds": db.list_feeds(),
            "settings": db.get_settings(),
        }

    @application.get("/api/feeds")
    async def api_list_feeds() -> dict[str, Any]:
        return {"feeds": db.list_feeds()}

    @application.post("/api/feeds")
    async def api_create_feed(payload: FeedCreate) -> dict[str, Any]:
        try:
            url = ensure_public_http_url(payload.url)
        except InvalidURL as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if db.get_feed_by_url(url):
            raise HTTPException(status_code=409, detail="このフィードは既に登録されています")
        color = _normalize_color(payload.color)
        custom_title = _clean_title(payload.custom_title)
        feed = db.insert_feed(url, title=domain_of(url) or url, custom_title=custom_title, color=color)
        refreshed = await refresh_feed(feed["id"])
        return {"feed": refreshed}

    @application.patch("/api/feeds/{feed_id}")
    async def api_update_feed(feed_id: int, payload: FeedUpdate) -> dict[str, Any]:
        if db.get_feed(feed_id) is None:
            raise HTTPException(status_code=404, detail="フィードが見つかりません")
        fields: dict[str, Any] = {}
        data = payload.model_dump(exclude_unset=True)
        if "custom_title" in data:
            fields["custom_title"] = _clean_title(payload.custom_title)
        if "color" in data:
            fields["color"] = _normalize_color(payload.color) or db.color_for_url(db.get_feed(feed_id)["url"])
        if "enabled" in data:
            fields["enabled"] = bool(payload.enabled)
        feed = db.update_feed(feed_id, **fields)
        return {"feed": feed}

    @application.delete("/api/feeds/{feed_id}")
    async def api_delete_feed(feed_id: int) -> dict[str, Any]:
        if not db.delete_feed(feed_id):
            raise HTTPException(status_code=404, detail="フィードが見つかりません")
        return {"ok": True}

    @application.post("/api/feeds/{feed_id}/refresh")
    async def api_refresh_feed(feed_id: int) -> dict[str, Any]:
        if db.get_feed(feed_id) is None:
            raise HTTPException(status_code=404, detail="フィードが見つかりません")
        feed = await refresh_feed(feed_id)
        return {"feed": feed}

    @application.post("/api/refresh")
    async def api_refresh_all() -> dict[str, Any]:
        feeds = await refresh_all_enabled()
        return {"feeds": feeds}

    @application.get("/api/timeline")
    async def api_timeline(
        feed_id: int | None = None,
        q: str | None = Query(default=None, max_length=200),
        bookmarks: bool = False,
        limit: int = Query(default=20, ge=1, le=50),
        cursor: str | None = None,
    ) -> dict[str, Any]:
        return db.list_timeline(
            feed_id=feed_id,
            q=q,
            bookmarks_only=bookmarks,
            limit=limit,
            cursor=cursor,
        )

    @application.post("/api/items/{item_id}/bookmark")
    async def api_toggle_bookmark(item_id: int) -> dict[str, Any]:
        result = db.toggle_bookmark(item_id)
        if result is None:
            raise HTTPException(status_code=404, detail="記事が見つかりません")
        return result

    @application.get("/api/settings")
    async def api_get_settings() -> dict[str, Any]:
        return db.get_settings()

    @application.put("/api/settings")
    async def api_put_settings(payload: SettingsUpdate) -> dict[str, Any]:
        try:
            return db.update_settings(
                theme=payload.theme,
                poll_interval_seconds=payload.poll_interval_seconds,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.get("/")
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    if STATIC_DIR.exists():
        application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    return application


app = create_app()
