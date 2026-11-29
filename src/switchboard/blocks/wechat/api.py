"""Tencent's published iLink bot API.

Use the HTTPX transport directly to avoid client-level URL logging. Suppress
httpcore wire traces only during iLink requests because they include headers.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import re
import secrets
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

import httpx

from ... import USER_AGENT
from .. import BlockError

DEFAULT_BASE_URL = "https://ilinkai.weixin.qq.com"
_CHANNEL_VERSION = "2.4.10"
_CLIENT_VERSION = (2 << 16) | (4 << 8) | 10
_WEIXIN_HOST = re.compile(
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*weixin\.qq\.com",
    re.ASCII | re.IGNORECASE,
)
_PRIVATE_IO = ContextVar("wechat_private_io", default=False)


class _WireLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return not _PRIVATE_IO.get()


_WIRE_LOG_FILTER = _WireLogFilter()


def _valid_host(host: str) -> bool:
    return isinstance(host, str) and len(host) <= 253 and _WEIXIN_HOST.fullmatch(host) is not None


def valid_base_url(url: str) -> bool:
    if not isinstance(url, str):
        return False
    scheme, sep, host = url.partition("://")
    return bool(sep) and scheme.lower() == "https" and _valid_host(host.removesuffix("/"))


@dataclass(frozen=True)
class Session:
    token: str = field(repr=False)
    bot_id: str
    owner_id: str
    base_url: str


class WeChatError(BlockError):
    def __init__(
        self, message: str = "WeChat request failed", *, code: int | None = None, status_code: int | None = None
    ):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class WeChatTimeout(WeChatError):
    pass


class WeChatAPI:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self._transport = transport if transport is not None else httpx.AsyncHTTPTransport(trust_env=False)
        for logger in ("httpx", "httpcore.connection", "httpcore.http11", "httpcore.http2", "httpcore.proxy", "httpcore.socks"):
            logging.getLogger(logger).addFilter(_WIRE_LOG_FILTER)

    async def aclose(self) -> None:
        marker = _PRIVATE_IO.set(True)
        try:
            await self._transport.aclose()
        except Exception:
            pass
        else:
            return
        finally:
            _PRIVATE_IO.reset(marker)
        raise WeChatError("WeChat transport close failed")

    async def qr_start(self) -> dict[str, Any]:
        data = await self._request(
            "POST", DEFAULT_BASE_URL, "get_bot_qrcode", timeout=15,
            params={"bot_type": "3"}, body={"local_token_list": []},
        )
        if not all(isinstance(data.get(key), str) and data[key] for key in ("qrcode", "qrcode_img_content")):
            raise WeChatError("Invalid WeChat QR response")
        return data

    async def qr_status(self, qrcode: str, host: str | None = None, pin: str | None = None) -> dict[str, Any]:
        if host is not None and not _valid_host(host):
            raise WeChatError("Invalid WeChat redirect host")
        params = {"qrcode": qrcode}
        if pin:
            params["verify_code"] = pin
        data = await self._request(
            "GET", DEFAULT_BASE_URL if host is None else f"https://{host}", "get_qrcode_status",
            timeout=35, params=params,
        )
        if not isinstance(data.get("status"), str) or not data["status"]:
            raise WeChatError("Invalid WeChat QR status response")
        return data

    async def updates(self, session: Session, cursor: str, timeout_ms: int) -> dict[str, Any]:
        return await self._bot_post(session, "getupdates", timeout_ms / 1000, {"get_updates_buf": cursor})

    async def send(self, session: Session, context_token: str, text: str) -> str:
        client_id = f"swb-{uuid4().hex}"
        await self._bot_post(session, "sendmessage", 15, {
            "msg": {
                "from_user_id": "",
                "to_user_id": session.owner_id,
                "client_id": client_id,
                "message_type": 2,
                "message_state": 2,
                "context_token": context_token,
                "item_list": [{"type": 1, "text_item": {"text": text}}],
            },
        })
        return client_id

    async def notify(self, session: Session, *, start: bool) -> None:
        await self._bot_post(session, "msg/notifystart" if start else "msg/notifystop", 10, {})

    async def _bot_post(
        self, session: Session, path: str, timeout: float, body: dict[str, Any]
    ) -> dict[str, Any]:
        if not valid_base_url(session.base_url):
            raise WeChatError("Invalid WeChat base URL")
        token = session.token.strip()
        if not token:
            raise WeChatError("WeChat session token is missing")
        return await self._request(
            "POST", session.base_url, path, timeout=timeout, token=token,
            body={**body, "base_info": {"channel_version": _CHANNEL_VERSION, "bot_agent": USER_AGENT}},
        )

    async def _request(
        self, method: str, base_url: str, path: str, *, timeout: float,
        params: dict[str, str] | None = None, body: dict[str, Any] | None = None, token: str | None = None,
    ) -> dict[str, Any]:
        headers = {"iLink-App-Id": "bot", "iLink-App-ClientVersion": str(_CLIENT_VERSION)}
        if method == "POST":
            headers.update({
                "AuthorizationType": "ilink_bot_token",
                "X-WECHAT-UIN": base64.b64encode(str(secrets.randbits(32)).encode("ascii")).decode("ascii"),
            })
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"

        marker = _PRIVATE_IO.set(True)
        try:
            async with asyncio.timeout(timeout):
                request = httpx.Request(
                    method, f"{base_url.rstrip('/')}/ilink/bot/{path}", headers=headers,
                    params=params, json=body, extensions={"timeout": httpx.Timeout(timeout).as_dict()},
                )
                response = await self._transport.handle_async_request(request)
                try:
                    if response.is_success:
                        await response.aread()
                finally:
                    await response.aclose()
        except (TimeoutError, httpx.TimeoutException):
            error = WeChatTimeout("WeChat request timed out")
        except Exception:
            error = WeChatError()
        else:
            error = None
        finally:
            _PRIVATE_IO.reset(marker)
        if error is not None:
            raise error

        status = response.status_code
        if not response.is_success:
            raise WeChatError(f"WeChat HTTP error {status}", status_code=status)
        try:
            data = response.json()
        except (ValueError, RecursionError):
            data = None
        if not isinstance(data, dict) or any(
            key in data and type(data[key]) is not int for key in ("ret", "errcode")
        ):
            raise WeChatError("Invalid WeChat API response", status_code=status)

        ret, errcode = data.get("ret", 0), data.get("errcode", 0)
        if ret or errcode:
            code = -14 if -14 in (ret, errcode) else errcode or ret
            raise WeChatError("WeChat API returned an error", code=code, status_code=status)
        return data
