import asyncio
import json
import re
import socket
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

from switchboard.companion.caps import happy
from switchboard.companion.caps.base import CapabilityError, CompanionContext, JobContext
from switchboard.companion.harness import Harness

TOKEN = "a" * 43
SESSION = "a1b2c3d4"
CONVERSATION = "h_0123456789abcdef"
MODE = {"providerId": "codex", "modelId": "openai/gpt-5.6-sol", "effort": "medium",
        "permissionMode": "auto", "serviceTier": None}
JOB = JobContext("job", AsyncMock(), AsyncMock())


def prompt(**overrides):
    return {"session": SESSION, "conversation": CONVERSATION, "agent": "happy", "text": "hello\n世界", **overrides}


def agent(ident, **overrides):
    return {"id": ident, "status": "idle", "title": "private generated title", "archivedAt": None,
            "canSendMessages": True, "userVisible": True, **overrides}


def owner(**overrides):
    return {"status": "active", "compute": {"path": "/Users/private/project"}, **overrides}


def run(ident, *messages, status="completed"):
    return {"id": ident, "status": status, "messages": list(messages)}


def user(ident):
    return {"id": ident, "role": "user", "content": [{"type": "text", "text": "private user text"}]}


def answer(text):
    return {"role": "agent", "content": [
        {"type": "reasoning", "text": "private reasoning"},
        {"type": "tool_call", "result": {"output": "private tool data"}},
        {"type": "text", "text": text},
    ]}


@dataclass
class Daemon:
    calls: list = field(default_factory=list)
    payloads: dict = field(default_factory=lambda: {
        **{f"/v0/{name}": (200, {name: []}) for name in ("projects", "workspaces", "bots", "tasks")},
        f"/v0/agents/{SESSION}/mode": (200, {"mode": MODE}),
        f"/v0/agents/{SESSION}/send": (202, {}),
        f"/v0/agents/{SESSION}/messages": (200, {"runs": []}),
    })

    async def handle(self, request):
        assert request.url.host == "localhost"
        assert request.headers["authorization"] == f"Bearer {TOKEN}"
        path = request.url.path
        self.calls.append((request.method, path, dict(request.url.params), json.loads(request.content or b"null")))
        status, payload = self.payloads.get((path, request.url.params.get("before")), self.payloads[path])
        return httpx.Response(status, json=payload)


@pytest.fixture
def daemon(tmp_path, monkeypatch):
    home = tmp_path / "happy"
    folder = home / "agent"
    folder.mkdir(parents=True)
    (folder / "token").write_text(TOKEN + "\n")
    monkeypatch.setenv("HAPPY_HOME_DIR", str(home))
    path = str(folder / "server.sock")
    fixture = Daemon()

    def transport(*, uds):
        assert uds == path
        return httpx.MockTransport(fixture.handle)

    monkeypatch.setattr(happy.httpx, "AsyncHTTPTransport", transport)
    with socket.socket(socket.AF_UNIX) as unix:
        unix.bind(path)
        yield fixture


@pytest.fixture
def runtime(monkeypatch):
    shared = Harness()
    monkeypatch.setattr(happy, "harness", lambda: shared)
    emit = AsyncMock(return_value={})
    return happy.HappyCapability(), shared, CompanionContext("companion", emit), emit


async def test_transport_uses_default_unix_socket_and_local_bearer(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("HAPPY_HOME_DIR", raising=False)
    monkeypatch.setenv("HTTP_PROXY", "http://unreachable.example:1")
    folder = tmp_path / ".happy" / "agent"
    folder.mkdir(parents=True)
    (folder / "token").write_text(TOKEN)
    seen = []

    async def handle(reader, writer):
        headers = await reader.readuntil(b"\r\n\r\n")
        seen.append(headers.decode("ascii").split("\r\n"))
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}")
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    async with await asyncio.start_unix_server(handle, folder / "server.sock"):
        assert happy.HappyCapability().available() is None
        async with happy._client() as client:
            assert await happy._request(client, "health") == {}
    assert seen[0][0] == "GET /v0/health HTTP/1.1"
    assert f"authorization: bearer {TOKEN}" in [line.lower() for line in seen[0]]


def test_availability_requires_socket_and_valid_token(daemon):
    cap = happy.HappyCapability()
    assert cap.available() is None
    path = Path(happy._credentials()[0]).with_name("token")
    path.write_text("fake\r\nInjected: header")
    assert cap.available() == "Start Happy Agent on this device."
    path.unlink()
    assert cap.available() == "Start Happy Agent on this device."


async def test_list_discovers_sendable_active_and_idle_agents(daemon, runtime):
    cap, _, _, _ = runtime
    daemon.payloads.update({
        "/v0/projects": (200, {"projects": [
            owner(agents=[
                agent(SESSION, status="thinking", subtasks=[agent("subtask1", pendingQuestionId="question1")]),
                agent("hidden1", userVisible=False), agent("archived1", archivedAt=1),
                agent("managed1", canSendMessages=False), agent("../bad"),
            ]),
            owner(status="archived", agents=[agent("archivedproject1")]),
        ]}),
        "/v0/workspaces": (200, {"workspaces": [
            owner(compute={"path": "/Users/private/nested"}, agents=[agent("workspace1"), agent(SESSION)]),
        ]}),
        "/v0/bots": (200, {"bots": [owner(agent=agent("bot1", status="running_tools"))]}),
        "/v0/tasks": (200, {"tasks": [owner(agent=agent("task1")), owner(status="archived", agent=agent("task2"))]}),
    })
    result = await cap.invoke("list", {}, JOB)
    assert [(row["session"], row["state"], row["dir"]) for row in result["sessions"]] == [
        (SESSION, "working", "project"), ("subtask1", "blocked", "project"),
        ("workspace1", "idle", "nested"), ("bot1", "working", "project"), ("task1", "idle", "project"),
    ]
    assert all(row["agent"] == row["harness"] == "happy" and not row["name"] for row in result["sessions"])
    assert "/Users/private" not in str(result) and "private generated title" not in str(result)
    assert {(method, path) for method, path, _, _ in daemon.calls} == {
        ("GET", f"/v0/{name}") for name in ("projects", "workspaces", "bots", "tasks")
    }
    with pytest.raises(CapabilityError, match="List takes no arguments"):
        await cap.invoke("list", {"all": True}, JOB)


async def test_reconcile_reports_session_end_and_preserves_state_on_error(daemon, runtime):
    cap, _, ctx, emit = runtime
    daemon.payloads["/v0/projects"] = (200, {"projects": [owner(agents=[agent(SESSION)])]})
    daemon.payloads["/v0/workspaces"] = (503, {})
    async with happy._client() as client:
        await cap._reconcile(client, ctx)
        daemon.payloads["/v0/projects"] = (502, {})
        with pytest.raises(CapabilityError):
            await cap._reconcile(client, ctx)
        daemon.payloads["/v0/projects"] = (200, {"projects": []})
        await cap._reconcile(client, ctx)
    assert [(kind, row["state"]) for kind, row in (call.args for call in emit.call_args_list)] == [
        ("happy.session", "idle"), ("happy.session", "ended"),
    ]


async def test_prompt_copies_mode_and_derives_a_stable_daemon_message_id(daemon, runtime):
    cap, shared, _, _ = runtime
    daemon.payloads[f"/v0/agents/{SESSION}/mode"] = (200, {"mode": {**MODE, "serviceTier": "priority"}})
    daemon.payloads[f"/v0/agents/{SESSION}/send"] = (202, "irrelevant durable response")
    for _ in range(2):
        assert await cap.invoke("prompt", prompt(), JOB) == {"delivered": True}
    first, second = daemon.calls[1], daemon.calls[3]
    assert first == second
    assert daemon.calls[0] == daemon.calls[2] == ("GET", f"/v0/agents/{SESSION}/mode", {}, None)
    assert first[:3] == ("POST", f"/v0/agents/{SESSION}/send", {})
    ident = first[3]["id"]
    assert re.fullmatch(r"[a-f][a-f0-9]{23}", ident)
    assert ident == "a" + sha256(CONVERSATION.encode()).hexdigest()[:23]
    assert first[3] == {"id": ident, "text": prompt()["text"], "mode": {**MODE, "serviceTier": "priority"}}
    wake = shared.pending([f"happy:{SESSION}:{ident}"])
    assert (wake.session, wake.conversation, wake.agent) == (SESSION, CONVERSATION, "happy")


async def test_untouched_agent_uses_configured_default_mode(daemon, runtime):
    cap, _, _, _ = runtime
    daemon.payloads[f"/v0/agents/{SESSION}/mode"] = (200, {"mode": None})
    daemon.payloads["/v0/config"] = (200, {"config": {"defaults": {
        key: value for key, value in MODE.items() if key != "serviceTier"
    }}})
    assert await cap.invoke("prompt", prompt(), JOB) == {"delivered": True}
    assert [call[1] for call in daemon.calls] == [
        f"/v0/agents/{SESSION}/mode", "/v0/config", f"/v0/agents/{SESSION}/send",
    ]
    assert daemon.calls[-1][3]["mode"] == MODE


@pytest.mark.parametrize(("args", "error"), [
    (prompt(session="../../config"), "Choose a Happy agent ID"),
    (prompt(session="SomeId"), "Choose a Happy agent ID"),
    (prompt(text="   "), "Provide prompt text"),
    (prompt(text="\0"), "unsupported characters"),
])
async def test_invalid_prompts_make_no_requests(daemon, runtime, args, error):
    cap, shared, _, _ = runtime
    with pytest.raises(CapabilityError, match=error):
        await cap.invoke("prompt", args, JOB)
    assert not daemon.calls and not shared.wakes


@pytest.mark.parametrize("status", [200, 302, 401, 404, 409, 500])
async def test_failed_sends_do_not_arm_native_reply_or_expose_error_body(daemon, runtime, status):
    cap, shared, _, _ = runtime
    daemon.payloads[f"/v0/agents/{SESSION}/send"] = (status, {"error": "private details"})
    with pytest.raises(CapabilityError, match=r"^Happy could not complete the request\.|^The Happy agent is unavailable\.") as error:
        await cap.invoke("prompt", prompt(), JOB)
    assert "private details" not in str(error.value) and not shared.wakes


async def test_native_reply_requires_matching_completed_run_and_uses_original_handle(daemon, runtime):
    cap, shared, ctx, emit = runtime
    path = f"/v0/agents/{SESSION}/messages"
    await cap.invoke("prompt", prompt(), JOB)
    ident = daemon.calls[-1][3]["id"]
    other = run("runother", user("other"), answer("unrelated"))
    daemon.payloads[path] = (200, {"runs": [other, run("runown", user(ident), answer("draft"), status="running")]})
    async with happy._client() as client:
        await cap._replies(client, ctx)
        assert not emit.called
        daemon.payloads[path] = (200, {"runs": [other, run("runown", user(ident), answer("First"), answer("Final"))]})
        await cap._replies(client, ctx)
        await cap._replies(client, ctx)
    assert daemon.calls[-1] == ("GET", path, {"omitToolData": "true"}, None)
    emit.assert_awaited_once_with("happy.reply", {
        "session": SESSION, "conversation": CONVERSATION, "agent": "happy", "text": "First\n\nFinal",
    })
    assert not shared.wakes


async def test_capability_loop_reports_sessions_and_relays_native_reply(daemon, runtime):
    cap, _, ctx, emit = runtime
    await cap.invoke("prompt", prompt(), JOB)
    ident = daemon.calls[-1][3]["id"]
    daemon.payloads["/v0/projects"] = (200, {"projects": [owner(agents=[agent(SESSION)])]})
    daemon.payloads[f"/v0/agents/{SESSION}/messages"] = (200, {
        "runs": [run("runown", user(ident), answer("Done."))],
    })
    replied = asyncio.Event()

    async def collect(kind, _payload):
        if kind == "happy.reply":
            replied.set()
        return {}

    emit.side_effect = collect
    listener = asyncio.create_task(cap.run(ctx))
    try:
        await asyncio.wait_for(replied.wait(), timeout=2)
    finally:
        listener.cancel()
        with pytest.raises(asyncio.CancelledError):
            await listener
    assert [call.args[0] for call in emit.call_args_list] == ["happy.session", "happy.reply"]


async def test_two_prompts_on_same_agent_keep_distinct_handles_across_history_pages(daemon, runtime):
    cap, _, ctx, emit = runtime
    another = "h_fedcba9876543210"
    await cap.invoke("prompt", prompt(), JOB)
    old = daemon.calls[-1][3]["id"]
    await cap.invoke("prompt", prompt(conversation=another, agent="desk"), JOB)
    new = daemon.calls[-1][3]["id"]
    assert old != new
    path = f"/v0/agents/{SESSION}/messages"
    daemon.payloads[path] = (200, {"runs": [run("runnew", user(new), answer("new"))], "hasMore": True})
    daemon.payloads[path, "runnew"] = (200, {"runs": [run("runold", user(old), answer("old"))], "hasMore": False})
    async with happy._client() as client:
        await cap._replies(client, ctx)
    assert [(event, row["conversation"], row["agent"], row["text"]) for event, row in
            (call.args for call in emit.call_args_list)] == [
        ("happy.reply", another, "desk", "new"), ("happy.reply", CONVERSATION, "happy", "old"),
    ]


@pytest.mark.parametrize(("status", "extra"), [("completed", [user("other")]), ("failed", []), ("aborted", [])])
async def test_ambiguous_or_unsuccessful_runs_do_not_relay(daemon, runtime, status, extra):
    cap, shared, ctx, emit = runtime
    await cap.invoke("prompt", prompt(), JOB)
    ident = daemon.calls[-1][3]["id"]
    daemon.payloads[f"/v0/agents/{SESSION}/messages"] = (200, {
        "runs": [run("runown", user(ident), *extra, answer("mixed or partial"), status=status)],
    })
    async with happy._client() as client:
        await cap._replies(client, ctx)
    assert not emit.called and not shared.wakes
