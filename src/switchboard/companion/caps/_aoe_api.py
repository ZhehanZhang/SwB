from __future__ import annotations

import asyncio
import json
import os
import re
import socket
import stat
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import aiohttp

from ..harness import LOCAL_SESSION_ID, REPLY_MAX, Session, reply_text
from ._ade_api import ApiUnavailable, TerminalReply
from ._harness import folder_name
from .base import CapabilityError

_AGENT = "agent-of-empires"
_ERROR = "Agent of Empires could not complete the request."
_OFFLINE = "The Agent of Empires socket is unavailable."
_AUTH = "Agent of Empires rejected the connection. Check its bearer token in SwB."
_BLOCKED = "Choose an idle Agent of Empires session."
_TURN_TIMEOUT = 600
_POLL_INTERVAL = 1
_MAX_BODY = 8 * 1024 * 1024
_MAX_SEQ = 2**64 - 1
_EPOCH = "aoe-runtime-epoch"
_REVISION = "aoe-runtime-revision"
_TOOL = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}")
_STATES = {
    "Creating": "working", "Starting": "working", "Running": "working", "Waiting": "blocked",
    "Idle": "idle", "Error": "ended", "Stopped": "ended", "Deleting": "ended",
}


def _object(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _sequence(value: object) -> bool:
    return type(value) is int and 0 <= value <= _MAX_SEQ


def _session_id(value: object) -> bool:
    return isinstance(value, str) and LOCAL_SESSION_ID.fullmatch(value) is not None and not value.startswith("-")


def _session(row: dict[str, Any]) -> Session:
    name = row.get("title")
    name = "".join(char for char in name[:64] if char.isprintable()) if isinstance(name, str) else ""
    status = row.get("status")
    state = _STATES.get(status, "unknown") if isinstance(status, str) else "unknown"
    return Session(_AGENT, row["id"], agent=_AGENT, name=name, dir=folder_name(row.get("project_path")),
                   state=state, reader=True)


def _default_socket() -> Path:
    home = Path.home()
    xdg_override = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    xdg = (xdg_override if xdg_override.is_absolute() else home / ".config") / "agent-of-empires"
    legacy = home / ".agent-of-empires"
    if sys.platform == "darwin":
        app = xdg if xdg.exists() or (not legacy.exists() and xdg_override.is_absolute()) else legacy
    else:
        app = xdg if sys.platform == "linux" else legacy
    return app / "daemon" / "api.sock"


def _private_socket(path: Path) -> Path:
    if not hasattr(os, "geteuid"):
        raise ApiUnavailable(_OFFLINE)
    try:
        uid = os.geteuid()
        parent = path.parent.resolve(strict=True)
        path = parent / path.name
        sock = path.lstat()
        directory = parent.lstat()
        if (not stat.S_ISSOCK(sock.st_mode) or sock.st_uid != uid or stat.S_IMODE(sock.st_mode) != 0o600
                or directory.st_uid != uid or stat.S_IMODE(directory.st_mode) != 0o700):
            raise CapabilityError("Choose the private Agent of Empires socket.")
        for ancestor in parent.parents:
            entry = ancestor.stat()
            if entry.st_uid not in (0, uid) or (entry.st_mode & 0o022 and not entry.st_mode & stat.S_ISVTX):
                raise CapabilityError("Choose the private Agent of Empires socket.")
        return path
    except FileNotFoundError:
        raise ApiUnavailable(_OFFLINE) from None
    except OSError:
        raise CapabilityError(_ERROR) from None


async def _no_redirect(_client: object, _ctx: object, _params: object) -> None:
    raise CapabilityError(_ERROR)


class _LoopbackResolver(aiohttp.abc.AbstractResolver):
    async def resolve(self, host: str, port: int = 0, family: int = socket.AF_UNSPEC) -> list[dict[str, Any]]:
        if host != "localhost":
            raise OSError("Expected a loopback address.")
        return [
            {"hostname": host, "host": address, "port": port, "family": kind, "proto": 0,
             "flags": socket.AI_NUMERICHOST}
            for address, kind in (("127.0.0.1", socket.AF_INET), ("::1", socket.AF_INET6))
            if family in (socket.AF_UNSPEC, kind)
        ]

    async def close(self) -> None:
        pass


class AoeAPI:
    """Agent of Empires orchestration over its local daemon API."""

    def __init__(self, credential: str | None = None, *, url: str | None = None, socket_path: str | None = None):
        endpoint = url if url is not None else os.environ.get("AOE_DAEMON_URL")
        if credential is not None:
            if not credential or any(not 33 <= ord(char) <= 126 for char in credential):
                raise CapabilityError(_AUTH)
            endpoint = endpoint or "http://127.0.0.1:8080"
        if endpoint:
            try:
                parsed = urlsplit(endpoint)
                if (not credential or socket_path or parsed.scheme not in ("http", "https")
                        or parsed.hostname not in ("127.0.0.1", "::1", "localhost") or parsed.port == 0
                        or parsed.username is not None or parsed.password is not None or parsed.query
                        or parsed.fragment or parsed.path not in ("", "/")):
                    raise ValueError
            except ValueError:
                raise CapabilityError("Choose a local Agent of Empires endpoint with its SwB bearer token.") from None
        self._url = endpoint.rstrip("/") if endpoint else None
        self._socket = Path(socket_path) if socket_path else None
        self._credential = credential

    @asynccontextmanager
    async def _client(self) -> AsyncIterator[aiohttp.ClientSession]:
        trace = aiohttp.TraceConfig()
        trace.on_request_redirect.append(_no_redirect)
        if self._url is None:
            connector = aiohttp.UnixConnector(path=str(_private_socket(self._socket or _default_socket())))
        else:
            connector = aiohttp.TCPConnector(resolver=_LoopbackResolver())
        headers = {"Authorization": f"Bearer {self._credential}"} if self._credential else {}
        async with aiohttp.ClientSession(
            self._url or "http://localhost", connector=connector, headers=headers, trust_env=False,
            cookie_jar=aiohttp.DummyCookieJar(), trace_configs=[trace],
            timeout=aiohttp.ClientTimeout(total=15, connect=5),
        ) as client:
            yield client

    async def _request(
        self, client: aiohttp.ClientSession, method: str, path: str, *, epoch: str | None = None,
        success: tuple[int, ...] = (200,), **options: Any,
    ) -> tuple[dict[str, Any], str | None, int | None]:
        try:
            async with client.request(method, path, allow_redirects=False,
                                      headers={_EPOCH: epoch} if epoch else {}, **options) as response:
                if response.status in (401, 403):
                    error = "This Agent of Empires daemon is read-only." if response.headers.get(
                        "aoe-error-code") == "read_only" else _AUTH
                    raise CapabilityError(error)
                if response.status not in success:
                    raise CapabilityError(_ERROR)
                data = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    data.extend(chunk)
                    if len(data) > _MAX_BODY:
                        raise CapabilityError(_ERROR)
                body = json.loads(data)
                if not isinstance(body, dict):
                    raise CapabilityError(_ERROR)
                revision = response.headers.get(_REVISION, "")
                return body, response.headers.get(_EPOCH), int(revision) if revision.isascii() and revision.isdecimal() else None
        except CapabilityError:
            raise
        except aiohttp.ClientConnectorError as exc:
            if (self._url is None and method == "GET" and isinstance(
                    exc.os_error, (FileNotFoundError, ConnectionRefusedError))):
                raise ApiUnavailable(_OFFLINE) from None
            raise CapabilityError(_ERROR) from None
        except (aiohttp.ClientError, OSError, ValueError, RecursionError):
            raise CapabilityError(_ERROR) from None

    async def _directory(
        self, client: aiohttp.ClientSession,
    ) -> tuple[dict[str, dict[str, Any]], str, int]:
        body, epoch, revision = await self._request(client, "GET", "/api/sessions", params={"state": "live"})
        rows = body.get("sessions")
        if not isinstance(rows, list) or not isinstance(epoch, str) or not epoch or not _sequence(revision):
            raise CapabilityError(_ERROR)
        sessions = {}
        own = os.environ.get("AOE_SESSION_ID")
        for value in rows:
            row = _object(value)
            ident = row.get("id")
            if (_session_id(ident) and ident != own and not row.get("archived_at") and not row.get("trashed_at")):
                if ident in sessions:
                    raise CapabilityError("Agent of Empires returned an ambiguous session ID.")
                sessions[ident] = row
        return sessions, epoch, revision

    async def list_sessions(self) -> dict[str, Session]:
        async with self._client() as client:
            rows, _, _ = await self._directory(client)
        return {ident: session for ident, row in rows.items()
                if (session := _session(row)).state != "ended"}

    async def prompt(self, session: str, text: str, accepted: Callable[[], None]) -> str:
        if not _session_id(session) or session == os.environ.get("AOE_SESSION_ID"):
            raise CapabilityError("Choose an Agent of Empires session.")
        async with self._client() as client:
            rows, epoch, _ = await self._directory(client)
            row = rows.get(session, {})
            self._require_idle(row)
            base = f"/api/sessions/{session}"
            try:
                async with asyncio.timeout(_TURN_TIMEOUT):
                    if row.get("view") == "structured":
                        return await self._structured(client, base, session, text, epoch, accepted)
                    if row.get("view") not in (None, "terminal") or row.get("has_terminal") is False:
                        raise CapabilityError(_BLOCKED)
                    return await self._terminal(client, base, session, text, epoch, accepted)
            except ApiUnavailable:
                raise CapabilityError(_ERROR) from None
            except TimeoutError:
                raise CapabilityError("The Agent of Empires reply timed out.") from None

    @staticmethod
    def _require_idle(row: dict[str, Any]) -> None:
        if (row.get("status") != "Idle" or row.get("pending_approvals") or row.get("dormant")
                or row.get("pane_dead_observed") or row.get("lifecycle_reservation")):
            raise CapabilityError(_BLOCKED)

    @staticmethod
    def _find(rows: list[object], ident: str) -> dict[str, Any]:
        found = [_object(row) for row in rows if _object(row).get("id") == ident]
        if len(found) != 1 or found[0].get("archived_at") or found[0].get("trashed_at"):
            raise CapabilityError(_ERROR)
        return found[0]

    async def _terminal(
        self, client: aiohttp.ClientSession, base: str, session: str, text: str, epoch: str,
        accepted: Callable[[], None],
    ) -> str:
        reply = TerminalReply(text)
        async with self._runtime(client) as (stream, observed_epoch):
            if epoch != observed_epoch:
                raise CapabilityError(_ERROR)
            async with asyncio.timeout(15):
                rows, revision = await self._snapshot(stream, epoch, minimum=0)
            row = self._find(rows, session)
            self._require_idle(row)
            if row.get("view") not in (None, "terminal") or row.get("has_terminal") is False:
                raise CapabilityError(_BLOCKED)
            generation = row.get("lifecycle_generation")
            body, receipt_epoch, receipt_revision = await self._request(
                client, "POST", f"{base}/send", epoch=epoch, json={"message": reply.prompt, "revive": False},
            )
            if (body.get("sent") is not True or receipt_epoch != epoch or not _sequence(receipt_revision)
                    or receipt_revision < revision):
                raise CapabilityError(_ERROR)
            accepted()
            if receipt_revision > revision:
                rows, revision = await self._snapshot(stream, epoch, minimum=receipt_revision)
            while True:
                row = self._find(rows, session)
                status = row.get("status")
                if (row.get("lifecycle_generation") != generation or row.get("view") not in (None, "terminal")
                        or row.get("has_terminal") is False or status in ("Error", "Stopped", "Deleting", "Waiting")):
                    raise CapabilityError(_BLOCKED)
                if status == "Idle":
                    captured, _, _ = await self._request(client, "GET", f"{base}/output", epoch=epoch,
                                                         params={"lines": 500, "format": "text"})
                    content = captured.get("content")
                    if captured.get("id") != session or captured.get("format") != "text" or not isinstance(content, str):
                        raise CapabilityError(_ERROR)
                    if answer := reply.extract(content):
                        return reply_text(answer)
                    try:
                        async with asyncio.timeout(_POLL_INTERVAL):
                            rows, revision = await self._snapshot(stream, epoch, minimum=revision + 1)
                    except TimeoutError:
                        continue
                else:
                    rows, revision = await self._snapshot(stream, epoch, minimum=revision + 1)

    async def _structured(
        self, client: aiohttp.ClientSession, base: str, session: str, text: str, epoch: str,
        accepted: Callable[[], None],
    ) -> str:
        replay = f"{base}/acp/replay"
        head, _, _ = await self._request(client, "GET", replay, epoch=epoch, params={"since": str(_MAX_SEQ), "limit": 1})
        cursor = head.get("highest_seq")
        if not _sequence(cursor):
            raise CapabilityError(_ERROR)
        prompt_id = uuid4().hex
        receipt, _, _ = await self._request(
            client, "POST", f"{base}/acp/prompt", epoch=epoch, success=(202,),
            json={"text": text, "prompt_id": prompt_id, "no_revive": True},
        )
        disposition = receipt.get("disposition")
        if disposition not in ("sent", "queued", "steered"):
            raise CapabilityError(_ERROR)
        accepted()
        if disposition == "steered":
            raise CapabilityError("Agent of Empires added the prompt to another turn.")
        matched = False
        answer = ""
        message_id: object = None
        while True:
            page, _, _ = await self._request(client, "GET", replay, epoch=epoch, params={"since": str(cursor), "limit": 64})
            frames = page.get("frames")
            if page.get("lost") is not False or not isinstance(frames, list):
                raise CapabilityError(_ERROR)
            for item in frames:
                frame = _object(item)
                seq = frame.get("seq")
                if frame.get("session_id") != session or not _sequence(seq) or seq <= cursor:
                    raise CapabilityError(_ERROR)
                cursor = seq
                event = _object(frame.get("event"))
                prompt = _object(event.get("UserPromptSent"))
                if not matched:
                    merged = prompt.get("merged_prompt_ids", [])
                    if prompt.get("prompt_id") == prompt_id:
                        if merged or (receipt.get("seq") is not None and receipt["seq"] != seq):
                            raise CapabilityError("Agent of Empires mixed the prompt with another turn.")
                        matched = True
                    elif isinstance(merged, list) and prompt_id in merged:
                        raise CapabilityError("Agent of Empires mixed the prompt with another turn.")
                    continue
                if any(kind in event for kind in ("ApprovalRequested", "ElicitationRequested")):
                    raise CapabilityError("The Agent of Empires session is waiting for input.")
                if any(kind in event for kind in (
                    "UserPromptSent", "UserDiffCommentsPrompt", "PromptRuntimeError", "AgentStartupError",
                    "IntegrationLost", "SessionCleared", "CancelRequested",
                )):
                    raise CapabilityError(_ERROR)
                if "Stopped" in event:
                    if _object(event["Stopped"]).get("reason") != "end_turn":
                        raise CapabilityError(_ERROR)
                    return reply_text(answer)
                chunk = _object(event.get("AgentMessageChunk"))
                if isinstance(fragment := chunk.get("text"), str):
                    current_id = chunk.get("message_id")
                    if current_id is not None and current_id != message_id:
                        answer = ""
                    message_id = current_id
                    answer += fragment[:REPLY_MAX - len(answer)]
            if (next_cursor := page.get("next_cursor")) is not None:
                if not _sequence(next_cursor) or next_cursor < cursor:
                    raise CapabilityError(_ERROR)
                cursor = next_cursor
            await asyncio.sleep(0 if page.get("has_more") is True else _POLL_INTERVAL)

    async def create(self, *, cwd: str, provider: str) -> Session:
        if not isinstance(cwd, str) or "\x00" in cwd or not Path(cwd).is_absolute():
            raise CapabilityError("Choose an absolute Agent of Empires working directory.")
        if not isinstance(provider, str) or not _TOOL.fullmatch(provider):
            raise CapabilityError("Choose an Agent of Empires tool.")
        async with self._client() as client:
            async with self._runtime(client) as (stream, epoch):
                async with asyncio.timeout(15):
                    _, before = await self._snapshot(stream, epoch, minimum=0)
                about, _, _ = await self._request(client, "GET", "/api/about", epoch=epoch)
            profile = about.get("profile")
            if not isinstance(profile, str) or not profile:
                raise CapabilityError(_ERROR)
            row, receipt_epoch, revision = await self._request(
                client, "POST", "/api/sessions", epoch=epoch, success=(200, 201),
                params={"wait": "ready"}, timeout=aiohttp.ClientTimeout(total=120, connect=5),
                json={"path": cwd, "tool": provider, "profile": profile, "idempotency_key": uuid4().hex},
            )
            ident = row.get("id")
            if not _session_id(ident) or receipt_epoch != epoch or not _sequence(revision) or revision < before:
                raise CapabilityError(_ERROR)
            async with self._runtime(client) as (stream, observed_epoch):
                if observed_epoch != epoch:
                    raise CapabilityError(_ERROR)
                async with asyncio.timeout(15):
                    rows, _ = await self._snapshot(stream, epoch, minimum=revision)
            found = self._find(rows, ident)
            if found.get("profile") != profile:
                raise CapabilityError(_ERROR)
            return _session(found)

    @asynccontextmanager
    async def _runtime(
        self, client: aiohttp.ClientSession,
    ) -> AsyncIterator[tuple[aiohttp.ClientWebSocketResponse, str]]:
        try:
            async with client.ws_connect("/api/runtime/ws", max_msg_size=_MAX_BODY) as stream:
                async with asyncio.timeout(15):
                    hello = _object(await stream.receive_json())
                info = _object(hello.get("data"))
                epoch = info.get("epoch")
                if (hello.get("kind") != "hello" or info.get("protocol_version") not in (4, 6)
                        or not isinstance(epoch, str) or not epoch or info.get("read_only")
                        or (self._url is None and info.get("local_owner") is not True)):
                    raise CapabilityError(_ERROR)
                yield stream, epoch
        except aiohttp.WSServerHandshakeError as exc:
            raise CapabilityError(_AUTH if exc.status in (401, 403) else _ERROR) from None
        except CapabilityError:
            raise
        except (aiohttp.ClientError, OSError, ValueError, RecursionError):
            raise CapabilityError(_ERROR) from None

    @staticmethod
    async def _snapshot(
        stream: aiohttp.ClientWebSocketResponse, epoch: str, *, minimum: int,
    ) -> tuple[list[object], int]:
        while True:
            frame = _object(await stream.receive_json())
            if frame.get("kind") not in ("snapshot", "creation", "sandbox", "owner_diagnostics"):
                raise CapabilityError(_ERROR)
            if frame.get("kind") != "snapshot":
                continue
            value = _object(frame.get("data"))
            cursor = _object(value.get("cursor"))
            revision = cursor.get("revision")
            sessions = value.get("sessions")
            if cursor.get("epoch") != epoch or not _sequence(revision) or not isinstance(sessions, list):
                raise CapabilityError(_ERROR)
            if revision >= minimum:
                return sessions, revision
