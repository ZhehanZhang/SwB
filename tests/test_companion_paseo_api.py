from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

import pytest
from aiohttp import web

from switchboard.companion.caps import _paseo_api
from switchboard.companion.caps._ade_api import ApiUnavailable
from switchboard.companion.caps._paseo_api import PaseoAPI
from switchboard.companion.caps.base import CapabilityError

_AGENT = "agent-123"
_SUB = "sub-123"
_TURN = "turn-123"


@asynccontextmanager
async def _serve(handler: Callable[[web.Request], Awaitable[web.StreamResponse]]) -> AsyncIterator[str]:
    app = web.Application()
    app.router.add_get("/ws", handler)
    runner = web.AppRunner(app)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        yield f"ws://127.0.0.1:{runner.addresses[0][1]}/ws"
    finally:
        await runner.cleanup()


async def _session(ws: web.WebSocketResponse, kind: str, **payload: Any) -> None:
    await ws.send_json({"type": "session", "message": {"type": kind, "payload": payload}})


async def _hello(
    ws: web.WebSocketResponse, request: web.Request, *, password: str | None = None, **features: bool,
) -> None:
    await ws.prepare(request)
    hello = await ws.receive_json()
    assert hello["type"] == "hello"
    assert hello["clientType"] == "cli"
    assert hello["protocolVersion"] == 1
    assert hello["clientId"].startswith("swb-")
    if password:
        assert hello["auth"] == {"kind": "password", "password": password}
    else:
        assert "auth" not in hello
    await _session(ws, "status", status="server_info", serverId="paseo-test", protocolVersion=1, features=features)


async def _request(ws: web.WebSocketResponse, kind: str) -> dict[str, Any]:
    wire = await ws.receive_json()
    assert wire["type"] == "session"
    message = wire["message"]
    assert message["type"] == kind
    assert message["requestId"]
    return message


def _agent(agent_id: str = _AGENT, **overrides: Any) -> dict[str, Any]:
    return {
        "id": agent_id, "status": "idle", "provider": "codex", "title": "Design\n review",
        "cwd": "/home/user/design", "pendingPermissions": [], "archivedAt": None, **overrides,
    }


async def _prompt_request(
    request: web.Request, *, blocked: bool = False,
) -> tuple[web.WebSocketResponse, dict[str, Any]]:
    ws = web.WebSocketResponse()
    await _hello(ws, request, nonAgentMessageQueue=True, selectiveAgentTimeline=True)
    fetched = await _request(ws, "fetch_agent_request")
    assert fetched["agentId"] == _AGENT
    agent = _agent(status="running", pendingPermissions=[{"requestId": "a"}]) if blocked else _agent()
    await _session(ws, "fetch_agent_response", requestId=fetched["requestId"], agent=agent, error=None)
    if blocked:
        return ws, {}
    subscribed = await _request(ws, "agent.timeline.set_subscription.request")
    assert subscribed["agentIds"] == [_AGENT]
    await _session(ws, "agent.timeline.set_subscription.response", requestId=subscribed["requestId"],
                   agentIds=[_AGENT], subscriptionId=_SUB)
    prompt = await _request(ws, "send_agent_message_request")
    assert prompt["agentId"] == _AGENT
    assert prompt["text"] == "Continue the review."
    assert prompt["activeTurnBehavior"] == "queue"
    assert prompt["messageId"]
    return ws, prompt


async def _receipt(ws: web.WebSocketResponse, prompt: dict[str, Any]) -> None:
    await _session(ws, "send_agent_message_response", requestId=prompt["requestId"], agentId=_AGENT,
                   messageId=prompt["messageId"], accepted=True, deliveryStatus="queued", error=None)


async def _stream(
    ws: web.WebSocketResponse, event_kind: str, *, agent_id: str = _AGENT,
    subscription_id: str = _SUB, turn_id: str = _TURN, **event: Any,
) -> None:
    await _session(ws, "agent_stream", agentId=agent_id, subscriptionId=subscription_id,
                   timestamp="2026-12-10T00:00:00.000Z",
                   event={"type": event_kind, "provider": "codex", "turnId": turn_id, **event})


async def _user(ws: web.WebSocketResponse, prompt: dict[str, Any], **stream: Any) -> None:
    await _stream(ws, "timeline", item={
        "type": "user_message", "text": "Continue the review.", "clientMessageId": prompt["messageId"],
    }, **stream)


async def test_lists_paginated_sessions_using_claim_password(monkeypatch):
    monkeypatch.setenv("PASEO_AGENT_ID", "own-agent")

    async def handler(request: web.Request) -> web.StreamResponse:
        assert "Authorization" not in request.headers
        ws = web.WebSocketResponse()
        await _hello(ws, request, password="mock password with spaces")
        first = await _request(ws, "fetch_agents_request")
        assert first["filter"] == {"includeArchived": False}
        assert "cursor" not in first["page"]
        await _session(ws, "fetch_agents_response", requestId="different-request", entries=[])
        await _session(ws, "fetch_agents_response", requestId=first["requestId"],
                       entries=[{"agent": _agent()}], pageInfo={"hasMore": True, "nextCursor": "next"})
        second = await _request(ws, "fetch_agents_request")
        assert second["page"]["cursor"] == "next"
        await _session(ws, "fetch_agents_response", requestId=second["requestId"], entries=[
            {"agent": _agent("busy", status="running")},
            {"agent": _agent("blocked", status="running", pendingPermissions=[{}])},
            {"agent": _agent("own-agent")},
            {"agent": _agent("archived", archivedAt="2026-12-10T00:00:00.000Z")},
            {"agent": _agent("ended", status="closed")},
            {"agent": _agent("../bad")},
        ], pageInfo={"hasMore": False, "nextCursor": None})
        await ws.receive()
        return ws

    async with _serve(handler) as url:
        result = await PaseoAPI("mock password with spaces", url=url).list_sessions()

    assert set(result) == {_AGENT, "busy", "blocked"}
    assert result[_AGENT].name == "Design review"
    assert result[_AGENT].dir == "design"
    assert result[_AGENT].state == "idle"
    assert result[_AGENT].reader is True
    assert result["busy"].state == "working"
    assert result["blocked"].state == "blocked"


async def test_streams_only_the_final_message_of_our_turn():
    accepted = asyncio.Event()

    async def handler(request: web.Request) -> web.StreamResponse:
        ws, prompt = await _prompt_request(request)
        await _user(ws, {"messageId": "another-message"}, turn_id="unrelated-turn")
        await _stream(ws, "turn_completed", turn_id="unrelated-turn")
        await _user(ws, prompt, agent_id="another-agent", turn_id="unrelated-turn")
        await _user(ws, prompt, subscription_id="other-sub", turn_id="unrelated-turn")
        await _user(ws, prompt)
        await _stream(ws, "timeline", item={"type": "assistant_message", "text": "A preamble", "messageId": "m1"})
        await _stream(ws, "timeline", item={"type": "reasoning", "text": "private reasoning"})
        await _receipt(ws, prompt)
        await asyncio.wait_for(accepted.wait(), 1)
        await _stream(ws, "timeline", turn_id="unrelated-turn",
                      item={"type": "assistant_message", "text": "some other reply"})
        await _stream(ws, "timeline", item={"type": "assistant_message", "text": "Final ", "messageId": "m2"})
        await _stream(ws, "timeline", item={"type": "notification", "level": "info", "message": "ignored"})
        await _stream(ws, "timeline", item={"type": "assistant_message", "text": "answer.", "messageId": "m2"})
        await _stream(ws, "turn_completed")
        await ws.receive()
        return ws

    calls = []

    def acknowledge():
        calls.append(_AGENT)
        accepted.set()

    async with _serve(handler) as url:
        assert await PaseoAPI(url=url).prompt(_AGENT, "Continue the review.", acknowledge) == "Final answer."
    assert calls == [_AGENT]


async def test_fast_turn_finishes_before_send_receipt():
    async def handler(request: web.Request) -> web.StreamResponse:
        ws, prompt = await _prompt_request(request)
        await _user(ws, prompt)
        await _stream(ws, "timeline", item={"type": "assistant_message", "text": "Done."})
        await _stream(ws, "turn_completed")
        await _receipt(ws, prompt)
        await ws.receive()
        return ws

    calls = []
    async with _serve(handler) as url:
        assert await PaseoAPI(url=url).prompt(_AGENT, "Continue the review.", lambda: calls.append(1)) == "Done."
    assert calls == [1]


@pytest.mark.parametrize("terminal", ["turn_failed", "turn_canceled", "permission_requested", "disconnect"])
async def test_accepted_turn_failure_cannot_fall_back(terminal):
    async def handler(request: web.Request) -> web.StreamResponse:
        ws, prompt = await _prompt_request(request)
        await _receipt(ws, prompt)
        if terminal == "disconnect":
            await ws.close()
        else:
            await _user(ws, prompt)
            await _stream(ws, terminal, error="daemon detail should stay local")
            await ws.receive()
        return ws

    calls = []
    async with _serve(handler) as url:
        with pytest.raises(CapabilityError, match="Paseo") as exc:
            await PaseoAPI(url=url).prompt(_AGENT, "Continue the review.", lambda: calls.append(1))
    assert calls == [1]
    assert not isinstance(exc.value, ApiUnavailable)
    assert "daemon detail" not in str(exc.value)


async def test_disconnect_after_send_before_receipt_cannot_fall_back():
    async def handler(request: web.Request) -> web.StreamResponse:
        ws, _ = await _prompt_request(request)
        await ws.close()
        return ws

    calls = []
    async with _serve(handler) as url:
        with pytest.raises(CapabilityError) as exc:
            await PaseoAPI(url=url).prompt(_AGENT, "Continue the review.", lambda: calls.append(1))
    assert not isinstance(exc.value, ApiUnavailable)
    assert calls == []


async def test_permission_and_busy_snapshot_prevent_send():
    async def handler(request: web.Request) -> web.StreamResponse:
        ws, _ = await _prompt_request(request, blocked=True)
        assert (await ws.receive()).type.name == "CLOSE"
        return ws

    calls = []
    async with _serve(handler) as url:
        with pytest.raises(CapabilityError, match="not ready"):
            await PaseoAPI(url=url).prompt(_AGENT, "Continue the review.", lambda: calls.append(1))
    assert calls == []


async def test_older_daemon_never_interrupts_turn_to_send():
    async def handler(request: web.Request) -> web.StreamResponse:
        ws = web.WebSocketResponse()
        await _hello(ws, request)
        assert (await ws.receive()).type.name == "CLOSE"
        return ws

    async with _serve(handler) as url:
        with pytest.raises(CapabilityError, match="Update the Paseo daemon") as exc:
            await PaseoAPI(url=url).prompt(_AGENT, "Continue the review.", lambda: None)
    assert not isinstance(exc.value, ApiUnavailable)


async def test_turn_deadline_after_receipt_is_not_unavailable(monkeypatch):
    monkeypatch.setattr(_paseo_api, "_TURN_TIMEOUT", 0.01)

    async def handler(request: web.Request) -> web.StreamResponse:
        ws, prompt = await _prompt_request(request)
        await _receipt(ws, prompt)
        await ws.receive()
        return ws

    async with _serve(handler) as url:
        with pytest.raises(CapabilityError, match="timed out") as exc:
            await PaseoAPI(url=url).prompt(_AGENT, "Continue the review.", lambda: None)
    assert not isinstance(exc.value, ApiUnavailable)


async def test_missing_daemon_is_unavailable():
    async def handler(_request: web.Request) -> web.StreamResponse:
        raise AssertionError("The server should be closed.")

    async with _serve(handler) as url:
        pass
    with pytest.raises(ApiUnavailable, match="unavailable"):
        await PaseoAPI(url=url).list_sessions()


async def test_password_rejection_is_not_unavailable_or_echoed():
    async def handler(request: web.Request) -> web.StreamResponse:
        assert request.headers.get("Authorization") == "Bearer fake-secret"
        assert request.headers.get("Sec-WebSocket-Protocol") == "paseo.bearer.fake-secret"
        ws = web.WebSocketResponse(protocols=["paseo.bearer.fake-secret"])
        await ws.prepare(request)
        assert (await ws.receive_json())["auth"] == {"kind": "password", "password": "fake-secret"}
        await ws.send_json({"type": "hello.rejected", "reason": "incorrect_password", "message": "fake-secret"})
        await ws.close()
        return ws

    async with _serve(handler) as url:
        with pytest.raises(CapabilityError, match="Check its password") as exc:
            await PaseoAPI("fake-secret", url=url).list_sessions()
    assert not isinstance(exc.value, ApiUnavailable)
    assert "fake-secret" not in str(exc.value)


@pytest.mark.parametrize("modern", [False, True])
async def test_creates_agent_in_explicit_cwd_with_explicit_model(modern):
    async def handler(request: web.Request) -> web.StreamResponse:
        ws = web.WebSocketResponse()
        await _hello(ws, request, creationLifecycle=modern)
        created = await _request(ws, "agent.create.request" if modern else "create_agent_request")
        assert created["config"] == {"cwd": "/example/repo", "provider": "opencode", "model": "anthropic/example"}
        assert "initialPrompt" not in created
        agent = _agent("new-agent", cwd=created["config"]["cwd"])
        if modern:
            assert created["idempotencyKey"]
            await _session(ws, "agent.create.response", requestId=created["requestId"], agent=agent, error=None)
        else:
            await _session(ws, "status", status="agent_created", requestId=created["requestId"],
                           agent=agent, agentId="new-agent")
        await ws.receive()
        return ws

    async with _serve(handler) as url:
        session = await PaseoAPI(url=url).create(cwd="/example/repo", provider="opencode/anthropic/example")
    assert session.session == "new-agent"
    assert session.dir == "repo"


@pytest.mark.parametrize(("cwd", "provider"), [("~/repo", "codex/model"), ("/repo", "codex"), ("", "codex/model")])
async def test_creation_requires_explicit_cwd_and_model(cwd, provider):
    with pytest.raises(CapabilityError, match="Choose") as exc:
        await PaseoAPI().create(cwd=cwd, provider=provider)
    assert not isinstance(exc.value, ApiUnavailable)


@pytest.mark.parametrize("url", ["ws://outside.example/ws", "ws://user:secret@127.0.0.1/ws", "http://127.0.0.1/ws"])
def test_rejects_unsafe_daemon_endpoints(url):
    with pytest.raises(CapabilityError, match="local or secure"):
        PaseoAPI(url=url)
