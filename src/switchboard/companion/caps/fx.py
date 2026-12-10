from __future__ import annotations

import asyncio
import json
import re
import shutil

from .antigravity import _exchange
from .base import CapabilityError

COMMAND = ("fx", "acp", "--permission-mode", "ask")
_SESSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,159}")


async def headless(cwd: str, text: str, session: str | None) -> tuple[str, str]:
    if session is not None and not _SESSION.fullmatch(session):
        raise CapabilityError("Choose a saved fx session.")
    if not (binary := shutil.which("fx")):
        raise CapabilityError("Install fx on this device.")
    argv = [binary, "ask", "--json", "--permission-mode", "ask"]
    if session:
        argv.extend(("--resume", session))
    try:
        async with asyncio.timeout(600):
            status, output, _ = await _exchange(argv, cwd, text.encode())
        result = json.loads(output)
        remote, answer = result["session_id"], result["final_output"]
        if status or not isinstance(remote, str) or not _SESSION.fullmatch(remote) or (session and remote != session):
            raise ValueError
        if isinstance(answer, str) and answer.strip():
            return remote, answer
    except (TimeoutError, OSError, ValueError, KeyError, TypeError, CapabilityError):
        pass
    raise CapabilityError("fx could not complete the request.")
