from pathlib import Path

from app.parser import parse_feed
from app.urls import InvalidURL, validate_http_url

STATIC = Path(__file__).resolve().parent.parent / "static"


def test_reject_non_http_urls():
    for url in (
        "javascript:alert(1)",
        "data:text/html,hi",
        "file:///etc/passwd",
        "ftp://example.com/rss",
        "https://localhost/rss",
        "",
    ):
        try:
            validate_http_url(url)
            raise AssertionError(f"should reject {url}")
        except InvalidURL:
            pass
    assert validate_http_url("https://s.cympfh.cc/rss") == "https://s.cympfh.cc/rss"


def test_api_rejects_unsafe_feed_url(client):
    res = client.post("/api/feeds", json={"url": "javascript:alert(1)"})
    assert res.status_code == 400
    res = client.post("/api/feeds", json={"url": "file:///etc/passwd"})
    assert res.status_code == 400


def test_parser_strips_html_payloads():
    xml = b"""<?xml version='1.0'?>
    <rss version='2.0'><channel><title>X</title>
    <item>
      <title>&lt;img src=x onerror=alert(1)&gt;Title</title>
      <guid>x1</guid>
      <link>https://example.com/x</link>
      <description>&lt;script&gt;alert(1)&lt;/script&gt;Hello</description>
    </item>
    </channel></rss>"""
    feed = parse_feed(xml)
    item = feed.items[0]
    assert "<" not in item.title
    assert "script" not in item.description.lower()
    assert "Hello" in item.description


def test_frontend_never_uses_localstorage_or_untrusted_innerhtml():
    for path in STATIC.rglob("*"):
        if path.suffix.lower() not in {".js", ".html", ".css"}:
            continue
        text = path.read_text(encoding="utf-8")
        assert "localStorage" not in text
        assert "sessionStorage" not in text
        if path.suffix == ".js":
            assert "innerHTML" not in text
            assert "insertAdjacentHTML" not in text
            assert "document.write" not in text


def test_timeline_json_does_not_need_html(client):
    from app import db
    from tests.conftest import insert_sample_items

    feed_id = db.list_feeds()[0]["id"]
    insert_sample_items(feed_id)
    item = client.get("/api/timeline").json()["items"][0]
    assert isinstance(item["title"], str)
    assert isinstance(item["description"], str)
