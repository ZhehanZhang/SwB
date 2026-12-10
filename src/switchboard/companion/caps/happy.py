from __future__ import annotations

import asyncio
import json
import os
import re
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Any

import httpx

from ..harness import Session, harness
from ._harness import HARNESS_ACTIONS, check_list_args, folder_name, prompt_args, reconnect
from .base import Capability, CapabilityError, CompanionContext, JobContext

_ID = re.compile(r"[a-z][a-z0-9]{1,95}")
_TOKEN = re.compile(r"[a-zA-Z0-9_-]{43}")
_LISTS = ("projects", "workspaces", "bots", "tasks")
_WORKING = frozenset({"thinking", "working", "generating_tools", "running_tools"})
_REFRESH_S = 10
_REPLY_POLL_S = 3
_HISTORY_PAGES = 3
_MAX_RESPONSE = 8 << 20
_UNAVAILABLE = "Start Happy Agent on this device."
_FAILED = "Happy could not complete the request."
_GONE = "The Happy agent is unavailable."


def _credentials() -> tuple[str, str]:
    try:
        home = os.environ.get("HAPPY_HOME_DIR")
        folder = (Path(home).expanduser() if home else Path.home() / ".happy") / "agent"
        socket = folder / "server.sock"
        if socket.is_socket():
            with (folder / "token").open(encoding="ascii") as secret:
                token = secret.read(64).strip()
            if _TOKEN.fullmatch(token):
                return str(socket), token
    except (OSError, ValueError, RuntimeError):
        pass
    raise CapabilityError(_UNAVAILABLE)


def _client() -> httpx.AsyncClient:
    socket, token = _credentials()
    return httpx.AsyncClient(
        base_url="http://localhost",
        transport=httpx.AsyncHTTPTransport(uds=socket),
        headers={"Authorization": f"Bearer {token}"},
        timeout=5,
        trust_env=False,
        follow_redirects=False,
    )


async def _request(
    client: httpx.AsyncClient, path: str, *, params: dict[str, str] | None = None,
    message: dict[str, Any] | None = None, optional: bool = False,
) -> dict[str, Any]:
    try:
        async with asyncio.timeout(10), client.stream(
            "GET" if message is None else "POST", f"/v0/{path}", params=params, json=message,
        ) as response:
            if message is not None and response.status_code == 202:
                return {}
            if optional and response.status_code == 503:
                return {path: []}
            if response.status_code == 404 and path.startswith("agents/"):
                raise CapabilityError(_GONE)
            if response.status_code != 200 or message is not None:
                raise CapabilityError(_FAILED)
            data = bytearray()
            async for chunk in response.aiter_bytes():
                if len(data) + len(chunk) > _MAX_RESPONSE:
                    raise CapabilityError(_FAILED)
                data.extend(chunk)
            value = json.loads(data)
    except CapabilityError:
        raise
    except (httpx.HTTPError, TimeoutError, RecursionError, ValueError):
        raise CapabilityError(_FAILED) from None
    if not isinstance(value, dict):
        raise CapabilityError(_FAILED)
    return value


def _objects(value: object) -> list[dict[str, Any]]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _sessions(agent: dict[str, Any], folder: str) -> dict[str, Session]:
    found = {}
    stack = [agent]
    while stack:
        row = stack.pop()
        ident = row.get("id")
        if (not isinstance(ident, str) or not _ID.fullmatch(ident) or ident in found
                or row.get("archivedAt") is not None or row.get("canSendMessages") is False
                or row.get("userVisible") is False):
            continue
        status = row.get("status")
        state = "unknown"
        if row.get("pendingQuestionId"):
            state = "blocked"
        elif status == "idle":
            state = "idle"
        elif isinstance(status, str) and status in _WORKING:
            state = "working"
        found[ident] = Session("happy", ident, agent="happy", dir=folder, state=state)
        stack.extend(reversed(_objects(row.get("subtasks"))))
    return found


async def _list(client: httpx.AsyncClient) -> dict[str, Session]:
    responses = await asyncio.gather(
        *(_request(client, kind, optional=kind == "workspaces") for kind in _LISTS),
        return_exceptions=True,
    )
    found = {}
    for kind, payload in zip(_LISTS, responses):
        if isinstance(payload, BaseException):
            raise payload
        rows = payload.get(kind)
        if not isinstance(rows, list):
            raise CapabilityError(_FAILED)
        for row in _objects(rows):
            if row.get("status") != "active":
                continue
            compute = row.get("compute")
            folder = folder_name(compute.get("path")) if isinstance(compute, dict) else ""
            roots = _objects(row.get("agents")) if kind in ("projects", "workspaces") else [row.get("agent")]
            for root in roots:
                if isinstance(root, dict):
                    for ident, session in _sessions(root, folder).items():
                        found.setdefault(ident, session)
    return found


async def _mode(client: httpx.AsyncClient, session: str) -> dict[str, Any]:
    mode_response = await _request(client, f"agents/{session}/mode")
    mode = mode_response.get("mode")
    if "mode" in mode_response and mode is None:
        payload = (await _request(client, "config")).get("config")
        defaults = payload.get("defaults") if isinstance(payload, dict) else None
        if isinstance(defaults, dict):
            mode = {**defaults, "serviceTier": None}
    if not isinstance(mode, dict) or any(
        field not in mode for field in ("providerId", "modelId", "effort", "permissionMode", "serviceTier")
    ):
        raise CapabilityError(_FAILED)
    return mode


def _key(session: str, message: str) -> str:
    return f"happy:{session}:{message}"


def _answer(messages: list[dict[str, Any]], message: str) -> str:
    users = [row for row in messages if row.get("role") == "user"]
    if len(users) != 1 or users[0].get("id") != message:
        return ""
    return "\n\n".join(
        block["text"] for row in messages if row.get("role") == "agent"
        for block in _objects(row.get("content"))
        if block.get("type") == "text" and isinstance(block.get("text"), str)
    )


class HappyCapability(Capability):
    id = "happy"
    version = "1"
    title = "Happy"
    actions = HARNESS_ACTIONS

    def __init__(self) -> None:
        self._reported: dict[str, Session] = {}
        self._pending: dict[str, set[str]] = {}

    def available(self) -> str | None:
        try:
            _credentials()
        except CapabilityError as error:
            return str(error)
        return None

    async def invoke(self, action: str, args: dict[str, Any], ctx: JobContext) -> dict[str, Any]:
        if action == "list":
            check_list_args(args)
            async with _client() as client:
                sessions = await _list(client)
            return {"sessions": [session.payload() for session in sessions.values()]}
        if action != "prompt":
            raise CapabilityError("Choose a Happy action.")
        session, text, conversation, agent = prompt_args(args)
        if not _ID.fullmatch(session):
            raise CapabilityError("Choose a Happy agent ID.")
        if not text.strip():
            raise CapabilityError("Provide prompt text.")
        message = "a" + sha256(conversation.encode()).hexdigest()[:23]
        async with _client() as client:
            mode = await _mode(client, session)
            await _request(client, f"agents/{session}/send", message={"id": message, "text": text, "mode": mode})
        key = _key(session, message)
        pending = self._pending.setdefault(session, set())
        if message not in pending:
            harness().expect((key,), session, conversation, agent)
            pending.add(message)
        return {"delivered": True}

    async def _reconcile(self, client: httpx.AsyncClient, ctx: CompanionContext) -> None:
        sessions = await _list(client)
        for ident in sorted(self._reported.keys() - sessions.keys()):
            await harness().report(ctx, self.id, replace(self._reported[ident], state="ended"))
            del self._reported[ident]
        for ident, session in sessions.items():
            await harness().report(ctx, self.id, session)
            self._reported[ident] = session

    async def _history(self, client: httpx.AsyncClient, ctx: CompanionContext, session: str, wanted: set[str]) -> None:
        params = {"omitToolData": "true"}
        for _ in range(_HISTORY_PAGES):
            payload = await _request(client, f"agents/{session}/messages", params=params)
            runs = _objects(payload.get("runs"))
            for run in runs:
                messages = _objects(run.get("messages"))
                matched = {row["id"] for row in messages if row.get("role") == "user"
                           and isinstance(row.get("id"), str) and row["id"] in wanted}
                wanted.difference_update(matched)
                if run.get("status") not in ("completed", "aborted", "failed"):
                    continue
                for message in matched:
                    key = (_key(session, message),)
                    text = _answer(messages, message) if run["status"] == "completed" else ""
                    if text.strip():
                        await harness().reply(ctx, self.id, key, text)
                    else:
                        harness().take(key)
            if not wanted or not payload.get("hasMore") or not runs:
                break
            before = runs[0].get("id")
            if not isinstance(before, str) or not _ID.fullmatch(before) or before == params.get("before"):
                break
            params["before"] = before

    async def _replies(self, client: httpx.AsyncClient, ctx: CompanionContext) -> None:
        failed = None
        for session, pending in tuple(self._pending.items()):
            wanted = set()
            for message in tuple(pending):
                if wake := harness().pending((_key(session, message),)):
                    if not harness().replying(wake):
                        wanted.add(message)
                else:
                    pending.discard(message)
            if not pending:
                del self._pending[session]
            if wanted:
                try:
                    await self._history(client, ctx, session, wanted)
                except CapabilityError as error:
                    if str(error) != _GONE:
                        failed = error
        if failed is not None:
            raise failed
        ctx.health("capability_loop", False)

    async def run(self, ctx: CompanionContext) -> None:
        async def listen() -> None:
            async with _client() as client:
                loop = asyncio.get_running_loop()
                refresh = 0.0
                while True:
                    if loop.time() >= refresh:
                        await self._reconcile(client, ctx)
                        refresh = loop.time() + _REFRESH_S
                    await self._replies(client, ctx)
                    await asyncio.sleep(_REPLY_POLL_S)

        await reconnect(listen, ctx)
