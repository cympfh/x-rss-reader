from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

os.environ["DISABLE_SCHEDULER"] = "1"
os.environ["DISABLE_STARTUP_FETCH"] = "1"

from app import db  # noqa: E402
from app.main import app  # noqa: E402
from app.parser import ParsedItem  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def db_file(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    monkeypatch.setenv("DB_PATH", str(path))
    monkeypatch.setenv("DISABLE_SCHEDULER", "1")
    monkeypatch.setenv("DISABLE_STARTUP_FETCH", "1")
    db.close()
    db.init_db()
    yield path
    db.close()


@pytest.fixture
def client(db_file):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def rss_xml() -> bytes:
    return (FIXTURES / "rss2.xml").read_bytes()


@pytest.fixture
def atom_xml() -> bytes:
    return (FIXTURES / "atom.xml").read_bytes()


def insert_sample_items(feed_id: int) -> None:
    db.upsert_items(
        feed_id,
        [
            ParsedItem(
                guid="g1",
                title="Alpha manga",
                link="https://example.com/alpha",
                description="first excerpt",
                published_at="2026-12-22T10:00:00Z",
            ),
            ParsedItem(
                guid="g2",
                title="Beta story",
                link="https://example.com/beta",
                description="second excerpt",
                published_at="2026-12-21T10:00:00Z",
            ),
            ParsedItem(
                guid="g3",
                title="Gamma news",
                link="https://example.com/gamma",
                description="third excerpt about cats",
                published_at="2026-12-20T10:00:00Z",
            ),
        ],
    )
