from __future__ import annotations

import asyncio
import json
import os
import shutil
import signal
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from ..harness import REPLY_MAX, Session, harness
from . import antigravity, copilot, fx
from ._harness import HARNESS_ACTIONS, check_list_args, prompt_args
from .base import ActionSpec, Capability, CapabilityError, CompanionContext, JobContext

UNREACHABLE = "The ACP server is unreachable."
FAILED = "The ACP server could not complete the request."
_AUTH = "Sign in to the agent CLI on this device."
_INITIALIZE_TIMEOUT = 7
_SETUP_TIMEOUT = 20
_TURN_TIMEOUT = 600
_MAX_LINE = 1 << 20
_MAX_SESSIONS = 256
_MAX_ACTIVE = 12


@dataclass(frozen=True)
class Preset:
    title: str
    command: tuple[str, ...]


PRESETS = {
    "antigravity-cli": Preset("Antigravity CLI", antigravity.COMMAND),
    "kiro": Preset("Kiro", ("kiro-cli", "acp", "--agent-engine=v3", "--workspace-trust=untrusted")),
    "cline": Preset("Cline", ("cline", "--acp")),
    copilot.AGENT: Preset(copilot.TITLE, copilot.COMMAND),
    "fx": Preset("fx", fx.COMMAND),
}
_HEADLESS = {"antigravity-cli": antigravity, "fx": fx}


class AcpUnavailable(CapabilityError):
    def __init__(self) -> None:
        super().__init__(UNREACHABLE)


async def close_process(process: asyncio.subprocess.Process) -> None:
    if process.returncode is None:
        with suppress(ProcessLookupError):
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
    with suppress(TimeoutError):
        async with asyncio.timeout(2):
            assert process.stdout is not None
            while await process.stdout.read(16384):
                pass
            await process.wait()


class Rpc:
    def __init__(self, process: asyncio.subprocess.Process) -> None:
        self.process = process
        self.requests: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self.updates: dict[str, Callable[[dict[str, Any]], None]] = {}
        self.next_id = 0
        self.reader = asyncio.create_task(self._read())

    @property
    def alive(self) -> bool:
        return not self.reader.done() and self.process.returncode is None

    async def _write(self, message: dict[str, Any]) -> None:
        assert self.process.stdin is not None
        try:
            self.process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n")
            await self.process.stdin.drain()
        except OSError:
            raise AcpUnavailable() from None

    async def call(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if not self.alive:
            raise AcpUnavailable()
        self.next_id += 1
        ident = self.next_id
        future = self.requests[ident] = asyncio.get_running_loop().create_future()
        try:
            await self._write({"id": ident, "method": method, "params": params})
            return await future
        finally:
            self.requests.pop(ident, None)
            if future.done() and not future.cancelled():
                future.exception()

    async def _read(self) -> None:
        assert self.process.stdout is not None
        try:
            while line := await self.process.stdout.readline():
                packet = json.loads(line)
                if not isinstance(packet, dict) or packet.get("jsonrpc") != "2.0":
                    break
                ident, method = packet.get("id"), packet.get("method")
                if isinstance(method, str):
                    if "id" in packet and type(ident) in (str, int):
                        response = ({"result": {"outcome": {"outcome": "cancelled"}}}
                                    if method == "session/request_permission"
                                    else {"error": {"code": -32601, "message": "Method not found"}})
                        await self._write({"id": ident, **response})
                    elif method == "session/update" and isinstance(params := packet.get("params"), dict):
                        session = params.get("sessionId")
                        update = params.get("update")
                        if isinstance(session, str) and session in self.updates and isinstance(update, dict):
                            self.updates[session](update)
                elif type(ident) is int and (future := self.requests.get(ident)) and not future.done():
                    if isinstance(result := packet.get("result"), dict):
                        future.set_result(result)
                    else:
                        error = packet.get("error")
                        code = error.get("code") if isinstance(error, dict) else None
                        future.set_exception(CapabilityError(_AUTH if code == -32000 else FAILED))
        except (OSError, ValueError, RecursionError, AcpUnavailable):
            pass
        finally:
            for future in self.requests.values():
                if not future.done():
                    future.set_exception(AcpUnavailable())

    async def close(self) -> None:
        self.reader.cancel()
        with suppress(asyncio.CancelledError):
            await self.reader
        await close_process(self.process)


@dataclass
class AgentProcess:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    rpc: Rpc | None = None
    capabilities: dict[str, Any] = field(default_factory=dict)
    sessions: dict[str, tuple[Rpc, str]] = field(default_factory=dict)

    async def session(self, preset: Preset, root: str, cwd: str) -> tuple[Rpc, str]:
        async with self.lock:
            if self.rpc is None or not self.rpc.alive:
                if self.rpc is not None:
                    await self.rpc.close()
                    self.rpc = None
                if not (binary := shutil.which(preset.command[0])):
                    raise AcpUnavailable()
                try:
                    process = await asyncio.create_subprocess_exec(
                        binary, *preset.command[1:], cwd=cwd, stdin=asyncio.subprocess.PIPE,
                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, limit=_MAX_LINE,
                        start_new_session=os.name == "posix",
                    )
                except OSError:
                    raise AcpUnavailable() from None
                rpc = Rpc(process)
                try:
                    try:
                        async with asyncio.timeout(_INITIALIZE_TIMEOUT):
                            result = await rpc.call("initialize", {
                                "protocolVersion": 1, "clientCapabilities": {},
                                "clientInfo": {"name": "swb", "title": "SwB", "version": "1"},
                            })
                    except TimeoutError:
                        raise AcpUnavailable() from None
                    if type(result.get("protocolVersion")) is not int or result["protocolVersion"] != 1:
                        raise AcpUnavailable()
                except BaseException:
                    await rpc.close()
                    raise
                self.rpc = rpc
                caps = result.get("agentCapabilities")
                self.capabilities = caps if isinstance(caps, dict) else {}
            rpc = self.rpc
            old = self.sessions.get(root)
            if old and old[0] is rpc:
                return old
            params: dict[str, Any] = {"cwd": cwd, "mcpServers": []}
            if old:
                caps = self.capabilities.get("sessionCapabilities")
                method = ("session/resume" if isinstance(caps, dict) and isinstance(caps.get("resume"), dict)
                          else "session/load" if self.capabilities.get("loadSession") is True else None)
                if method:
                    await rpc.call(method, {"sessionId": old[1], **params})
                    self.sessions[root] = (rpc, old[1])
                    return self.sessions[root]
            if old is None and len(self.sessions) >= _MAX_SESSIONS:
                raise CapabilityError("The ACP session limit has been reached.")
            result = await rpc.call("session/new", params)
            session = result.get("sessionId")
            if not isinstance(session, str) or not session or len(session) > 512:
                raise CapabilityError(FAILED)
            self.sessions[root] = (rpc, session)
            return self.sessions[root]


class AcpCapability(Capability):
    id = "acp"
    version = "1"
    title = "Agent Client Protocol"
    actions = {**HARNESS_ACTIONS, "prompt": ActionSpec(HARNESS_ACTIONS["prompt"].description, {
        **HARNESS_ACTIONS["prompt"].schema,
        "properties": {**HARNESS_ACTIONS["prompt"].schema["properties"], "root": {"type": "string"}},
        "required": [*HARNESS_ACTIONS["prompt"].schema["required"], "root"],
    })}

    def __init__(self) -> None:
        self._agents = {agent: AgentProcess() for agent in PRESETS}
        self._fx: dict[str, AgentProcess] = {}
        self._ctx: CompanionContext | None = None
        self._active: set[tuple[str, str]] = set()
        self._tasks: set[asyncio.Task[None]] = set()
        self._headless_sessions: dict[tuple[str, str], str] = {}
        self._cwd = str(Path.cwd())

    def _sessions(self) -> dict[str, Session]:
        return {agent: Session(self.id, agent, agent, preset.title, state="idle")
                for agent, preset in PRESETS.items() if shutil.which(preset.command[0])
                or (agent == "antigravity-cli" and shutil.which("gemini"))}

    async def invoke(self, action: str, args: dict[str, Any], ctx: JobContext) -> dict[str, Any]:
        if action == "list":
            check_list_args(args)
            return {"sessions": [session.payload() for session in self._sessions().values()]}
        if action != "prompt":
            raise CapabilityError("Choose an ACP action.")
        session, text, conversation, agent = prompt_args({k: v for k, v in args.items() if k != "root"})
        root = args.get("root")
        if session != agent or agent not in PRESETS or not isinstance(root, str) or not root.isprintable() or len(root) > 160:
            raise CapabilityError("Choose an ACP agent and conversation.")
        if self._ctx is None:
            raise AcpUnavailable()
        key = agent, root
        if key in self._active or len(self._active) >= _MAX_ACTIVE:
            raise CapabilityError("The ACP agent is busy.")
        self._active.add(key)
        try:
            try:
                if key in self._headless_sessions:
                    raise AcpUnavailable()
                preset = PRESETS[agent]
                if agent == "antigravity-cli" and not shutil.which(preset.command[0]):
                    preset = replace(preset, command=antigravity.LEGACY_COMMAND)
                try:
                    if agent == "fx" and root not in self._fx and len(self._fx) >= 32:
                        raise CapabilityError("The fx session limit has been reached.")
                    process = self._fx.setdefault(root, AgentProcess()) if agent == "fx" else self._agents[agent]
                    async with asyncio.timeout(_SETUP_TIMEOUT):
                        rpc, remote = await process.session(preset, root, self._cwd)
                except TimeoutError:
                    raise CapabilityError("The ACP server took too long to open the session.") from None
            except AcpUnavailable:
                if agent not in _HEADLESS or not shutil.which(PRESETS[agent].command[0]):
                    raise
                if key not in self._headless_sessions and len(self._headless_sessions) >= _MAX_SESSIONS:
                    raise CapabilityError("The command-line session limit has been reached.") from None
                turn = self._headless_turn(self._ctx, key, conversation, text)
            else:
                turn = self._turn(self._ctx, key, rpc, remote, conversation, text)
            task = asyncio.create_task(turn)
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        except BaseException:
            self._active.discard(key)
            raise
        return {"delivered": True}

    async def _headless_turn(self, ctx: CompanionContext, key: tuple[str, str], conversation: str, text: str) -> None:
        agent, root = key
        try:
            saved = self._headless_sessions.get(key)
            if saved is None and agent == "fx" and (process := self._fx.get(root)) and root in process.sessions:
                saved = process.sessions[root][1]
            session, answer = await _HEADLESS[agent].headless(self._cwd, text, saved)
            self._headless_sessions[key] = session
            await self._reply(ctx, [f"{self.id}:{conversation}"], agent, conversation, answer)
        except CapabilityError:
            ctx.health("capability_loop", True)
        finally:
            self._active.discard(key)

    async def _turn(
        self, ctx: CompanionContext, key: tuple[str, str], rpc: Rpc, remote: str, conversation: str, text: str,
    ) -> None:
        agent, _ = key
        chunks: list[str] = []
        remaining = REPLY_MAX

        def collect(update: dict[str, Any]) -> None:
            nonlocal remaining
            content = update.get("content")
            if (remaining and update.get("sessionUpdate") == "agent_message_chunk" and isinstance(content, dict)
                    and content.get("type") == "text" and isinstance(chunk := content.get("text"), str) and chunk):
                chunks.append(chunk[:remaining])
                remaining -= len(chunks[-1])

        wake_keys = [f"{self.id}:{conversation}"]
        try:
            rpc.updates[remote] = collect
            async with asyncio.timeout(_TURN_TIMEOUT):
                await rpc.call("session/prompt", {"sessionId": remote, "prompt": [{"type": "text", "text": text}]})
            await self._reply(ctx, wake_keys, agent, conversation, "".join(chunks))
        except TimeoutError:
            with suppress(CapabilityError, TimeoutError):
                async with asyncio.timeout(1):
                    await rpc._write({"method": "session/cancel", "params": {"sessionId": remote}})
            ctx.health("capability_loop", True)
        except CapabilityError:
            ctx.health("capability_loop", True)
        finally:
            if rpc.updates.get(remote) is collect:
                del rpc.updates[remote]
            self._active.discard(key)

    async def _reply(self, ctx: CompanionContext, keys: list[str], agent: str, conversation: str, text: str) -> None:
        if text.strip():
            harness().expect(keys, agent, conversation, agent)
            await harness().reply(ctx, self.id, keys, text)

    async def run(self, ctx: CompanionContext) -> None:
        self._ctx = ctx
        previous: dict[str, Session] = {}
        try:
            while True:
                sessions = self._sessions()
                for name in previous.keys() - sessions.keys():
                    await harness().report(ctx, self.id, replace(previous[name], state="ended"))
                for session in sessions.values():
                    await harness().report(ctx, self.id, session)
                previous = sessions
                await asyncio.sleep(10)
        finally:
            self._ctx = None
            tasks = tuple(self._tasks)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await asyncio.gather(*(agent.rpc.close() for agent in (*self._agents.values(), *self._fx.values()) if agent.rpc is not None))
