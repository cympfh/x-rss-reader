"""HTTP fetching with timeouts, size limits, redirect checks, and SSRF protection."""

from __future__ import annotations

import time
from urllib.parse import urljoin

import httpx

from app.config import USER_AGENT
from app.urls import InvalidURL, ensure_public_http_url

MAX_REDIRECTS = 5
REDIRECT_STATUSES = {301, 302, 303, 307, 308}

# Tests may inject an httpx transport. Production leaves this as None.
_transport: httpx.BaseTransport | None = None


class FetchError(RuntimeError):
    """Raised when a remote document cannot be retrieved safely."""


def _remaining(deadline: float) -> float:
    left = deadline - time.monotonic()
    if left <= 0:
        raise FetchError("タイムアウトしました")
    return left


async def fetch_bytes(
    url: str,
    *,
    timeout: float,
    max_bytes: int,
    accept: str = "*/*",
) -> tuple[bytes, str, str]:
    current = ensure_public_http_url(url)
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": accept,
    }
    deadline = time.monotonic() + timeout
    client_kwargs: dict = {
        "follow_redirects": False,
        "timeout": httpx.Timeout(timeout),
        "headers": headers,
    }
    if _transport is not None:
        client_kwargs["transport"] = _transport
    try:
        async with httpx.AsyncClient(**client_kwargs) as client:
            for _hop in range(MAX_REDIRECTS + 1):
                remaining = _remaining(deadline)
                async with client.stream(
                    "GET",
                    current,
                    timeout=httpx.Timeout(remaining),
                ) as response:
                    if response.status_code in REDIRECT_STATUSES:
                        location = response.headers.get("location")
                        if not location:
                            raise FetchError("リダイレクト先がありません")
                        next_url = urljoin(str(response.url), location)
                        try:
                            current = ensure_public_http_url(next_url)
                        except InvalidURL as exc:
                            raise FetchError("リダイレクト先 URL が不正です") from exc
                        continue
                    if response.status_code >= 400:
                        raise FetchError(f"HTTP {response.status_code}")
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in response.aiter_bytes():
                        _remaining(deadline)
                        total += len(chunk)
                        if total > max_bytes:
                            raise FetchError("レスポンスがサイズ上限を超えています")
                        chunks.append(chunk)
                    content_type = response.headers.get("content-type", "")
                    return b"".join(chunks), content_type, str(response.url)
            raise FetchError("リダイレクトが多すぎます")
    except FetchError:
        raise
    except InvalidURL:
        raise
    except httpx.TimeoutException as exc:
        raise FetchError("タイムアウトしました") from exc
    except httpx.HTTPError as exc:
        raise FetchError(f"取得に失敗しました: {exc}") from exc
