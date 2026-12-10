from importlib.resources import files

import pytest
from test_companion_ade import connected, executable, wake
from test_companion_ade import isolated as isolated

from switchboard.companion.caps._ade_manifest import drivers, manifest
from switchboard.companion.caps.ade import AdeCapability
from switchboard.companion.caps.base import CapabilityError


def test_traycer_preset_loads(isolated):
    raw = files("switchboard.companion.caps").joinpath("ade_presets", "traycer.json").read_bytes()
    loaded, errors = drivers()
    assert "traycer.json" not in errors
    assert loaded["traycer"] == manifest(raw)


@pytest.fixture
def traycer(isolated, monkeypatch):
    root, _ = isolated
    monkeypatch.setenv("TRAYCER_AGENT_ID", "caller")
    monkeypatch.setenv("TRAYCER_EPIC_ID", "task-id")
    text = "--expect-reply\n$(literal) café"
    executable(root, "traycer", f'''
import json, os, sys

args = sys.argv[1:]
if args == ["--version"]:
    print("1.5.4")
    raise SystemExit(0)
assert os.environ["TRAYCER_AGENT_ID"] == "caller"
assert os.environ["TRAYCER_EPIC_ID"] == "task-id"

def agent(id, **overrides):
    return {{
        "id": id, "title": "Review change", "folderPaths": ["/work/review"],
        "active": False, "isLocal": True, "isSelf": False, "archived": False,
        "capabilities": {{"sendMessage": True, "readTranscript": True}},
        **overrides,
    }}

if args == ["agent", "list", "--json", "--no-progress"]:
    data = {{
        "caller": {{"agentId": "caller", "canSendMessages": os.getenv("TRAYCER_AGENT_CLI_SURFACE") != "readonly"}},
        "scope": "user",
        "agents": [
            agent("caller", isSelf=True), agent("target"), agent("busy", active=True),
            agent("remote", isLocal=False), agent("archived", archived=True),
            agent("archive-unknown", archived=None), agent("read-only", capabilities={{"sendMessage": False}}),
        ],
    }}
elif args == ["agent", "send", "--to", "target", {f"--message={text}"!r}, "--json", "--no-progress"]:
    assert sys.stdin.read() == ""
    data = {{"responseId": None}}
else:
    raise SystemExit(2)
print(json.dumps({{"type": "result", "status": "ok", "data": data, "timestamp": "2026-12-01T00:00:00Z"}}))
''')
    return text


async def test_traycer_lists_local_peers_and_sends_literal_text(traycer):
    async with connected(cap := AdeCapability()):
        found = await cap.invoke("list", {}, None)
        assert "traycer" not in found.get("unavailable", {})
        assert [(row["session"], row["name"], row["dir"], row["state"]) for row in found["sessions"]] == [
            ("target", "Review change", "review", "idle"),
            ("busy", "Review change", "review", "working"),
        ]
        for target in ("caller", "busy", "remote", "archived", "archive-unknown", "read-only"):
            with pytest.raises(CapabilityError, match="not ready"):
                await cap.invoke("prompt", wake("traycer", target), None)
        assert await cap.invoke("prompt", wake("traycer", "target", traycer), None) == {"delivered": True}


async def test_traycer_declines_read_only_caller(traycer, monkeypatch):
    monkeypatch.setenv("TRAYCER_AGENT_CLI_SURFACE", "readonly")
    async with connected(cap := AdeCapability()):
        found = await cap.invoke("list", {}, None)
        assert found["sessions"] == []
        assert "traycer" in found["unavailable"]


async def test_traycer_requires_agent_context(traycer, monkeypatch):
    monkeypatch.delenv("TRAYCER_AGENT_ID")
    async with connected(cap := AdeCapability()):
        out = await cap.invoke("list", {}, None)
    assert out["unavailable"]["traycer"] == "Run the companion in a Traycer agent terminal in the same Task."
