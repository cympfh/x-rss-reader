from app.config import SEED_FEED_URL
from tests.conftest import insert_sample_items
from app import db


def test_healthz(client):
    res = client.get("/healthz")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_bootstrap_includes_seed_feed(client):
    res = client.get("/api/bootstrap")
    assert res.status_code == 200
    data = res.json()
    assert data["settings"]["theme"] == "dark"
    assert any(feed["url"] == SEED_FEED_URL for feed in data["feeds"])


def test_feed_crud_and_refresh(client, rss_xml, monkeypatch):
    async def fake_fetch(url, **kwargs):
        return rss_xml, "application/rss+xml", url

    monkeypatch.setattr("app.scheduler.fetch_bytes", fake_fetch)

    created = client.post(
        "/api/feeds",
        json={"url": "https://example.com/feed.xml", "custom_title": "Example", "color": "#ff7a00"},
    )
    assert created.status_code == 200, created.text
    feed = created.json()["feed"]
    assert feed["custom_title"] == "Example"
    assert feed["title"] == "Sample RSS"
    assert feed["color"] == "#ff7a00"
    feed_id = feed["id"]

    listed = client.get("/api/feeds").json()["feeds"]
    assert any(f["id"] == feed_id for f in listed)

    patched = client.patch(f"/api/feeds/{feed_id}", json={"custom_title": "Renamed", "enabled": False})
    assert patched.status_code == 200
    assert patched.json()["feed"]["display_title"] == "Renamed"
    assert patched.json()["feed"]["enabled"] is False

    enabled = client.patch(f"/api/feeds/{feed_id}", json={"enabled": True})
    assert enabled.json()["feed"]["enabled"] is True

    refreshed = client.post(f"/api/feeds/{feed_id}/refresh")
    assert refreshed.status_code == 200
    timeline = client.get("/api/timeline", params={"feed_id": feed_id}).json()
    assert len(timeline["items"]) == 2

    deleted = client.delete(f"/api/feeds/{feed_id}")
    assert deleted.status_code == 200
    assert client.get(f"/api/feeds").json()["feeds"]
    assert all(f["id"] != feed_id for f in client.get("/api/feeds").json()["feeds"])


def test_duplicate_feed_rejected(client, rss_xml, monkeypatch):
    async def fake_fetch(url, **kwargs):
        return rss_xml, "application/rss+xml", url

    monkeypatch.setattr("app.scheduler.fetch_bytes", fake_fetch)
    payload = {"url": "https://example.com/dup.xml"}
    assert client.post("/api/feeds", json=payload).status_code == 200
    again = client.post("/api/feeds", json=payload)
    assert again.status_code == 409


def test_timeline_uses_feed_display_title(client):
    feed_id = db.list_feeds()[0]["id"]
    insert_sample_items(feed_id)
    item = client.get("/api/timeline").json()["items"][0]
    assert item["title"] == "Alpha manga"
    assert item["feed_title"] == "web-manga-check"
    assert item["feed_title"] != item["title"]


def test_timeline_filter_search_pagination(client):
    feed_id = db.list_feeds()[0]["id"]
    insert_sample_items(feed_id)

    page1 = client.get("/api/timeline", params={"limit": 2}).json()
    assert len(page1["items"]) == 2
    assert page1["has_more"] is True
    assert page1["items"][0]["title"] == "Alpha manga"

    page2 = client.get("/api/timeline", params={"limit": 2, "cursor": page1["next_cursor"]}).json()
    assert len(page2["items"]) == 1
    assert page2["items"][0]["title"] == "Gamma news"
    assert page2["has_more"] is False

    filtered = client.get("/api/timeline", params={"feed_id": feed_id}).json()
    assert len(filtered["items"]) == 3

    searched = client.get("/api/timeline", params={"q": "cats"}).json()
    assert len(searched["items"]) == 1
    assert searched["items"][0]["title"] == "Gamma news"


def test_bookmark_toggle_and_bookmarks_view(client):
    feed_id = db.list_feeds()[0]["id"]
    insert_sample_items(feed_id)
    item_id = client.get("/api/timeline").json()["items"][0]["id"]

    on = client.post(f"/api/items/{item_id}/bookmark")
    assert on.status_code == 200
    assert on.json()["bookmarked"] is True

    bookmarks = client.get("/api/timeline", params={"bookmarks": True}).json()
    assert len(bookmarks["items"]) == 1
    assert bookmarks["items"][0]["id"] == item_id
    assert bookmarks["items"][0]["bookmarked"] is True

    off = client.post(f"/api/items/{item_id}/bookmark")
    assert off.json()["bookmarked"] is False
    bookmarks = client.get("/api/timeline", params={"bookmarks": True}).json()
    assert bookmarks["items"] == []


def test_settings_persist_server_side(client):
    saved = client.put("/api/settings", json={"theme": "light", "poll_interval_seconds": 120})
    assert saved.status_code == 200
    assert saved.json() == {"theme": "light", "poll_interval_seconds": 120}

    loaded = client.get("/api/settings")
    assert loaded.json()["theme"] == "light"
    assert loaded.json()["poll_interval_seconds"] == 120

    bad = client.put("/api/settings", json={"theme": "dim"})
    assert bad.status_code == 400


def test_refresh_all(client, rss_xml, monkeypatch):
    async def fake_fetch(url, **kwargs):
        return rss_xml, "application/rss+xml", url

    monkeypatch.setattr("app.scheduler.fetch_bytes", fake_fetch)
    res = client.post("/api/refresh")
    assert res.status_code == 200
    timeline = client.get("/api/timeline").json()
    assert len(timeline["items"]) == 2


def test_atom_refresh(client, atom_xml, monkeypatch):
    async def fake_fetch(url, **kwargs):
        return atom_xml, "application/atom+xml", url

    monkeypatch.setattr("app.scheduler.fetch_bytes", fake_fetch)
    created = client.post("/api/feeds", json={"url": "https://example.com/atom.xml"})
    assert created.status_code == 200
    feed_id = created.json()["feed"]["id"]
    items = client.get("/api/timeline", params={"feed_id": feed_id}).json()["items"]
    assert {item["guid"] for item in items} == {"atom-1", "atom-2"}


def test_index_and_static(client):
    index = client.get("/")
    assert index.status_code == 200
    assert "x-rss-reader" in index.text
    css = client.get("/static/css/app.css")
    assert css.status_code == 200
    js = client.get("/static/js/app.js")
    assert js.status_code == 200
