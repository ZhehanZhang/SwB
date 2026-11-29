from __future__ import annotations

import asyncio
import json
import math
from collections.abc import AsyncIterator, Callable
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import quote, unquote

import httpx

from .. import BlockError

API_URL = "https://api.conductor.build/v0"
REQUEST_TIMEOUT = 10
MAX_RETRY_DELAY = 3600
PAGE_SIZE = 100
MAX_PAGES = 100
MAX_RESPONSE = 8 * 1024 * 1024


class ConductorError(BlockError):
    def __init__(self, reason: str, *, retryable: bool = False, retry_at: float = 0):
        super().__init__(reason)
        self.retryable = retryable
        self.retry_at = retry_at


def segment(value: str) -> str:
    if not value or value in (".", "..") or len(value) > 200 or any(not c.isprintable() or c.isspace() for c in value):
        raise ConductorError("Invalid Conductor identifier.")
    return quote(value, safe="")


def field(row: dict[str, Any], name: str) -> str:
    value = row.get(name)
    if not isinstance(value, str) or not value:
        raise ConductorError("Conductor returned an incomplete response.")
    return value


def _retry_delay(value: str, now: float) -> float:
    try:
        delay = float(value)
    except ValueError:
        try:
            delay = max(0, parsedate_to_datetime(value).timestamp() - now)
        except (ValueError, OverflowError, TypeError):
            return 60
    return min(delay, MAX_RETRY_DELAY) if math.isfinite(delay) and delay >= 0 else 60


class ConductorAPI:
    def __init__(self, key: Callable[[], str | None], clock: Callable[[], float], transport: httpx.AsyncBaseTransport | None):
        self.key, self.clock = key, clock
        self.retry_at = 0.0
        self.http = httpx.AsyncClient(base_url=API_URL, headers={"User-Agent": "SwB Conductor Cloud"},
                                      transport=transport, timeout=REQUEST_TIMEOUT, trust_env=False)

    async def request(self, method: str, path: str, *, params: dict[str, Any] | None = None,
                      body: dict[str, Any] | None = None) -> dict[str, Any]:
        key = self.key()
        if not key:
            raise ConductorError("Connect a Conductor API key.")
        if key in unquote(path) or any(key in str(value) for value in (params or {}).values()):
            raise ConductorError("Conductor credentials cannot be used as an identifier.")
        if self.clock() < self.retry_at:
            raise ConductorError("Conductor is rate limiting requests.", retryable=True, retry_at=self.retry_at)
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT):
                async with self.http.stream(method, path, headers={"Authorization": f"Bearer {key}"}, params=params, json=body) as response:
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        data.extend(chunk)
                        if len(data) > MAX_RESPONSE:
                            raise ConductorError("The Conductor response is too large.")
        except (TimeoutError, httpx.TimeoutException):
            raise ConductorError("The Conductor request timed out.", retryable=True) from None
        except (httpx.RequestError, UnicodeError, ValueError):
            raise ConductorError("The Conductor API could not be reached.", retryable=True) from None
        try:
            payload = json.loads(data)
        except (ValueError, RecursionError):
            payload = None
        if not response.is_success:
            status = response.status_code
            retryable = status in (408, 429) or status >= 500
            if status == 429 or status == 503 and "Retry-After" in response.headers:
                now = self.clock()
                self.retry_at = max(self.retry_at, now + _retry_delay(response.headers.get("Retry-After", ""), now))
            reason = payload.get("userMessage") if isinstance(payload, dict) else None
            if isinstance(payload, dict):
                retryable |= payload.get("retryable") is True
            reason = " ".join(reason.replace(key, "[redacted]").split())[:200] if isinstance(reason, str) else ""
            raise ConductorError(reason or f"Conductor returned HTTP {status}.", retryable=retryable, retry_at=self.retry_at)
        if not isinstance(payload, dict):
            raise ConductorError("Conductor returned invalid JSON.")
        if not (method == "GET" and path.endswith("/messages")) and key in json.dumps(payload, ensure_ascii=False):
            raise ConductorError("Conductor returned an unsafe response.")
        return payload

    async def rows(self, path: str, *, after: str | None = None) -> AsyncIterator[dict[str, Any]]:
        offset = 0
        for _ in range(MAX_PAGES):
            params = {"offset": offset} if after is None else {"after": after}
            page = await self.request("GET", path, params={"limit": PAGE_SIZE, **params})
            rows, more, at = page.get("data"), page.get("hasMore"), page.get("offset")
            if (not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows)
                    or type(more) is not bool or type(at) is not int or at < 0):
                raise ConductorError("Conductor returned an invalid page.")
            for row in rows:
                yield row
            if not more:
                return
            if not rows:
                break
            if after is None:
                offset = at + len(rows)
            else:
                cursor = field(rows[-1], "id")
                if cursor == after:
                    break
                after = cursor
        raise ConductorError("Conductor pagination could not finish.")
