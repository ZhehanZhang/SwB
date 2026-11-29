"""Telegram's Bot API. Its credential is in the URL, so requests bypass httpx's client-level URL logging."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

import httpx

from .. import BlockError


class TelegramError(BlockError):
    def __init__(self, method: str, reason: str, *, code: int | None = None, retry_after: int | None = None,
                 credential_rejected: bool = False):
        super().__init__(f"Telegram {method}: {reason}")
        self.method = method
        self.code, self.retry_after = code, retry_after
        self.credential_rejected = credential_rejected


class BotAPI:
    def __init__(self, transport: httpx.AsyncBaseTransport | None, credential_result: Callable[[str, bool], None]):
        self._transport = transport if transport is not None else httpx.AsyncHTTPTransport(trust_env=False)
        self._credential_result = credential_result

    async def aclose(self) -> None:
        await self._transport.aclose()

    async def _request(self, token: str, method: str, **payload: Any) -> Any:
        timeout = httpx.Timeout(10, read=60 if method == "getUpdates" else 10)
        request = httpx.Request("POST", f"https://api.telegram.org/bot{token}/{method}",
                                extensions={"timeout": timeout.as_dict()}, **payload)
        try:
            response = await self._transport.handle_async_request(request)
            try:
                await response.aread()
            finally:
                await response.aclose()
        except httpx.HTTPError:
            response = None
        if response is None:
            raise TelegramError(method, "network request failed")

        try:
            data = response.json()
        except ValueError:
            data = None
        status = response.status_code
        if not isinstance(data, dict):
            data = {}
        if 200 <= status < 300 and data.get("ok") is True and "result" in data:
            self._credential_result(token, True)
            return data["result"]
        code = data.get("error_code")
        code = code if type(code) is int and 400 <= code <= 599 and status not in (401, 404, 409, 429) else status
        details = data.get("parameters")
        delay = details.get("retry_after") if isinstance(details, dict) else None
        if 400 <= code <= 599:
            auth_code = code if 200 <= status < 300 and data.get("ok") is False else status
            rejected = auth_code == 401 or (auth_code == 404 and method == "getMe")
            if rejected:
                self._credential_result(token, False)
            raise TelegramError(method, f"API error {code}", code=code,
                                retry_after=delay if code == 429 and type(delay) is int and delay >= 0 else None,
                                credential_rejected=rejected)
        raise TelegramError(method, "invalid API response")

    async def call(self, token: str, method: str, *, retry: bool = True, **params: Any) -> Any:
        try:
            return await self._request(token, method, json=params)
        except TelegramError as exc:
            if not retry or exc.code != 429:
                raise
            delay = exc.retry_after
        await asyncio.sleep(delay if delay is not None else 1)
        return await self._request(token, method, json=params)

    async def multipart(self, token: str, method: str, *, data: dict[str, str], files: dict[str, tuple[str, bytes, str]]) -> Any:
        return await self._request(token, method, data=data, files=files)
