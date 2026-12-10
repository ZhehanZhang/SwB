from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest
from aiohttp import web

from switchboard.companion.caps import _aoe_api
from switchboard.companion.caps._ade_api import ApiUnavailable
from switchboard.companion.caps._aoe_api import AoeAPI
from switchboard.companion.caps.base import CapabilityError

_EPOCH = "aoe-runtime-epoch"
_REV = "aoe-runtime-revision"
_ROOT = "/api/sessions"
_ID = "session-1"


def _row(ident: str = _ID, **changes: Any) -> dict[str, Any]:
    return {
        "id": ident, "title": "Fix\ntests", "project_path": "/home/agent/repo", "status": "Idle",
        "profile": "work", "has_terminal": True, **changes,
    }


def _body(body: dict, *, status: int = 200, revision: int = 10, epoch: str = "daemon") -> web.Response:
    return web.json_response(body, status=status, headers={_EPOCH: epoch, _REV: str(revision)})


def _directory(*rows: dict):
    async def handler(request: web.Request) -> web.Response:
        assert request.query.get("state") == "live"
        return _body({"sessions": rows})

    return handler


async def _runtime(request: web.Request) -> web.WebSocketResponse:
    assert request.headers.get("Authorization") == "Bearer test-token"
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    await ws.send_json({"kind": "hello", "data": {"protocol_version": 6, "epoch": "daemon", "local_owner": False}})
    return ws


async def _snapshot(ws: web.WebSocketResponse, revision: int, *rows: dict) -> None:
    await ws.send_json({"kind": "snapshot", "data": {
        "cursor": {"epoch": "daemon", "revision": revision}, "sessions": rows,
    }})


@asynccontextmanager
async def _server(app: web.Application) -> AsyncIterator[str]:
    runner = web.AppRunner(app)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        yield f"http://127.0.0.1:{runner.addresses[0][1]}"
    finally:
        await runner.cleanup()


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch):
    monkeypatch.delenv("AOE_DAEMON_URL", raising=False)
    monkeypatch.delenv("AOE_SESSION_ID", raising=False)
    monkeypatch.setattr(_aoe_api, "_POLL_INTERVAL", 0)


async def test_unix_same_user_socket_lists_sessions_without_tcp_secret(tmp_path, monkeypatch):
    monkeypatch.setenv("AOE_SESSION_ID", "self")
    parent = tmp_path / "daemon"
    parent.mkdir(mode=0o700)
    socket_path = parent / "api.sock"
    seen = []

    async def handler(request: web.Request) -> web.Response:
        seen.append(request.headers.get("Authorization"))
        return await _directory(
            _row(), _row("busy", status="Running"), _row("blocked", status="Waiting"), _row("self"),
            _row("archived", archived_at="2026-12-10"), _row("trashed", trashed_at="2026-12-10"),
            _row("stopped", status="Stopped"), _row("../bad"),
        )(request)

    app = web.Application()
    app.router.add_get(_ROOT, handler)
    runner = web.AppRunner(app)
    await runner.setup()
    try:
        await web.UnixSite(runner, str(socket_path)).start()
        socket_path.chmod(0o600)
        sessions = await AoeAPI(socket_path=str(socket_path)).list_sessions()
    finally:
        await runner.cleanup()
    assert seen == [None]
    assert set(sessions) == {_ID, "busy", "blocked"}
    assert sessions[_ID].name == "Fixtests"
    assert sessions[_ID].dir == "repo"
    assert sessions[_ID].reader is True
    assert sessions["busy"].state == "working"
    assert sessions["blocked"].state == "blocked"


async def test_absent_socket_and_unsafe_socket_have_separate_fallback_behavior(tmp_path):
    with pytest.raises(ApiUnavailable):
        await AoeAPI(socket_path=str(tmp_path / "missing")).list_sessions()
    fake = tmp_path / "file.sock"
    fake.write_text("not a socket")
    with pytest.raises(CapabilityError, match="private Agent of Empires socket") as exc:
        await AoeAPI(socket_path=str(fake)).list_sessions()
    assert not isinstance(exc.value, ApiUnavailable)


@pytest.mark.parametrize("status", [401, 403])
async def test_explicit_token_refusal_cannot_fall_back_or_expose_secret(status):
    async def handler(request: web.Request) -> web.Response:
        assert request.headers.get("Authorization") == "Bearer test-token"
        return web.Response(status=status, text="test-token")

    app = web.Application()
    app.router.add_get(_ROOT, handler)
    async with _server(app) as url:
        with pytest.raises(CapabilityError, match="bearer token") as exc:
            await AoeAPI("test-token", url=url).list_sessions()
    assert not isinstance(exc.value, ApiUnavailable)
    assert "test-token" not in str(exc.value)


async def test_tcp_redirects_are_not_followed():
    called = []

    async def handler(_request: web.Request) -> web.Response:
        raise web.HTTPFound("/other")

    async def other(_request: web.Request) -> web.Response:
        called.append(1)
        return web.json_response({})

    app = web.Application()
    app.router.add_get(_ROOT, handler)
    app.router.add_get("/other", other)
    async with _server(app) as url:
        with pytest.raises(CapabilityError):
            await AoeAPI("test-token", url=url).list_sessions()
    assert called == []


@pytest.mark.parametrize("url", ["http://example.com", "http://login:secret@127.0.0.1:8080", "http://localhost/?token=x"])
def test_rejects_explicit_unsafe_tcp_endpoints(url):
    with pytest.raises(CapabilityError, match="Choose a local"):
        AoeAPI("test-token", url=url)


def test_explicit_local_tcp_requires_claim():
    with pytest.raises(CapabilityError, match="bearer token"):
        AoeAPI(url="http://127.0.0.1:8080")


async def test_terminal_uses_no_revive_and_reads_only_matching_nonce():
    accepted = asyncio.Event()
    idle = asyncio.Event()
    called = []
    markers = []

    async def runtime(request: web.Request) -> web.StreamResponse:
        ws = await _runtime(request)
        await _snapshot(ws, 10, _row())
        await asyncio.wait_for(accepted.wait(), 1)
        await _snapshot(ws, 11, _row(status="Running"))
        await asyncio.sleep(0.01)
        assert called == []
        idle.set()
        await _snapshot(ws, 12, _row())
        await ws.receive()
        return ws

    async def send(request: web.Request) -> web.Response:
        assert request.headers.get("Authorization") == "Bearer test-token"
        assert request.headers.get(_EPOCH) == "daemon"
        body = await request.json()
        assert body["revive"] is False
        assert body["message"].startswith("Continue this terminal session.\n")
        markers.extend(re.findall(r"SWB-[a-f0-9]+-(?:START|END)", body["message"]))
        return _body({"sent": True}, revision=11)

    async def output(request: web.Request) -> web.Response:
        assert idle.is_set()
        assert request.query.get("format") == "text"
        called.append("output")
        content = "SWB-old-START\nA previous reply\nSWB-old-END"
        if len(called) > 1:
            content += f"\n{markers[0]}\nFinal answer.\n{markers[1]}"
        return _body({"id": _ID, "format": "text", "content": content})

    app = web.Application()
    app.router.add_get(_ROOT, _directory(_row()))
    app.router.add_get("/api/runtime/ws", runtime)
    app.router.add_post(f"{_ROOT}/{_ID}/send", send)
    app.router.add_get(f"{_ROOT}/{_ID}/output", output)
    async with _server(app) as url:
        assert await AoeAPI("test-token", url=url).prompt(_ID, "Continue this terminal session.", accepted.set) == "Final answer."
    assert called == ["output", "output"]


async def test_terminal_confirmations_with_wrong_epoch_or_stale_revision_cannot_fall_back():
    for epoch, revision in [("different", 11), ("daemon", 9)]:
        calls = []

        async def runtime(request: web.Request) -> web.StreamResponse:
            ws = await _runtime(request)
            await _snapshot(ws, 10, _row())
            await ws.receive()
            return ws

        async def send(_request: web.Request) -> web.Response:
            calls.append("send")
            return _body({"sent": True}, revision=revision, epoch=epoch)

        app = web.Application()
        app.router.add_get(_ROOT, _directory(_row()))
        app.router.add_get("/api/runtime/ws", runtime)
        app.router.add_post(f"{_ROOT}/{_ID}/send", send)
        async with _server(app) as url:
            with pytest.raises(CapabilityError) as exc:
                await AoeAPI("test-token", url=url).prompt(_ID, "Continue.", lambda: calls.append("accepted"))
        assert calls == ["send"]
        assert not isinstance(exc.value, ApiUnavailable)


async def test_session_must_be_idle_before_any_mutation():
    calls = []

    async def send(_request: web.Request) -> web.Response:
        calls.append("send")
        return _body({"sent": True})

    app = web.Application()
    app.router.add_get(_ROOT, _directory(_row(status="Waiting")))
    app.router.add_post(f"{_ROOT}/{_ID}/send", send)
    async with _server(app) as url:
        with pytest.raises(CapabilityError, match="Choose an idle"):
            await AoeAPI("test-token", url=url).prompt(_ID, "Continue.", lambda: calls.append("accepted"))
    assert calls == []


@pytest.mark.parametrize("disposition", ["sent", "queued"])
async def test_structured_replay_filters_other_turns_and_reassembles_last_reply(disposition):
    calls = []
    prompt_id = []

    def frame(seq: int, kind: str, **event: Any) -> dict[str, Any]:
        return {"session_id": _ID, "seq": seq, "event": {kind: event}}

    async def replay(request: web.Request) -> web.Response:
        assert request.headers.get(_EPOCH) == "daemon"
        since = int(request.query["since"])
        if since == 2**64 - 1:
            return _body({"highest_seq": 100, "frames": [], "lost": False})
        assert calls == ["accepted"]
        if since == 100:
            return _body({"lost": False, "has_more": True, "next_cursor": 104, "frames": [
                frame(101, "UserPromptSent", text="Continue.", prompt_id="other-message"),
                frame(102, "AgentMessageChunk", text="Unrelated answer."),
                frame(103, "Stopped", reason="end_turn"),
                frame(104, "UserPromptSent", text="Continue.", prompt_id=prompt_id[0]),
            ]})
        assert since == 104
        return _body({"lost": False, "has_more": True, "next_cursor": 110, "frames": [
            frame(105, "TurnStarted", generation=1, ordinal=10),
            frame(106, "AgentMessageChunk", text="Going to check.", message_id="intro"),
            frame(107, "AgentThoughtChunk", text="Do not publish."),
            frame(108, "AgentMessageChunk", text="Final ", message_id="final"),
            frame(109, "AgentMessageChunk", text="answer.", message_id="final"),
            frame(110, "Stopped", reason="end_turn"),
        ]})

    async def send(request: web.Request) -> web.Response:
        assert request.headers.get(_EPOCH) == "daemon"
        body = await request.json()
        assert body["no_revive"] is True
        assert body["text"] == "Continue."
        prompt_id.append(body["prompt_id"])
        receipt = {"seq": 104} if disposition == "sent" else {"queued_id": "queued-1"}
        return _body({"disposition": disposition, **receipt}, status=202)

    app = web.Application()
    app.router.add_get(_ROOT, _directory(_row(view="structured", has_terminal=False)))
    app.router.add_post(f"{_ROOT}/{_ID}/acp/prompt", send)
    app.router.add_get(f"{_ROOT}/{_ID}/acp/replay", replay)
    async with _server(app) as url:
        assert await AoeAPI("test-token", url=url).prompt(_ID, "Continue.", lambda: calls.append("accepted")) == "Final answer."


async def test_structured_merged_turn_cannot_publish_an_uncorrelated_reply():
    calls = []
    prompt_id = []

    async def send(request: web.Request) -> web.Response:
        prompt_id.append((await request.json())["prompt_id"])
        return _body({"disposition": "queued", "queued_id": "queued-1"}, status=202)

    async def replay(request: web.Request) -> web.Response:
        if request.query.get("limit") == "1":
            return _body({"highest_seq": 8})
        return _body({"lost": False, "frames": [{
            "session_id": _ID, "seq": 9, "event": {
                "UserPromptSent": {"prompt_id": "another-prompt", "merged_prompt_ids": [prompt_id[0]]},
            },
        }]})

    app = web.Application()
    app.router.add_get(_ROOT, _directory(_row(view="structured")))
    app.router.add_post(f"{_ROOT}/{_ID}/acp/prompt", send)
    app.router.add_get(f"{_ROOT}/{_ID}/acp/replay", replay)
    async with _server(app) as url:
        with pytest.raises(CapabilityError, match="mixed the prompt") as exc:
            await AoeAPI("test-token", url=url).prompt(_ID, "Continue.", lambda: calls.append("accepted"))
    assert calls == ["accepted"]
    assert not isinstance(exc.value, ApiUnavailable)


async def test_create_waits_for_same_epoch_snapshot_at_receipt_revision():
    requested = []

    async def runtime(request: web.Request) -> web.StreamResponse:
        ws = await _runtime(request)
        await _snapshot(ws, 10)
        if requested:
            await _snapshot(ws, 11, _row(title="Canonical session"))
        await ws.receive()
        return ws

    async def create(request: web.Request) -> web.Response:
        assert request.headers.get(_EPOCH) == "daemon"
        assert request.query.get("wait") == "ready"
        body = await request.json()
        assert body.pop("idempotency_key")
        requested.append(body)
        return _body(_row(title="Receipt only"), status=201, revision=11)

    async def about(_request: web.Request) -> web.Response:
        return _body({"profile": "work"})

    app = web.Application()
    app.router.add_get("/api/runtime/ws", runtime)
    app.router.add_get("/api/about", about)
    app.router.add_post(_ROOT, create)
    async with _server(app) as url:
        session = await AoeAPI("test-token", url=url).create(cwd="/explicit/repo", provider="codex")
    assert requested == [{"path": "/explicit/repo", "tool": "codex", "profile": "work"}]
    assert session.session == _ID
    assert session.name == "Canonical session"


@pytest.mark.parametrize(("cwd", "provider"), [("~/repo", "codex"), ("/repo", "codex --unsafe")])
async def test_create_rejects_implicit_paths_and_command_overrides(cwd, provider):
    with pytest.raises(CapabilityError, match="Choose"):
        await AoeAPI().create(cwd=cwd, provider=provider)
