from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
from contextlib import suppress
from dataclasses import dataclass, replace
from pathlib import PurePath
from typing import Any

from ..harness import REX_PANE_ID as _PANE_ID, Session, harness
from ._harness import HARNESS_ACTIONS, check_list_args, folder_name, prompt_args, reconnect
from .base import Capability, CapabilityError, CompanionContext, JobContext

MIN_API_REVISION = 24
HOSTS_ENV = "SWB_REX_HOSTS"
_TERMINAL = "com.superlogical.terminal"
_BLOCK_ID = re.compile(rf"block:({_PANE_ID.pattern})")
_SESSION_ID = re.compile(rf"session:{_PANE_ID.pattern}")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_AGENTS = ("claude", "codex", "gemini", "opencode", "amp", "goose", "qwen", "kiro", "kiro-cli", "cline", "dsh", "antigravity", "agy")
_AGENT_NAMES = {"agy": "antigravity", "kiro-cli": "kiro"}
_INTERPRETERS = frozenset({"node", "bun", "deno", "python", "python3"})
_IO_TIMEOUT = 5
_RECONCILE_S = 10
_SUBMIT_DELAY_S = 0.3
_PARALLEL = 4
_MAX_OUTPUT = 1 << 20
_UNAVAILABLE = "Rex is unavailable on this device."
_OUTDATED = f"Update Rex to API revision {MIN_API_REVISION} or later to use it with SwB."
_HOSTS = f"Set {HOSTS_ENV} to Rex host labels from rex hosts, separated by commas."
_REQUEST_FAILED = "Rex could not complete the request."
_CLOSED = "The Rex pane is closed."
_UNREACHABLE = "The Rex server is unreachable."


@dataclass(frozen=True)
class _Pane:
    host: str
    session_id: str
    session: Session


def _binary() -> str | None:
    if (folder := os.environ.get("REX_BIN_DIR")) and (path := shutil.which("rex", path=folder)):
        return path
    return shutil.which("rex")


def _hosts() -> tuple[str, ...]:
    labels = tuple(dict.fromkeys(label.strip() for label in os.environ.get(HOSTS_ENV, "").split(",") if label.strip()))
    if not all(_NAME.fullmatch(label) for label in labels):
        raise CapabilityError(_HOSTS)
    return ("", *labels)


def _argv(binary: str, host: str, *args: str) -> list[str]:
    return [binary, "--autostart=false", "--color=never", f"--timeout={_IO_TIMEOUT}s",
            *([f"--server={host}"] if host else []), *args]


async def _rex(binary: str, host: str, *args: str, stdin: bytes | None = None) -> bytes:
    try:
        process = await asyncio.create_subprocess_exec(
            *_argv(binary, host, *args), stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
    except OSError:
        raise CapabilityError(_UNAVAILABLE) from None
    try:
        async with asyncio.timeout(_IO_TIMEOUT * 2):
            output, _ = await process.communicate(stdin)
    except (TimeoutError, OSError):
        with suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        raise CapabilityError(_REQUEST_FAILED) from None
    if process.returncode == 3:
        raise CapabilityError(_CLOSED)
    if process.returncode == 4:
        raise CapabilityError(_UNREACHABLE)
    if process.returncode != 0 or len(output) > _MAX_OUTPUT:
        raise CapabilityError(_REQUEST_FAILED)
    return output


def _rows(output: bytes, field: str) -> list[Any]:
    try:
        value = json.loads(output)
    except (ValueError, RecursionError):
        raise CapabilityError(_REQUEST_FAILED) from None
    rows = value.get(field) if isinstance(value, dict) else None
    if not isinstance(rows, list):
        raise CapabilityError(_REQUEST_FAILED)
    return rows


def _label(value: object) -> str:
    return value if isinstance(value, str) and value.isprintable() and not any(c in value for c in "/\\:") else ""


def _agent(process: object) -> str:
    if not isinstance(process, dict):
        return ""
    name = process.get("name")
    names = [name, process.get("argv0")]
    if name in _INTERPRETERS and isinstance(script := process.get("script"), str):
        names.extend(PurePath(script.replace("\\", "/")).parts)
    for value in names:
        if isinstance(value, str) and (value := value.lstrip("-").lower()):
            if agent := next((agent for agent in _AGENTS if value == agent or value.startswith(f"{agent}-")), ""):
                return _AGENT_NAMES.get(agent, agent)
    return name.lower() if isinstance(name, str) and _NAME.fullmatch(name) else ""


async def _process(binary: str, host: str, block: str, limit: asyncio.Semaphore) -> dict[str, Any]:
    async with limit:
        try:
            value = json.loads(await _rex(binary, host, "block", "call", f"--block={block}", "process"))
        except (CapabilityError, ValueError, RecursionError):
            return {}
    return value if isinstance(value, dict) else {}


async def _list_host(binary: str, host: str) -> dict[str, _Pane]:
    found: list[tuple[str, str, str, str]] = []
    for row in _rows(await _rex(binary, host, "ls", "--json"), "sessions"):
        if not isinstance(row, dict) or not isinstance(session_id := row.get("session_id"), str):
            continue
        if not _SESSION_ID.fullmatch(session_id):
            continue
        try:
            blocks = _rows(await _rex(binary, host, "block", "ls", f"--session={session_id}", "--json"), "blocks")
        except CapabilityError as error:
            if str(error) == _CLOSED:
                continue
            raise
        name = _label(row.get("label"))
        for block in blocks:
            if (isinstance(block, dict) and block.get("creator_name") == _TERMINAL
                    and isinstance(block_id := block.get("block_id"), str) and (match := _BLOCK_ID.fullmatch(block_id))):
                label = " ".join(part for part in (name, _label(block.get("label"))) if part)
                found.append((match[1], session_id, block_id, label))
    limit = asyncio.Semaphore(_PARALLEL)
    processes = await asyncio.gather(*(_process(binary, host, block_id, limit) for _, _, block_id, _ in found))
    panes = {}
    for (pane, session_id, _, label), process in zip(found, processes):
        foreground = process.get("foreground") or process.get("child")
        cwd = foreground.get("cwd") if isinstance(foreground, dict) else None
        panes.setdefault(pane, _Pane(host, session_id, Session(
            harness="rex", session=pane, agent=_agent(foreground), name=label, dir=folder_name(cwd),
            detail=f"host {host}" if host else "",
        )))
    return panes


class RexCapability(Capability):
    id = "rex"
    version = "1"
    title = "Rex"
    actions = HARNESS_ACTIONS

    def __init__(self) -> None:
        self._panes: dict[str, _Pane] = {}
        self._reported: dict[str, Session] = {}
        self._prompting: set[str] = set()

    def available(self) -> str | None:
        if not (binary := _binary()):
            return _UNAVAILABLE
        try:
            _hosts()
        except CapabilityError as error:
            return str(error)
        try:
            result = subprocess.run(_argv(binary, "", "version", "--json"), stdin=subprocess.DEVNULL,
                                    capture_output=True, timeout=_IO_TIMEOUT * 2, check=False)
        except (OSError, subprocess.SubprocessError):
            return _UNAVAILABLE
        try:
            revision = json.loads(result.stdout).get("api_revision") if result.returncode == 0 else None
        except (ValueError, AttributeError, RecursionError):
            revision = None
        if type(revision) is not int or revision < MIN_API_REVISION:
            return _OUTDATED
        return None

    async def _list(self) -> dict[str, _Pane]:
        if not (binary := _binary()):
            raise CapabilityError(_UNAVAILABLE)
        hosts = _hosts()
        results = await asyncio.gather(*(_list_host(binary, host) for host in hosts), return_exceptions=True)
        for result in results:
            if isinstance(result, BaseException) and not isinstance(result, CapabilityError):
                raise result
        if all(isinstance(result, CapabilityError) for result in results):
            raise results[0]
        panes: dict[str, _Pane] = {}
        for host, result in zip(hosts, results):
            if isinstance(result, CapabilityError):
                result = {key: pane for key, pane in self._panes.items() if pane.host == host}
            for key, pane in result.items():
                panes.setdefault(key, pane)
        return panes

    async def invoke(self, action: str, args: dict[str, Any], ctx: JobContext) -> dict[str, Any]:
        if action == "list":
            check_list_args(args)
            self._panes = await self._list()
            return {"sessions": [pane.session.payload() for pane in self._panes.values()]}
        if action != "prompt":
            raise CapabilityError("Choose a Rex action.")
        target, text, conversation, agent = prompt_args(args)
        if not _PANE_ID.fullmatch(target):
            raise CapabilityError("Choose a Rex pane ID.")
        if "\r" in text:
            raise CapabilityError("Prompt text contains unsupported characters.")
        if not (binary := _binary()):
            raise CapabilityError(_UNAVAILABLE)
        if target in self._prompting:
            raise CapabilityError("A prompt is being sent to this Rex pane.")
        self._prompting.add(target)
        try:
            if not (pane := self._panes.get(target)):
                self._panes = await self._list()
                if not (pane := self._panes.get(target)):
                    raise CapabilityError(_CLOSED)
            block = f"block:{target}"
            paste = {"session_id": pane.session_id, "block_id": block, "event": {"type": "paste", "payload": {"text": text}}}
            try:
                await _rex(binary, pane.host, "api", "call", "block.event", "-",
                           stdin=json.dumps(paste, ensure_ascii=False).encode("utf-8"))
                await asyncio.sleep(_SUBMIT_DELAY_S)
                await _rex(binary, pane.host, "send", f"--block={block}", stdin=b"\r")
            except CapabilityError as error:
                if str(error) == _CLOSED:
                    self._panes.pop(target, None)
                raise
            harness().expect([f"rex:{target}"], target, conversation, agent)
        finally:
            self._prompting.remove(target)
        return {"delivered": True}

    async def _reconcile(self, ctx: CompanionContext) -> None:
        panes = await self._list()
        self._panes = panes
        for key in self._reported.keys() - panes.keys():
            keys = [f"rex:{key}"]
            if (wake := harness().pending(keys)) and not harness().replying(wake):
                harness().take(keys)
            await harness().report(ctx, self.id, replace(self._reported.pop(key), state="ended"))
        for key, pane in panes.items():
            await harness().report(ctx, self.id, pane.session)
            self._reported[key] = pane.session

    async def run(self, ctx: CompanionContext) -> None:
        async def listen() -> None:
            while True:
                await self._reconcile(ctx)
                await asyncio.sleep(_RECONCILE_S)

        await reconnect(listen)
