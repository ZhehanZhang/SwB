from __future__ import annotations

import json
import os
import sys

import pytest

from switchboard.companion.caps import _vibe_kanban
from switchboard.companion.caps._vibe_kanban import VibeKanbanDriver
from switchboard.companion.caps.base import CapabilityError

WORKSPACE = "6d37c77b-53eb-4227-ae3a-109f06b68b21"
OTHER_WORKSPACE = "aa64ee79-faf3-4407-9b27-e79487a274de"
SESSION = "42c94816-67d5-4b8f-95f7-443254eb1395"
OTHER_SESSION = "9b5eb9cb-d1d1-4db7-9e67-d04fd66483b6"
REPO = "8f4fc68a-df94-4e3f-82a2-c20cffbc1004"
OTHER_REPO = "b9fe5eca-4883-452f-8076-b6eba421937d"
EXECUTION = "fa9904ee-c2bd-4df7-88a4-b1393b0d080c"
PROMPT = '  Review the notes.\n\n---\nUse reply(conversation="h_example", text=<answer>, final=true).\nSave useful results to memory.\n'
DIAGNOSTIC = "private-vibe-diagnostic"
WORKSPACES_ARGS = {"archived": False, "limit": 50}

_MOCK = """
import json
import sys
import time
from pathlib import Path

plan = json.loads(Path(PLAN).read_text())
for line in sys.stdin:
    req = json.loads(line)
    if "id" not in req:
        continue
    method = req["method"]
    p = req.get("params") or {}
    if method == "initialize":
        res = {"protocolVersion": "2025-11-25", "serverInfo": {"name": "vibe_kanban", "version": "test"},
               "capabilities": {"tools": {}}}
    elif method == "tools/list":
        res = {"tools": [{"name": name, "inputSchema": {"type": "object"}}
                         for name in dict.fromkeys(r["name"] for r in plan)]}
    elif method == "tools/call":
        with Path(EVENTS).open("a") as f:
            f.write(json.dumps((p["name"], p["arguments"])) + "\\n")
        item = next((r for r in plan if r["name"] == p["name"] and r["args"] == p["arguments"]), None)
        if item is None:
            res = {"isError": True, "content": []}
        elif item["wire"] == "structured":
            res = {"structuredContent": item["data"], "content": []}
        elif item["wire"] == "malformed":
            res = {"content": [{"type": "text", "text": item["data"]}]}
        elif item["wire"] == "rpc-error":
            print(json.dumps({"jsonrpc": "2.0", "id": req["id"],
                              "error": {"code": -32603, "message": item["data"]}}), flush=True)
            continue
        elif item["wire"] == "timeout":
            time.sleep(60)
            continue
        else:
            res = {"isError": item["wire"] == "error",
                   "content": [{"type": "text", "text": json.dumps(item["data"])}]}
    else:
        raise ValueError(method)
    print(json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": res}), flush=True)
"""


def response(name, args, data, wire="text"):
    return {"name": name, "args": args, "data": data, "wire": wire}


def workspaces(*rows):
    return response("list_workspaces", WORKSPACES_ARGS, {"workspaces": list(rows)})


def sessions(workspace_id, *rows):
    return response("list_sessions", {"workspace_id": workspace_id}, {"workspace_id": workspace_id, "sessions": list(rows)})


def repo_start(repo=REPO):
    return {"name": "SwB swb", "executor": "claude-code", "repositories": [{"repo_id": repo, "branch": "main"}],
            "prompt": PROMPT}


@pytest.fixture
def mock_vibe(tmp_path, monkeypatch):
    if os.name == "nt":
        pytest.skip("The fixture installs a POSIX executable shim.")
    events = tmp_path / "calls.jsonl"
    plan = tmp_path / "plan.json"
    executable = tmp_path / "vibe-kanban-mcp"
    executable.write_text(f"#!{sys.executable}\nPLAN = {str(plan)!r}\nEVENTS = {str(events)!r}\n{_MOCK}")
    executable.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    driver = VibeKanbanDriver()

    def setup(*items):
        plan.write_text(json.dumps(items))
        return driver

    def calls():
        return [json.loads(line) for line in events.read_text().splitlines()] if events.exists() else []

    return setup, calls


async def test_wake_uses_native_binary_only(tmp_path, monkeypatch):
    npx = tmp_path / ("npx.exe" if os.name == "nt" else "npx")
    npx.touch(mode=0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    driver = VibeKanbanDriver()
    assert not driver.available()
    with pytest.raises(CapabilityError, match="MCP executable on PATH"):
        await driver.sessions()


async def test_discovers_all_sessions_and_resumes_the_selected_uuid(mock_vibe):
    setup, calls = mock_vibe
    args = {"session_id": OTHER_SESSION, "prompt": PROMPT}
    driver = setup(
        workspaces({"id": WORKSPACE, "name": "Local workspace", "branch": "feature/work"},
                   {"id": OTHER_WORKSPACE, "archived": True}),
        sessions(WORKSPACE,
                 {"id": SESSION, "workspace_id": WORKSPACE, "name": "First", "executor": "CODEX"},
                 {"id": OTHER_SESSION, "workspace_id": WORKSPACE, "name": "Second", "executor": "AMP"},
                 {"id": EXECUTION, "workspace_id": WORKSPACE, "is_orchestrator_session": True},
                 {"id": OTHER_WORKSPACE, "workspace_id": OTHER_WORKSPACE}),
        response("list_repos", {}, {"repos": []}),
        response("run_session_prompt", args, {"session_id": OTHER_SESSION, "execution_id": EXECUTION}, "structured"),
    )
    assert driver.available()
    found = await driver.sessions()
    assert set(found) == {SESSION, OTHER_SESSION}
    assert found[OTHER_SESSION].name == "Local workspace / Second"
    assert found[OTHER_SESSION].state == "unknown"
    assert found[OTHER_SESSION].agent == found[OTHER_SESSION].harness == "vibe-kanban"
    assert await driver.send(OTHER_SESSION, PROMPT) is None
    assert calls() == [
        ["list_workspaces", WORKSPACES_ARGS], ["list_sessions", {"workspace_id": WORKSPACE}],
        ["list_repos", {}], ["run_session_prompt", args],
    ]


async def test_explicit_start_targets_use_the_registered_repo_uuid(mock_vibe):
    setup, calls = mock_vibe
    args = repo_start(OTHER_REPO)
    driver = setup(
        workspaces(),
        response("list_repos", {}, {"repos": [{"id": REPO, "name": "swb"}, {"id": OTHER_REPO, "name": "swb"}]}),
        response("start_workspace", args, {"workspace_id": WORKSPACE}),
    )
    found = await driver.sessions()
    assert set(found) == {f"start-{REPO}", f"start-{OTHER_REPO}"}
    target = found[f"start-{OTHER_REPO}"]
    assert target.name == "Start with Claude Code / swb"
    assert target.detail == f"Branch main / {OTHER_REPO[:8]}"
    assert target.state == "idle"
    assert await driver.send(target.session, PROMPT) is None
    assert calls() == [["list_workspaces", WORKSPACES_ARGS], ["list_repos", {}], ["start_workspace", args]]

    next_prompt = "Read the updated notes.\n" + PROMPT
    next_args = {"session_id": SESSION, "prompt": next_prompt}
    setup(
        workspaces({"id": WORKSPACE, "name": "SwB swb"}),
        sessions(WORKSPACE, {"id": SESSION, "workspace_id": WORKSPACE}),
        response("list_repos", {}, {"repos": [{"id": OTHER_REPO, "name": "swb"}]}),
        response("run_session_prompt", next_args, {"session_id": SESSION, "execution_id": EXECUTION}),
    )
    assert SESSION in await driver.sessions()
    assert await driver.send(SESSION, next_prompt) is None
    assert [call for call in calls() if call[0] in {"start_workspace", "run_session_prompt"}] == [
        ["start_workspace", args], ["run_session_prompt", next_args],
    ]


@pytest.mark.parametrize("repo_catalogue", [[], [response("list_repos", {}, DIAGNOSTIC, "rpc-error")]])
async def test_unavailable_repo_catalogue_leaves_existing_sessions_routable(mock_vibe, repo_catalogue):
    setup, calls = mock_vibe
    args = {"session_id": SESSION, "prompt": PROMPT}
    driver = setup(
        workspaces({"id": WORKSPACE}),
        sessions(WORKSPACE, {"id": SESSION, "workspace_id": WORKSPACE}),
        *repo_catalogue,
        response("run_session_prompt", args, {"session_id": SESSION, "execution_id": EXECUTION}),
    )
    assert set(await driver.sessions()) == {SESSION}
    assert await driver.send(SESSION, PROMPT) is None
    assert calls()[-1] == ["run_session_prompt", args]


async def test_unknown_or_unlisted_targets_never_send(mock_vibe):
    setup, calls = mock_vibe
    driver = setup(workspaces(), response("list_repos", {}, {"repos": []}))
    for target in (SESSION, f"start-{REPO}", "--other-command"):
        with pytest.raises(CapabilityError, match="current Vibe Kanban session or start target"):
            await driver.send(target, PROMPT)
    assert calls() == []


async def test_rejected_start_is_not_retried_or_redirected(mock_vibe):
    setup, calls = mock_vibe
    args = repo_start()
    driver = setup(
        workspaces(),
        response("list_repos", {}, {"repos": [{"id": REPO, "name": "swb"}]}),
        response("start_workspace", args, {"success": False, "error": DIAGNOSTIC}, "error"),
    )
    await driver.sessions()
    with pytest.raises(CapabilityError, match="Check the main branch and Claude Code") as failure:
        await driver.send(f"start-{REPO}", PROMPT)
    assert DIAGNOSTIC not in str(failure.value)
    assert calls()[-1:] == [["start_workspace", args]]
    assert len(calls()) == 3


@pytest.mark.parametrize(("data", "wire"), [
    ({"session_id": OTHER_SESSION, "execution_id": EXECUTION}, "text"),
    ({"session_id": SESSION}, "text"),
    (DIAGNOSTIC, "malformed"),
    (None, "timeout"),
])
async def test_invalid_session_receipt_fails_without_retry(mock_vibe, monkeypatch, data, wire):
    if wire == "timeout":
        monkeypatch.setattr(_vibe_kanban, "_SEND_TIMEOUT", 0.5)
    setup, calls = mock_vibe
    args = {"session_id": SESSION, "prompt": PROMPT}
    driver = setup(
        workspaces({"id": WORKSPACE}),
        sessions(WORKSPACE, {"id": SESSION, "workspace_id": WORKSPACE}),
        response("list_repos", {}, {"repos": []}),
        response("run_session_prompt", args, data, wire),
    )
    await driver.sessions()
    with pytest.raises(CapabilityError, match="could not accept the session prompt") as failure:
        await driver.send(SESSION, PROMPT)
    assert DIAGNOSTIC not in str(failure.value)
    assert calls()[-1:] == [["run_session_prompt", args]]
    assert len(calls()) == 4
