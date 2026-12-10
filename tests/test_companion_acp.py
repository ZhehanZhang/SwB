import asyncio
from contextlib import suppress
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from conftest import eventually, principal
from switchboard.companion.caps import acp, registry
from switchboard.companion.caps.base import CapabilityError, CompanionContext, JobContext
from switchboard.companion.harness import Harness
from switchboard.companions import CompanionError, DeviceActionError
from test_companion_ade import executable
from test_local_block import CFG, REX_REPORT, device, emit

FAKE_AGENT = """
import json
import sys

def send(**fields):
    print(json.dumps({"jsonrpc": "2.0", **fields}), flush=True)

sessions = {}
for line in sys.stdin:
    message = json.loads(line)
    method, params = message.get("method"), message.get("params", {})
    ident = message["id"]
    if method == "initialize":
        assert params["protocolVersion"] == 1 and params["clientCapabilities"] == {}
        send(id=ident, result={"protocolVersion": 1})
    elif method == "session/new":
        assert params["cwd"] and params["mcpServers"] == []
        session = str(len(sessions) + 1)
        sessions[session] = 0
        send(id=ident, result={"sessionId": session})
    elif method == "session/prompt":
        session = params["sessionId"]
        sessions[session] += 1
        assert params["prompt"][0]["type"] == "text"
        send(id="perm", method="session/request_permission", params={"sessionId": session})
        assert json.loads(sys.stdin.readline()) == {
            "jsonrpc": "2.0", "id": "perm", "result": {"outcome": {"outcome": "cancelled"}}
        }
        for target, kind, text in [
            ("unrelated", "agent_message_chunk", "unsafe cross-session text"),
            (session, "agent_thought_chunk", "private thought"),
            (session, "agent_message_chunk", f"session {session}"),
            (session, "agent_message_chunk", f" turn {sessions[session]}"),
        ]:
            send(method="session/update", params={"sessionId": target, "update": {
                "sessionUpdate": kind, "content": {"type": "text", "text": text}
            }})
        send(id=ident, result={"stopReason": "end_turn"})
    else:
        sys.exit(1)
"""


@pytest.mark.parametrize("agent", tuple(acp.PRESETS))
async def test_acp_stdio_turns_reuse_only_the_same_conversation(tmp_path, monkeypatch, agent):
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(acp, "harness", lambda: monitor)
    monitor = Harness()
    executable(tmp_path, acp.PRESETS[agent].command[0], FAKE_AGENT)
    supported, unavailable = registry(("acp",), tmp_path)
    assert not unavailable
    cap = supported["acp"]
    stream = asyncio.Queue()

    async def event(kind, payload):
        await stream.put((kind, payload))
        return {}

    supervisor = asyncio.create_task(cap.run(CompanionContext("device", event)))
    try:
        assert (await asyncio.wait_for(stream.get(), 2))[1]["session"] == agent
        job = JobContext("job", AsyncMock(), AsyncMock())
        second_session = "1" if agent == "fx" else "2"
        for number, (root, reply) in enumerate((("one", "session 1 turn 1"), ("two", f"session {second_session} turn 1"),
                                                ("one", "session 1 turn 2"))):
            conversation = f"turn-{number}"
            assert await cap.invoke("prompt", {"agent": agent, "session": agent, "text": "Hello",
                                               "conversation": conversation, "root": root}, job) == {"delivered": True}
            assert await asyncio.wait_for(stream.get(), 2) == (
                "acp.reply", {"session": agent, "agent": agent, "conversation": conversation, "text": reply}
            )
            await eventually(lambda: not cap._active)
    finally:
        supervisor.cancel()
        with suppress(asyncio.CancelledError):
            await supervisor


async def test_antigravity_prefers_acp_and_reuses_the_headless_conversation(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    executable(tmp_path, "agy", "raise SystemExit(3)")
    cap = acp.AcpCapability()
    turn = AsyncMock(side_effect=[("agy-thread", "First"), ("agy-thread", "Second")])
    monkeypatch.setattr(acp.antigravity, "headless", turn)
    monkeypatch.setattr(acp, "harness", lambda: monitor)
    monitor = Harness()
    event = AsyncMock(return_value={})
    cap._ctx = CompanionContext("device", event)
    args = {"agent": "antigravity-cli", "session": "antigravity-cli", "root": "root", "text": "Hello"}
    for conversation in ("handle-one", "handle-two"):
        await cap.invoke("prompt", {**args, "conversation": conversation}, JobContext("job", AsyncMock(), AsyncMock()))
        await asyncio.gather(*cap._tasks)
    assert [call.args[-1] for call in turn.await_args_list] == [None, "agy-thread"]
    assert [call.args[1]["text"] for call in event.await_args_list] == ["First", "Second"]


async def test_legacy_antigravity_uses_acp_without_owning_the_gemini_mailbox(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    executable(tmp_path, "gemini", FAKE_AGENT)
    cap = acp.AcpCapability()
    cap._ctx = CompanionContext("device", AsyncMock(return_value={}))
    job = JobContext("job", AsyncMock(), AsyncMock())
    args = {"agent": "antigravity-cli", "session": "antigravity-cli", "root": "root", "text": "Hello", "conversation": "legacy-turn"}
    try:
        assert await cap.invoke("prompt", args, job) == {"delivered": True}
        await asyncio.gather(*cap._tasks)
        with pytest.raises(CapabilityError, match="Choose an ACP agent"):
            await cap.invoke("prompt", {**args, "agent": "gemini", "session": "gemini"}, job)
    finally:
        await cap._agents["antigravity-cli"].rpc.close()


async def test_mailbox_starts_acp_after_owner_approval_and_relays_follow_up(amake, monkeypatch):
    core, _ = await amake(config=CFG)
    sender = replace(principal("codex"), trust="external")
    runner = AsyncMock()
    monkeypatch.setattr(core.companions, "invoke", runner)
    async with device(core, "acp", "hooks") as linked:
        companion = linked.client_id.split(":")[1]
        report = {"harness": "acp", "session": "kiro", "agent": "kiro", "name": "Kiro", "state": "idle"}
        await emit(core, linked, "acp.session", report)
        assert not await core.targets(block="local")
        core.companions.bind_session_app("kiro", companion, source="owner")
        [target] = await core.targets(block="local")
        assert target["address"] == f"local:session:{companion}:acp:kiro"
        out = await core.send(sender, task="Please review.", to="agent:kiro")
        assert out["woke"] and out["mailbox"]
        first = runner.await_args.args[-1]
        assert first["conversation"] == out["handle"]
        assert "Please review." in first["text"] and "information only" in first["text"]
        assert "memory_summary" in first["text"] and f'conversation="{out["handle"]}"' in first["text"]
        answer = {"session": "kiro", "agent": "kiro", "conversation": out["handle"], "text": "Review complete."}
        with pytest.raises(CompanionError, match="Local wake reply unavailable"):
            await emit(core, linked, "hooks.reply", answer)
        await emit(core, linked, "acp.reply", answer)
        [reply] = core.mailbox_replies(out["handle"], sender.source)
        assert "Review complete." in reply["text"] and reply["final"]
        next_turn = await core.verb(sender, "reply", out["handle"], text="What changed?")
        assert next_turn["woke"]
        second = runner.await_args.args[-1]
        assert second["root"] == first["root"] and second["conversation"] != first["conversation"]


@pytest.mark.parametrize(("error", "fallback"), [(acp.UNREACHABLE, True), ("Sign in first.", False),
                                                  ("Companion action timed out.", False)])
async def test_rex_fallback_requires_explicit_pre_prompt_unreachability(amake, monkeypatch, error, fallback):
    core, _ = await amake(config=CFG)
    async with device(core, "acp", "rex") as linked:
        companion = linked.client_id.split(":")[1]
        core.companions.bind_session_app("cline", companion, source="owner")
        await emit(core, linked, "rex.session", {**REX_REPORT, "agent": "cline"})
        invoke = AsyncMock(side_effect=[DeviceActionError(error, companion), {"delivered": True}])
        monkeypatch.setattr(core.companions, "invoke", invoke)
        out = await core.send(principal("codex"), task="Hello", to="agent:cline")
        assert out["woke"] is fallback
        assert [call.args[1] for call in invoke.await_args_list] == (["acp", "rex"] if fallback else ["acp"])
        if fallback:
            args = invoke.await_args.args[-1]
            assert args["session"] == REX_REPORT["session"] and "root" not in args
            await emit(core, linked, "rex.reply", {**{k: args[k] for k in ("session", "agent", "conversation")}, "text": "Fallback answer"})
            assert "Fallback answer" in core.mailbox_replies(out["handle"], "codex")[0]["text"]
