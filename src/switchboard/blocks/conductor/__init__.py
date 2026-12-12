from __future__ import annotations

import asyncio
import hashlib
import logging
from collections import Counter
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from .. import Action, Address, AgentSpec, Block, BlockError, BlockRefused, Call, Manifest, TargetKind
from ...auth import Principal
from ...block_env import CONDUCTOR_API_KEY
from ...companion.harness import reply_text
from ...core import CoreError
from ...refusals import TARGET_REQUIRED
from ...subject import display_subject
from ...targets import SLUG_RE, slugify
from ...provenance import frame_delivery
from ...trust import acts_for_owner
from ...visibility import Who
from .api import ConductorAPI, ConductorError, field, segment

if TYPE_CHECKING:
    from sqlite3 import Row

    from ...core import Switchboard

log = logging.getLogger(__name__)

AGENT = "conductor"
DEFAULT_MODELS = {"codex": "gpt-6.2-sol", "claude": "opus-5-5-1m", "cursor": "composer-2.5"}
CONFIG_EXAMPLE = {"agent": "codex", "model": DEFAULT_MODELS["codex"]}
FIRST_POLL = 120
MAX_INTERVAL = 1800
FOLLOW_LIMIT = 86400
DISCOVERY_TIMEOUT = 20
TRANSCRIPT_TIMEOUT = 20
SCHEMA = """
CREATE TABLE IF NOT EXISTS conductor_dispatches (
    conversation TEXT PRIMARY KEY REFERENCES handles(handle) ON DELETE CASCADE,
    block TEXT NOT NULL,
    session TEXT NOT NULL,
    started INTEGER NOT NULL,
    cursor TEXT NOT NULL,
    deadline REAL NOT NULL,
    next_at REAL,
    interval INTEGER NOT NULL,
    settled TEXT
)
"""


def _assistant_text(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, dict):
        content = content.get("message", content)
        if not isinstance(content, dict) or content.get("role", "assistant") != "assistant":
            return ""
        if isinstance(text := content.get("text"), str):
            return text.strip()
        content = content.get("content")
        if isinstance(content, str):
            return content.strip()
    if isinstance(content, list):
        return "\n".join(part["text"].strip() for part in content if isinstance(part, dict)
                         and part.get("type") in ("text", "output_text") and isinstance(part.get("text"), str)
                         and part["text"].strip())
    return ""


class ConductorBlock(Block):
    connect_kinds = ("conductor",)
    manifest = Manifest(
        id="conductor",
        title="Conductor Cloud",
        kind="sink",
        level_out="L1",
        verbs={"send": "send"},
        targets=(TargetKind("project", slug_from="name"), TargetKind("session")),
        agents=(AgentSpec(AGENT, "Conductor"),),
        secrets=(CONDUCTOR_API_KEY,),
        network=("api.conductor.build",),
        config_schema={"type": "object", "properties": {
            "agent": {"enum": list(DEFAULT_MODELS), "default": CONFIG_EXAMPLE["agent"]},
            "model": {"type": "string", "default": CONFIG_EXAMPLE["model"]},
        }},
    )

    def __init__(self, core: Switchboard, config: dict[str, Any]):
        super().__init__(core, config)
        self.agent = config.get("agent", CONFIG_EXAMPLE["agent"])
        if not isinstance(self.agent, str) or self.agent not in DEFAULT_MODELS:
            raise BlockError("Conductor agent must be codex, claude, or cursor.")
        self.model = config.get("model", DEFAULT_MODELS[self.agent])
        if not isinstance(self.model, str) or not self.model.strip():
            raise BlockError("Conductor model must be a model ID for the selected agent.")
        self.api = ConductorAPI(self._key, core.clock, config.get("transport", core.http_transport))
        self._changed = asyncio.Event()
        core.store.x(SCHEMA)
        core.store.x("CREATE INDEX IF NOT EXISTS conductor_due ON conductor_dispatches(block, next_at) WHERE next_at IS NOT NULL")
        core.store.x("CREATE INDEX IF NOT EXISTS conductor_sessions ON conductor_dispatches(block, session) WHERE started = 1")

    def _key(self) -> str | None:
        return self.core.secret(CONDUCTOR_API_KEY)

    @property
    def online(self) -> bool:
        return bool(self._key())

    def problems(self) -> list[str]:
        return [] if self.online else ["Conductor needs an API key."]

    async def connect_steps(self, kind: str, principal: Principal, project: str | None,
                            choose: dict[str, Any] | None) -> dict[str, Any] | None:
        if kind not in self.connect_kinds:
            return None
        if self.online:
            return {"done": ["Conductor API key is configured."], "next": []}
        step = self.token_step(principal, CONDUCTOR_API_KEY, "Save the Conductor API key in this private form.",
                               label="Conductor API key")
        return {"done": [], "next": [step]}

    def actions(self) -> list[Action]:
        return [Action("send", "Send to Conductor", "Send a prompt to a Conductor project or session.", self.send,
                       capped=True, previewable=True)]

    def target_address(self, kind: str, ident: str) -> str:
        return f"{self.name}:{ident}" if kind == "project" else super().target_address(kind, ident)

    def canonical_target(self, addr: Address) -> Address:
        return Address(self.name, "project", addr.id.lower()) if addr.kind in ("", "project") else addr

    def _allowed(self, principal: Principal, kind: str, ident: str) -> bool:
        who = principal.visibility_who or Who(owner=acts_for_owner(principal.trust))
        address = self.target_address(kind, ident)
        return self.core.visibility.allows(who, f"target:{address}")

    def filter_targets(self, principal: Principal, targets: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [row for row in targets if self._allowed(principal, row["kind"], row["id"])]

    async def _projects(self) -> dict[str, dict[str, Any]]:
        pending = [(slugify(field(row, "name")) or "project", field(row, "id"), row) async for row in self.api.rows("projects")]
        counts = Counter(slug for slug, _, _ in pending)
        result = {slug: row for slug, _, row in pending if counts[slug] == 1}
        for slug, ident, row in sorted(pending, key=lambda entry: (entry[0], entry[1])):
            if counts[slug] > 1:
                suffix = hashlib.sha256(ident.encode()).hexdigest()
                alias = next((f"{slug[:39 - length]}-{suffix[:length]}" for length in range(8, 33, 4)
                              if f"{slug[:39 - length]}-{suffix[:length]}" not in result), None)
                if alias is None:
                    raise ConductorError("Conductor projects could not be assigned unique targets.")
                result[alias] = row
        return result

    async def targets(self) -> list[dict[str, Any]]:
        if not self.online:
            return []
        sessions = {r["session"]: r["title"] for r in self.core.store.q(
            "SELECT d.session, h.title FROM conductor_dispatches d JOIN handles h ON h.handle = d.conversation "
            "WHERE d.block = ? AND d.started = 1", (self.name,),
        )}
        try:
            async with asyncio.timeout(DISCOVERY_TIMEOUT):
                projects = await self._projects()
                async for workspace in self.api.rows("workspaces"):
                    if workspace.get("state") in ("archived", "deleted"):
                        continue
                    path = f"workspaces/{segment(field(workspace, 'id'))}/sessions"
                    async for session in self.api.rows(path):
                        ident = field(session, "id")
                        if not session.get("archivedAt"):
                            sessions[ident] = session.get("name") or sessions.get(ident) or field(workspace, "name")
        except TimeoutError:
            raise ConductorError("Conductor target discovery timed out.") from None
        return [
            *({"kind": "project", "id": slug, "name": row["name"], "slugs": [f"conductor-{slug}"], "persona": {"id": AGENT}}
              for slug, row in projects.items()),
            *({"kind": "session", "id": ident, "name": name or "Conductor session", "persona": {"id": AGENT}}
              for ident, name in sessions.items()),
        ]

    async def send(self, call: Call, *, task: str, target: str = "", title: str | None = None, project: str | None = None,
                   repos: list[str] | None = None, files: list[dict[str, Any]] | None = None, **_: Any) -> dict[str, Any]:
        started = not target.startswith("session:")
        kind = "project" if started else "session"
        ident = target.removeprefix(f"{kind}:").strip()
        if not ident or (started and not SLUG_RE.fullmatch(ident)):
            raise BlockError(f"Choose a Conductor project or session from targets(block='{self.name}').")
        segment(ident)
        if not self._allowed(call.principal, kind, ident):
            raise BlockRefused(TARGET_REQUIRED, "Access to this Conductor target is restricted.")
        if not task.strip():
            raise BlockError("Text is empty.")
        if files:
            raise BlockError("Conductor sends take text. Include links in the brief instead of files.")
        key = self._key()
        if not key:
            raise BlockError("Connect a Conductor API key.")
        if any(key in value for value in (ident, task, title or "", *(repos or ()))):
            raise BlockError("Conductor credentials cannot be included in a send.")
        address = self.target_address(kind, ident)
        subject = display_subject(title, task, "SwB task")
        call.note(target=address, title=subject)
        if call.dry_run:
            return {"to": address, "title": subject, "agent": AGENT}
        if started:
            try:
                async with asyncio.timeout(DISCOVERY_TIMEOUT):
                    provider_project = (await self._projects()).get(ident)
            except TimeoutError:
                raise ConductorError("Conductor project discovery timed out.") from None
            if provider_project is None:
                raise BlockError("Conductor project not found. Refresh targets.")
            workspace = await self.api.request("POST", "workspaces", body={
                "projectId": field(provider_project, "id"), "name": slugify(subject) or "swb-task",
                "agent": self.agent, "model": self.model,
            })
            session = field(workspace, "sessionId")
        else:
            session = ident
            current = await self.api.request("GET", f"sessions/{segment(session)}")
            if current.get("archivedAt"):
                raise BlockError("This Conductor session is archived. Choose an open session.")
        path = f"sessions/{segment(session)}"
        mailbox = await self.core.agent_send(call.principal, to=AGENT, text=task, project=project, allow_self=True,
                                             handle=call.handle, title=title, _session_target=address,
                                             handle_meta={**call.handle_meta, "single_final_reply": True})
        conversation = mailbox["handle"]
        call.note(ref=conversation)
        envelope = self.core.inbox.handle(conversation)["meta"]
        _, brief = frame_delivery(task, envelope["from"])
        if repos:
            _, context = frame_delivery(f"Repos: {', '.join(repos)}", envelope["from"])
            brief = f"{brief}\n\n{context}"
        message = (f"{brief}\n\n---\nWhen SwB tools are available, answer through SwB with "
                   f'reply(conversation="{conversation}", text=<answer>, final=true). '
                   "Use that exact conversation. Otherwise, leave your final answer in this session.")
        message_id = str(uuid4())
        now = self.core.clock()
        follow = started or self.core.store.one(
            "SELECT 1 FROM conductor_dispatches WHERE block = ? AND session = ? AND started = 1", (self.name, session),
        ) is not None
        self.core.store.x("INSERT INTO conductor_dispatches(conversation, block, session, started, cursor, deadline, next_at, interval) "
                          "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                          (conversation, self.name, session, int(started), message_id, now + FOLLOW_LIMIT,
                           now + FIRST_POLL if follow else None, FIRST_POLL))
        if follow:
            self._changed.set()
        try:
            self.core.provenance.delivered(AGENT, (envelope,))
            receipt = await self.api.request("POST", f"{path}/messages", body={"message": message, "messageId": message_id})
            cursor = field(receipt, "messageId")
            state = field(receipt, "state")
        except ConductorError:
            self._stop(conversation, "failed")
            raise
        self.core.store.x("UPDATE conductor_dispatches SET cursor = ?, next_at = CASE WHEN next_at IS NULL THEN NULL ELSE ? END "
                          "WHERE conversation = ?", (cursor, min(self.core.clock() + FIRST_POLL, now + FOLLOW_LIMIT), conversation))
        if follow:
            self._changed.set()
        return {"handle": conversation, "to": address, "agent": AGENT, "session_id": session, "status": state,
                "url": receipt.get("deepLink")}

    async def start(self) -> None:
        self.core.spawn(self._run(), name=f"{self.name}-follow")

    async def aclose(self) -> None:
        await self.api.http.aclose()

    def _next_follow(self) -> Row | None:
        return self.core.store.one("SELECT * FROM conductor_dispatches WHERE block = ? AND next_at IS NOT NULL "
                                   "ORDER BY next_at LIMIT 1", (self.name,))

    async def _run(self) -> None:
        while True:
            self._changed.clear()
            row = self._next_follow()
            if row is None:
                await self._changed.wait()
                continue
            try:
                delay = row["next_at"] - self.core.clock()
                if delay > 0:
                    try:
                        async with asyncio.timeout(delay):
                            await self._changed.wait()
                    except TimeoutError:
                        pass
                    continue
                await self._poll(row)
            except Exception as exc:
                log.warning("Conductor follow failed: %s", type(exc).__name__)
                try:
                    self._stop(row["conversation"], "failed")
                except Exception as exc:
                    log.warning("Conductor follow status could not be updated: %s", type(exc).__name__)

    def _open(self, conversation: str) -> bool:
        h = self.core.inbox.handle(conversation)
        return h is not None and h["status"] != "cancelled" and not self.core.inbox.has_final_reply(h)

    def _stop(self, conversation: str, status: str | None = None) -> None:
        self.core.store.x("UPDATE conductor_dispatches SET next_at = NULL WHERE conversation = ?", (conversation,))
        if status and self._open(conversation):
            self.core.inbox.update_handle(conversation, status=status)
            self.core.inbox.signal_waiters()

    async def _poll(self, row: Row) -> None:
        conversation = row["conversation"]
        if not self._open(conversation):
            self._stop(conversation)
            return
        if self.core.clock() >= row["deadline"]:
            self._stop(conversation, "expired")
            return
        settled = row["settled"]
        retry_at = 0.0
        try:
            path = f"sessions/{segment(row['session'])}"
            status = settled or field(await self.api.request("GET", f"{path}/status"), "status")
            if status not in ("working", "idle", "error"):
                raise ConductorError("Conductor returned an unknown session status.")
            if status != "working":
                if not self._open(conversation):
                    self._stop(conversation)
                    return
                settled = status
                last = ""
                remaining = row["deadline"] - self.core.clock()
                async with asyncio.timeout(min(remaining, TRANSCRIPT_TIMEOUT)):
                    async for message in self.api.rows(f"{path}/messages", after=row["cursor"]):
                        if message.get("type") == "user":
                            break
                        if message.get("type") == "assistant" and (text := _assistant_text(message.get("content"))):
                            last = text
                if self.core.clock() >= row["deadline"]:
                    self._stop(conversation, "expired")
                    return
                if last:
                    if not self._open(conversation):
                        self._stop(conversation)
                        return
                    if key := self._key():
                        last = last.replace(key, "[redacted]")
                    actor = Principal(AGENT, "conductor:cloud", "service", origin=AGENT, trust="external")
                    try:
                        await self.core.verb(actor, "reply", conversation, text=reply_text(last), final=True)
                    except (BlockError, CoreError):
                        self._stop(conversation, "failed")
                        return
                    self._stop(conversation)
                    return
                settled = None
        except ConductorError as exc:
            if not exc.retryable:
                self._stop(conversation, "failed")
                return
            retry_at = exc.retry_at
        except TimeoutError:
            pass
        if not self._open(conversation):
            self._stop(conversation)
            return
        interval = min(2 * row["interval"], MAX_INTERVAL)
        now = self.core.clock()
        next_at = min(max(now + interval, retry_at), row["deadline"])
        self.core.store.x("UPDATE conductor_dispatches SET next_at = ?, interval = ?, settled = ? WHERE conversation = ?",
                          (next_at, interval, settled, conversation))
