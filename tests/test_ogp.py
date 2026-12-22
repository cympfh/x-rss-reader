from pathlib import Path

from app.ogp import extract_ogp

FIXTURES = Path(__file__).parent / "fixtures"


def test_extract_ogp_resolves_relative_image():
    html = (FIXTURES / "ogp.html").read_bytes()
    ogp = extract_ogp(html, "https://example.com/articles/1")
    assert ogp["og_title"] == "OG Title"
    assert ogp["og_description"] == "OG Description"
    assert ogp["og_image"] == "https://example.com/images/cover.png"


def test_extract_ogp_falls_back_to_twitter_image_and_title():
    html = b"""
    <html><head>
      <title>Page Title</title>
      <meta name="twitter:image" content="https://cdn.example.com/a.jpg">
      <meta name="description" content="desc">
    </head></html>
    """
    ogp = extract_ogp(html, "https://example.com/")
    assert ogp["og_title"] == "Page Title"
    assert ogp["og_image"] == "https://cdn.example.com/a.jpg"
    assert ogp["og_description"] == "desc"


def test_extract_ogp_rejects_javascript_image():
    html = b'<html><head><meta property="og:image" content="javascript:alert(1)"></head></html>'
    ogp = extract_ogp(html, "https://example.com/")
    assert ogp["og_image"] == ""
