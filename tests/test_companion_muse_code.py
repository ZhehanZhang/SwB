from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from switchboard.companion.caps import _muse_code
from switchboard.companion.caps._muse_code import MuseCodeDriver
from switchboard.companion.caps.base import CapabilityError

_SESSION = "0198f0aa-1111-7000-8000-0000000000aa"
_RETAINED = "0198f0aa-1111-7000-8000-0000000000bb"
_MOCK = r'''
import json
import os
import sys
import time
from pathlib import Path
from uuid import UUID

root = str(Path(__file__).parent)
mode = Path(root, "mode").read_text()
session = "0198f0aa-1111-7000-8000-0000000000aa"
retained = "0198f0aa-1111-7000-8000-0000000000bb"
turn = "0198f0aa-1111-7000-8000-0000000000cc"
old = "0198f0aa-1111-7000-8000-0000000000dd"
args = sys.argv[1:]
row = {"sessionId": session, "workspaceRoot": root, "name": "Stored name", "status": "notLoaded"}

def read():
    return json.loads(sys.stdin.readline())

def emit(**frame):
    print(json.dumps({"jsonrpc": "2.0", **frame}), flush=True)

def item(owner, turn_id, text, phase="finalAnswer"):
    emit(method="item/completed", params={"sessionId": owner, "item": {
        "turnId": turn_id, "kind": "agentMessage", "status": "completed",
        "messagePhase": phase, "text": text,
    }})

def terminal(owner, turn_id, result):
    emit(method="turn/completed", params={"sessionId": owner, "turnId": turn_id, "terminal": result})

if args == ["sessions", "--json"]:
    print(json.dumps({"sessions": [
        {"sessionId": session, "workspaceLabel": "project", "name": "Live name", "attachable": True},
        {"sessionId": "--disable-sandbox", "workspaceLabel": "bogus"},
    ]}))
    sys.exit(0)

if args[0] == "exec":
    assert args[1:5] == ["--session-id", session, "--workspace", root]
    assert args[5] == "--prompt-file" and args[7:] == ["--api-key-stdin"]
    assert Path(args[6]).read_text() == "-literal\nsecond line"
    assert Path(args[6]).parent.stat().st_mode & 0o077 == 0
    assert sys.stdin.read() == "mock-key\n"
    assert "META_API_KEY" not in os.environ
    print("headless final", flush=True)
    sys.exit(1 if mode == "exec-failed" else 0)

init = read()
assert init["method"] == "initialize" and init["params"]["clientInfo"]["name"] == "swb"
assert init["params"]["capabilities"] == {"userInputDialogs": False}
if args[0] == "attach":
    assert args == ["attach", "--stdio", session]
    if mode in ("exit-1", "exit-4", "exit-2", "exec-failed"):
        sys.exit(1 if mode in ("exit-1", "exec-failed") else int(mode[-1]))
    if mode == "handshake-timeout":
        time.sleep(5)
        sys.exit(0)
emit(id=init["id"], result={"schema": {
    "version": 1, "fingerprint": "sha256:" + "0" * 64,
    "compatibilityEpoch": int(args[0] == "attach" and mode == "unsupported"),
}})
assert read() == {"jsonrpc": "2.0", "method": "initialized"}
request = read()
params = request["params"]
if args == ["serve"]:
    if request["method"] == "session/list":
        emit(id=request["id"], result={"nextCursor": None, "sessions": [
            row, {**row, "sessionId": retained, "name": "", "title": "Retained"}, {"sessionId": "bad"},
        ]})
    else:
        assert request["method"] == "session/read" and params == {"sessionId": session, "excludeItems": True}
        emit(id=request["id"], result={"session": row})
    sys.exit(0)

assert request["method"] == "session/resume" and params["sessionId"] == session
assert params["excludeItems"] is True and UUID(params["commandId"]).version == 7
if mode == "resume-ambiguous":
    sys.exit(1)
emit(id=request["id"], result={"session": row})
request = read()
params = request["params"]
assert request["method"] == "turn/start"
assert params["sessionId"] == session and params["ifBusy"] == "queue"
assert params["input"] == [{"type": "text", "text": "-literal\nsecond line"}]
assert UUID(params["commandId"]).version == 7
if mode == "turn-ambiguous":
    sys.exit(1)
if mode == "turn-rejected":
    emit(id=request["id"], error={"code": -32030, "message": "sensitive provider diagnostics"})
    sys.exit(1)

ack = {"status": "accepted", "commandId": params["commandId"], "turnId": turn, "disposition": "queued"}
if mode == "post-ack-disconnect":
    emit(id=request["id"], result=ack)
    sys.exit(1)
if mode == "wrong-ack":
    emit(id=request["id"], result={**ack, "commandId": old})
    sys.exit(1)
if mode == "queued":
    emit(id=request["id"], result=ack)
    gate = Path(root) / "release"
    for _ in range(200):
        if gate.exists():
            break
        time.sleep(.01)
    else:
        sys.exit(1)

emit(id="server-request", method="approval/request", params={"sessionId": session})
assert read() == {"jsonrpc": "2.0", "id": "server-request", "result": {}}
item(session, old, "old turn reply")
terminal(session, old, "completed")
item(retained, turn, "wrong session")
terminal(retained, turn, "completed")
item(session, turn, "live final")
item(session, turn, "commentary gets ignored", "commentary")
if mode == "unqueued":
    emit(method="turn/unqueued", params={"sessionId": session, "turnId": turn})
else:
    terminal(session, turn, "failed" if mode == "turn-failed" else "completed")
if mode != "queued":
    emit(id=request["id"], result=ack)
'''


@pytest.fixture
def mock_muse(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Callable[[str], None]:
    executable = tmp_path / "muse"
    executable.write_text(f"#!{sys.executable}\n{_MOCK}", encoding="utf-8")
    executable.chmod(0o700)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("META_API_KEY", "must-not-reach-the-child")
    return lambda mode: (tmp_path / "mode").write_text(mode)


@pytest.fixture
def key_claim() -> tuple[Callable[[], Awaitable[str]], list[str]]:
    calls: list[str] = []

    async def get_key() -> str:
        calls.append("claim")
        return "mock-key"

    return get_key, calls


async def test_muse_code_discovery_and_correlated_final_before_ack(mock_muse, key_claim, tmp_path):
    mock_muse("live")
    key, calls = key_claim
    driver = MuseCodeDriver()
    assert driver.available()
    sessions = await driver.sessions()
    assert set(sessions) == {_SESSION, _RETAINED}
    assert sessions[_SESSION].agent == sessions[_SESSION].harness == "muse-code"
    assert sessions[_SESSION].name == "Live name"
    assert sessions[_SESSION].dir == str(tmp_path)
    assert sessions[_RETAINED].name == "Retained"
    assert sessions[_RETAINED].state == "idle"
    result = await driver.send(_SESSION, "-literal\nsecond line", api_key=key, accepted=lambda: calls.append("ack"))
    assert result == "live final"
    assert calls == ["ack"]


async def test_muse_code_queued_ack_precedes_final(mock_muse, key_claim, tmp_path):
    mock_muse("queued")
    key, calls = key_claim
    accepted = asyncio.Event()
    driver = MuseCodeDriver()
    task = asyncio.create_task(driver.send(
        _SESSION, "-literal\nsecond line", api_key=key, accepted=accepted.set,
    ))
    try:
        await asyncio.wait_for(accepted.wait(), 2)
        assert not task.done()
        tmp_path.joinpath("release").touch()
        assert await asyncio.wait_for(task, 2) == "live final"
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    assert calls == []


@pytest.mark.parametrize("mode", ["turn-failed", "unqueued"])
async def test_muse_code_abandoned_turn_has_no_reply(mock_muse, key_claim, mode):
    mock_muse(mode)
    key, calls = key_claim
    driver = MuseCodeDriver()
    result = await driver.send(_SESSION, "-literal\nsecond line", api_key=key, accepted=lambda: calls.append("ack"))
    assert result is None
    assert calls == ["ack"]


async def test_muse_code_disconnect_after_ack_never_runs_fallback(mock_muse, key_claim):
    mock_muse("post-ack-disconnect")
    key, calls = key_claim
    with pytest.raises(CapabilityError):
        await MuseCodeDriver().send(
            _SESSION, "-literal\nsecond line", api_key=key, accepted=lambda: calls.append("ack"),
        )
    assert calls == ["ack"]


@pytest.mark.parametrize("mode", [
    "turn-ambiguous", "resume-ambiguous", "turn-rejected", "wrong-ack", "unsupported", "exit-2", "handshake-timeout",
])
async def test_muse_code_never_claims_key_for_ambiguous_or_rejected_start(mock_muse, key_claim, monkeypatch, mode):
    mock_muse(mode)
    if mode == "handshake-timeout":
        monkeypatch.setattr(_muse_code, "_RPC_TIMEOUT", 0.2)
    key, calls = key_claim
    driver = MuseCodeDriver()
    with pytest.raises(CapabilityError) as error:
        await driver.send(_SESSION, "-literal\nsecond line", api_key=key, accepted=lambda: calls.append("ack"))
    assert "sensitive provider diagnostics" not in str(error.value)
    assert calls == []


@pytest.mark.parametrize("mode", ["exit-1", "exit-4", "exec-failed"])
async def test_muse_code_confirmed_unreachable_uses_same_session_exec(mock_muse, key_claim, mode):
    mock_muse(mode)
    key, calls = key_claim
    driver = MuseCodeDriver()
    await driver.sessions()
    send = driver.send(_SESSION, "-literal\nsecond line", api_key=key, accepted=lambda: calls.append("ack"))
    if mode == "exec-failed":
        with pytest.raises(CapabilityError, match="headless turn"):
            await send
    else:
        assert await send == "headless final"
    assert calls == ["claim", "ack"]


async def test_muse_code_rejects_invalid_id_before_launch(mock_muse, key_claim):
    key, calls = key_claim
    with pytest.raises(CapabilityError, match="retained Muse Code session"):
        await MuseCodeDriver().send("--disable-sandbox", "test", api_key=key)
    assert calls == []
