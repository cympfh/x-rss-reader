"""HTTP/HTTPS URL validation."""

from __future__ import annotations

from urllib.parse import urlparse, urlunparse


class InvalidURL(ValueError):
    """Raised when a URL is not a safe http(s) URL."""


def validate_http_url(url: str, *, field: str = "url") -> str:
    if not isinstance(url, str):
        raise InvalidURL(f"{field} が不正です")
    candidate = url.strip()
    if not candidate:
        raise InvalidURL(f"{field} を入力してください")
    if len(candidate) > 2048:
        raise InvalidURL(f"{field} が長すぎます")
    parsed = urlparse(candidate)
    if parsed.scheme not in {"http", "https"}:
        raise InvalidURL("URL は http または https のみ対応しています")
    if not parsed.netloc or not parsed.hostname:
        raise InvalidURL("URL のホスト名が不正です")
    if parsed.username or parsed.password:
        raise InvalidURL("認証情報付き URL は使えません")
    host = parsed.hostname.lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".localhost"):
        raise InvalidURL("ローカルホストの URL は使えません")
    # Rebuild without fragments so stored URLs stay stable.
    cleaned = urlunparse(
        (parsed.scheme, parsed.netloc, parsed.path or "/", parsed.params, parsed.query, "")
    )
    return cleaned


def domain_of(url: str | None) -> str:
    if not url:
        return ""
    try:
        host = urlparse(url).hostname or ""
    except ValueError:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def is_http_url(url: str | None) -> bool:
    if not url:
        return False
    try:
        validate_http_url(url)
        return True
    except InvalidURL:
        return False
