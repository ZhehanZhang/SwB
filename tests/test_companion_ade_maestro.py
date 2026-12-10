import asyncio
from importlib.resources import files

import pytest
from test_companion_ade import connected, executable, until_reply, wake
from test_companion_ade import isolated as isolated
from test_companion_ade import poll_clock as poll_clock

from switchboard.companion.caps._ade_manifest import drivers, manifest
from switchboard.companion.caps.ade import AdeCapability
from switchboard.companion.caps.base import CapabilityError


def test_maestro_preset_loads(isolated):
    raw = files("switchboard.companion.caps").joinpath("ade_presets", "maestro.json").read_bytes()
    loaded, errors = drivers()
    assert "maestro.json" not in errors
    assert loaded["maestro"] == manifest(raw)


@pytest.mark.parametrize("queued", [False, True], ids=["immediate", "queued"])
async def test_maestro_lists_and_dispatches_to_exact_tab(isolated, monkeypatch, queued):
    root, _ = isolated
    monkeypatch.setenv("MAESTRO_USER_DATA", str(root))
    text = "--focus\n$(literal) café"
    executable(root, "maestro-cli", f'''
import json, os, sys

assert os.environ["MAESTRO_USER_DATA"] == {str(root)!r}
args = sys.argv[1:]
if args == ["status"]:
    print("Maestro is running on port 12345 with 2 agents")
    raise SystemExit(0)
if args == ["session", "list", "--json"]:
    result = {{"success": True, "sessions": [
        {{"tabId": tab, "sessionId": tab, "agentId": agent, "name": name, "state": state}}
        for tab, agent, name, state in [
            ("tab-target", "agent-review", "Review branch", "idle"),
            ("tab-busy", "agent-review", "Active turn", "busy"),
            ("tab-unknown", "agent-other", None, "unknown"),
            ("tab-invalid", "--invalid", "Invalid owner", "idle"),
        ]
    ]}}
elif args[:3] == ["dispatch", "agent-review", "--tab"]:
    tab = args[3]
    assert tab in ("tab-target", "tab-busy") and args[4:] == ["--queue", "--", {text!r}]
    assert sys.stdin.read() == ""
    result = {{"success": True, "agentId": "agent-review", "sessionId": tab,
               "tabId": tab, "queued": {queued!r} or tab == "tab-busy"}}
    if result["queued"]:
        result.update(queuePosition=1, itemId="queue-item")
else:
    raise SystemExit(2)
print(json.dumps(result))
''')
    async with connected(cap := AdeCapability()):
        found = await cap.invoke("list", {}, None)
        assert [(row["session"], row["name"], row["dir"], row["state"]) for row in found["sessions"]] == [
            ("tab-target", "Review branch", "", "idle"),
            ("tab-busy", "Active turn", "", "working"),
            ("tab-unknown", "", "", "unknown"),
        ]
        for tab in ("tab-unknown", "tab-invalid"):
            with pytest.raises(CapabilityError, match="not ready"):
                await cap.invoke("prompt", wake("maestro", tab), None)
        assert await cap.invoke("prompt", wake("maestro", "tab-target", text), None) == {"delivered": True}
        assert await cap.invoke("prompt", wake("maestro", "tab-busy", text), None) == {"delivered": True}


async def test_maestro_reads_the_tab_answer_for_the_sent_turn(isolated, monkeypatch, poll_clock):
    root, _ = isolated
    text = "SwB question\n\n---\nReply here."
    executable(root, "maestro-cli", f'''
import json, sys
from pathlib import Path

args = sys.argv[1:]
root = Path(__file__).parent
if args == ["status"]:
    raise SystemExit(0)
if args == ["session", "list", "--json"]:
    result = {{"success": True, "sessions": [{{"tabId": "tab-target", "agentId": "agent-review", "state": "idle"}}]}}
elif args == ["dispatch", "agent-review", "--tab", "tab-target", "--queue", "--", {text!r}]:
    (root / "sent").write_text(args[-1])
    result = {{"success": True, "agentId": "agent-review", "sessionId": "tab-target", "tabId": "tab-target"}}
elif args == ["session", "show", "tab-target", "--tail", "50", "--json"]:
    marker = root / "read"
    done = marker.exists()
    marker.touch()
    user = {{"role": "user", "source": "user", "content": (root / "sent").read_text()}}
    messages = [
        {{**user, "content": "Earlier question"}},
        {{"role": "assistant", "source": "stdout", "content": "Earlier answer"}},
        user,
        {{"role": "tool", "source": "tool", "content": "ls"}},
    ]
    if done:
        messages.append({{"role": "assistant", "source": "stdout", "content": "Maestro answer"}})
    result = {{"success": True, "tabId": "tab-target", "messages": messages}}
else:
    raise SystemExit(2)
print(json.dumps(result))
''')
    async with connected(cap := AdeCapability()) as events:
        assert await cap.invoke("prompt", wake("maestro", "tab-target", text), None) == {"delivered": True}
        assert await until_reply(events) == [
            {"session": "tab-target", "conversation": "h_wake", "agent": "maestro", "text": "Maestro answer"},
        ]
        assert poll_clock.now == 1


async def test_maestro_ignores_a_tab_from_another_turn(isolated, monkeypatch, poll_clock):
    root, _ = isolated
    executable(root, "maestro-cli", '''
import json, sys

args = sys.argv[1:]
if args == ["status"]:
    raise SystemExit(0)
if args == ["session", "list", "--json"]:
    result = {"success": True, "sessions": [{"tabId": "tab-target", "agentId": "agent-review", "state": "idle"}]}
elif args[:2] == ["dispatch", "agent-review"]:
    result = {"success": True, "tabId": "tab-target"}
elif args[:3] == ["session", "show", "tab-target"]:
    result = {"success": True, "tabId": "tab-other", "messages": [
        {"role": "user", "source": "user", "content": "A wake"},
        {"role": "assistant", "source": "stdout", "content": "Wrong tab"},
    ]}
else:
    raise SystemExit(2)
print(json.dumps(result))
''')
    async with connected(cap := AdeCapability()) as events:
        assert await cap.invoke("prompt", wake("maestro", "tab-target"), None) == {"delivered": True}
        for _ in range(50):
            await asyncio.sleep(0.02)
        assert not any(kind == "ade.reply" for kind, _ in events)
