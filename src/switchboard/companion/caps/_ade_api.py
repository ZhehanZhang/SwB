from __future__ import annotations

import re
import secrets
from collections.abc import Callable
from typing import Protocol

from ..harness import Session
from .base import CapabilityError

API_NAMES = frozenset({"agent-of-empires", "cmux", "paseo"})


class ApiUnavailable(CapabilityError):
    pass


class AdeAPI(Protocol):
    async def list_sessions(self) -> dict[str, Session]: ...

    async def prompt(self, session: str, text: str, accepted: Callable[[], None]) -> str: ...

    async def create(self, *, cwd: str, provider: str) -> Session: ...


class TerminalReply:
    def __init__(self, text: str):
        nonce = secrets.token_hex(8)
        start, end = f"SWB-{nonce}-START", f"SWB-{nonce}-END"
        self.prompt = (
            f"{text}\n\nIf you answer here, put your final answer between the following markers. "
            f"Place each marker on its own line: start with {start} and finish with {end}."
        )
        self._pattern = re.compile(
            rf"(?m)^[ \t]*{start}[ \t]*\n(.*?)^[ \t]*{end}[ \t]*(?=\n|$)", re.S,
        )

    def extract(self, screen: str) -> str:
        if match := self._pattern.search(screen.replace("\r\n", "\n")):
            return match[1].strip()
        return ""
