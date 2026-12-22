"""Runtime configuration from environment variables."""

from __future__ import annotations

import os
from pathlib import Path

DEFAULT_DB_PATH = "/app/data/x-rss-reader.db"
DEFAULT_PORT = 8092
DEFAULT_POLL_INTERVAL = 600
SEED_FEED_URL = "https://s.cympfh.cc/rss"
USER_AGENT = "x-rss-reader/1.0 (+https://s.cympfh.cc/x)"

FEED_TIMEOUT_SECONDS = 15.0
FEED_MAX_BYTES = 5 * 1024 * 1024
OGP_TIMEOUT_SECONDS = 5.0
OGP_MAX_BYTES = 2 * 1024 * 1024
OGP_CONCURRENCY = 4

FEED_COLORS = (
    "#1d9bf0",
    "#f91880",
    "#00ba7c",
    "#ff7a00",
    "#7856ff",
    "#ffd400",
    "#f4212e",
    "#1d9bf0",
)


def db_path() -> str:
    return os.environ.get("DB_PATH", DEFAULT_DB_PATH)


def root_path() -> str:
    raw = os.environ.get("ROOT_PATH", "").strip()
    if not raw or raw == "/":
        return ""
    if not raw.startswith("/"):
        raw = "/" + raw
    return raw.rstrip("/")


def port() -> int:
    try:
        return int(os.environ.get("PORT", str(DEFAULT_PORT)))
    except ValueError:
        return DEFAULT_PORT


def disable_scheduler() -> bool:
    return os.environ.get("DISABLE_SCHEDULER", "").lower() in {"1", "true", "yes"}


def disable_startup_fetch() -> bool:
    return os.environ.get("DISABLE_STARTUP_FETCH", "").lower() in {"1", "true", "yes"}


def static_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "static"
