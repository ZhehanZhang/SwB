from __future__ import annotations

import asyncio
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from ..harness import LOCAL_SESSION_ID, Session, Wake, harness
from ._harness import HARNESS_ACTIONS, check_list_args, prompt_args
from .base import Capability, CapabilityError, CompanionContext, JobContext

if TYPE_CHECKING:
    from ._muse_code import MuseCodeDriver

MUSE_AGENT = "muse-code"
MUSE_EXEC_KEY = "MUSE_CODE_API_KEY"
MUSE_EXEC_CLAIM = "muse_code.api_key"
_ADMISSION_SECONDS = 8
_MAX_ACTIVE = 8


class MuseCapability(Capability):
    id = "muse"
    version = "1"
    title = "Muse Code"
    actions = HARNESS_ACTIONS

    def __init__(self, driver: MuseCodeDriver | None = None) -> None:
        if driver is None:
            from ._muse_code import MuseCodeDriver

            driver = MuseCodeDriver()
        self._driver = driver
        self._context: CompanionContext | None = None
        self._group: asyncio.TaskGroup | None = None
        self._active: set[str] = set()
        self._previous: dict[str, Session] = {}
        self._discovery = asyncio.Lock()

    def available(self) -> str | None:
        return None if self._driver.available() else "Install the Muse Code command."

    async def _list(self, context: CompanionContext) -> dict[str, Session]:
        async with self._discovery:
            sessions = await self._driver.sessions()
            for ident in self._previous.keys() - sessions.keys():
                await harness().report(context, self.id, replace(self._previous[ident], state="ended"))
            for session in sessions.values():
                await harness().report(context, self.id, session)
            self._previous = sessions
            return sessions

    async def invoke(self, action: str, args: dict[str, Any], ctx: JobContext) -> dict[str, Any]:
        context, group = self._context, self._group
        if context is None or group is None:
            raise CapabilityError("The Muse Code companion is offline.")
        if action == "list":
            check_list_args(args)
            return {"sessions": [session.payload() for session in (await self._list(context)).values()]}
        if action != "prompt":
            raise CapabilityError("Choose a Muse Code action.")
        session, text, conversation, agent = prompt_args(args)
        if agent != MUSE_AGENT or not LOCAL_SESSION_ID.fullmatch(session) or session.startswith("-"):
            raise CapabilityError("Choose a Muse Code session.")
        if session in self._active or len(self._active) >= _MAX_ACTIVE:
            raise CapabilityError("A Muse Code turn is already pending.")
        self._active.add(session)
        keys = (f"{self.id}:{session}",)
        monitor = harness()
        admitted: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        dispatch = None
        try:
            async with asyncio.timeout(_ADMISSION_SECONDS):
                target = (await self._driver.sessions()).get(session)
                if target is None or target.state == "blocked":
                    raise CapabilityError("Choose a ready Muse Code session.")
                monitor.expect(keys, session, conversation, agent)
                wake = monitor.pending(keys)
                assert wake is not None
                dispatch = group.create_task(self._complete(ctx, context, session, text, keys, wake, admitted))
                await asyncio.shield(admitted)
        except BaseException as exc:
            if dispatch is None:
                self._active.discard(session)
            elif not admitted.done():
                admitted.cancel()
                dispatch.cancel()
            if isinstance(exc, TimeoutError):
                raise CapabilityError("Muse Code did not confirm the turn.") from None
            raise
        return {"queued": True}

    async def _complete(
        self, job: JobContext, context: CompanionContext, session: str, text: str, keys: tuple[str, ...],
        wake: Wake, admitted: asyncio.Future[None],
    ) -> None:
        monitor = harness()

        async def api_key() -> str:
            result = await job.claim(MUSE_EXEC_CLAIM, {})
            value = result.get("api_key")
            return value if isinstance(value, str) else ""

        def accepted() -> None:
            if not admitted.done():
                admitted.set_result(None)

        try:
            answer = await self._driver.send(session, text, api_key=api_key, accepted=accepted)
            accepted()
            if answer and monitor.pending(keys) is wake:
                await monitor.reply(context, self.id, keys, answer)
            context.health("muse_turn", False)
        except CapabilityError as exc:
            if not admitted.done():
                admitted.set_exception(exc)
            else:
                context.health("muse_turn", True)
        finally:
            if monitor.pending(keys) is wake and not monitor.replying(wake):
                monitor.take(keys)
            self._active.discard(session)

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
