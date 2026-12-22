from app.parser import parse_datetime, parse_feed, strip_html


def test_parse_rss2(rss_xml):
    feed = parse_feed(rss_xml)
    assert feed.title == "Sample RSS"
    assert len(feed.items) == 2
    first = feed.items[0]
    assert first.guid == "rss-1"
    assert first.title == "Hello World"
    assert first.link == "https://example.com/hello"
    assert "script" not in first.description.lower()
    assert "Safe excerpt" in first.description
    assert first.published_at == "2026-12-22T10:07:30Z"
    assert feed.items[1].published_at == "2026-12-21T00:00:00Z"


def test_parse_atom(atom_xml):
    feed = parse_feed(atom_xml)
    assert feed.title == "Sample Atom"
    assert len(feed.items) == 2
    assert feed.items[0].guid == "atom-1"
    assert feed.items[0].link == "https://example.com/atom-one"
    assert feed.items[0].description == "Atom excerpt"
    assert feed.items[0].published_at == "2026-12-22T01:02:03Z"
    assert feed.items[1].published_at == "2026-12-19T15:00:00Z"


def test_strip_html_and_dates():
    assert strip_html("<p>Hi<br>there</p>") == "Hi there"
    assert parse_datetime("Tue, 22 Dec 2026 10:07:30 +0000") == "2026-12-22T10:07:30Z"
    assert parse_datetime("2026-12-22T10:07:30Z") == "2026-12-22T10:07:30Z"
    assert parse_datetime("not-a-date") is None


def test_tolerant_invalid_chars():
    raw = b"<?xml version='1.0'?><rss version='2.0'><channel><title>T</title><item><title>A\x00B</title><guid>g</guid></item></channel></rss>"
    feed = parse_feed(raw)
    assert feed.items[0].guid == "g"
