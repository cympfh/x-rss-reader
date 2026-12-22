"""HTTP/HTTPS URL validation and SSRF protection."""

from __future__ import annotations

import ipaddress
import os
import socket
from urllib.parse import urlparse, urlunparse

CGNAT_V4 = ipaddress.ip_network("100.64.0.0/10")


class InvalidURL(ValueError):
    """Raised when a URL is not a safe http(s) URL."""


def allow_private_fetch() -> bool:
    """Test-only escape hatch. Never enable this in production."""
    return os.environ.get("X_RSS_ALLOW_PRIVATE_FETCH", "").lower() in {"1", "true", "yes"}


def validate_http_url(url: str, *, field: str = "url") -> str:
    """Validate scheme/host syntax. Does not resolve DNS."""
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
    cleaned = urlunparse(
        (parsed.scheme, parsed.netloc, parsed.path or "/", parsed.params, parsed.query, "")
    )
    return cleaned


def ensure_public_http_url(url: str, *, field: str = "url") -> str:
    """Validate an http(s) URL and reject hosts that resolve to non-public IPs."""
    cleaned = validate_http_url(url, field=field)
    if allow_private_fetch():
        return cleaned
    host = urlparse(cleaned).hostname
    if not host:
        raise InvalidURL("URL のホスト名が不正です")
    for ip in resolve_host_ips(host):
        if not is_global_ip(ip):
            raise InvalidURL("プライベートまたは予約済みアドレスへのアクセスはできません")
    return cleaned


def resolve_host_ips(host: str) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    literal = parse_ip_literal(host)
    if literal is not None:
        return [literal]
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise InvalidURL("ホスト名を解決できません") from exc
    ips: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    seen: set[str] = set()
    for info in infos:
        raw = info[4][0]
        try:
            ip = ipaddress.ip_address(raw)
        except ValueError:
            continue
        key = str(ip)
        if key in seen:
            continue
        seen.add(key)
        ips.append(ip)
    if not ips:
        raise InvalidURL("ホスト名を解決できません")
    return ips


def parse_ip_literal(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    candidate = host.strip()
    if candidate.startswith("[") and candidate.endswith("]"):
        candidate = candidate[1:-1]
    try:
        return ipaddress.ip_address(candidate)
    except ValueError:
        pass
    value: int | None = None
    lowered = candidate.lower()
    try:
        if lowered.startswith("0x"):
            value = int(lowered, 16)
        elif candidate.isdigit():
            value = int(candidate, 10)
    except ValueError:
        value = None
    if value is not None and 0 <= value <= 0xFFFFFFFF:
        return ipaddress.IPv4Address(value)
    return None


def unwrap_ip(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    return ip


def is_global_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    addr = unwrap_ip(ip)
    if (
        addr.is_loopback
        or addr.is_private
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
        or not addr.is_global
    ):
        return False
    if isinstance(addr, ipaddress.IPv4Address) and addr in CGNAT_V4:
        return False
    return True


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
