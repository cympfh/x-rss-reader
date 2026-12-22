"""RSS 2.0 / Atom parser with tolerant fallbacks."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree as ET

from bs4 import BeautifulSoup

from app.urls import is_http_url

ATOM_NS = "http://www.w3.org/2005/Atom"
CONTENT_NS = "http://purl.org/rss/1.0/modules/content/"
DC_NS = "http://purl.org/dc/elements/1.1/"
RDF_NS = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
RSS1_NS = "http://purl.org/rss/1.0/"

_INVALID_XML_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_TAG_RE = re.compile(r"<[^>]+>")


@dataclass
class ParsedItem:
    guid: str
    title: str
    link: str
    description: str
    published_at: str | None


@dataclass
class ParsedFeed:
    title: str
    link: str
    items: list[ParsedItem] = field(default_factory=list)


class FeedParseError(ValueError):
    """Raised when a document cannot be interpreted as RSS or Atom."""


def strip_html(value: str | None) -> str:
    if not value:
        return ""
    soup = BeautifulSoup(value, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    text = soup.get_text(" ", strip=True)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def parse_datetime(value: str | None) -> str | None:
    if not value:
        return None
    raw = value.strip()
    if not raw:
        return None
    dt: datetime | None = None
    try:
        dt = parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError, OverflowError):
        dt = None
    if dt is None:
        iso = raw.replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(iso)
        except ValueError:
            dt = None
    if dt is None:
        for fmt in (
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d",
            "%Y/%m/%d %H:%M:%S",
            "%Y/%m/%d",
        ):
            try:
                dt = datetime.strptime(raw, fmt)
                break
            except ValueError:
                continue
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _local(tag: str) -> str:
    if tag.startswith("{"):
        return tag.rsplit("}", 1)[-1]
    return tag


def _child(el: ET.Element, *names: str) -> ET.Element | None:
    wanted = {n.lower() for n in names}
    for child in list(el):
        if _local(child.tag).lower() in wanted:
            return child
    return None


def _children(el: ET.Element, *names: str) -> list[ET.Element]:
    wanted = {n.lower() for n in names}
    return [child for child in list(el) if _local(child.tag).lower() in wanted]


def _text(el: ET.Element | None) -> str:
    if el is None:
        return ""
    parts = [el.text or ""]
    for child in list(el):
        parts.append(_text(child))
        if child.tail:
            parts.append(child.tail)
    return "".join(parts).strip()


def _attr(el: ET.Element, name: str) -> str:
    if name in el.attrib:
        return el.attrib[name]
    for key, value in el.attrib.items():
        if _local(key) == name:
            return value
    return ""


def _parse_xml(data: bytes) -> ET.Element:
    try:
        return ET.fromstring(data)
    except ET.ParseError:
        cleaned = _INVALID_XML_CHARS.sub("", data.decode("utf-8", errors="replace")).encode("utf-8")
        try:
            return ET.fromstring(cleaned)
        except ET.ParseError:
            soup = BeautifulSoup(cleaned, "html.parser")
            xml_root = soup.find(["rss", "feed", "rdf:rdf", "rdf"])
            if xml_root is None:
                # Last resort: wrap recovered markup.
                recovered = soup.decode()
                try:
                    return ET.fromstring(recovered.encode("utf-8"))
                except ET.ParseError as exc:
                    raise FeedParseError("フィード XML を解析できません") from exc
            try:
                return ET.fromstring(str(xml_root).encode("utf-8"))
            except ET.ParseError as exc:
                raise FeedParseError("フィード XML を解析できません") from exc


def _atom_link(entry: ET.Element) -> str:
    fallback = ""
    for link in _children(entry, "link"):
        href = _attr(link, "href") or _text(link)
        rel = (_attr(link, "rel") or "alternate").lower()
        if not href:
            continue
        if rel in {"alternate", ""}:
            return href.strip()
        if not fallback:
            fallback = href.strip()
    return fallback


def _rss_item(item: ET.Element) -> ParsedItem | None:
    title = strip_html(_text(_child(item, "title")))
    link = (_text(_child(item, "link")) or "").strip()
    guid_el = _child(item, "guid")
    guid = _text(guid_el).strip() if guid_el is not None else ""
    description = _text(_child(item, "description"))
    encoded = _child(item, "encoded")
    if not description and encoded is not None:
        description = _text(encoded)
    description = strip_html(description)
    published = parse_datetime(
        _text(_child(item, "pubDate", "pubdate", "date", "published", "updated"))
    )
    if not guid:
        guid = link or f"{title}|{published or ''}"
    if not guid:
        return None
    if link and not is_http_url(link):
        link = ""
    if not title:
        title = description[:80] or "(無題)"
    return ParsedItem(
        guid=guid[:1024],
        title=title[:500],
        link=link[:2048],
        description=description[:4000],
        published_at=published,
    )


def _atom_item(entry: ET.Element) -> ParsedItem | None:
    title = strip_html(_text(_child(entry, "title")))
    link = _atom_link(entry)
    guid = _text(_child(entry, "id")).strip() or link
    summary = _text(_child(entry, "summary")) or _text(_child(entry, "content"))
    description = strip_html(summary)
    published = parse_datetime(
        _text(_child(entry, "published")) or _text(_child(entry, "updated"))
    )
    if not guid:
        guid = f"{title}|{published or ''}"
    if not guid:
        return None
    if link and not is_http_url(link):
        link = ""
    if not title:
        title = description[:80] or "(無題)"
    return ParsedItem(
        guid=guid[:1024],
        title=title[:500],
        link=link[:2048],
        description=description[:4000],
        published_at=published,
    )


def parse_feed(data: bytes) -> ParsedFeed:
    if not data or not data.strip():
        raise FeedParseError("空のフィードです")
    root = _parse_xml(data)
    tag = _local(root.tag).lower()

    if tag == "rss" or _child(root, "channel") is not None:
        channel = _child(root, "channel")
        if channel is None:
            raise FeedParseError("RSS channel がありません")
        title = strip_html(_text(_child(channel, "title"))) or "RSS"
        link = (_text(_child(channel, "link")) or "").strip()
        items = []
        for item_el in _children(channel, "item"):
            parsed = _rss_item(item_el)
            if parsed:
                items.append(parsed)
        return ParsedFeed(title=title[:200], link=link, items=items)

    if tag == "feed":
        title = strip_html(_text(_child(root, "title"))) or "Atom"
        link = _atom_link(root)
        items = []
        for entry in _children(root, "entry"):
            parsed = _atom_item(entry)
            if parsed:
                items.append(parsed)
        return ParsedFeed(title=title[:200], link=link, items=items)

    if tag in {"rdf", "rdf:rdf"}:
        title = "RSS"
        link = ""
        channel = _child(root, "channel")
        if channel is not None:
            title = strip_html(_text(_child(channel, "title"))) or title
            link = (_text(_child(channel, "link")) or "").strip()
        items = []
        for item_el in _children(root, "item"):
            parsed = _rss_item(item_el)
            if parsed:
                items.append(parsed)
        if not items and channel is None:
            raise FeedParseError("対応していないフィード形式です")
        return ParsedFeed(title=title[:200], link=link, items=items)

    raise FeedParseError("RSS 2.0 / Atom 以外の文書です")
