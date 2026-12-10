from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import shutil
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from uuid import UUID

from ... import __version__
from ..harness import REPLY_MAX, WAKE_TTL_S, Session
from .base import CapabilityError

_RPC_TIMEOUT = 10
_MAX_FRAME = 10 * 1024 * 1024
_FINGERPRINT = re.compile(r"sha256:[0-9a-f]{64}")
_MISSING = "Choose a retained Muse Code session."
_OFFLINE = "Muse Code's session host is unreachable."
_PROTOCOL = "Muse Code did not confirm the request."
_REJECTED = "Muse Code rejected the request."
_ENV = ("PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "APPDATA", "LOCALAPPDATA", "USER", "LOGNAME",
        "SHELL", "LANG", "LC_ALL", "TMP", "TEMP", "TMPDIR", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME",
        "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME")


class _HostClosed(Exception):
    pass


class _ServeOffline(CapabilityError):
    def __init__(self) -> None:
        super().__init__(_OFFLINE)


def _object(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _string(value: object) -> str:
    return value if isinstance(value, str) else ""


def _session_id(value: object) -> str:
    if isinstance(value, str):
        with suppress(ValueError):
            if str(UUID(value)) == value:
                return value
    return ""


def _command_id() -> str:
    timestamp = (time.time_ns() // 1_000_000).to_bytes(6, "big")
    tail = bytearray(secrets.token_bytes(10))
    tail[0] = (tail[0] & 0x0F) | 0x70
    tail[2] = (tail[2] & 0x3F) | 0x80
    return str(UUID(bytes=timestamp + tail))


async def _stop(proc: asyncio.subprocess.Process) -> None:
    if proc.stdin is not None:
        proc.stdin.close()
    try:
        async with asyncio.timeout(1):
            if proc.stdout is not None:
                while await proc.stdout.read(65536):
                    pass
            await proc.wait()
    except TimeoutError:
        with suppress(ProcessLookupError):
            proc.kill()
        with suppress(TimeoutError):
            async with asyncio.timeout(1):
                if proc.stdout is not None:
                    while await proc.stdout.read(65536):
                        pass
                await proc.wait()


@asynccontextmanager
async def _spawn(*argv: str) -> AsyncIterator[asyncio.subprocess.Process]:
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, limit=_MAX_FRAME,
            env={name: os.environ[name] for name in _ENV if name in os.environ},
        )
    except OSError:
        raise CapabilityError("Could not start Muse Code.") from None
    try:
        yield proc
    finally:
        await _stop(proc)


class _MSP:
    def __init__(self, proc: asyncio.subprocess.Process) -> None:
        self.proc = proc
        self._id = 0

    async def _write(self, frame: dict[str, Any]) -> None:
        assert self.proc.stdin is not None
        try:
            self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", **frame}).encode() + b"\n")
            await self.proc.stdin.drain()
        except (OSError, RuntimeError):
            raise _HostClosed from None

    async def read(self) -> dict[str, Any]:
        assert self.proc.stdout is not None
        while True:
            try:
                line = await self.proc.stdout.readline()
                if not line:
                    raise _HostClosed
                frame = _object(json.loads(line))
            except OSError:
                raise _HostClosed from None
            except (ValueError, RecursionError):
                raise CapabilityError(_PROTOCOL) from None
            if frame.get("jsonrpc") != "2.0":
                raise CapabilityError(_PROTOCOL)
            method = frame.get("method")
            if isinstance(method, str) and "id" in frame:
                receipt: dict[str, Any] = (
                    {"result": {}} if method in ("approval/request", "userInput/request")
                    else {"error": {"code": -32601, "message": "Method not found"}}
                )
                await self._write({"id": frame["id"], **receipt})
                continue
            return frame

    async def call(
        self, method: str, params: dict[str, Any],
        event: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        self._id += 1
        async with asyncio.timeout(_RPC_TIMEOUT):
            await self._write({"id": self._id, "method": method, "params": params})
            while True:
                frame = await self.read()
                if "method" not in frame and type(frame.get("id")) is int and frame["id"] == self._id:
                    if "error" in frame:
                        raise CapabilityError(_REJECTED)
                    if not isinstance(frame.get("result"), dict):
                        raise CapabilityError(_PROTOCOL)
                    return frame["result"]
                if event is not None:
                    event(frame)

    async def initialize(self) -> None:
        result = await self.call("initialize", {
            "clientInfo": {"name": "swb", "version": __version__},
            "capabilities": {"userInputDialogs": False},
        })
        schema = _object(result.get("schema"))
        epoch = schema.get("compatibilityEpoch", 0)
        if (type(schema.get("version")) is not int or schema["version"] != 1
                or type(epoch) is not int or epoch != 0
                or not _FINGERPRINT.fullmatch(_string(schema.get("fingerprint")))):
            raise CapabilityError("Muse Code uses an unsupported session protocol.")
        async with asyncio.timeout(_RPC_TIMEOUT):
            await self._write({"method": "initialized"})


@asynccontextmanager
async def _connect(binary: str, *args: str) -> AsyncIterator[_MSP]:
    async with _spawn(binary, *args) as proc:
        msp = _MSP(proc)
        try:
            await msp.initialize()
        except _HostClosed:
            try:
                async with asyncio.timeout(1):
                    status = await proc.wait()
            except TimeoutError:
                raise CapabilityError(_PROTOCOL) from None
            if (args[0] == "attach" and status in (1, 4)) or (args[0] == "serve" and status == 5):
                raise _ServeOffline from None
            raise CapabilityError(_PROTOCOL) from None
        except TimeoutError:
            raise CapabilityError(_PROTOCOL) from None
        try:
            yield msp
        except (_HostClosed, TimeoutError):
            raise CapabilityError(_PROTOCOL) from None


class _Turn:
    def __init__(self, session: str) -> None:
        self.session = session
        self.turn = ""
        self.answers: dict[str, str] = {}
        self.terminals: dict[str, str] = {}

    def observe(self, frame: dict[str, Any]) -> None:
        params = _object(frame.get("params"))
        if params.get("sessionId") != self.session:
            return
        method = frame.get("method")
        if method in ("view/gap", "session/closed"):
            raise CapabilityError(_PROTOCOL)
        if method == "item/completed":
            item = _object(params.get("item"))
            turn = _session_id(item.get("turnId"))
            text = item.get("text")
            if (turn and (not self.turn or turn == self.turn)
                    and item.get("kind") == "agentMessage" and item.get("status") == "completed"
                    and item.get("messagePhase") != "commentary" and isinstance(text, str)):
                self.answers[turn] = text[:REPLY_MAX]
        elif method in ("turn/completed", "turn/unqueued"):
            turn = _session_id(params.get("turnId"))
            if turn and (not self.turn or turn == self.turn):
                self.terminals[turn] = _string(params.get("terminal")) if method == "turn/completed" else "cancelled"
        if len(self.answers) + len(self.terminals) > 128:
            raise CapabilityError(_PROTOCOL)

    async def final(self, msp: _MSP, turn: str) -> str | None:
        self.turn = turn
        async with asyncio.timeout(WAKE_TTL_S):
            while turn not in self.terminals:
                self.observe(await msp.read())
        if self.terminals[turn] == "completed":
            answer = self.answers.get(turn, "")
            return answer if answer.strip() else None
        return None


class MuseCodeDriver:
    def __init__(self) -> None:
        self._known: set[str] = set()
        self._workspaces: dict[str, str] = {}

    @staticmethod
    def available() -> bool:
        return MuseCodeDriver._executable() is not None

    @staticmethod
    def _executable() -> str | None:
        path = shutil.which("muse")
        return path if path and Path(path).is_absolute() and not path.lower().endswith((".cmd", ".bat")) else None

    async def sessions(self) -> dict[str, Session]:
        binary = self._executable()
        if not binary:
            return {}
        sessions: dict[str, Session] = {}
        live = await self._live_sessions(binary)
        try:
            async with _connect(binary, "serve") as msp:
                result = await msp.call("session/list", {"limit": 200})
                rows = result.get("sessions")
                if not isinstance(rows, list):
                    raise CapabilityError(_PROTOCOL)
                for entry in rows:
                    row = _object(entry)
                    session = _session_id(row.get("sessionId"))
                    if not session:
                        continue
                    status = _string(row.get("status"))
                    sessions[session] = Session(
                        harness="muse-code", session=session, agent="muse-code",
                        name=_string(row.get("name")) or _string(row.get("title")),
                        dir=self._workspace(row), state={"notLoaded": "idle", "idle": "idle", "running": "working"}.get(
                            status, "unknown",
                        ),
                    )
        except _ServeOffline:
            pass
        except CapabilityError:
            if not live:
                raise
        self._workspaces = {session: info.dir for session, info in sessions.items() if info.dir}
        for session, row in live.items():
            stored = sessions.get(session)
            sessions[session] = Session(
                harness="muse-code", session=session, agent="muse-code",
                name=_string(row.get("name")) or (stored.name if stored else ""),
                dir=(stored.dir if stored and stored.dir else _string(row.get("workspaceLabel"))),
                state="unknown",
            )
        self._known = set(sessions)
        return sessions

    @staticmethod
    async def _live_sessions(binary: str) -> dict[str, dict[str, Any]]:
        async with _spawn(binary, "sessions", "--json") as proc:
            assert proc.stdout is not None
            try:
                async with asyncio.timeout(_RPC_TIMEOUT):
                    output = await proc.stdout.readline()
                    status = await proc.wait()
                if status != 0:
                    return {}
                rows = _object(json.loads(output)).get("sessions")
            except (ValueError, RecursionError, TimeoutError):
                raise CapabilityError("Muse Code's session registry is unavailable.") from None
        if not isinstance(rows, list):
            raise CapabilityError("Muse Code's session registry is unavailable.")
        return {
            session: row for entry in rows if (row := _object(entry))
            if (session := _session_id(row.get("sessionId")))
        }

    @staticmethod
    def _workspace(row: dict[str, Any]) -> str:
        workspace = _string(row.get("workspaceRoot"))
        if workspace and "\x00" not in workspace and Path(workspace).is_absolute():
            return workspace
        return ""

    async def _retained_workspace(self, binary: str, session: str) -> str:
        async with _connect(binary, "serve") as msp:
            details = await msp.call("session/read", {"sessionId": session, "excludeItems": True})
            row = _object(details.get("session"))
            if row.get("sessionId") == session and (workspace := self._workspace(row)):
                return workspace
        raise CapabilityError(_MISSING)

    async def send(
        self, session: str, text: str, *,
        api_key: Callable[[], Awaitable[str]] | None = None,
        accepted: Callable[[], None] | None = None,
    ) -> str | None:
        if not _session_id(session):
            raise CapabilityError(_MISSING)
        binary = self._executable()
        if not binary:
            raise _ServeOffline

        workspace = self._workspaces.get(session, "")
        if session not in self._known and session not in await self._live_sessions(binary):
            workspace = await self._retained_workspace(binary, session)

        try:
            async with _connect(binary, "attach", "--stdio", session) as msp:
                result = await msp.call("session/resume", {
                    "sessionId": session, "commandId": _command_id(), "excludeItems": True,
                })
                if _object(result.get("session")).get("sessionId") != session:
                    raise CapabilityError(_PROTOCOL)
                command = _command_id()
                reply = _Turn(session)
                ack = await msp.call("turn/start", {
                    "sessionId": session, "commandId": command,
                    "ifBusy": "queue", "input": [{"type": "text", "text": text}],
                }, reply.observe)
                turn = _session_id(ack.get("turnId"))
                if (not turn or ack.get("commandId") != command or ack.get("status") != "accepted"
                        or ack.get("disposition") not in ("started", "queued")):
                    raise CapabilityError(_PROTOCOL)
                if accepted is not None:
                    accepted()
                return await reply.final(msp, turn)
        except _ServeOffline:
            if api_key is None:
                raise
        workspace = workspace or await self._retained_workspace(binary, session)
        return await self._exec(binary, session, workspace, text, api_key, accepted)

    @staticmethod
    async def _exec(
        binary: str, session: str, workspace: str, text: str, api_key: Callable[[], Awaitable[str]],
        accepted: Callable[[], None] | None,
    ) -> str | None:
        key = await api_key()
        if not isinstance(key, str) or not key or any(char in key for char in "\r\n\x00"):
            raise CapabilityError("Muse Code needs a valid API key.")
        try:
            key_input = key.encode() + b"\n"
        except UnicodeError:
            raise CapabilityError("Muse Code needs a valid API key.") from None
        with TemporaryDirectory(prefix="swb-muse-") as private_dir:
            prompt = Path(private_dir, "prompt")
            prompt.write_text(text, encoding="utf-8")
            async with _spawn(
                binary, "exec", "--session-id", session, "--workspace", workspace,
                "--prompt-file", str(prompt), "--api-key-stdin",
            ) as proc:
                assert proc.stdin is not None and proc.stdout is not None
                try:
                    async with asyncio.timeout(WAKE_TTL_S):
                        proc.stdin.write(key_input)
                        await proc.stdin.drain()
                        proc.stdin.close()
                        if accepted is not None:
                            accepted()
                        output = bytearray()
                        while chunk := await proc.stdout.read(65536):
                            output.extend(chunk[:max(0, 4 * REPLY_MAX - len(output))])
                        status = await proc.wait()
                except (OSError, TimeoutError):
                    raise CapabilityError(_PROTOCOL) from None
        if status != 0:
            raise CapabilityError("Muse Code could not complete the headless turn.")
        answer = output.decode("utf-8", errors="replace").rstrip("\r\n")
        if not answer.strip() or key in answer:
            return None
        return answer[:REPLY_MAX]
