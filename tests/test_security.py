import asyncio
import ipaddress
from pathlib import Path

import httpx
import pytest

from app import fetch as fetch_mod
from app.fetch import FetchError, fetch_bytes
from app.parser import parse_feed
from app.urls import InvalidURL, ensure_public_http_url, validate_http_url

STATIC = Path(__file__).resolve().parent.parent / "static"

BLOCKED_URLS = (
    "http://127.0.0.1/rss",
    "http://[::ffff:127.0.0.1]/rss",
    "http://2130706433/rss",
    "http://0x7f000001/rss",
    "http://0.0.0.0/rss",
    "http://172.17.0.1/rss",
    "http://169.254.169.254/latest/meta-data",
    "http://100.64.0.1/rss",
)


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
    assert ensure_public_http_url("https://s.cympfh.cc/rss") == "https://s.cympfh.cc/rss"


@pytest.mark.parametrize("url", BLOCKED_URLS)
def test_reject_non_public_addresses(url):
    with pytest.raises(InvalidURL):
        ensure_public_http_url(url)


def test_hostname_resolving_to_loopback_is_rejected(monkeypatch):
    monkeypatch.setattr(
        "app.urls.resolve_host_ips",
        lambda host: [ipaddress.ip_address("127.0.0.1")],
    )
    with pytest.raises(InvalidURL):
        ensure_public_http_url("https://evil.example/rss")


def test_allow_private_fetch_is_opt_in(monkeypatch):
    monkeypatch.setenv("X_RSS_ALLOW_PRIVATE_FETCH", "1")
    assert ensure_public_http_url("http://127.0.0.1/rss") == "http://127.0.0.1/rss"


def test_api_rejects_unsafe_feed_url(client):
    res = client.post("/api/feeds", json={"url": "javascript:alert(1)"})
    assert res.status_code == 400
    res = client.post("/api/feeds", json={"url": "file:///etc/passwd"})
    assert res.status_code == 400
    res = client.post("/api/feeds", json={"url": "http://127.0.0.1/rss"})
    assert res.status_code == 400
    res = client.post("/api/feeds", json={"url": "http://169.254.169.254/latest/meta-data"})
    assert res.status_code == 400


def test_redirect_from_public_url_to_internal_ip(monkeypatch):
    from app.urls import resolve_host_ips as real_resolve

    def fake_resolve(host: str):
        if host == "example.com":
            return [ipaddress.ip_address("1.1.1.1")]
        return real_resolve(host)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "example.com":
            return httpx.Response(302, headers={"Location": "http://127.0.0.1/secret"})
        return httpx.Response(200, content=b"should-not-fetch")

    monkeypatch.setattr("app.urls.resolve_host_ips", fake_resolve)
    monkeypatch.setattr(fetch_mod, "_transport", httpx.MockTransport(handler))

    with pytest.raises(FetchError, match="リダイレクト先"):
        asyncio.run(fetch_bytes("https://example.com/start", timeout=5, max_bytes=1024))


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
