from __future__ import annotations

import asyncio
import json
import re
from contextlib import asynccontextmanager

import pytest

from switchboard.companion.caps._ade_api import ApiUnavailable
from switchboard.companion.caps._cmux_api import CmuxAPI
from switchboard.companion.caps.base import CapabilityError


@asynccontextmanager
async def cmux(path, respond):
    async def handle(reader, writer):
        request = json.loads(await reader.readline())
        result = respond(request["method"], request["params"])
        response = {"id": request["id"], "ok": result is not None, "result": result}
        writer.write(json.dumps(response).encode() + b"\n")
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    async with await asyncio.start_unix_server(handle, path):
        yield CmuxAPI(str(path))


async def test_cmux_targets_explicit_surfaces_creates_workspace_and_gets_correlated_reply(tmp_path, monkeypatch):
    monkeypatch.setenv("CMUX_SURFACE_ID", "companion_surface")
    markers = []
    calls = []

    def respond(method, params):
        calls.append((method, params))
        if method == "workspace.list":
            return {"workspaces": [{"id": "workspace_1", "title": "Workspace"}]}
        if method == "surface.list":
            assert params == {"workspace_id": "workspace_1"}
            return {"surfaces": [
                {"id": "agent_surface", "type": "terminal", "cwd": "/tmp/project"},
                {"id": "companion_surface", "type": "terminal"},
                {"id": "shell_surface", "type": "terminal"},
            ]}
        if method == "surface.input_state":
            return {"agent": params["surface_id"] == "agent_surface", "terminal": True, "lifecycle": "idle",
                    "state": "empty", "blocks_typing": False}
        if method == "workspace.create":
            assert params == {"cwd": str(tmp_path), "initial_command": "claude"}
            return {"workspace_id": "workspace_2", "surface_id": "new_agent"}
        assert params["surface_id"] == "agent_surface"
        if method == "terminal.paste":
            assert params["submit_key"] == "return"
            assert params["text"].startswith("hello\nand goodbye")
            markers.extend(re.findall(r"SWB-[0-9a-f]+-(?:START|END)", params["text"]))
            return {"submitted": True}
        assert method == "surface.wait_text_change"
        if not params.get("after_revision"):
            return {"text": "Prior answer", "revision": "old"}
        assert params["after_revision"] == "old"
        return {"text": f"Prior answer\n{markers[0]}\nNew answer\n{markers[1]}\n", "revision": "new", "changed": True}

    async with cmux(tmp_path / "socket", respond) as api:
        sessions = await api.list_sessions()
        assert list(sessions) == ["agent_surface"]
        assert sessions["agent_surface"].dir == "project"
        assert (await api.create(cwd=str(tmp_path), provider="claude")).session == "new_agent"
        accepted = []
        answer = await api.prompt("agent_surface", "hello\nand goodbye", lambda: accepted.append(True))
    assert accepted == [True]
    assert answer == "New answer"
    assert [params for method, params in calls if method == "surface.input_state"] == [
        {"surface_id": "agent_surface"}, {"surface_id": "shell_surface"}, {"surface_id": "agent_surface"},
    ]


async def test_cmux_access_denials_and_drafts_do_not_allow_fallback(tmp_path):
    path = tmp_path / "socket"
    with pytest.raises(ApiUnavailable):
        await CmuxAPI(str(path)).list_sessions()
    async with cmux(path, lambda *_: None) as api:
        with pytest.raises(CapabilityError) as denied:
            await api.list_sessions()
    assert not isinstance(denied.value, ApiUnavailable)

    def respond(method, params):
        assert method == "surface.input_state"
        return {"agent": True, "terminal": True, "lifecycle": "idle", "state": "draft", "blocks_typing": True}

    async with cmux(path, respond) as api:
        with pytest.raises(CapabilityError, match="empty prompt") as blocked:
            await api.prompt("agent_surface", "do not type", lambda: pytest.fail("Unexpected delivery"))
    assert not isinstance(blocked.value, ApiUnavailable)
