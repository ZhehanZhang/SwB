from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mcp import ClientSession, types
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.shared.exceptions import MCPError

from ..harness import Session
from .base import CapabilityError

_COMMAND = "vibe-kanban-mcp"
_MISSING = "Put the Vibe Kanban MCP executable on PATH."
_DISCOVERY_FAILED = "Open Vibe Kanban and check its MCP server."
_TOOL_FAILED = "Vibe Kanban MCP returned an invalid result or refused the request."
_START_FAILED = "Vibe Kanban could not start the workspace. Check the main branch and Claude Code."
_SEND_FAILED = "Vibe Kanban could not accept the session prompt."
_DISCOVERY_TIMEOUT = 3.5
_REPO_DISCOVERY_TIMEOUT = 1
_SEND_TIMEOUT = 5
_WORKSPACE_LIMIT = 50
_RESULT_TEXT_LIMIT = 1024 * 1024
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _executable() -> str | None:
    executable = shutil.which(_COMMAND)
    if executable and Path(executable).is_absolute() and (os.name != "nt" or Path(executable).suffix.lower() in (".exe", ".com")):
        return executable
    return None


def _id(value: object) -> str:
    return value if isinstance(value, str) and _UUID.fullmatch(value) else ""


def _label(value: object) -> str:
    return "".join(char for char in value[:64] if char.isprintable()).strip() if isinstance(value, str) else ""


@asynccontextmanager
async def _client(timeout: float, failure: str) -> AsyncIterator[_Tools]:
    if not (executable := _executable()):
        raise CapabilityError(_MISSING)
    env = {"TMPDIR": temp_dir} if (temp_dir := os.environ.get("TMPDIR")) else {}
    try:
        with open(os.devnull, "w", encoding="utf-8") as errlog:
            params = StdioServerParameters(command=executable, env=env)
            async with stdio_client(params, errlog=errlog) as (read, write), ClientSession(read, write) as client:
                async with asyncio.timeout(timeout):
                    await client.initialize()
                    tools = await client.list_tools()
                    yield _Tools(client, {tool.name for tool in tools.tools})
    except Exception:
        raise CapabilityError(failure) from None


@dataclass(frozen=True)
class _Tools:
    client: ClientSession
    names: set[str]

    async def call(self, name: str, args: dict[str, Any], *, timeout: float | None = None) -> dict[str, Any]:
        if name not in self.names:
            raise CapabilityError(_TOOL_FAILED)
        try:
            result = await self.client.call_tool(name, args, read_timeout_seconds=timeout)
        except MCPError:
            raise CapabilityError(_TOOL_FAILED) from None
        if not isinstance(result, types.CallToolResult) or result.is_error:
            raise CapabilityError(_TOOL_FAILED)
        data = result.structured_content
        if (data is None and len(result.content) == 1 and isinstance(block := result.content[0], types.TextContent)
                and len(block.text) <= _RESULT_TEXT_LIMIT):
            with suppress(ValueError, RecursionError):
                data = json.loads(block.text)
        if not isinstance(data, dict) or data.get("success") is False:
            raise CapabilityError(_TOOL_FAILED)
        return data


def _rows(data: dict[str, Any], field: str) -> list[dict[str, Any]]:
    rows = data.get(field)
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise CapabilityError(_TOOL_FAILED)
    return rows


class VibeKanbanDriver:
    name = "vibe-kanban"

    def __init__(self) -> None:
        self._sessions: set[str] = set()
        self._starts: dict[str, tuple[str, str]] = {}

    def available(self) -> bool:
        return _executable() is not None

    async def _workspace(self, tools: _Tools, workspace: dict[str, Any]) -> dict[str, Session]:
        workspace_id = _id(workspace["id"])
        data = await tools.call("list_sessions", {"workspace_id": workspace_id})
        if data.get("workspace_id") != workspace_id:
            raise CapabilityError(_TOOL_FAILED)
        workspace_name = _label(workspace.get("name")) or _label(workspace.get("branch"))
        sessions = {}
        for row in _rows(data, "sessions"):
            if (not (session_id := _id(row.get("id"))) or row.get("workspace_id") != workspace_id
                    or row.get("is_orchestrator_session") is True):
                continue
            executor = _label(row.get("executor"))
            name = _label(row.get("name"))
            label = _label(" / ".join(filter(None, (workspace_name, name)))) or executor
            sessions[session_id] = Session(self.name, session_id, agent=self.name, name=label, detail=executor)
        return sessions

    async def sessions(self) -> dict[str, Session]:
        async with _client(_DISCOVERY_TIMEOUT, _DISCOVERY_FAILED) as tools:
            data = await tools.call("list_workspaces", {"archived": False, "limit": _WORKSPACE_LIMIT})
            workspaces = {
                row["id"]: row for row in _rows(data, "workspaces")[:_WORKSPACE_LIMIT]
                if _id(row.get("id")) and row.get("archived") is not True
            }
            sessions: dict[str, Session] = {}
            rows = list(workspaces.values())
            for offset in range(0, len(rows), 8):
                async with asyncio.TaskGroup() as group:
                    tasks = [group.create_task(self._workspace(tools, row)) for row in rows[offset:offset + 8]]
                for task in tasks:
                    sessions.update(task.result())

            starts = {}
            with suppress(CapabilityError):
                repos = await tools.call("list_repos", {}, timeout=_REPO_DISCOVERY_TIMEOUT)
                for row in _rows(repos, "repos"):
                    if (repo_id := _id(row.get("id"))) and (name := _label(row.get("name"))):
                        starts[f"start-{repo_id}"] = (repo_id, name)

        self._sessions = set(sessions)
        self._starts = starts
        duplicates = Counter(repo for _, repo in starts.values())
        for target, (repo_id, repo) in starts.items():
            detail = f"Branch main / {repo_id[:8]}" if duplicates[repo] > 1 else "Branch main"
            sessions[target] = Session(self.name, target, agent=self.name, name=f"Start with Claude Code / {repo}",
                                       state="idle", detail=detail)
        return sessions

    async def send(self, session: str, text: str) -> None:
        start = self._starts.get(session)
        if start is None and session not in self._sessions:
            raise CapabilityError("Choose a current Vibe Kanban session or start target.")
        if not isinstance(text, str) or not text.strip():
            raise CapabilityError("Provide a Vibe Kanban prompt.")
        async with _client(_SEND_TIMEOUT, _START_FAILED if start else _SEND_FAILED) as tools:
            if start:
                repo_id, repo = start
                result = await tools.call("start_workspace", {
                    "name": f"SwB {repo}",
                    "executor": "claude-code",
                    "repositories": [{"repo_id": repo_id, "branch": "main"}],
                    "prompt": text,
                })
                if not _id(result.get("workspace_id")):
                    raise CapabilityError(_TOOL_FAILED)
            else:
                result = await tools.call("run_session_prompt", {"session_id": session, "prompt": text})
                if result.get("session_id") != session or not _id(result.get("execution_id")):
                    raise CapabilityError(_TOOL_FAILED)
