from __future__ import annotations

import asyncio
import json
import os
import socket
import stat
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any

from ..harness import Session, harness
from ..hook import LINE_LIMIT, SOCKET_TIMEOUT, event_payload, event_state, socket_path, supported, wake_subscription
from ..memory import MEMORY_FRAME_LIMIT, MEMORY_SYNC_EVENT, MEMORY_SYNC_SOURCE, sync_item
from ._harness import HARNESS_ACTIONS, prompt_args
from .base import ActionSpec, Capability, CapabilityError, CompanionContext, JobContext

_PENDING_LIMIT = 64
_SUBSCRIPTION_LIMIT = 32


@contextmanager
def _listener(path: Path) -> Iterator[socket.socket]:
    import fcntl

    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = os.open(path.parent, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    try:
        if os.fstat(directory).st_uid != os.getuid():
            raise PermissionError("Choose a private companion settings directory.")
        fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
        os.fchmod(directory, 0o700)
        try:
            previous = path.lstat()
        except FileNotFoundError:
            pass
        else:
            if not stat.S_ISSOCK(previous.st_mode) or previous.st_uid != os.getuid():
                raise PermissionError("Choose a private companion socket.")
            path.unlink()

        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
            listener.bind(str(path))
            try:
                path.chmod(0o600)
                yield listener
            finally:
                path.unlink(missing_ok=True)
    finally:
        os.close(directory)


class HooksCapability(Capability):
    id = "hooks"
    version = "1"
    title = "Local agent hooks"
    prompt_schema = HARNESS_ACTIONS["prompt"].schema
    actions = {"prompt": ActionSpec("Send a message to a subscribed hook session.", {
        **prompt_schema,
        "properties": {**prompt_schema["properties"], "harness": {"type": "string", "minLength": 1}},
        "required": [*prompt_schema["required"], "harness"],
    })}

    def __init__(self, *, memory_sync: bool = True):
        self.memory_sync = memory_sync
        self._streams: dict[tuple[str, str], asyncio.StreamWriter] = {}

    def available(self) -> str | None:
        return None if supported() else "Local agent hooks require Linux or macOS."

    async def invoke(self, action: str, args: dict[str, Any], ctx: JobContext) -> dict[str, Any]:
        if action != "prompt":
            raise CapabilityError("Choose the hook prompt action.")
        session, text, conversation, agent = prompt_args({k: v for k, v in args.items() if k != "harness"})
        target = wake_subscription(args.get("harness"), session)
        if target is None:
            raise CapabilityError("Choose a hook session.")
        writer = self._streams.get(target)
        if writer is None or writer.is_closing():
            raise CapabilityError("No wake stream is open for this hook session.")
        hook_agent = target[0]
        shared = harness()
        if (report := shared.reported.get(f"hooks:{hook_agent}:{session}")) and report[1]["state"] == "blocked":
            raise CapabilityError("Agent is waiting on a prompt.")
        keys = (f"hooks:{hook_agent}:{session}",)
        if shared.pending(keys):
            raise CapabilityError("The hook session has a pending wake.")
        shared.expect(keys, session, conversation, agent)
        wake = shared.pending(keys)
        try:
            writer.write(json.dumps({"text": text, "conversation": conversation}, ensure_ascii=False).encode("utf-8") + b"\n")
            await asyncio.wait_for(writer.drain(), SOCKET_TIMEOUT)
        except (OSError, TimeoutError, UnicodeError) as exc:
            if shared.pending(keys) is wake:
                shared.take(keys)
            writer.close()
            raise CapabilityError("The hook wake stream closed.") from exc
        return {}

    async def run(self, ctx: CompanionContext) -> None:
        if not supported():
            return
        events: asyncio.Queue[tuple[float, dict[str, Any]]] = asyncio.Queue(maxsize=_PENDING_LIMIT)
        readers: dict[asyncio.Task[None], asyncio.StreamWriter] = {}

        async def receive(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            subscription = None
            try:
                line = await asyncio.wait_for(reader.readuntil(b"\n"), timeout=SOCKET_TIMEOUT)
                received_at = time.monotonic()
                if len(line) <= MEMORY_FRAME_LIMIT:
                    value = json.loads(line.decode("utf-8"))
                    if isinstance(value, dict) and value.keys() == {"harness", "wakes"}:
                        target = wake_subscription(value["harness"], value["wakes"])
                        if target is not None and target not in self._streams and len(self._streams) < _SUBSCRIPTION_LIMIT:
                            subscription = target
                            self._streams[target] = writer
                            await reader.read(1)
                        return
                    if isinstance(value, dict) and (payload := event_payload(value.get("harness"), value)):
                        if ("memory" in payload and self.memory_sync) or ("memory" not in payload and len(line) <= LINE_LIMIT):
                            events.put_nowait((received_at, payload))
            except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.QueueFull,
                    OSError, ValueError, RecursionError):
                pass
            finally:
                if subscription is not None:
                    del self._streams[subscription]
                writer.close()

        def accept(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            if len(readers) - len(self._streams) >= _PENDING_LIMIT:
                writer.close()
                return
            task = asyncio.create_task(receive(reader, writer))
            readers[task] = writer
            task.add_done_callback(readers.pop)

        with _listener(socket_path()) as listener:
            server = await asyncio.start_unix_server(accept, sock=listener, limit=MEMORY_FRAME_LIMIT)
            try:
                while True:
                    received_at, payload = await events.get()
                    if memory := payload.get("memory"):
                        with suppress(CapabilityError):
                            await ctx.emit(MEMORY_SYNC_EVENT, {
                                "source": MEMORY_SYNC_SOURCE, "items": [sync_item(memory["path"], memory["content"])],
                                "dir": payload.get("dir", ""),
                            })
                        continue
                    agent, session, event = (payload[key] for key in ("harness", "session_id", "hook_event_name"))
                    state = event_state(agent, event, payload.get("notification_type", "")) or "unknown"
                    detail = f"ade: {ade}" if (ade := payload.get("ade")) else ""
                    if event == "StopFailure":
                        detail = f"{detail}, API error" if detail else "API error"
                    with suppress(CapabilityError):
                        await harness().report(ctx, self.id, Session(
                            agent, session, agent=agent, name=payload.get("name", ""), dir=payload.get("dir", ""), state=state,
                            detail=detail,
                        ))
                    shared = harness()
                    stream_keys = (f"hooks:{agent}:{session}",)
                    text = payload.get("text")
                    if wake := shared.pending(stream_keys, received_at=received_at):
                        conversation = payload.get("conversation")
                        if text and (conversation is None or conversation == wake.conversation):
                            with suppress(CapabilityError):
                                await shared.reply(ctx, self.id, stream_keys, text, received_at=received_at)
                            continue
                        if conversation == wake.conversation and not shared.replying(wake):
                            shared.take(stream_keys, received_at=received_at)
                    if text and "conversation" not in payload:
                        keys = [f"{agent}:{session}"]
                        if pane := payload.get("pane_id"):
                            keys.append(f"herdr:{pane}")
                        with suppress(CapabilityError):
                            await shared.reply(ctx, self.id, keys, text, received_at=received_at, expected_agent=agent)
            finally:
                server.close()
                for task, writer in readers.items():
                    writer.close()
                    task.cancel()
                await asyncio.gather(*readers, return_exceptions=True)
                await server.wait_closed()
