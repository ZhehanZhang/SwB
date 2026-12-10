from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from hashlib import sha256
from typing import Any

from ..harness import LOCAL_SESSION_ID, Session
from ._harness import folder_name
from .base import CapabilityError


def _id(value: object) -> bool:
    return isinstance(value, str) and not value.startswith("-") and LOCAL_SESSION_ID.fullmatch(value) is not None


class MaestroDriver:
    name = "maestro"
    background = True

    def __init__(self, run: Callable[..., Awaitable[Any]], exists: Callable[[str], str | None]) -> None:
        self._run = run
        self._exists = exists
        self._targets: dict[str, tuple[str, str]] = {}

    def available(self) -> bool:
        return self._exists("maestro-cli") is not None

    async def _cli(self, *args: str, timeout: int = 2) -> Any:
        return await self._run("maestro-cli", *args, timeout=timeout, environment=("MAESTRO_USER_DATA", "APPDATA"))

    async def sessions(self) -> dict[str, Session]:
        agents = await self._cli("list", "agents", "--json")
        if not isinstance(agents, list):
            raise CapabilityError("Maestro agent discovery failed.")
        sessions: dict[str, Session] = {}
        targets: dict[str, tuple[str, str]] = {}

        def add(agent: str, provider: str, name: object, cwd: object) -> None:
            ident = "provider-" + sha256(f"{agent}\0{provider}".encode()).hexdigest()[:32]
            targets[ident] = (agent, provider)
            label = name if isinstance(name, str) and name else agent
            sessions[ident] = Session(self.name, ident, self.name, label[:64], folder_name(cwd), "idle",
                                      "Resume provider session" if provider else "Start provider session")

        rows = [row for row in agents[:32] if isinstance(row, dict) and _id(row.get("id"))
                and not (row.get("groupHidden") or row.get("sshRemoteId"))]

        async def history(row: dict) -> None:
            agent = row["id"]
            add(agent, "", row.get("name"), row.get("cwd"))
            if row.get("toolType") != "claude-code":
                return
            try:
                result = await self._cli("list", "sessions", agent, "--limit", "10", "--json")
            except CapabilityError:
                return
            if not isinstance(result, dict) or result.get("success") is not True or result.get("agentId") != agent:
                return
            for session in result.get("sessions", []) if isinstance(result.get("sessions"), list) else []:
                if isinstance(session, dict) and _id(provider := session.get("sessionId")):
                    add(agent, provider, session.get("sessionName"), row.get("cwd"))

        await asyncio.gather(*(history(row) for row in rows))
        for ident, (agent, provider) in self._targets.items():
            if provider and any((agent, "") == target for target in targets.values()):
                if len(sessions) >= 352:
                    break
                if ident not in targets:
                    targets[ident] = (agent, provider)
                    sessions[ident] = Session(self.name, ident, self.name, agent, state="idle",
                                              detail="Resume provider session")
        self._targets = targets
        return sessions

    async def send(self, session: str, text: str) -> str | None:
        agent, provider = self._targets[session]
        resume = ("--session", provider) if provider else ()
        result = await self._cli("send", *resume, "--", agent, text, timeout=600)
        if (not isinstance(result, dict) or result.get("success") is not True
                or result.get("agentId") != agent or not _id(ident := result.get("sessionId"))
                or (provider and ident != provider)):
            raise CapabilityError("Maestro did not confirm the provider session.")
        if not provider:
            key = "provider-" + sha256(f"{agent}\0{ident}".encode()).hexdigest()[:32]
            self._targets[key] = (agent, ident)
        answer = result.get("response")
        return answer if isinstance(answer, str) else None
