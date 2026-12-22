from app import db
from app.config import SEED_FEED_URL
from app.parser import ParsedItem
from tests.conftest import insert_sample_items


def test_init_seeds_default_feed(db_file):
    feeds = db.list_feeds()
    assert len(feeds) == 1
    assert feeds[0]["url"] == SEED_FEED_URL
    assert db.get_setting("initial_seeded") == "1"
    settings = db.get_settings()
    assert settings["theme"] == "dark"
    assert settings["poll_interval_seconds"] == 600


def test_seed_is_idempotent_and_not_recreated(db_file):
    db.init_db()
    db.init_db()
    feeds = db.list_feeds()
    assert len(feeds) == 1
    db.delete_feed(feeds[0]["id"])
    assert db.list_feeds() == []
    db.init_db()
    assert db.list_feeds() == []
    assert db.get_setting("initial_seeded") == "1"


def test_wal_mode(db_file):
    row = db.query_one("PRAGMA journal_mode")
    assert str(row[0]).lower() == "wal"


def test_item_dedup_by_feed_and_guid(db_file):
    feed_id = db.list_feeds()[0]["id"]
    item = ParsedItem("same", "One", "https://example.com/1", "d", "2026-12-22T00:00:00Z")
    assert db.upsert_items(feed_id, [item]) == 1
    item2 = ParsedItem("same", "One updated", "https://example.com/1", "d2", "2026-12-22T00:00:00Z")
    assert db.upsert_items(feed_id, [item2]) == 0
    timeline = db.list_timeline()
    assert len(timeline["items"]) == 1
    assert timeline["items"][0]["title"] == "One updated"


def test_cascade_delete_removes_items_and_bookmarks(db_file):
    feed_id = db.list_feeds()[0]["id"]
    insert_sample_items(feed_id)
    item_id = db.list_timeline()["items"][0]["id"]
    db.toggle_bookmark(item_id)
    db.delete_feed(feed_id)
    assert db.query("SELECT * FROM items") == []
    assert db.query("SELECT * FROM bookmarks") == []
