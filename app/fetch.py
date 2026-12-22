"""HTTP fetching with timeouts, size limits, and scheme checks."""

from __future__ import annotations

import httpx

from app.config import USER_AGENT
from app.urls import InvalidURL, validate_http_url


class FetchError(RuntimeError):
    """Raised when a remote document cannot be retrieved safely."""


async def fetch_bytes(
    url: str,
    *,
    timeout: float,
    max_bytes: int,
    accept: str = "*/*",
) -> tuple[bytes, str, str]:
    safe_url = validate_http_url(url)
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": accept,
    }
    try:
        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=httpx.Timeout(timeout),
            headers=headers,
            max_redirects=5,
        ) as client:
            async with client.stream("GET", safe_url) as response:
                final_url = str(response.url)
                try:
                    validate_http_url(final_url)
                except InvalidURL as exc:
                    raise FetchError("リダイレクト先 URL が不正です") from exc
                if response.status_code >= 400:
                    raise FetchError(f"HTTP {response.status_code}")
                chunks: list[bytes] = []
                total = 0
                async for chunk in response.aiter_bytes():
                    total += len(chunk)
                    if total > max_bytes:
                        raise FetchError("レスポンスがサイズ上限を超えています")
                    chunks.append(chunk)
                content_type = response.headers.get("content-type", "")
                return b"".join(chunks), content_type, final_url
    except FetchError:
        raise
    except InvalidURL:
        raise
    except httpx.TimeoutException as exc:
        raise FetchError("タイムアウトしました") from exc
    except httpx.HTTPError as exc:
        raise FetchError(f"取得に失敗しました: {exc}") from exc
