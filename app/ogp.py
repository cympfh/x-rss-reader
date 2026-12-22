"""Open Graph / Twitter card extraction."""

from __future__ import annotations

from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.parser import strip_html
from app.urls import is_http_url


def _meta(soup: BeautifulSoup, *keys: str) -> str:
    for key in keys:
        tag = soup.find("meta", attrs={"property": key}) or soup.find("meta", attrs={"name": key})
        if tag and tag.get("content"):
            return str(tag.get("content")).strip()
    return ""


def extract_ogp(html_bytes: bytes, page_url: str) -> dict[str, str]:
    soup = BeautifulSoup(html_bytes, "html.parser")
    title = strip_html(_meta(soup, "og:title", "twitter:title"))
    if not title and soup.title and soup.title.string:
        title = strip_html(soup.title.string)
    description = strip_html(_meta(soup, "og:description", "twitter:description", "description"))
    image = _meta(soup, "og:image", "og:image:url", "twitter:image", "twitter:image:src")
    if image:
        image = urljoin(page_url, image)
        if not is_http_url(image):
            image = ""
    return {
        "og_title": title[:300],
        "og_description": description[:500],
        "og_image": image[:2048],
    }
