from __future__ import annotations

import asyncio
import json
import os
import re
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import aiohttp

from ..harness import LOCAL_SESSION_ID, REPLY_MAX, Session, reply_text
from ._ade_api import ApiUnavailable
from ._harness import folder_name
from .base import CapabilityError

_URL = "ws://127.0.0.1:6767/ws"
_CONNECT_TIMEOUT = 5
_RPC_TIMEOUT = 30
_TURN_TIMEOUT = 600
_MAX_PAGES = 100
_FAILED = "The Paseo daemon could not complete the request."
_UNAVAILABLE = "The Paseo daemon is unavailable."
_AUTH = "The Paseo daemon rejected the connection. Check its password in SwB."
_BLOCKED = "The Paseo session is not ready for a prompt."
_STATES = {"initializing": "working", "running": "working", "idle": "idle", "error": "ended", "closed": "ended"}
_LEGACY_BEARER = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+")


def _object(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _session_id(value: object) -> bool:
    return isinstance(value, str) and not value.startswith("-") and LOCAL_SESSION_ID.fullmatch(value) is not None


def _session(agent: dict[str, Any]) -> Session:
    status = agent.get("status")
    state = _STATES.get(status, "unknown") if isinstance(status, str) else "unknown"
    if state != "ended" and (agent.get("pendingPermissions") or agent.get("attentionReason") == "permission"):
        state = "blocked"
    title = agent.get("title")
    name = "".join(char for char in title[:64] if char.isprintable()) if isinstance(title, str) else ""
    return Session("paseo", agent["id"], agent="paseo", name=name, dir=folder_name(agent.get("cwd")),
                   state=state, reader=True)


async def _reject_redirect(_client: object, _ctx: object, _params: object) -> None:
    raise CapabilityError(_FAILED)


class _Connection:
    def __init__(self, ws: aiohttp.ClientWebSocketResponse):
        self.ws = ws
        self.features: dict[str, Any] = {}

    async def read(self) -> tuple[str, dict[str, Any]]:
        while True:
            frame = await self.ws.receive()
            if frame.type != aiohttp.WSMsgType.TEXT:
                if self.ws.close_code == 4003:
                    raise CapabilityError(_AUTH)
                raise CapabilityError(_FAILED)
            wire = _object(json.loads(frame.data))
            if wire.get("type") == "hello.rejected":
                if wire.get("reason") in ("incorrect_password", "password_required"):
                    raise CapabilityError(_AUTH)
                raise CapabilityError(_FAILED)
            if wire.get("type") == "pong":
                continue
            message = _object(wire.get("message"))
            kind = message.get("type")
            if wire.get("type") != "session" or not isinstance(kind, str):
                raise CapabilityError(_FAILED)
            return kind, _object(message.get("payload"))

    async def request(
        self, kind: str, response: str, *, observe: Callable[[str, dict[str, Any]], None] | None = None,
        **fields: Any,
    ) -> dict[str, Any]:
        request_id = str(uuid4())
        async with asyncio.timeout(_RPC_TIMEOUT):
            await self.ws.send_json({
                "type": "session",
                "message": {"type": kind, "requestId": request_id, **fields},
            })
            while True:
                message, payload = await self.read()
                if payload.get("requestId") == request_id:
                    if message == response and not payload.get("error"):
                        return payload
                    if message in (response, "rpc_error"):
                        raise CapabilityError(_FAILED)
                if observe:
                    observe(message, payload)


class _TurnReply:
    def __init__(self, agent_id: str, message_id: str, subscription: object):
        self.agent_id = agent_id
        self.message_id = message_id
        self.subscription = subscription
        self.turn_id: str | None = None
        self.finished = False
        self.error = ""
        self.text = ""
        self._message: object = None
        self._continued = False
        self._notice = False

    def observe(self, kind: str, payload: dict[str, Any]) -> None:
        if self.finished or payload.get("agentId") != self.agent_id:
            return
        if self.subscription is not None and payload.get("subscriptionId") != self.subscription:
            return
        event = _object(payload.get("event"))
        item = _object(event.get("item"))
        item_kind = item.get("type")
        event_kind = event.get("type")
        turn_id = event.get("turnId")
        if self.turn_id is None:
            if (kind == "agent_stream" and event_kind == "timeline" and item_kind == "user_message"
                    and item.get("clientMessageId") == self.message_id and isinstance(turn_id, str) and turn_id):
                self.turn_id = turn_id
            return
        if kind in ("agent.timeline.replacement", "agent.timeline.rewind"):
            self.error = _FAILED
        elif kind != "agent_stream":
            return
        elif event_kind == "permission_requested":
            self.error = "The Paseo session is waiting for permission."
        elif self.turn_id != turn_id:
            return
        elif event_kind == "turn_completed":
            self.finished = True
        elif event_kind in ("turn_failed", "turn_canceled"):
            self.error = _FAILED
        elif event_kind == "timeline":
            if item_kind == "assistant_message" and isinstance(chunk := item.get("text"), str):
                message = item.get("messageId")
                if (not self._continued or (message is not None and message != self._message)
                        or (self._notice and message is None)):
                    self.text = ""
                self.text += chunk[:REPLY_MAX - len(self.text)]
                self._continued = True
                self._message = message
                self._notice = False
            elif item_kind == "notification":
                self._notice = True
            else:
                self._continued = False
        if self.error:
            self.finished = True


class PaseoAPI:
    """Direct daemon client for the Paseo SDK agent and timeline operations."""

    def __init__(self, password: str | None = None, *, url: str = _URL):
        try:
            endpoint = urlsplit(url)
            if (endpoint.scheme not in ("ws", "wss") or not endpoint.hostname or endpoint.port == 0
                    or endpoint.username is not None or endpoint.password is not None
                    or endpoint.query or endpoint.fragment or not endpoint.path.endswith("/ws")
                    or (endpoint.scheme == "ws" and endpoint.hostname not in ("127.0.0.1", "::1", "localhost"))):
                raise ValueError
        except ValueError:
            raise CapabilityError("Choose a local or secure Paseo WebSocket endpoint.") from None
        self._url = url
        self._password = password

    @asynccontextmanager
    async def _connect(self) -> AsyncIterator[_Connection]:
        trace = aiohttp.TraceConfig()
        trace.on_request_redirect.append(_reject_redirect)
        headers, protocols = {}, ()
        if self._password and _LEGACY_BEARER.fullmatch(self._password):
            headers = {"Authorization": f"Bearer {self._password}"}
            protocols = (f"paseo.bearer.{self._password}",)
        try:
            async with aiohttp.ClientSession(trace_configs=[trace], trust_env=False) as client:
                try:
                    async with asyncio.timeout(_CONNECT_TIMEOUT):
                        ws = await client.ws_connect(self._url, headers=headers, protocols=protocols, heartbeat=20)
                except aiohttp.ClientSSLError:
                    raise CapabilityError(_FAILED) from None
                except (aiohttp.ClientConnectorError, TimeoutError):
                    raise ApiUnavailable(_UNAVAILABLE) from None
                except aiohttp.WSServerHandshakeError as exc:
                    raise CapabilityError(_AUTH if exc.status in (401, 403) else _FAILED) from None
                async with ws:
                    connection = _Connection(ws)
                    hello: dict[str, Any] = {
                        "type": "hello", "clientId": f"swb-{uuid4()}", "clientType": "cli", "protocolVersion": 1,
                        "capabilities": {
                            "selective_agent_timeline": True,
                            "owned_subscriptions": True,
                            "hello_rejection": True,
                            "all_providers": True,
                            "timeline_replacement_invalidation": True,
                            "timeline_rewind_operations": True,
                            "timeline_notifications": True,
                        },
                    }
                    if self._password:
                        hello["auth"] = {"kind": "password", "password": self._password}
                    async with asyncio.timeout(_CONNECT_TIMEOUT):
                        await ws.send_json(hello)
                        while True:
                            kind, payload = await connection.read()
                            if kind == "status" and payload.get("status") == "server_info":
                                if not isinstance(server_id := payload.get("serverId"), str) or not server_id.strip():
                                    raise CapabilityError(_FAILED)
                                if payload.get("protocolVersion", 1) != 1:
                                    raise CapabilityError(_FAILED)
                                connection.features = _object(payload.get("features"))
                                break
                    yield connection
        except CapabilityError:
            raise
        except TimeoutError:
            raise CapabilityError("The Paseo daemon timed out.") from None
        except (aiohttp.ClientError, OSError, ValueError, RecursionError):
            raise CapabilityError(_FAILED) from None

    async def list_sessions(self) -> dict[str, Session]:
        sessions = {}
        page: dict[str, Any] = {"limit": 100}
        seen = set()
        caller = os.environ.get("PASEO_AGENT_ID")
        async with self._connect() as connection:
            for _ in range(_MAX_PAGES):
                payload = await connection.request("fetch_agents_request", "fetch_agents_response",
                                                   filter={"includeArchived": False}, page=page)
                entries = payload.get("entries")
                if not isinstance(entries, list):
                    raise CapabilityError(_FAILED)
                for row in entries:
                    agent = _object(_object(row).get("agent"))
                    ident = agent.get("id")
                    if not _session_id(ident) or ident == caller or agent.get("archivedAt"):
                        continue
                    session = _session(agent)
                    if session.state != "ended":
                        sessions[ident] = session
                info = _object(payload.get("pageInfo"))
                if info.get("hasMore") is False:
                    return sessions
                cursor = info.get("nextCursor")
                if info.get("hasMore") is not True or not isinstance(cursor, str) or not cursor or cursor in seen:
                    raise CapabilityError(_FAILED)
                seen.add(cursor)
                page["cursor"] = cursor
        raise CapabilityError("The Paseo session list is too large.")

    async def prompt(self, session: str, text: str, accepted: Callable[[], None]) -> str:
        if not _session_id(session) or session == os.environ.get("PASEO_AGENT_ID"):
            raise CapabilityError("Choose a Paseo session.")
        async with self._connect() as connection:
            if connection.features.get("nonAgentMessageQueue") is not True:
                raise CapabilityError("Update the Paseo daemon to queue prompts.")
            snapshot = await connection.request("fetch_agent_request", "fetch_agent_response", agentId=session)
            agent = _object(snapshot.get("agent"))
            if (agent.get("id") != session or agent.get("status") != "idle" or agent.get("archivedAt")
                    or agent.get("activeTurn") or agent.get("pendingPermissions") != []
                    or agent.get("attentionReason") == "permission"):
                raise CapabilityError(_BLOCKED)
            subscription = None
            if connection.features.get("selectiveAgentTimeline") is True:
                subscribed = await connection.request(
                    "agent.timeline.set_subscription.request", "agent.timeline.set_subscription.response",
                    agentIds=[session],
                )
                if subscribed.get("agentIds") != [session]:
                    raise CapabilityError(_FAILED)
                subscription = subscribed.get("subscriptionId")
            turn = _TurnReply(session, str(uuid4()), subscription)
            receipt = await connection.request(
                "send_agent_message_request", "send_agent_message_response", observe=turn.observe,
                agentId=session, text=text, messageId=turn.message_id, activeTurnBehavior="queue",
            )
            if receipt.get("accepted") is not True or receipt.get("agentId") != session:
                raise CapabilityError(_FAILED)
            accepted()
            async with asyncio.timeout(_TURN_TIMEOUT):
                while not turn.finished:
                    turn.observe(*await connection.read())
            if turn.error:
                raise CapabilityError(turn.error)
            return reply_text(turn.text)

    async def create(self, *, cwd: str, provider: str) -> Session:
        if (not isinstance(cwd, str) or not cwd.strip() or "\x00" in cwd
                or not (PurePosixPath(cwd).is_absolute() or PureWindowsPath(cwd).is_absolute())):
            raise CapabilityError("Choose an absolute Paseo working directory.")
        provider_id, _, model = provider.partition("/") if isinstance(provider, str) else ("", "", "")
        if not provider_id or not model or any(char.isspace() or not char.isprintable() for char in provider):
            raise CapabilityError("Choose a Paseo provider and model.")
        async with self._connect() as connection:
            config = {"cwd": cwd, "provider": provider_id, "model": model}
            if connection.features.get("creationLifecycle") is True:
                result = await connection.request("agent.create.request", "agent.create.response",
                                                  config=config, idempotencyKey=str(uuid4()))
            else:
                result = await connection.request("create_agent_request", "status", config=config)
                if result.get("status") != "agent_created":
                    raise CapabilityError(_FAILED)
            agent = _object(result.get("agent"))
            if not _session_id(agent.get("id")):
                raise CapabilityError(_FAILED)
            return _session(agent)
