import sys

from test_companion_ade import connected, executable, until_reply, wake
from test_companion_ade import isolated as isolated

from switchboard.companion.caps.ade import AdeCapability


async def test_orca_creates_a_workspace_and_reaches_a_local_chat(isolated):
    root, _ = isolated
    executable(root, "orca-ide" if sys.platform == "linux" else "orca", '''
import json, sys

args = sys.argv[1:]
assert args.pop() == "--json"
if args == ["status"]:
    result = {}
elif args == ["repo", "list"]:
    result = {"repos": [
        {"id": "repo-local", "kind": "git", "displayName": "Review", "path": "/src/review"},
        {"id": "repo-remote", "executionHostId": "ssh:remote", "kind": "git"},
    ]}
elif args == ["agent", "installed"]:
    result = {"agents": [{"id": "codex", "default": True}]}
elif args == ["agent", "list"]:
    result = {"truncated": False, "agents": [
        {"kind": "chat", "hostId": "local", "orcaSessionId": "one", "title": "Local chat", "state": "working"},
        {"kind": "chat", "hostId": "ssh:work", "orcaSessionId": "two", "title": "Remote chat", "state": "idle"},
    ]}
elif args[:2] == ["worktree", "create"]:
    assert args[2:8] == ["--repo", "id:repo-local", "--host", "local", "--name", args[7]]
    assert args[7].startswith("swb-")
    assert args[8:] == ["--setup", "skip", "--no-parent", "--agent", "codex", "--prompt=A wake"]
    result = {"worktree": {"id": "created"}}
elif args == ["agent", "send", "orca_session_id:one", "--text=--literal"]:
    result = {"status": "accepted"}
else:
    raise SystemExit(2)
print(json.dumps({"ok": True, "result": result}))
''')
    async with connected(cap := AdeCapability()):
        assert cap.available() is None
        sessions = (await cap.invoke("list", {}, None))["sessions"]
        assert [row["name"] for row in sessions] == ["Review", "Local chat"]
        assert await cap.invoke("prompt", wake("orca", sessions[0]["session"]), None) == {"delivered": True}
        assert await cap.invoke("prompt", wake("orca", sessions[1]["session"], "--literal"), None) == {"delivered": True}


async def test_maestro_starts_and_resumes_a_provider_session_and_relays_the_answer(isolated):
    root, _ = isolated
    executable(root, "maestro-cli", '''
import json, sys
from pathlib import Path

args = sys.argv[1:]
started = Path(__file__).with_name("started")
if args == ["status"]:
    raise SystemExit(1)
if args == ["list", "agents", "--json"]:
    result = [{"id": "agent-one", "name": "One", "toolType": "claude-code"}]
elif args == ["list", "sessions", "agent-one", "--limit", "10", "--json"]:
    result = {"success": True, "agentId": "agent-one", "sessions": []}
elif args == ["send", "--", "agent-one", "A wake"] and not started.exists():
    started.touch()
    result = {"success": True, "agentId": "agent-one", "sessionId": "provider-session", "response": "First answer"}
elif args == ["send", "--session", "provider-session", "--", "agent-one", "--literal"]:
    result = {"success": True, "agentId": "agent-one", "sessionId": "provider-session", "response": "Second answer"}
else:
    raise SystemExit(2)
print(json.dumps(result))
''')
    async with connected(cap := AdeCapability()) as events:
        [starter] = (await cap.invoke("list", {}, None))["sessions"]
        assert starter["detail"] == "Start provider session"
        assert await cap.invoke("prompt", wake("maestro", starter["session"]), None) == {"queued": True}
        first = (await until_reply(events))[0]
        assert first["conversation"] == "h_wake" and first["text"] == "First answer"
        events.clear()
        sessions = (await cap.invoke("list", {}, None))["sessions"]
        [resumable] = [row for row in sessions if row["detail"] == "Resume provider session"]
        args = {**wake("maestro", resumable["session"], "--literal"), "conversation": "h_followup"}
        assert await cap.invoke("prompt", args, None) == {"queued": True}
        second = (await until_reply(events))[0]
        assert second["session"] == resumable["session"] and second["conversation"] == "h_followup"
        assert second["text"] == "Second answer"
