from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

from ..harness import LOCAL_SESSION_ID, Session
from ._ade_api import ApiUnavailable, TerminalReply
from ._harness import folder_name
from .base import CapabilityError

_ERROR = "cmux could not complete the request."
_OFFLINE = "The cmux socket is unavailable."
_BLOCKED = "Choose an idle agent surface with an empty prompt in cmux."
_RUNNERS = {"claude": "claude", "codex": "codex"}


class CmuxAPI:
    def __init__(self, path: str | None = None):
        self.path = path or os.environ.get("CMUX_SOCKET_PATH") or "/tmp/cmux.sock"

    async def _rpc(self, method: str, *, timeout: int = 3, **params: Any) -> dict[str, Any]:
        writer = None
        try:
            async with asyncio.timeout(timeout):
                try:
                    reader, writer = await asyncio.open_unix_connection(self.path, limit=2**20)
                except (FileNotFoundError, ConnectionRefusedError, NotImplementedError):
                    raise ApiUnavailable(_OFFLINE) from None
                writer.write(json.dumps({"id": "swb", "method": method, "params": params}).encode() + b"\n")
                await writer.drain()
                line = await reader.readline()
                response = json.loads(line)
                if (not isinstance(response, dict) or response.get("id") != "swb" or response.get("ok") is not True
                        or not isinstance(result := response.get("result"), dict)):
                    raise CapabilityError(_ERROR)
                return result
        except CapabilityError:
            raise
        except (TimeoutError, OSError, ValueError, RecursionError):
            raise CapabilityError(_ERROR) from None
        finally:
            if writer is not None:
                writer.close()
                with suppress(OSError, TimeoutError):
                    await asyncio.wait_for(writer.wait_closed(), 1)

    async def _inputs(self, surface: str) -> dict[str, Any]:
        return await self._rpc("surface.input_state", surface_id=surface)

    async def list_sessions(self) -> dict[str, Session]:
        result = await self._rpc("workspace.list")
        workspaces = result.get("workspaces")
        if not isinstance(workspaces, list):
            raise CapabilityError(_ERROR)
        sessions = {}
        for workspace in workspaces[:32]:
            if not isinstance(workspace, dict) or not isinstance(wid := workspace.get("id"), str):
                continue
            result = await self._rpc("surface.list", workspace_id=wid)
            surfaces = result.get("surfaces")
            if not isinstance(surfaces, list):
                raise CapabilityError(_ERROR)
            for row in surfaces[:32]:
                if (not isinstance(row, dict) or row.get("type") != "terminal"
                        or not isinstance(sid := row.get("id"), str) or not LOCAL_SESSION_ID.fullmatch(sid)):
                    continue
                if sid == os.environ.get("CMUX_SURFACE_ID"):
                    continue
                inputs = await self._inputs(sid)
                if inputs.get("agent") is not True or inputs.get("terminal") is not True:
                    continue
                lifecycle = inputs.get("lifecycle")
                state = ({"running": "working", "idle": "idle", "needsInput": "blocked"}.get(lifecycle, "unknown")
                         if isinstance(lifecycle, str) else "unknown")
                if inputs.get("blocks_typing") is True:
                    state = "blocked"
                label = row.get("title") or workspace.get("title")
                sessions[sid] = Session(
                    "cmux", sid, "cmux", label[:64] if isinstance(label, str) else "",
                    folder_name(row.get("cwd")), state,
                )
        return sessions

    async def create(self, *, cwd: str, provider: str) -> Session:
        if not Path(cwd).is_absolute() or "\0" in cwd or not Path(cwd).is_dir() or provider not in _RUNNERS:
            raise CapabilityError("Choose an absolute directory and Claude or Codex.")
        result = await self._rpc("workspace.create", cwd=cwd, initial_command=_RUNNERS[provider])
        sid = result.get("surface_id")
        if not isinstance(sid, str) or not LOCAL_SESSION_ID.fullmatch(sid):
            raise CapabilityError(_ERROR)
        return Session("cmux", sid, "cmux", dir=folder_name(cwd))

    async def prompt(self, session: str, text: str, accepted: Callable[[], None]) -> str:
        if not LOCAL_SESSION_ID.fullmatch(session) or session == os.environ.get("CMUX_SURFACE_ID"):
            raise CapabilityError(_BLOCKED)
        inputs = await self._inputs(session)
        if (inputs.get("agent") is not True or inputs.get("terminal") is not True
                or inputs.get("lifecycle") != "idle" or inputs.get("state") != "empty"
                or inputs.get("blocks_typing") is not False):
            raise CapabilityError(_BLOCKED)
        reply = TerminalReply(text)
        selectors = {"surface_id": session, "scrollback": True, "lines": 200}
        screen = await self._rpc("surface.wait_text_change", **selectors)
        if not isinstance(revision := screen.get("revision"), str):
            raise CapabilityError(_ERROR)
        try:
            out = await self._rpc("terminal.paste", surface_id=session, text=reply.prompt, submit_key="return")
        except ApiUnavailable:
            raise CapabilityError(_ERROR) from None
        if out.get("submitted") is not True:
            raise CapabilityError(_ERROR)
        accepted()
        while True:
            screen = await self._rpc(
                "surface.wait_text_change", timeout=17, after_revision=revision, timeout_ms=15000, **selectors,
            )
            if not isinstance(revision := screen.get("revision"), str) or not isinstance(content := screen.get("text"), str):
                raise CapabilityError(_ERROR)
            if answer := reply.extract(content):
                return answer
