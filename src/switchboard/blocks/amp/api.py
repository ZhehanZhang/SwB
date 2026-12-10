from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

import httpx

from .. import BlockError

API_URL = "https://ampcode.com/api/v2"
REQUEST_TIMEOUT = 15
POLL_TIMEOUT = 180
POLL_INTERVAL = 2
MAX_PAGES = 100


class AmpError(BlockError):
    def __init__(self, reason: str, *, status_code: int | None = None):
        super().__init__(reason)
        self.status_code = status_code


def _thread_id(value: Any, token: str) -> str:
    if (not isinstance(value, str) or not re.fullmatch(r"T-[A-Za-z0-9_-]{1,200}", value)
            or (token and token in value)):
        raise AmpError("Invalid Amp thread ID.")
    return value


def _thread_from(payload: dict[str, Any], token: str) -> str:
    thread = payload.get("thread")
    return _thread_id(thread.get("id") if isinstance(thread, dict) else None, token)


def _blocks(row: dict[str, Any]) -> list[dict[str, Any]]:
    content = row.get("content")
    return [part for part in content if isinstance(part, dict)] if isinstance(content, list) else []


def _timestamp(value: Any) -> datetime | None:
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
        if parsed.tzinfo is not None:
            return parsed
    return None


class AmpAPI:
    def __init__(self, http: httpx.AsyncClient, token: str, *, project: str | None = None):
        self.http = http
        self.token = token
        self.project = project

    async def _request(
        self, method: str, path: str, *, body: dict[str, str] | None = None, params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not self.token:
            raise AmpError("Connect an Amp access token.")
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT):
                response = await self.http.request(
                    method, f"{API_URL}{path}", json=body, params=params, auth=None,
                    headers={"Authorization": f"Bearer {self.token}", "Accept": "application/json"},
                    follow_redirects=False, timeout=REQUEST_TIMEOUT,
                )
        except (TimeoutError, httpx.TimeoutException):
            raise AmpError("The Amp API request timed out.") from None
        except (httpx.RequestError, ValueError):
            raise AmpError("The Amp API request could not be completed.") from None
        if not response.is_success:
            status = response.status_code
            raise AmpError(f"The Amp API returned HTTP {status}.", status_code=status)
        try:
            data = response.json()
        except (ValueError, RecursionError):
            raise AmpError("The Amp API returned invalid JSON.") from None
        if not isinstance(data, dict):
            raise AmpError("The Amp API returned invalid JSON.")
        return data

    async def turn(
        self, text: str, state: dict[str, str], save: Callable[[dict[str, str]], Awaitable[None]],
    ) -> str:
        message_id = None
        if "thread_id" in state:
            thread_id = _thread_id(state["thread_id"], self.token)
            posted = await self._request("POST", f"/threads/{thread_id}/messages", body={"message": text})
            message_id = posted.get("messageID")
            if _thread_from(posted, self.token) != thread_id or not isinstance(message_id, str) or not message_id:
                raise AmpError("The Amp API returned an invalid message receipt.")
        else:
            body = {"message": text}
            if self.project is not None:
                body["project"] = self.project
            thread_id = _thread_from(await self._request("POST", "/threads", body=body), self.token)
            await save({**state, "thread_id": thread_id})
            state["thread_id"] = thread_id

        path = f"/threads/{thread_id}"
        try:
            async with asyncio.timeout(POLL_TIMEOUT):
                while True:
                    metadata = await self._request("GET", f"{path}/metadata")
                    if metadata.get("archived") is True:
                        raise AmpError("The Amp thread was archived.")
                    agent = metadata.get("agentState")
                    status = agent.get("state") if isinstance(agent, dict) else None
                    if status == "error":
                        raise AmpError("The Amp agent reported an error.")
                    if status == "awaiting_approval":
                        raise AmpError("The Amp agent is waiting for approval in its thread.")
                    if status == "idle":
                        reply = await self._reply(path, message_id, _timestamp(agent.get("updatedAt")))
                        if reply:
                            return reply.replace(self.token, "[redacted]")
                    await asyncio.sleep(POLL_INTERVAL)
        except TimeoutError:
            raise AmpError("Timed out waiting for an Amp reply.") from None

    async def _reply(self, path: str, message_id: str | None, idle_at: datetime | None) -> str:
        cursor = None
        seen: set[str] = set()
        after_prompt = False
        reply = ""
        for _ in range(MAX_PAGES):
            params = {"limit": 100} if cursor is None else {"limit": 100, "cursor": cursor}
            page = await self._request("GET", f"{path}/messages", params=params)
            rows = page.get("messages")
            if not isinstance(rows, list):
                raise AmpError("The Amp API returned an invalid message page.")
            for row in rows:
                if not isinstance(row, dict):
                    continue
                role, blocks = row.get("role"), _blocks(row)
                user_input = role == "user" and (
                    bool(row.get("authorUserID")) or any(part.get("type") in ("text", "image") for part in blocks)
                )
                if not after_prompt:
                    after_prompt = user_input if message_id is None else row.get("messageID") == message_id
                    if after_prompt and idle_at is not None:
                        sent_at = _timestamp(row.get("createdAt"))
                        if sent_at is not None and sent_at > idle_at:
                            return ""
                elif user_input:
                    return reply
                elif role == "assistant" and row.get("stopReason") not in ("tool_use", "cancelled") and not any(
                    part.get("type") == "tool_use" for part in blocks
                ):
                    text = "\n".join(
                        part["text"] for part in blocks
                        if part.get("type") == "text" and isinstance(part.get("text"), str)
                    ).strip()
                    if text:
                        reply = text
            cursor = page.get("nextCursor")
            if cursor is None:
                return reply
            if not isinstance(cursor, str) or not cursor or cursor in seen or self.token in cursor:
                raise AmpError("The Amp API returned an invalid message cursor.")
            seen.add(cursor)
        raise AmpError("The Amp message history exceeds the page limit.")
