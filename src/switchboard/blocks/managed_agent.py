from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from . import Action, Block, BlockError, BlockRefused, Call, Manifest, TargetKind
from .. import USER_AGENT
from ..refusals import SCOPE_REQUIRED, TARGET_REQUIRED
from ..subject import wake_text
from ..trust import acts_for_owner
from ..visibility import Who

log = logging.getLogger(__name__)

SESSION = "session:cloud"
MEMORY_NEXT = (
    "When SwB memory tools are available, read project memory with memory_search before you start. "
    "Save durable facts, decisions, and outcomes with memory_write during and after the task. "
    "When you read or save in your own memory, also read or save the same information in SwB project memory."
)


class ManagedAgentBlock(Block):
    wakes_agents = True
    cache_targets = False
    key_name: str
    key_label: str
    key_url: str

    def __init__(self, core: Any, config: dict[str, Any]):
        super().__init__(core, config)
        self.http = httpx.AsyncClient(timeout=30, headers={"User-Agent": USER_AGENT})
        self._tasks: dict[str, asyncio.Task[None]] = {}

    @property
    def online(self) -> bool:
        return bool(self.core.secret(self.key_name))

    def problems(self) -> list[str]:
        return [] if self.online else [f"Connect the {self.key_label}."]

    @property
    def setup_call(self) -> str:
        return f'connect(what="{self.manifest.id}")'

    def next_step(self) -> str | None:
        return None if self.online else f"Call {self.setup_call} to save your {self.key_label}."

    async def connect_steps(self, kind: str, principal: Any, project: str | None,
                            choose: dict[str, Any] | None) -> dict[str, Any]:
        if self.online:
            return {"done": [f"{self.key_label} saved. Send to {self.name}:{SESSION}."], "next": []}
        return {"done": [], "next": [self.token_step(
            principal, self.key_name, f"Save your {self.key_label} through this private link.",
            label=self.key_label,
        ) | {"get_key": self.key_url}]}

    def actions(self) -> list[Action]:
        return [
            Action("send", f"Send to {self.title}", "Start a cloud session.", self.send, capped=True, previewable=True),
            Action("reply", f"Reply to {self.title}", "Continue this cloud session.", self.reply, capped=True),
            Action("status", "Cloud session status", "Read this cloud conversation status.", self.status_action, read_only=True),
            Action("result", "Cloud session result", "Read this cloud conversation result.", self.result, read_only=True),
        ]

    def verb_args(self, verb: str, ref: str, extra: dict[str, Any]) -> dict[str, Any]:
        return {"ref": ref, **({"text": extra.get("text", "")} if verb == "reply" else {})}

    def _allowed(self, principal: Any) -> bool:
        who = principal.visibility_who or Who(owner=acts_for_owner(principal.trust))
        return self.core.visibility.allows(who, f"target:{self.name}:{SESSION}")

    def filter_targets(self, principal: Any, targets: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return targets if self._allowed(principal) else []

    async def targets(self) -> list[dict[str, Any]]:
        if not self.online:
            return []
        return [{"kind": "session", "id": "cloud", "name": self.title, "slugs": [self.name],
                 "persona": {"id": self.manifest.id}}]

    async def validate_route_target(self, target: dict[str, Any], defaults: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        if target != {"session": "cloud"} or defaults:
            raise BlockError(f"Use {self.name}:{SESSION} as the target.")
        return target, {}

    def _token(self, call: Call, text: str) -> str:
        if not self._allowed(call.principal):
            raise BlockRefused(TARGET_REQUIRED, f"Access to {self.title} is restricted.")
        token = self.core.secret(self.key_name)
        if not token:
            raise BlockError(f"Save your {self.key_label} through {self.setup_call}.")
        if not text.strip():
            raise BlockError("Text is empty.")
        if token in text:
            raise BlockError("Remove the credential from the message.")
        return token

    async def send(self, call: Call, *, task: str, target: str = "", title: str | None = None,
                   project: str | None = None, files: list[Any] | None = None, repos: list[str] | None = None,
                   **_: Any) -> dict[str, Any]:
        if target != SESSION:
            raise BlockError(f"Choose the {self.name}:{SESSION} target.")
        if files or repos:
            raise BlockError(f"{self.title} sends take text. Include links in the message.")
        key = self._token(call, task)
        address = f"{self.name}:{SESSION}"
        call.note(target=address)
        if call.dry_run:
            return {"to": address, "title": title}
        if "from" not in call.handle_meta:
            task, call.handle_meta = self.core.prepare_delivery(call.principal, task, meta=call.handle_meta)
        ref = self.core.inbox.open_handle(owner=call.principal.source, destination=self.name, ref=address,
                                          project=project, title=title, meta=call.handle_meta,
                                          handle=call.handle, status="working", target=address)
        return self._queue(call, ref, task, key, {}, project)

    def _handle(self, ref: str) -> dict[str, Any]:
        h = self.core.inbox.handle(ref)
        if h is None or h["destination"] != self.name:
            raise BlockError("Choose a cloud conversation handle.")
        return h

    async def reply(self, call: Call, *, ref: str, text: str) -> dict[str, Any]:
        h = self._handle(ref)
        if h["project"] and not call.principal.allows_routing_scope(f"project:{h['project']}"):
            raise BlockRefused(SCOPE_REQUIRED, "This caller cannot send to that SwB scope.")
        if h["status"] == "working":
            raise BlockError(f"Wait for the current {self.title} turn to finish.")
        key = self._token(call, text)
        brief, envelope = self.core.prepare_delivery(call.principal, text, record=h)
        self.core.inbox.remember_delivery(ref, envelope)
        return self._queue(call, ref, brief, key, h["state"].get("provider", {}), h["project"])

    def _queue(self, call: Call, ref: str, text: str, key: str, state: dict[str, str], project: str | None) -> dict[str, Any]:
        framing = (f"Write your final answer here. SwB delivers it as a reply in conversation {ref}. "
                   + (f"The SwB project is {project}. " if project else "") + MEMORY_NEXT)
        payload = wake_text("", text, None, framing)
        self.core.provenance.delivered(self.manifest.id, (self.core.inbox.handle(ref)["meta"],))
        self.core.inbox.update_handle(ref, status="working", state={"provider": state}, open=True)
        task = asyncio.create_task(self._run(ref, payload, key, state))
        self._tasks[ref] = task
        task.add_done_callback(lambda done: self._tasks.pop(ref, None) if self._tasks.get(ref) is done else None)
        call.note(ref=ref)
        return {"handle": ref, "conversation": ref, "status": "working", "to": f"{self.name}:{SESSION}"}

    def driver(self, key: str) -> Any:
        raise NotImplementedError

    async def _run(self, ref: str, payload: str, key: str, state: dict[str, str]) -> None:
        tag = self.core.credential_tag(self.key_name, key)

        async def save(provider: dict[str, str]) -> None:
            nonlocal state
            state = dict(provider)
            self.core.inbox.update_handle(ref, state={"provider": state})

        try:
            text = await self.driver(key).turn(payload, dict(state), save)
        except BlockError as exc:
            if getattr(exc, "status_code", None) in (401, 403):
                self.core.credential_rejected(self, self.key_name, tag, label=self.key_label)
            await self._record(ref, state, "error", str(exc).replace(key, "[credential]"))
        except Exception as exc:
            log.warning("%s cloud turn failed: %s", self.name, type(exc).__name__)
            await self._record(ref, state, "error", f"{self.title} could not complete the turn.")
        else:
            self.core.credential_accepted(self, self.key_name, tag)
            await self._record(ref, state, "final", text.replace(key, "[credential]"))

    async def _record(self, ref: str, state: dict[str, str], kind: str, text: str) -> None:
        if self.core.inbox.handle(ref) is None:
            return
        data = {"text": text, "from": {"kind": "agent", "agent": self.name, "label": self.title}}
        status = "answered" if kind == "final" else "failed"
        self.core.inbox.update_handle(ref, status=status, state={"provider": state, kind: data}, open=False)
        await self.core.deliver(ref, kind, data)

    async def status_action(self, call: Call, *, ref: str) -> dict[str, Any]:
        return {"conversation": ref, "status": self._handle(ref)["status"]}

    async def result(self, call: Call, *, ref: str) -> dict[str, Any]:
        h = self._handle(ref)
        return {"conversation": ref, "status": h["status"], "final": h["state"].get("final"), "error": h["state"].get("error")}

    async def start(self) -> None:
        for row in self.core.store.q("SELECT handle FROM handles WHERE destination = ? AND status = 'working'", (self.name,)):
            ref = row["handle"]
            if h := self.core.inbox.handle(ref):
                await self._record(ref, h["state"].get("provider", {}), "error",
                                   f"SwB restarted before receiving the {self.title} reply.")

    async def aclose(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await self.http.aclose()


def managed_manifest(name: str, title: str, secret: str, host: str) -> Manifest:
    return Manifest(
        id=name, title=title, kind="sink", level_out="L1",
        verbs={verb: verb for verb in ("send", "reply", "status", "result")},
        targets=(TargetKind("session", slug_from="name", persona=True),),
        secrets=(secret,), network=(host,),
        instructions=f"Send to {name}:{SESSION} to start a {title} session. Reply with its conversation handle to continue.",
    )


class AmpCloudBlock(ManagedAgentBlock):
    connect_kinds = ("amp-cloud",)
    key_name = "AMP_API_KEY"
    key_label = "Amp API key"
    key_url = "https://ampcode.com/settings"
    manifest = managed_manifest("amp-cloud", "Amp", key_name, "ampcode.com")

    @property
    def setup_call(self) -> str:
        return 'connect(what="amp", choose={"delivery":"cloud"})'

    def driver(self, key: str) -> Any:
        from .amp.api import AmpAPI

        return AmpAPI(self.http, key)


class AntigravityBlock(ManagedAgentBlock):
    connect_kinds = ("antigravity-cloud",)
    key_name = "GEMINI_API_KEY"
    key_label = "Gemini API key"
    key_url = "https://aistudio.google.com/api-keys"
    manifest = managed_manifest("antigravity-cloud", "Antigravity", key_name, "generativelanguage.googleapis.com")

    def driver(self, key: str) -> Any:
        from .antigravity.api import AntigravityAPI

        return AntigravityAPI(self.http, key)
