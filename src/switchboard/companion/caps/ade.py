from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
from asyncio import sleep
from contextlib import suppress
from dataclasses import replace
from time import monotonic
from typing import Any

from ..harness import REPLY_MAX, LOCAL_SESSION_ID, WAKE_TTL_S, Session, Wake, harness
from ._ade_manifest import MISSING, Command, Driver, at, drivers, expand, invalid_constant, matches
from ._harness import HARNESS_ACTIONS, check_list_args, folder_name, prompt_args
from .base import ActionSpec, Capability, CapabilityError, CompanionContext, JobContext

_ENV = ("PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR",
        "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR")
_UNAVAILABLE = "No ADE drivers are available."
_FAILED = "The ADE driver could not complete the request."
_BLOCKED = "The ADE session is not ready for a prompt."
_ACTIVE_LIMIT = 8
_POLL_MAX_S = 30
_IDLE_HOLD_S = 30
_READ_OUTPUT_MAX = 2 * 1024 * 1024


def _env(driver: Driver) -> dict[str, str]:
    env = {name: os.environ[name] for name in (*_ENV, *driver.environment) if name in os.environ}
    if (caller := _caller(driver)):
        env[driver.caller_env] = caller
    return env


def _caller(driver: Driver) -> str:
    value = os.environ.get(driver.caller_env, "") if driver.caller_env else ""
    return value if LOCAL_SESSION_ID.fullmatch(value) and not value.startswith("-") else ""


def _executable(driver: Driver, command: Command) -> str | None:
    name = driver.linux_executable if sys.platform == "linux" and driver.linux_executable else command.argv[0]
    path = shutil.which(name, path=os.environ.get("PATH", os.defpath))
    if not path or not os.path.isabs(path) or path.lower().endswith((".cmd", ".bat")):
        return None
    return path


def _probe(driver: Driver) -> str | None:
    command = driver.available
    if not (program := _executable(driver, command)):
        return f"{driver.name}: CLI unavailable."
    if driver.caller_error and not _caller(driver):
        return driver.caller_error
    try:
        result = subprocess.run((program, *command.argv[1:]), env=_env(driver), timeout=command.timeout,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return f"{driver.name}: CLI unavailable."
    return f"{driver.name}: CLI unavailable." if result.returncode else None


async def _run(driver: Driver, command: Command, bindings: dict[str, str]) -> Any:
    if not (program := _executable(driver, command)):
        raise CapabilityError(_FAILED)
    argv = (program, *(expand(arg, bindings) for arg in command.argv[1:]))
    output_max = _READ_OUTPUT_MAX if command is driver.read else REPLY_MAX
    process = None
    try:
        async with asyncio.timeout(command.timeout):
            process = await asyncio.create_subprocess_exec(
                *argv, env=_env(driver), stderr=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stdin=subprocess.PIPE if command.stdin else subprocess.DEVNULL, limit=REPLY_MAX,
            )

            async def feed() -> None:
                if process.stdin is not None:
                    with suppress(BrokenPipeError, ConnectionResetError):
                        process.stdin.write(bindings["text"].encode())
                        await process.stdin.drain()
                    process.stdin.close()

            async def output() -> bytes:
                assert process.stdout is not None
                data = bytearray()
                while chunk := await process.stdout.read(min(4096, output_max + 1 - len(data))):
                    data.extend(chunk)
                    if len(data) > output_max:
                        raise CapabilityError("The ADE driver output is too large.")
                return bytes(data)

            writer = asyncio.create_task(feed())
            try:
                raw = await output()
                await writer
            finally:
                if not writer.done():
                    writer.cancel()
                    with suppress(asyncio.CancelledError):
                        await writer
            if await process.wait():
                raise CapabilityError(_FAILED)
            data = json.loads(raw, parse_constant=invalid_constant)
            if not matches(data, command.expect, bindings):
                raise CapabilityError(_FAILED)
            return data
    except TimeoutError:
        raise CapabilityError("The ADE driver timed out.") from None
    except CapabilityError:
        raise
    except (OSError, ValueError, RecursionError):
        raise CapabilityError(_FAILED) from None
    finally:
        if process is not None and process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            with suppress(TimeoutError):
                async with asyncio.timeout(0.25):
                    if process.stdout is not None:
                        while await process.stdout.read(4096):
                            pass
                    await process.wait()


def _label(value: Any) -> str:
    return "".join(char for char in value[:64] if char.isprintable()) if isinstance(value, str) else ""


class AdeCapability(Capability):
    id = "ade"
    version = "1"
    title = "Local ADE"
    actions = {
        **HARNESS_ACTIONS,
        "prompt": ActionSpec(HARNESS_ACTIONS["prompt"].description, {
            **HARNESS_ACTIONS["prompt"].schema,
            "properties": {**HARNESS_ACTIONS["prompt"].schema["properties"], "harness": {"type": "string", "minLength": 1}},
            "required": [*HARNESS_ACTIONS["prompt"].schema["required"], "harness"],
        }),
    }

    def __init__(self) -> None:
        self._drivers: dict[str, Driver] = {}
        self._unavailable: dict[str, str] = {}
        self._unavailable_reason = _UNAVAILABLE
        self._loaded = False
        self._context: CompanionContext | None = None
        self._group: asyncio.TaskGroup | None = None
        self._active: dict[tuple[str, str], Wake] = {}
        self._starting: set[tuple[str, str]] = set()
        self._previous: dict[str, dict[str, Session]] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def available(self) -> str | None:
        if not self._loaded:
            self._loaded = True
            manifests, self._unavailable = drivers()
            for name, driver in manifests.items():
                if reason := _probe(driver):
                    self._unavailable[name] = reason
                    if reason == driver.caller_error:
                        self._unavailable_reason = reason
                else:
                    self._drivers[name] = driver
        if self._drivers:
            return None
        return next((reason for key, reason in self._unavailable.items() if key.endswith(".json") or key == "config"),
                    self._unavailable_reason)

    async def _snapshot(self, driver: Driver) -> dict[str, Session]:
        bindings = {"caller": _caller(driver)}
        data = at(await _run(driver, driver.list, bindings), driver.sessions)
        if not isinstance(data, list):
            raise CapabilityError(_FAILED)
        sessions = {}
        for row in data:
            ident, state = at(row, driver.id), at(row, driver.state)
            if (not isinstance(ident, str) or not LOCAL_SESSION_ID.fullmatch(ident) or ident.startswith("-")
                    or ident == bindings["caller"] or not matches(row, driver.where, bindings)
                    or any(at(row, path) in (MISSING, None, "") for path in driver.present)):
                continue
            raw_state = state if isinstance(state, str) else str(state).lower() if type(state) in (bool, int) else ""
            state = driver.states.get(raw_state, "unknown")
            if state != "ended":
                sessions[ident] = Session(driver.name, ident, agent=driver.name,
                                          name=_label(at(row, driver.label)), dir=folder_name(at(row, driver.dir)),
                                          state=state)
        return sessions

    async def _list(self, driver: Driver, ctx: CompanionContext) -> dict[str, Session]:
        async with self._locks.setdefault(driver.name, asyncio.Lock()):
            sessions = await self._snapshot(driver)
            previous = self._previous.setdefault(driver.name, {})
            for ident in previous.keys() - sessions.keys():
                with suppress(CapabilityError):
                    await harness().report(ctx, self.id, replace(previous[ident], state="ended"))
                    del previous[ident]
            for session in sessions.values():
                with suppress(CapabilityError):
                    await harness().report(ctx, self.id, session)
                    previous[session.session] = session
            return sessions

    async def invoke(self, action: str, args: dict[str, Any], ctx: JobContext) -> dict[str, Any]:
        context, group = self._context, self._group
        if context is None or group is None:
            raise CapabilityError("The ADE companion is offline.")
        if action == "list":
            check_list_args(args)
            results = await asyncio.gather(*(self._list(driver, context) for driver in self._drivers.values()),
                                           return_exceptions=True)
            sessions, unavailable = [], dict(self._unavailable)
            for name, result in zip(self._drivers, results, strict=True):
                if isinstance(result, CapabilityError):
                    unavailable[name] = f"{name}: {result}"
                elif isinstance(result, BaseException):
                    raise result
                else:
                    sessions.extend(session.payload() for session in result.values())
            return {"sessions": sessions, **({"unavailable": unavailable} if unavailable else {})}
        if action != "prompt":
            raise CapabilityError("Choose an ADE action.")
        name = args.get("harness")
        if not isinstance(name, str):
            raise CapabilityError("Choose an available ADE driver.")
        if not (driver := self._drivers.get(name)):
            raise CapabilityError(self._unavailable.get(name, "Choose an available ADE driver."))
        ident, text, conversation, agent = prompt_args({key: value for key, value in args.items() if key != "harness"})
        if not LOCAL_SESSION_ID.fullmatch(ident) or ident.startswith("-") or agent != name:
            raise CapabilityError("Choose an ADE session.")
        caller = _caller(driver)
        if driver.caller_env and not caller:
            if driver.without_caller:
                send, reply = driver.without_caller
                assert driver.read is not None
                driver = replace(driver, send=send, read=replace(driver.read, reply=reply))
            else:
                raise CapabilityError(driver.caller_error or "Start the companion in its own ADE session.")
        monitor = harness()
        key, bindings = (name, ident), {"session": ident, "text": text, "caller": caller}
        keys = (f"{self.id}:{name}:{ident}",)
        held = self._active.get(key)
        if (key in self._starting or (held is None and len(self._active) + len(self._starting) >= _ACTIVE_LIMIT)
                or (held is not None and monotonic() - (held.expires - WAKE_TTL_S) < _IDLE_HOLD_S)):
            raise CapabilityError("An ADE wake is already pending.")
        self._starting.add(key)
        try:
            sessions = await self._snapshot(driver)
            current = sessions.get(ident)
            if current is None or current.state not in ("idle", "done"):
                raise CapabilityError(_BLOCKED)
            if driver.check:
                try:
                    await _run(driver, driver.check, bindings)
                except CapabilityError:
                    raise CapabilityError(_BLOCKED) from None
            monitor.expect(keys, ident, conversation, agent)
            wake = monitor.pending(keys)
            assert wake is not None
            if driver.send.reply:
                self._active[key] = wake
                group.create_task(self._complete(context, driver, key, keys, bindings, wake))
                return {"queued": True}
            try:
                sent = await _run(driver, driver.send, bindings)
            except (CapabilityError, asyncio.CancelledError):
                if monitor.pending(keys) is wake:
                    monitor.take(keys)
                raise
            self._active[key] = wake
            group.create_task(self._complete(context, driver, key, keys, bindings, wake, sent))
            return {"delivered": True}
        finally:
            self._starting.discard(key)

    async def _complete(
        self, ctx: CompanionContext, driver: Driver, key: tuple[str, str], keys: tuple[str, ...],
        bindings: dict[str, str], wake: Wake, sent: Any = MISSING,
    ) -> None:
        monitor = harness()
        try:
            if sent is MISSING:
                sent = await _run(driver, driver.send, bindings)
            if driver.send.receipt is not None:
                receipt = at(sent, driver.send.receipt)
                if not isinstance(receipt, str) or not LOCAL_SESSION_ID.fullmatch(receipt) or receipt.startswith("-"):
                    raise CapabilityError(_FAILED)
                bindings["receipt"] = receipt
            answer = driver.send.reply.select(sent, bindings) if driver.send.reply else MISSING
            if driver.read:
                assert driver.read.reply is not None
                delay = 1
                while monitor.pending(keys) is wake and (remaining := wake.expires - monotonic()) > 0:
                    with suppress(CapabilityError, TimeoutError):
                        async with asyncio.timeout(remaining):
                            if driver.wait:
                                await _run(driver, driver.wait, bindings)
                            data = await _run(driver, driver.read, bindings)
                            answer = driver.read.reply.select(data, bindings)
                    if isinstance(answer, str) and answer.strip():
                        break
                    await sleep(min(delay, max(0, wake.expires - monotonic())))
                    delay = min(delay * 2, _POLL_MAX_S)
            if monitor.pending(keys) is wake and isinstance(answer, str):
                await monitor.reply(ctx, self.id, keys, answer)
        except CapabilityError:
            pass
        finally:
            if self._active.get(key) is wake:
                del self._active[key]
        with suppress(CapabilityError):
            await self._list(driver, ctx)

    async def run(self, ctx: CompanionContext) -> None:
        self._context = ctx
        try:
            async with asyncio.TaskGroup() as group:
                self._group = group
                await asyncio.Future()
        finally:
            self._context = self._group = None
            self._previous.clear()
