"""SQLite persistence for feeds, items, bookmarks, and settings."""

from __future__ import annotations

import hashlib
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from app.config import DEFAULT_POLL_INTERVAL, FEED_COLORS, SEED_FEED_URL, db_path

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None
_opened_path: str | None = None

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS feeds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL UNIQUE,
    title TEXT,
    custom_title TEXT,
    color TEXT,
    enabled INTEGER NOT NULL DEFAULT 1,
    last_fetched_at TEXT,
    last_error TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    feed_id INTEGER NOT NULL REFERENCES feeds(id) ON DELETE CASCADE,
    guid TEXT NOT NULL,
    title TEXT,
    link TEXT,
    description TEXT,
    published_at TEXT,
    fetched_at TEXT NOT NULL,
    og_title TEXT,
    og_description TEXT,
    og_image TEXT,
    og_fetched INTEGER NOT NULL DEFAULT 0,
    UNIQUE (feed_id, guid)
);

CREATE TABLE IF NOT EXISTS bookmarks (
    item_id INTEGER PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_items_published ON items (published_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_items_feed ON items (feed_id);
CREATE INDEX IF NOT EXISTS idx_items_og ON items (og_fetched);
"""


def utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def color_for_url(url: str) -> str:
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
    return FEED_COLORS[int(digest[:8], 16) % len(FEED_COLORS)]


def display_title(feed: sqlite3.Row | dict[str, Any]) -> str:
    keys = feed.keys() if hasattr(feed, "keys") else feed
    custom_raw = feed["custom_title"] if "custom_title" in keys else None
    custom = (custom_raw or "").strip() if custom_raw else ""
    title_raw = None
    if "feed_title" in keys:
        title_raw = feed["feed_title"]
    elif "title" in keys:
        title_raw = feed["title"]
    title = (title_raw or "").strip() if title_raw else ""
    if custom:
        return custom
    if title:
        return title
    url = feed["feed_url"] if "feed_url" in keys else feed["url"]
    host = urlparse(url).hostname or url
    return host


def connect() -> sqlite3.Connection:
    global _conn, _opened_path
    path = db_path()
    with _lock:
        if _conn is not None and _opened_path == path:
            return _conn
        if _conn is not None:
            _conn.close()
            _conn = None
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA busy_timeout = 5000")
        _conn = conn
        _opened_path = path
        return conn


def close() -> None:
    global _conn, _opened_path
    with _lock:
        if _conn is not None:
            _conn.close()
        _conn = None
        _opened_path = None


def execute(sql: str, params: tuple | list = ()) -> sqlite3.Cursor:
    with _lock:
        conn = connect()
        cur = conn.execute(sql, params)
        conn.commit()
        return cur


def query(sql: str, params: tuple | list = ()) -> list[sqlite3.Row]:
    with _lock:
        conn = connect()
        return list(conn.execute(sql, params).fetchall())


def query_one(sql: str, params: tuple | list = ()) -> sqlite3.Row | None:
    with _lock:
        conn = connect()
        return conn.execute(sql, params).fetchone()


def get_setting(key: str, default: str | None = None) -> str | None:
    row = query_one("SELECT value FROM settings WHERE key = ?", (key,))
    if row is None:
        return default
    return row["value"]


def set_setting(key: str, value: str) -> None:
    execute(
        "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


def init_db() -> None:
    with _lock:
        conn = connect()
        conn.executescript(SCHEMA)
        conn.commit()
        defaults = {
            "theme": "dark",
            "poll_interval_seconds": str(DEFAULT_POLL_INTERVAL),
        }
        for key, value in defaults.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)",
                (key, value),
            )
        seeded = conn.execute(
            "SELECT value FROM settings WHERE key = 'initial_seeded'"
        ).fetchone()
        if seeded is None:
            now = utcnow()
            conn.execute(
                """
                INSERT OR IGNORE INTO feeds(url, title, custom_title, color, enabled, created_at)
                VALUES (?, ?, NULL, ?, 1, ?)
                """,
                (SEED_FEED_URL, "web-manga-check", color_for_url(SEED_FEED_URL), now),
            )
            conn.execute(
                "INSERT INTO settings(key, value) VALUES('initial_seeded', '1')"
            )
        conn.commit()


def feed_to_dict(row: sqlite3.Row, item_count: int | None = None) -> dict[str, Any]:
    data = {
        "id": row["id"],
        "url": row["url"],
        "title": row["title"],
        "custom_title": row["custom_title"],
        "display_title": display_title(row),
        "color": row["color"] or color_for_url(row["url"]),
        "enabled": bool(row["enabled"]),
        "last_fetched_at": row["last_fetched_at"],
        "last_error": row["last_error"],
        "created_at": row["created_at"],
        "domain": urlparse(row["url"]).hostname or "",
    }
    if item_count is not None:
        data["item_count"] = item_count
    return data


def list_feeds() -> list[dict[str, Any]]:
    rows = query(
        """
        SELECT f.*, COUNT(i.id) AS item_count
        FROM feeds f
        LEFT JOIN items i ON i.feed_id = f.id
        GROUP BY f.id
        ORDER BY f.id ASC
        """
    )
    return [feed_to_dict(row, int(row["item_count"])) for row in rows]


def get_feed(feed_id: int) -> dict[str, Any] | None:
    row = query_one(
        """
        SELECT f.*, COUNT(i.id) AS item_count
        FROM feeds f
        LEFT JOIN items i ON i.feed_id = f.id
        WHERE f.id = ?
        GROUP BY f.id
        """,
        (feed_id,),
    )
    if row is None:
        return None
    return feed_to_dict(row, int(row["item_count"]))


def get_feed_by_url(url: str) -> dict[str, Any] | None:
    row = query_one("SELECT * FROM feeds WHERE url = ?", (url,))
    if row is None:
        return None
    return feed_to_dict(row)


def insert_feed(url: str, title: str | None, custom_title: str | None, color: str | None) -> dict[str, Any]:
    now = utcnow()
    chosen = color or color_for_url(url)
    cur = execute(
        """
        INSERT INTO feeds(url, title, custom_title, color, enabled, created_at)
        VALUES (?, ?, ?, ?, 1, ?)
        """,
        (url, title, custom_title, chosen, now),
    )
    feed = get_feed(int(cur.lastrowid))
    assert feed is not None
    return feed


def update_feed(feed_id: int, **fields: Any) -> dict[str, Any] | None:
    allowed = {"title", "custom_title", "color", "enabled", "last_fetched_at", "last_error"}
    sets = []
    values: list[Any] = []
    for key, value in fields.items():
        if key not in allowed:
            continue
        if key == "enabled":
            value = 1 if value else 0
        sets.append(f"{key} = ?")
        values.append(value)
    if not sets:
        return get_feed(feed_id)
    values.append(feed_id)
    execute(f"UPDATE feeds SET {', '.join(sets)} WHERE id = ?", values)
    return get_feed(feed_id)


def delete_feed(feed_id: int) -> bool:
    cur = execute("DELETE FROM feeds WHERE id = ?", (feed_id,))
    return cur.rowcount > 0


def upsert_items(feed_id: int, items: list[Any]) -> int:
    now = utcnow()
    inserted = 0
    with _lock:
        conn = connect()
        for item in items:
            existing = conn.execute(
                "SELECT id, link FROM items WHERE feed_id = ? AND guid = ?",
                (feed_id, item.guid),
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO items(feed_id, guid, title, link, description, published_at, fetched_at, og_fetched)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 0)
                    """,
                    (
                        feed_id,
                        item.guid,
                        item.title,
                        item.link,
                        item.description,
                        item.published_at,
                        now,
                    ),
                )
                inserted += 1
            else:
                reset_og = 1 if (item.link or "") != (existing["link"] or "") else 0
                conn.execute(
                    """
                    UPDATE items
                    SET title = ?, link = ?, description = ?, published_at = ?, fetched_at = ?,
                        og_fetched = CASE WHEN ? = 1 THEN 0 ELSE og_fetched END,
                        og_title = CASE WHEN ? = 1 THEN NULL ELSE og_title END,
                        og_description = CASE WHEN ? = 1 THEN NULL ELSE og_description END,
                        og_image = CASE WHEN ? = 1 THEN NULL ELSE og_image END
                    WHERE id = ?
                    """,
                    (
                        item.title,
                        item.link,
                        item.description,
                        item.published_at,
                        now,
                        reset_og,
                        reset_og,
                        reset_og,
                        reset_og,
                        existing["id"],
                    ),
                )
        conn.commit()
    return inserted


def pending_ogp_items(limit: int = 40) -> list[sqlite3.Row]:
    return query(
        """
        SELECT id, link FROM items
        WHERE og_fetched = 0 AND link IS NOT NULL AND link != ''
        ORDER BY id DESC
        LIMIT ?
        """,
        (limit,),
    )


def save_ogp(item_id: int, og_title: str, og_description: str, og_image: str) -> None:
    execute(
        """
        UPDATE items
        SET og_title = ?, og_description = ?, og_image = ?, og_fetched = 1
        WHERE id = ?
        """,
        (og_title, og_description, og_image, item_id),
    )


def mark_ogp_failed(item_id: int) -> None:
    execute("UPDATE items SET og_fetched = 1 WHERE id = ?", (item_id,))


def item_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "feed_id": row["feed_id"],
        "guid": row["guid"],
        "title": row["title"] or "",
        "link": row["link"] or "",
        "description": row["description"] or "",
        "published_at": row["published_at"],
        "fetched_at": row["fetched_at"],
        "og_title": row["og_title"] or "",
        "og_description": row["og_description"] or "",
        "og_image": row["og_image"] or "",
        "bookmarked": bool(row["bookmarked"]),
        "feed_title": display_title(row),
        "feed_color": row["color"] or color_for_url(row["feed_url"]),
        "feed_url": row["feed_url"],
        "feed_domain": urlparse(row["feed_url"]).hostname or "",
        "feed_enabled": bool(row["enabled"]),
    }


def list_timeline(
    *,
    feed_id: int | None = None,
    q: str | None = None,
    bookmarks_only: bool = False,
    limit: int = 20,
    cursor: str | None = None,
) -> dict[str, Any]:
    limit = max(1, min(limit, 50))
    where = ["1=1"]
    params: list[Any] = []
    if bookmarks_only:
        where.append("b.item_id IS NOT NULL")
    else:
        where.append("f.enabled = 1")
    if feed_id is not None:
        where.append("i.feed_id = ?")
        params.append(feed_id)
    if q:
        like = f"%{q.strip()}%"
        where.append(
            "(i.title LIKE ? OR i.description LIKE ? OR IFNULL(f.custom_title, f.title) LIKE ? OR i.link LIKE ?)"
        )
        params.extend([like, like, like, like])
    if cursor:
        try:
            published, item_id_s = cursor.split("|", 1)
            item_id = int(item_id_s)
        except ValueError:
            published, item_id = "", 0
        where.append(
            "(IFNULL(i.published_at, i.fetched_at) < ? OR (IFNULL(i.published_at, i.fetched_at) = ? AND i.id < ?))"
        )
        params.extend([published, published, item_id])
    sql = f"""
        SELECT i.*, f.url AS feed_url, f.title AS feed_title, f.custom_title, f.color, f.enabled,
               CASE WHEN b.item_id IS NULL THEN 0 ELSE 1 END AS bookmarked
        FROM items i
        JOIN feeds f ON f.id = i.feed_id
        LEFT JOIN bookmarks b ON b.item_id = i.id
        WHERE {' AND '.join(where)}
        ORDER BY IFNULL(i.published_at, i.fetched_at) DESC, i.id DESC
        LIMIT ?
    """
    params.append(limit + 1)
    rows = query(sql, params)
    has_more = len(rows) > limit
    rows = rows[:limit]
    items = [item_to_dict(row) for row in rows]
    next_cursor = None
    if has_more and rows:
        last = rows[-1]
        stamp = last["published_at"] or last["fetched_at"]
        next_cursor = f"{stamp}|{last['id']}"
    return {"items": items, "next_cursor": next_cursor, "has_more": has_more}


def toggle_bookmark(item_id: int) -> dict[str, Any] | None:
    row = query_one("SELECT id FROM items WHERE id = ?", (item_id,))
    if row is None:
        return None
    existing = query_one("SELECT item_id FROM bookmarks WHERE item_id = ?", (item_id,))
    if existing:
        execute("DELETE FROM bookmarks WHERE item_id = ?", (item_id,))
        bookmarked = False
    else:
        execute(
            "INSERT INTO bookmarks(item_id, created_at) VALUES (?, ?)",
            (item_id, utcnow()),
        )
        bookmarked = True
    return {"item_id": item_id, "bookmarked": bookmarked}


def get_settings() -> dict[str, Any]:
    theme = get_setting("theme", "dark") or "dark"
    if theme not in {"dark", "light"}:
        theme = "dark"
    try:
        interval = int(get_setting("poll_interval_seconds", str(DEFAULT_POLL_INTERVAL)) or DEFAULT_POLL_INTERVAL)
    except ValueError:
        interval = DEFAULT_POLL_INTERVAL
    interval = max(60, min(interval, 86400))
    return {"theme": theme, "poll_interval_seconds": interval}


def update_settings(*, theme: str | None = None, poll_interval_seconds: int | None = None) -> dict[str, Any]:
    if theme is not None:
        if theme not in {"dark", "light"}:
            raise ValueError("theme は dark または light です")
        set_setting("theme", theme)
    if poll_interval_seconds is not None:
        interval = int(poll_interval_seconds)
        if interval < 60 or interval > 86400:
            raise ValueError("poll_interval_seconds は 60〜86400 です")
        set_setting("poll_interval_seconds", str(interval))
    return get_settings()
