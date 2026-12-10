from __future__ import annotations

import asyncio
import json
import os
import shutil
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from ..harness import Session
from ._harness import check_list_args, prompt_args
from .acp import _MAX_ACTIVE, _MAX_LINE, _TURN_TIMEOUT, AcpCapability, close_process
from .base import CapabilityError, CompanionContext, JobContext

PROFILES = {"pi": ("Pi", "agent_settled"), "omp": ("omp", "session_settled")}
SessionKey = tuple[str, str]


class PiCapability(AcpCapability):
    id = "pi"
    title = "Pi"

    def __init__(self) -> None:
        super().__init__()
        self.processes: dict[SessionKey, asyncio.subprocess.Process] = {}
        self.pending: dict[SessionKey, list[str]] = {}
        self._acks: dict[str, asyncio.Future[bool]] = {}

    def _sessions(self) -> dict[str, Session]:
        return {agent: Session("pi", agent, agent, title, state="idle") for agent, (title, _) in PROFILES.items()
                if shutil.which(agent)}

    @asynccontextmanager
    async def _process(self, key: SessionKey) -> AsyncIterator[asyncio.subprocess.Process]:
        agent, _ = key
        if not (binary := shutil.which(agent)):
            raise OSError
        flags = ("--no-ui",) if agent == "omp" else ()
        process = await asyncio.create_subprocess_exec(
            binary, "--mode", "rpc", "--no-session", *flags, cwd=self._cwd, start_new_session=os.name == "posix",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            limit=_MAX_LINE,
        )
        self.processes[key] = process
        try:
            yield process
        finally:
            self.processes.pop(key, None)
            await close_process(process)

    async def invoke(self, action: str, args: dict[str, Any], ctx: JobContext) -> dict[str, Any]:
        if action == "list":
            check_list_args(args)
            return {"sessions": [row.payload() for row in self._sessions().values()]}
        if action != "prompt":
            raise CapabilityError("Choose a Pi action.")
        session, text, conversation, agent = prompt_args({k: v for k, v in args.items() if k != "root"})
        root = args.get("root")
        if session != agent or agent not in PROFILES or not isinstance(root, str) or not root.isprintable() or len(root) > 160:
            raise CapabilityError("Choose a terminal agent conversation.")
        if self._ctx is None or agent not in self._sessions():
            raise CapabilityError("The terminal agent is unavailable on this device.")
        key = agent, root
        if key not in self.pending:
            if len(self.pending) >= _MAX_ACTIVE:
                raise CapabilityError("The terminal agent is busy.")
            self.pending[key] = []
            ready: asyncio.Future[asyncio.subprocess.Process] = asyncio.get_running_loop().create_future()
            task = asyncio.create_task(self._listen(self._ctx, key, ready))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
            try:
                process = await asyncio.wait_for(ready, 7)
            except TimeoutError:
                task.cancel()
                raise CapabilityError("The terminal agent took too long to start.") from None
        elif (process := self.processes.get(key)) is None:
            raise CapabilityError("The terminal agent is starting.")
        pending = self.pending[key]
        if len(pending) >= _MAX_ACTIVE:
            raise CapabilityError("The terminal agent is busy.")
        prompt = {"id": conversation, "type": "prompt", "message": f"SwB message\n\n{text}"}
        if pending:
            prompt["streamingBehavior"] = "steer"
        pending.append(conversation)
        ack = self._acks[conversation] = asyncio.get_running_loop().create_future()
        try:
            assert process.stdin is not None
            process.stdin.write(json.dumps(prompt).encode() + b"\n")
            async with asyncio.timeout(5):
                await process.stdin.drain()
                if not await ack:
                    raise CapabilityError("The terminal agent did not start the prompt.")
        except (OSError, TimeoutError):
            raise CapabilityError("The terminal agent could not confirm the prompt.") from None
        finally:
            self._acks.pop(conversation, None)
        return {"delivered": True}

    async def _listen(self, ctx: CompanionContext, key: SessionKey, ready: asyncio.Future[asyncio.subprocess.Process]) -> None:
        agent, _ = key
        last_event = PROFILES[agent][1]
        try:
            async with self._process(key) as process:
                if not ready.done():
                    ready.set_result(process)
                assert process.stdout is not None
                answer = ""
                while True:
                    async with asyncio.timeout(_TURN_TIMEOUT if self.pending[key] else 3600):
                        line = await process.stdout.readline()
                    if not line:
                        break
                    event = json.loads(line)
                    kind = event.get("type")
                    if kind == "message_end" and (message := event.get("message", {})).get("role") == "assistant":
                        answer = "".join(part.get("text", "") for part in message.get("content", [])
                                         if isinstance(part, dict) and part.get("type") == "text")[:12000]
                    elif kind == "response" and event.get("command") == "prompt":
                        ident, data = event.get("id"), event.get("data") or {}
                        accepted = (event.get("success") is True and data.get("disposition") != "handled"
                                    and data.get("agentInvoked") is not False)
                        if not accepted and ident in self.pending[key]:
                            self.pending[key].remove(ident)
                        if isinstance(ident, str) and (future := self._acks.get(ident)) and not future.done():
                            future.set_result(accepted)
                    elif kind == "prompt_result" and agent == "omp":
                        ident = event.get("id")
                        if ident in self.pending[key] and event.get("status") != "completed":
                            self.pending[key].remove(ident)
                    elif kind == last_event:
                        batch, self.pending[key] = self.pending[key], []
                        if not event.get("aborted"):
                            for conversation in batch:
                                await self._reply(ctx, [f"pi:{conversation}"], agent, conversation, answer)
                        answer = ""
        except (OSError, TimeoutError, ValueError, AttributeError, TypeError):
            ctx.health("capability_loop", True)
        finally:
            if not ready.done():
                ready.set_exception(CapabilityError("The terminal agent could not open a session."))
            for conversation in self.pending.pop(key, []):
                if (future := self._acks.get(conversation)) and not future.done():
                    future.set_result(False)
