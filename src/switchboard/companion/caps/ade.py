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
from ._ade_api import API_NAMES, ApiUnavailable, AdeAPI
from ._ade_manifest import MISSING, Command, Driver, at, drivers, expand, invalid_constant, matches
from ._harness import HARNESS_ACTIONS, check_list_args, folder_name, prompt_args
from ._maestro import MaestroDriver
from ._orca import OrcaDriver
from ._vibe_kanban import VibeKanbanDriver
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
    data = await _run_cli(argv, _env(driver), command.timeout, output_max,
                          stdin=bindings["text"] if command.stdin else None, output_format=command.output)
    if not matches(data, command.expect, bindings):
        raise CapabilityError(_FAILED)
    return data


async def _run_cli(argv: tuple[str, ...], env: dict[str, str], timeout: int, output_max: int,
                   *, stdin: str | None = None, output_format: str = "json") -> Any:
    process = None
    try:
        async with asyncio.timeout(timeout):
            process = await asyncio.create_subprocess_exec(
                *argv, env=env, stderr=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL, limit=REPLY_MAX,
            )

            async def feed() -> None:
                if process.stdin is not None and stdin is not None:
                    with suppress(BrokenPipeError, ConnectionResetError):
                        process.stdin.write(stdin.encode())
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
            if output_format == "none":
                return {}
            if output_format == "lines":
                data = []
                for line in raw.splitlines():
                    with suppress(ValueError, RecursionError):
                        data.append(json.loads(line, parse_constant=invalid_constant))
            else:
                data = json.loads(raw, parse_constant=invalid_constant)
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


async def _native_settings(ctx: JobContext | None) -> dict[str, Any]:
    return await ctx.claim("ade-settings", {}) if ctx is not None else {}


def _native(name: str, settings: dict[str, Any]) -> AdeAPI | None:
    if not isinstance(values := settings.get(name), dict):
        return None
    credential = values.get("credential")
    if name == "cmux":
        from ._cmux_api import CmuxAPI

        return CmuxAPI()
    if name == "paseo":
        from ._paseo_api import PaseoAPI

        return PaseoAPI(credential)
    if name == "agent-of-empires":
        from ._aoe_api import AoeAPI

        return AoeAPI(credential)
    return None


def _native_executable(name: str) -> str | None:
    path = shutil.which(name, path=os.environ.get("PATH", os.defpath))
    return path if path and os.path.isabs(path) and not path.lower().endswith((".cmd", ".bat")) else None


async def _native_cli(program: str, *args: str, timeout: int = 3, environment: tuple[str, ...] = ()) -> Any:
    if not (path := _native_executable(program)):
        raise CapabilityError(_FAILED)
    env = {name: os.environ[name] for name in (*_ENV, *environment) if name in os.environ}
    return await _run_cli((path, *args), env, timeout, _READ_OUTPUT_MAX)


class AdeCapability(Capability):
    id = "ade"
    version = "1"
    title = "Local ADE"
    actions = {
        **HARNESS_ACTIONS,
        "create": ActionSpec("Start a local agent session.", {
            "type": "object", "additionalProperties": False,
            "properties": {name: {"type": "string"} for name in ("harness", "cwd", "provider")},
            "required": ["harness", "cwd", "provider"],
        }),
        "prompt": ActionSpec(HARNESS_ACTIONS["prompt"].description, {
            **HARNESS_ACTIONS["prompt"].schema,
            "properties": {**HARNESS_ACTIONS["prompt"].schema["properties"], "harness": {"type": "string", "minLength": 1}},
            "required": [*HARNESS_ACTIONS["prompt"].schema["required"], "harness"],
        }),
    }

    def __init__(self) -> None:
        self._drivers: dict[str, Driver] = {}
        self._unavailable: dict[str, str] = {}
        self._loaded = False
        self._waiting: dict[str, Driver] = {}
        self._context: CompanionContext | None = None
        self._group: asyncio.TaskGroup | None = None
        self._active: dict[tuple[str, str], Wake] = {}
        self._starting: set[tuple[str, str]] = set()
        self._previous: dict[str, dict[str, Session]] = {}
        self._bound: dict[tuple[str, str], dict[str, str]] = {}
        self._own: dict[tuple[str, str], str] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._native = {
            "orca": OrcaDriver(_native_cli, _native_executable),
            "maestro": MaestroDriver(_native_cli, _native_executable),
            "vibe-kanban": VibeKanbanDriver(),
        }

    def available(self) -> str | None:
        if not self._loaded:
            self._loaded = True
            manifests, self._unavailable = drivers()
            for name, driver in manifests.items():
                if reason := _probe(driver):
                    self._unavailable[name] = reason
                    self._waiting[name] = driver
                else:
                    self._drivers[name] = driver
        if self._drivers or any(driver.available() for name, driver in self._native.items() if name != "orca"):
            return None
        if (orca := self._waiting.get("orca")) and self._native["orca"].available() and not _probe(replace(orca, caller_error="")):
            return None
        return next((reason for key, reason in self._unavailable.items() if key.endswith(".json") or key == "config"),
                    None)

    async def _caller_session(self, driver: Driver, caller: str) -> str:
        if driver.caller_session is None or not caller:
            return ""
        if (own := self._own.get((driver.name, caller))) is None:
            command, path = driver.caller_session
            own = at(await _run(driver, command, {"caller": caller}), path)
            if not isinstance(own, str) or not LOCAL_SESSION_ID.fullmatch(own) or own.startswith("-"):
                raise CapabilityError(_FAILED)
            self._own[driver.name, caller] = own
        return own

    async def _snapshot(self, driver: Driver) -> dict[str, Session]:
        bindings = {"caller": _caller(driver)}
        own = await self._caller_session(driver, bindings["caller"])
        data = at(await _run(driver, driver.list, bindings), driver.sessions)
        if not isinstance(data, list):
            raise CapabilityError(_FAILED)
        sessions = {}
        for row in data:
            ident, state = at(row, driver.id), at(row, driver.state)
            if (not isinstance(ident, str) or not LOCAL_SESSION_ID.fullmatch(ident) or ident.startswith("-")
                    or ident in (bindings["caller"], own) or not matches(row, driver.where, bindings)
                    or any(at(row, path) in (MISSING, None, "") for path in driver.present)):
                continue
            bound = {key: at(row, path) for key, path in driver.bind}
            if not all(isinstance(value, str) and LOCAL_SESSION_ID.fullmatch(value) and not value.startswith("-")
                       for value in bound.values()):
                continue
            raw_state = state if isinstance(state, str) else str(state).lower() if type(state) in (bool, int) else ""
            state = driver.states.get(raw_state, "unknown")
            if state != "ended":
                self._bound[driver.name, ident] = bound
                sessions[ident] = Session(driver.name, ident, agent=driver.name,
                                          name=_label(at(row, driver.label)), dir=folder_name(at(row, driver.dir)),
                                          state=state)
        return sessions

    async def _list(self, name: str, ctx: CompanionContext) -> dict[str, Session]:
        async with self._locks.setdefault(name, asyncio.Lock()):
            native, legacy = self._native.get(name), self._drivers.get(name)
            listing = []
            if native and native.available():
                listing.append(native.sessions())
            if legacy:
                listing.append(self._snapshot(legacy))
            results = await asyncio.gather(*listing, return_exceptions=True)
            sessions: dict[str, Session] = {}
            healthy = False
            failure = _FAILED
            for result in results:
                if isinstance(result, CapabilityError):
                    failure = str(result)
                    continue
                if isinstance(result, BaseException):
                    raise result
                healthy = True
                for key, value in result.items():
                    sessions.setdefault(key, value)
            if not healthy:
                raise CapabilityError(self._unavailable.get(name, failure))
            await self._report(name, ctx, sessions)
            return sessions

    async def _report(self, name: str, ctx: CompanionContext, sessions: dict[str, Session]) -> None:
        previous = self._previous.setdefault(name, {})
        for ident in previous.keys() - sessions.keys():
            with suppress(CapabilityError):
                await harness().report(ctx, self.id, replace(previous[ident], state="ended"))
                del previous[ident]
        for session in sessions.values():
            with suppress(CapabilityError):
                await harness().report(ctx, self.id, session)
                previous[session.session] = session

    async def _list_provider(self, name: str, settings: dict[str, Any], ctx: CompanionContext) -> dict[str, Session]:
        if native := _native(name, settings):
            async with self._locks.setdefault(name, asyncio.Lock()):
                try:
                    async with asyncio.timeout(3.5):
                        sessions = await native.list_sessions()
                except ApiUnavailable:
                    if name not in self._drivers:
                        raise
                except TimeoutError:
                    raise CapabilityError(f"{name}: API discovery timed out.") from None
                except CapabilityError:
                    await self._report(name, ctx, {})
                    raise
                else:
                    await self._report(name, ctx, sessions)
                    return sessions
        return await self._list(name, ctx)

    async def invoke(self, action: str, args: dict[str, Any], ctx: JobContext) -> dict[str, Any]:
        context, group = self._context, self._group
        if context is None or group is None:
            raise CapabilityError("The ADE companion is offline.")
        if action == "list":
            check_list_args(args)
            settings = await _native_settings(ctx)
            waiting = list(self._waiting.items())
            probes = await asyncio.gather(*(asyncio.to_thread(_probe, driver) for _, driver in waiting))
            for (name, driver), reason in zip(waiting, probes, strict=True):
                if not reason and name in self._waiting:
                    del self._waiting[name], self._unavailable[name]
                    self._drivers[name] = driver
            ready = {name for name, driver in self._native.items() if driver.available()}
            names = sorted(self._drivers.keys() | (settings.keys() & API_NAMES) | ready)
            results = await asyncio.gather(*(self._list_provider(name, settings, context) for name in names),
                                           return_exceptions=True)
            sessions, unavailable = [], dict(self._unavailable)
            for name, result in zip(names, results, strict=True):
                if isinstance(result, CapabilityError):
                    unavailable.setdefault(name, f"{name}: {result}")
                elif isinstance(result, BaseException):
                    raise result
                else:
                    unavailable.pop(name, None)
                    sessions.extend(session.payload() for session in result.values())
            return {"sessions": sessions, **({"unavailable": unavailable} if unavailable else {})}
        if action == "create":
            if (args.keys() != {"harness", "cwd", "provider"} or not all(isinstance(v, str) for v in args.values())
                    or not (native := _native(args["harness"], await _native_settings(ctx)))):
                raise CapabilityError("Choose an approved app, an absolute folder path, and an agent provider.")
            session = await native.create(cwd=args["cwd"], provider=args["provider"])
            await harness().report(context, self.id, session)
            return session.payload()
        if action != "prompt":
            raise CapabilityError("Choose an ADE action.")
        name = args.get("harness")
        if not isinstance(name, str):
            raise CapabilityError("Choose an available ADE driver.")
        ident, text, conversation, agent = prompt_args({key: value for key, value in args.items() if key != "harness"})
        if not LOCAL_SESSION_ID.fullmatch(ident) or ident.startswith("-") or agent != name:
            raise CapabilityError("Choose an ADE session.")
        if name in API_NAMES and (native := _native(name, await _native_settings(ctx))):
            try:
                return await self._native_prompt(context, group, native, name, ident, text, conversation)
            except ApiUnavailable:
                if name not in self._drivers:
                    raise
        if (native := self._native.get(name)) and native.available() and (
            name not in self._drivers or name == "orca" and ident.startswith(("start-", "chat-"))
            or name == "maestro" and ident.startswith("provider-")
        ):
            return await self._prompt_native(name, ident, text, conversation, context, group)
        if not (driver := self._drivers.get(name)):
            raise CapabilityError(self._unavailable.get(name, "Choose an available ADE driver."))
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
            if current is None or (current.state not in ("idle", "done") and not (
                name == "maestro" and current.state == "working"
            )):
                raise CapabilityError(_BLOCKED)
            bindings.update(self._bound.get(key, {}))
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

    async def _native_prompt(
        self, ctx: CompanionContext, group: asyncio.TaskGroup, native: AdeAPI,
        name: str, ident: str, text: str, conversation: str,
    ) -> dict[str, Any]:
        key = (name, ident)
        if key in self._active or key in self._starting or len(self._active) + len(self._starting) >= _ACTIVE_LIMIT:
            raise CapabilityError("An ADE wake is already pending.")
        self._starting.add(key)
        delivery = asyncio.get_running_loop().create_future()
        keys = (f"{self.id}:{name}:{ident}",)
        monitor = harness()
        wake = None

        def accepted() -> None:
            nonlocal wake
            if not delivery.done():
                monitor.expect(keys, ident, conversation, name)
                wake = monitor.pending(keys)
                delivery.set_result(None)

        async def run() -> None:
            try:
                async with asyncio.timeout(WAKE_TTL_S):
                    answer = await native.prompt(ident, text, accepted)
                    if wake is not None and monitor.pending(keys) is wake:
                        await monitor.reply(ctx, self.id, keys, answer)
                    elif not delivery.done():
                        delivery.set_exception(CapabilityError(_FAILED))
            except (CapabilityError, TimeoutError) as exc:
                if not delivery.done():
                    delivery.set_exception(exc if isinstance(exc, CapabilityError) else CapabilityError(_FAILED))
                elif wake is not None and monitor.pending(keys) is wake and not monitor.replying(wake):
                    monitor.take(keys)
            finally:
                self._starting.discard(key)

        task = group.create_task(run())
        try:
            async with asyncio.timeout(8):
                await delivery
        except TimeoutError:
            task.cancel()
            raise CapabilityError("The ADE API did not confirm delivery in time.") from None
        except asyncio.CancelledError:
            task.cancel()
            raise
        return {"delivered": True}

    async def _prompt_native(
        self, name: str, ident: str, text: str, conversation: str, ctx: CompanionContext, group: asyncio.TaskGroup,
    ) -> dict[str, Any]:
        key = name, ident
        monitor = harness()
        keys = (f"{self.id}:{name}:{ident}",)
        if (key in self._starting or key in self._active
                or len(self._active) + len(self._starting) >= _ACTIVE_LIMIT):
            raise CapabilityError("An ADE wake is already pending.")
        native = self._native[name]
        self._starting.add(key)
        try:
            current = (await native.sessions()).get(ident)
            if current is None or current.state == "blocked":
                raise CapabilityError(_BLOCKED)
            monitor.expect(keys, ident, conversation, name)
            wake = monitor.pending(keys)
            assert wake is not None
            if name == "maestro":
                self._active[key] = wake
                group.create_task(self._complete_native(name, ident, text, keys, wake, ctx))
                return {"queued": True}
            try:
                await native.send(ident, text)
            except (CapabilityError, asyncio.CancelledError):
                if monitor.pending(keys) is wake:
                    monitor.take(keys)
                raise
            return {"delivered": True}
        finally:
            self._starting.discard(key)

    async def _complete_native(self, name: str, ident: str, text: str, keys: tuple[str, ...],
                               wake: Wake, ctx: CompanionContext) -> None:
        try:
            answer = await self._native[name].send(ident, text)
            if answer and harness().pending(keys) is wake:
                await harness().reply(ctx, self.id, keys, answer)
            ctx.health("ade_reply", False)
        except CapabilityError:
            ctx.health("ade_reply", True)
        finally:
            self._active.pop((name, ident), None)
        with suppress(CapabilityError):
            await self._list(name, ctx)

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
            await self._list(driver.name, ctx)

    async def run(self, ctx: CompanionContext) -> None:
        self._context = ctx
        try:
            async with asyncio.TaskGroup() as group:
                self._group = group
                ctx.health("capability_loop", False)
                await asyncio.Future()
        finally:
            self._context = self._group = None
            self._previous.clear()
