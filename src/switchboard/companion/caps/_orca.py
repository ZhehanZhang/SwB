from __future__ import annotations

import asyncio
import sys
from collections.abc import Awaitable, Callable
from hashlib import sha256
from typing import Any
from uuid import uuid4

from ..harness import LOCAL_SESSION_ID, Session
from ._harness import folder_name
from .base import CapabilityError


def _id(value: object) -> bool:
    return isinstance(value, str) and not value.startswith("-") and LOCAL_SESSION_ID.fullmatch(value) is not None


class OrcaDriver:
    name = "orca"

    def __init__(self, run: Callable[..., Awaitable[Any]], exists: Callable[[str], str | None]) -> None:
        self._run = run
        self._exists = exists
        self._program = "orca-ide" if sys.platform == "linux" else "orca"
        self._starts: dict[str, tuple[str, str]] = {}
        self._chats: set[str] = set()

    def available(self) -> bool:
        return self._exists(self._program) is not None

    async def _cli(self, *args: str, timeout: int = 3) -> dict[str, Any]:
        data = await self._run(self._program, *args, "--json", timeout=timeout)
        if not isinstance(data, dict) or data.get("ok") is not True or not isinstance(data.get("result"), dict):
            raise CapabilityError("Orca did not confirm the request.")
        return data["result"]

    async def sessions(self) -> dict[str, Session]:
        repos, installed, chats = await asyncio.gather(
            self._cli("repo", "list"), self._cli("agent", "installed"), self._cli("agent", "list"),
            return_exceptions=True,
        )
        if all(isinstance(result, CapabilityError) for result in (repos, installed, chats)):
            raise CapabilityError("The Orca runtime is unavailable.")
        sessions: dict[str, Session] = {}
        starts: dict[str, tuple[str, str]] = {}
        chat_ids: set[str] = set()
        if isinstance(repos, dict) and isinstance(installed, dict):
            rows, agents = repos.get("repos"), installed.get("agents")
            if isinstance(rows, list) and isinstance(agents, list):
                choices = [row for row in agents if isinstance(row, dict) and _id(row.get("id"))]
                default = next((row for row in choices if row.get("default") is True), None)
                if default is None and len(choices) == 1:
                    default = choices[0]
                if default:
                    for row in rows[:32]:
                        if (not isinstance(row, dict) or not _id(repo := row.get("id")) or row.get("hiddenAt")
                                or row.get("kind", "git") != "git" or row.get("connectionId")
                                or row.get("executionHostId") not in (None, "local")):
                            continue
                        ident = "start-" + sha256(repo.encode()).hexdigest()[:32]
                        label = row.get("displayName")
                        starts[ident] = (repo, default["id"])
                        sessions[ident] = Session(self.name, ident, self.name, str(label or repo)[:64],
                                                  folder_name(row.get("path")), "idle",
                                                  f"Start workspace with {default['id']}")
        if isinstance(chats, dict) and isinstance(rows := chats.get("agents"), list) and chats.get("truncated") is False:
            for row in rows[:100]:
                if (not isinstance(row, dict) or row.get("kind") != "chat" or row.get("hostId") != "local"
                        or not _id(chat := row.get("orcaSessionId"))):
                    continue
                ident = f"chat-{chat}"
                if not _id(ident):
                    continue
                chat_ids.add(ident)
                state = "blocked" if row.get("state") == "waiting" else row.get("state")
                label = row.get("title") or row.get("workspace") or "Orca chat"
                sessions[ident] = Session(self.name, ident, self.name, str(label)[:64], state=(
                    state if state in ("idle", "working", "done", "blocked") else "unknown"))
        self._starts, self._chats = starts, chat_ids
        return sessions

    async def send(self, session: str, text: str) -> None:
        if start := self._starts.get(session):
            repo, agent = start
            result = await self._cli("worktree", "create", "--repo", f"id:{repo}", "--host", "local",
                                     "--name", f"swb-{uuid4().hex[:10]}", "--setup", "skip", "--no-parent",
                                     "--agent", agent, f"--prompt={text}", timeout=8)
            if not isinstance(result.get("worktree"), dict):
                raise CapabilityError("Orca did not confirm the new workspace.")
        elif session in self._chats:
            chat = session.removeprefix("chat-")
            result = await self._cli("agent", "send", f"orca_session_id:{chat}", f"--text={text}", timeout=5)
            if result.get("status") != "accepted":
                raise CapabilityError("Orca did not accept the chat message.")
        else:
            raise CapabilityError("Choose a local Orca session.")
