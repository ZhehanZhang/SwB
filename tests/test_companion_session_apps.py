from __future__ import annotations

import asyncio
from contextlib import suppress
from unittest.mock import AsyncMock

import pytest

from switchboard.companion.caps import fx, pi
from switchboard.companion.caps.base import CompanionContext, JobContext
from switchboard.companion.harness import Harness
from test_companion_ade import executable

FAKE_RPC = """
import json
import sys

def emit(**data):
    print(json.dumps(data), flush=True)

for count, line in enumerate(sys.stdin, 1):
    prompt = json.loads(line)
    assert prompt["type"] == "prompt"
    ident = prompt["id"]
    if prompt["message"].endswith("wait here"):
        emit(type="response", command="prompt", id=ident, success=True, data={"disposition": "started"})
        continue
    if prompt["message"].endswith("steer here"):
        assert prompt["streamingBehavior"] == "steer"
    else:
        assert "streamingBehavior" not in prompt
    emit(type="response", command="prompt", id=ident, success=True, data={"disposition": "started"})
    emit(type="message_end", message={"role":"assistant","content":[{"type":"text","text":f"turn {count}"}]})
    emit(type="SETTLED")
"""


@pytest.mark.parametrize(("agent", "settled"), [("pi", "agent_settled"), ("omp", "session_settled")])
async def test_pi_profiles_stream_steer_and_isolate_conversations(tmp_path, monkeypatch, agent, settled):
    from switchboard.companion.caps import acp

    monkeypatch.setenv("PATH", str(tmp_path))
    monitor = Harness()
    monkeypatch.setattr(acp, "harness", lambda: monitor)
    executable(tmp_path, agent, FAKE_RPC.replace("SETTLED", settled))
    cap = pi.PiCapability()
    events = asyncio.Queue()

    async def emit(kind, payload):
        await events.put((kind, payload))
        return {}

    runner = asyncio.create_task(cap.run(CompanionContext("device", emit)))
    job = JobContext("job", AsyncMock(), AsyncMock())
    try:
        assert (await asyncio.wait_for(events.get(), 2))[1]["agent"] == agent
        base = {"session": agent, "agent": agent}
        await cap.invoke("prompt", {**base, "root": "one", "conversation": "h_wait", "text": "wait here"}, job)
        assert events.empty()
        await cap.invoke("prompt", {**base, "root": "one", "conversation": "h_steer", "text": "steer here"}, job)
        for expected in ("h_wait", "h_steer"):
            kind, reply = await asyncio.wait_for(events.get(), 2)
            assert kind == "pi.reply"
            assert reply == {"session": agent, "agent": agent, "conversation": expected, "text": "turn 2"}
        await cap.invoke("prompt", {**base, "root": "two", "conversation": "h_other", "text": "new"}, job)
        assert (await asyncio.wait_for(events.get(), 2))[1]["text"] == "turn 1"
    finally:
        runner.cancel()
        with suppress(asyncio.CancelledError):
            await runner


async def test_fx_fallback_reads_stdin_and_resumes_exact_session(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    executable(tmp_path, "fx", """
import json
import sys
assert sys.argv[1:] == ["ask", "--json", "--permission-mode", "ask", "--resume", "thread-01"]
assert sys.stdin.read() == "--unknown flag"
print(json.dumps({"session_id":"thread-01","final_output":"Answer"}))
""")
    assert await fx.headless(str(tmp_path), "--unknown flag", "thread-01") == ("thread-01", "Answer")
