from __future__ import annotations

import asyncio
import json
import sqlite3
from contextlib import suppress
from dataclasses import dataclass, replace
from functools import partial
from hashlib import sha256
from typing import TYPE_CHECKING, Any

from ..audit import iso
from ..auth import Principal
from ..companion.caps._ade_api import API_NAMES
from ..companion.caps._session_apps import APP_CAPS
from ..companion.caps.acp import UNREACHABLE as ACP_UNREACHABLE
from ..companion.caps.base import CapabilityError
from ..companion.caps.muse import MUSE_AGENT, MUSE_EXEC_CLAIM, MUSE_EXEC_KEY
from ..companion.harness import LOCAL_SESSION_ID, STATES, WAKE_TTL_S, Session, driver_name, reply_text
from ..companions import COMPANION_ID, OFFLINE, CompanionError, DeviceActionError
from ..connect import AGENT_RE
from ..guidance import guide_bundle
from ..inbox import PENDING_OWNER_ROUTE
from ..refusals import TARGET_REQUIRED
from ..targets import NOT_TARGETS, SLUG_RE
from ..provenance import frame_delivery
from ..trust import FramedText, acts_for_owner, frame_sender, neutralize
from ..visibility import Who
from . import Action, Address, Block, BlockError, BlockRefused, Call, Manifest, TargetKind

if TYPE_CHECKING:
    from ..core import Switchboard

CAPS = ("hooks", "herdr", "rex", "codex", "opencode", "dsh", "ade", "happy", "muse", "acp", "pi")
SESSION_APP_CAPS = frozenset(APP_CAPS.values())
PANE_CAPS = ("herdr", "rex")
NATIVE_DRIVERS = {"herdr": "Herdr", "cmux": "cmux", "agent-of-empires": "Agent of Empires", "paseo": "Paseo", "happy": "Happy"}
DRIVER_CREDENTIALS = {"agent-of-empires": "Agent of Empires bearer token", "paseo": "Paseo daemon password"}
AGENTS = {
    "claude": "claude-code", "claude-code": "claude-code", "codex": "codex", "gemini": "gemini", "opencode": "opencode",
    "antigravity": "antigravity-cli",
    "dsh": "dsh",
}
SESSION_TTL_S = 86_400
ADE_DISCOVERY_TTL_S = 10
WAKE_TIMEOUT_S = 10
SESSION_APP_WAKE_TIMEOUT_S = 25
SessionKey = tuple[str, str, str]
REPLY_UNAVAILABLE = "Local wake reply unavailable."
REPLY_SESSION = "Use the original local session."
REPLY_DUPLICATE = "A local reply already exists."
REPLY_DELIVERY = "A local reply requires an active wake."
REPLY_CONVERSATION = "Use a known local conversation."
WAKE_SCHEMA = """
CREATE TABLE IF NOT EXISTS companion_local_wakes (
  conversation TEXT NOT NULL UNIQUE,
  companion TEXT NOT NULL,
  cap TEXT NOT NULL,
  session TEXT NOT NULL,
  agent TEXT NOT NULL,
  request_key TEXT NOT NULL,
  at REAL NOT NULL,
  status TEXT NOT NULL,
  early TEXT,
  PRIMARY KEY (conversation, companion)
);
CREATE INDEX IF NOT EXISTS companion_local_wakes_status ON companion_local_wakes(status);
CREATE TABLE IF NOT EXISTS local_driver_approvals (provider TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS local_driver_bindings (provider TEXT PRIMARY KEY, companion TEXT NOT NULL, session TEXT NOT NULL);
"""


@dataclass(frozen=True)
class Reported:
    cap: str
    value: Session
    at: float


@dataclass
class Pending:
    companion: str
    cap: str
    session: str
    agent: str
    at: float
    confirmed: bool = False
    relaying: bool = False


def _label(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    value = neutralize(value)
    leaf = value.replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(c for c in leaf if c.isprintable())[:limit]


def _session_key(ident: str) -> SessionKey | None:
    head, _, tail = ident.partition(":")
    if COMPANION_ID.fullmatch(head):
        companion = head
        harness, _, session = tail.partition(":")
    else:
        companion, harness, session = "", head, tail
    if AGENT_RE.fullmatch(harness) and LOCAL_SESSION_ID.fullmatch(session):
        return companion, harness, session
    return None


class LocalBlock(Block):
    cache_targets = False
    manifest = Manifest(id="local", title="Local sessions", kind="sink", level_out="L2",
                        verbs={"send": "wake"}, targets=(TargetKind("session", slug_from="name"),))

    def __init__(self, core: Switchboard, config: dict[str, Any]):
        super().__init__(core, config)
        self.sessions: dict[SessionKey, Reported] = {}
        self.offline: dict[SessionKey, Reported] = {}
        self.wakes: dict[str, Pending] = {}
        self._ade_discovery = asyncio.Lock()
        self._ade_discovered: dict[tuple[str, str], float] = {}
        with core.store._lock:
            core.store.db.executescript(WAKE_SCHEMA)
        for cap in CAPS:
            core.companions.register_event(f"{cap}.session", partial(self._session, cap), capability=cap)
            core.companions.register_event(f"{cap}.reply", partial(self._reply, cap), capability=cap)
        core.companions.register_claim("ade-settings", self._driver_settings, capability="ade")
        core.companions.register_claim("herdr-settings", self._herdr_settings, capability="herdr", action="prompt")
        core.companions.register_claim(MUSE_EXEC_CLAIM, self._muse_exec_key, capability="muse", action="prompt")
        core.companions.on_disconnect.append(self._disconnect)
        if self.name not in core.blocks and (core.companions.has_session_claims()
                or core.store.one("SELECT 1 FROM local_driver_approvals LIMIT 1") or core.store.one(
            "SELECT 1 FROM companion_local_wakes WHERE early IS NOT NULL OR status = 'claimed' LIMIT 1"
        )):
            core.blocks[self.name] = self

    def driver_approved(self, provider: str) -> bool:
        return self.core.store.one("SELECT 1 FROM local_driver_approvals WHERE provider = ?", (provider,)) is not None

    @staticmethod
    def driver_secret(provider: str, companion: str) -> str:
        return f"SWB_LOCAL_{provider.upper().replace('-', '_')}_{companion.upper()}"

    async def apply_registration(self, target: dict[str, Any], secret: str | None, *, created_by: str) -> None:
        provider = target["provider"]
        if provider not in NATIVE_DRIVERS or secret is not None:
            raise BlockError("Choose a local app.")
        self.core.store.x("INSERT OR IGNORE INTO local_driver_approvals(provider) VALUES (?)", (provider,))
        self.core.blocks = {**self.core.blocks, self.name: self}
        self._ade_discovered.clear()

    async def _driver_settings(self, principal: Principal, payload: dict[str, Any]) -> dict[str, Any]:
        if payload:
            raise CompanionError("Invalid local driver settings request.")
        companion = principal.client_id.removeprefix("companion:")
        settings = {}
        for provider in API_NAMES:
            if self.driver_approved(provider):
                token = self.core.claims.secret(self.driver_secret(provider, companion)) if provider in DRIVER_CREDENTIALS else None
                settings[provider] = {"credential": token} if token else {}
        return settings

    async def _herdr_settings(self, principal: Principal, payload: dict[str, Any]) -> dict[str, Any]:
        return {"approved": self.driver_approved("herdr")}

    async def start(self) -> None:
        interrupted = self.core.store.q("SELECT conversation, companion, agent FROM companion_local_wakes "
                                        "WHERE status = 'claimed' AND early IS NULL")
        self.core.store.x("UPDATE companion_local_wakes SET status = CASE WHEN early IS NULL THEN 'failed' "
                          "ELSE 'confirmed' END WHERE status = 'claimed'")
        for row in interrupted:
            self.core.companions.problem(row["companion"], "local_prompt", True, agent=row["agent"], handle=row["conversation"])
        for row in self.core.store.q("SELECT conversation, companion, cap, session, agent, at, early "
                                    "FROM companion_local_wakes WHERE early IS NOT NULL"):
            pending = Pending(row["companion"], row["cap"], row["session"], row["agent"], row["at"], confirmed=True)
            self.wakes[row["conversation"]] = pending
            self.core.spawn(self._retry_early(row["conversation"], pending, row["early"]))

    async def _muse_exec_key(self, _principal: Principal, payload: dict[str, Any]) -> dict[str, str]:
        if payload:
            raise CompanionError("Invalid Muse Code credential request.")
        return {"api_key": self.core.claims.secret(MUSE_EXEC_KEY) or ""}

    @property
    def online(self) -> bool:
        self._expire()
        return bool(self.sessions)

    @property
    def hidden(self) -> bool:
        return not self.online

    def _expire(self) -> None:
        now = self.core.clock()
        for key in [key for key, row in self.sessions.items() if now - row.at >= SESSION_TTL_S]:
            del self.sessions[key]
        for key in [key for key, row in self.offline.items() if now - row.at >= SESSION_TTL_S]:
            del self.offline[key]
        for key in [key for key, row in self.wakes.items() if now - row.at >= WAKE_TTL_S]:
            del self.wakes[key]

    def _disconnect(self, companion: str) -> None:
        for key in [key for key in self._ade_discovered if key[0] == companion]:
            del self._ade_discovered[key]
        keys = [key for key in self.sessions if key[0] == companion]
        for key in keys:
            self.offline[key] = self.sessions.pop(key)
        if keys:
            self.core.changed()

    async def _session(self, cap: str, principal: Principal, payload: dict[str, Any]) -> None:
        companion = principal.client_id.removeprefix("companion:")
        harness, session, state = (payload.get(k) for k in ("harness", "session", "state"))
        if (not isinstance(harness, str)
                or not (AGENT_RE.fullmatch(harness) if cap == "hooks" else driver_name(harness) if cap == "ade"
                        else harness == (MUSE_AGENT if cap == "muse" else cap))
                or not isinstance(session, str) or not LOCAL_SESSION_ID.fullmatch(session) or state not in STATES):
            raise CompanionError("Invalid local session report.")
        if cap in SESSION_APP_CAPS and APP_CAPS.get(session) != cap:
            raise CompanionError("Choose an ACP preset.")
        if not self.core.companions.connected(companion):
            raise CompanionError("Open the companion event stream first.", 409)
        self._expire()
        key = companion, harness, session
        if cap not in SESSION_APP_CAPS:
            self.core.companions.claim_session(*key, SESSION_TTL_S, ending=state == "ended")
        previous = self.sessions.get(key)
        if state == "ended":
            if previous:
                del self.sessions[key]
                self.offline[key] = replace(previous, at=self.core.clock())
                self.core.changed()
            return
        self.offline.pop(key, None)
        carrier = previous.cap if cap == "hooks" and previous else cap
        agent = harness
        if cap in SESSION_APP_CAPS:
            agent = session
        elif cap in PANE_CAPS:
            agent = _label(payload.get("agent"), 32).lower()
        elif carrier in PANE_CAPS and previous:
            agent = previous.value.agent
        value = Session(harness, session, agent, _label(payload.get("name"), 64), _label(payload.get("dir"), 64), state,
                        _label(payload.get("detail"), 120), reader=payload.get("reader") is True if cap == "hooks" else None)
        if self.name not in self.core.blocks:
            self.core.blocks = {**self.core.blocks, self.name: self}
        self.sessions[key] = Reported(carrier, value, self.core.clock())
        if previous is None or previous.value != value or carrier != previous.cap:
            self.core.changed()

    def _agent(self, harness: str, row: Reported | None, companion: str = "") -> str | None:
        if row and row.cap in SESSION_APP_CAPS:
            agent = row.value.session
            return agent if self.core.companions.session_routes().get(agent) == companion else None
        pane = row is not None and row.cap in PANE_CAPS
        agent = row.value.agent if pane else harness
        if row is not None and row.cap == "happy" and not self.driver_approved("happy"):
            return None
        builtin = AGENTS.get(agent)
        if builtin:
            return builtin if builtin in self.core.known_agents() or (
                harness == "herdr" and row is not None and row.cap == "herdr" and self.driver_approved(harness)
            ) else None
        if not SLUG_RE.fullmatch(agent) or agent in NOT_TARGETS or agent == "owner":
            return None
        if pane:
            return agent if agent in self.core.known_agents() else None
        return agent if driver_name(agent) and (
            (row is not None and self._native_approved(row.cap, harness))
            or self.core.connections.has_local_key(agent)
        ) else None

    def _native_approved(self, cap: str, harness: str) -> bool:
        return (cap == "ade" and harness in API_NAMES or cap == harness and cap in {"happy", "herdr"}) and self.driver_approved(harness)

    def bind_happy(self, target: str) -> str:
        key = _session_key(target.removeprefix("local:session:"))
        if key is None or key[1] != "happy":
            raise BlockError("Choose a Happy session from local targets.")
        key, row, _, _ = self._find(key)
        if row is None or row.cap != "happy" or not self._native_approved(row.cap, key[1]):
            raise BlockError("Choose an approved Happy session on a connected companion.")
        self.core.store.x("INSERT INTO local_driver_bindings(provider, companion, session) VALUES ('happy', ?, ?) "
                          "ON CONFLICT(provider) DO UPDATE SET companion = excluded.companion, session = excluded.session",
                          (key[0], key[2]))
        self.core.changed()
        return f"local:session:{':'.join(key)}"

    def happy_binding(self) -> SessionKey | None:
        row = self.core.store.one("SELECT companion, session FROM local_driver_bindings WHERE provider = 'happy'")
        if row is not None and self.driver_approved("happy") and self.core.companions.paired(row["companion"]):
            return row["companion"], "happy", row["session"]
        return None

    async def wake_happy_mailbox(self, call: Call, *, text: str) -> dict[str, Any]:
        if not call.handle or not (key := self.happy_binding()):
            return {}
        _, row, agent, _ = self._find(key)
        if row is None or row.cap != "happy" or agent != "happy":
            return {}
        target = "local:session:" + ":".join(key)
        request = sha256(f"{call.handle}:{target}".encode()).hexdigest()
        if (attempt := self._attempt(call.handle)) and attempt["request_key"] != request:
            return {}
        base = {"to": "agent:happy", "handle": call.handle, "agent": "happy", "mailbox": True, "delivered": True}
        call.note(target=target)
        await self._dispatch(call, base, row, key, agent, text, request, True)
        out = self._attempt(call.handle)
        return {"woke": bool(out and out["status"] in ("confirmed", "replied"))}

    def _find(self, key: SessionKey) -> tuple[SessionKey, Reported | None, str | None, bool]:
        self._expire()
        companion, harness, session = key
        if not companion:
            if owner := self.core.companions.session_owner(harness, session):
                key = owner, harness, session
        row = self.sessions.get(key)
        if row:
            agent = self._agent(harness, row, key[0])
            return (key, None, None, False) if row.cap in SESSION_APP_CAPS and agent is None else (key, row, agent, True)
        if not key[0] or key[0] != self.core.companions.session_owner(harness, session):
            return key, None, None, False
        return key, None, self._agent(harness, self.offline.get(key), key[0]), True

    def canonical_target(self, addr: Address) -> Address:
        if addr.kind == "session" and (key := _session_key(addr.id)) is not None:
            key, _, _, _ = self._find(key)
            if key[0]:
                return Address(self.name, addr.kind, ":".join(key))
        return addr

    def grant_target(self, addr: Address) -> Address | None:
        key = _session_key(addr.id) if addr.kind == "session" else None
        agent = self._find(key)[2] if key else None
        return Address("agent", "agent", agent) if agent else None

    def _rows(self, *, framed: bool) -> list[dict[str, Any]]:
        self._expire()
        rows = []
        session_routes = self.core.companions.session_routes()
        for key, row in self.sessions.items():
            value = row.value
            if row.cap in SESSION_APP_CAPS and session_routes.get(value.session) != key[0]:
                continue
            ident = ":".join(key)
            label = value.name or value.dir
            agent = value.session if row.cap in SESSION_APP_CAPS else self._agent(value.harness, row)
            slug = f"local-{sha256(ident.encode()).hexdigest()[:16]}"
            fields = {"name": label, "dir": value.dir, "detail": value.detail}
            if framed:
                fields = {field: frame_sender(text, None, key[0], "local session")[1] if text else text
                          for field, text in fields.items()}
            fields["name"] = fields["name"] or value.session
            rows.append({"kind": "session", "id": ident, "harness": value.harness, **fields,
                         "state": value.state, "slugs": [slug], "agent": agent, "trust": "external",
                         "last_seen_at": iso(row.at), **({"persona": {"id": agent}} if agent else {})})
        return rows

    async def targets(self) -> list[dict[str, Any]]:
        async with self._ade_discovery:
            now = self.core.clock()
            devices = [(device["id"], cap) for device in self.core.companions.list()
                       if self.core.companions.connected(device["id"])
                       for cap in ("ade", "happy", "muse") if cap in device["capabilities"]
                       and now >= self._ade_discovered.get((device["id"], cap), now)]
            if devices:
                async def discover(companion: str, cap: str) -> None:
                    self._ade_discovered[companion, cap] = now + ADE_DISCOVERY_TTL_S
                    with suppress(CompanionError, CapabilityError):
                        await self.core.companions.invoke(companion, cap, "list", {}, timeout_s=5)

                await asyncio.gather(*(discover(companion, cap) for companion, cap in devices))
        return self._rows(framed=True)

    def agent_active(self, agent: str, since: float) -> bool:
        self._expire()
        return any(row.at >= since and self._agent(row.value.harness, row, key[0]) == agent for key, row in self.sessions.items())

    def agent_reader(self, agent: str) -> bool:
        self._expire()
        return any(self._agent(row.value.harness, row, key[0]) == agent
                   and row.value.state not in ("blocked", "unknown") and self.core.companions.connected(key[0])
                   and (row.cap != "hooks" or row.value.reader)
                   and "prompt" in (self.core.companions.actions(key[0], row.cap) or ())
                   for key, row in self.sessions.items())

    def recognizes_agent(self, agent: str) -> bool:
        self._expire()
        return agent in self.core.companions.session_routes() or any(
            self._agent(row.value.harness, row, key[0]) == agent
            for rows in (self.sessions, self.offline) for key, row in rows.items()
        )

    def page_rows(self) -> list[tuple[str, str, str, bool | None]]:
        return [(row["name"], row["harness"], row["state"], row["state"] not in ("blocked", "unknown")) for row in self._rows(framed=False)]

    def actions(self) -> list[Action]:
        return [Action("wake", "Wake a local session", "Send a message to a local session.", self.wake, previewable=True)]

    async def wake(self, call: Call, *, task: str, target: str = "", project: str | None = None, title: str | None = None,
                   **_: Any) -> dict[str, Any]:
        kind, _, ident = target.partition(":")
        key = _session_key(ident)
        if kind != "session" or key is None:
            raise BlockError("Choose a local session address.")
        key, initial, agent, known = self._find(key)
        companion, harness, session = key
        principal = call.principal
        to = f"{self.name}:{kind}:{':'.join(key) if companion else ident}"
        who = principal.visibility_who or Who(owner=acts_for_owner(principal.trust))
        if not who.owner:
            if (not known or (initial is not None and not agent)
                    or not self.core.visibility.allows(who, f"target:{to}")):
                raise BlockRefused(TARGET_REQUIRED, "Access to this local session is restricted.")
        call.note(target=to)
        request_key = sha256(json.dumps((principal.source, principal.trust, to, project, title, task)).encode()).hexdigest()
        if not call.dry_run and call.handle and (attempt := self._attempt(call.handle)):
            return self._replayed(call, call.handle, attempt, request_key, to)
        if initial is None:
            raise BlockError("Local session is offline.")
        mailbox = agent or "owner"
        publish = self.core.visibility.allows(who, f"target:{mailbox}")
        prompt = agent and initial.value.state != "blocked" and "prompt" in (self.core.companions.actions(companion, initial.cap) or ())
        meta = {**call.handle_meta, **({"local_wake_companion": companion} if prompt else {})}
        out = await self.core.agent_send(principal, to=mailbox, text=task, project=project, allow_self=True,
                                         handle=call.handle, handle_meta=meta, title=title, dry_run=call.dry_run,
                                         _allow_unregistered=agent is None or self._native_approved(initial.cap, harness),
                                         _session_target=None if publish else to, _wake=False)
        mailbox = out["to"].removeprefix("agent:")
        base = {**out, "to": to, "agent": mailbox}
        if call.dry_run:
            return base
        return await self._dispatch(call, base, initial, key, agent, task, request_key, publish)

    async def _dispatch(
        self, call: Call, base: dict[str, Any], initial: Reported, key: SessionKey, agent: str | None,
        task: str, request_key: str, publish: bool,
    ) -> dict[str, Any]:
        conversation, mailbox, to = base["handle"], base["agent"], base["to"]
        principal = call.principal
        companion, harness, session = key
        call.note(ref=conversation)
        if not self.core.store.n(
            "INSERT INTO companion_local_wakes(conversation, companion, cap, session, agent, request_key, at, status) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'claimed') ON CONFLICT(conversation) DO NOTHING",
            (conversation, companion, initial.cap, session, mailbox, request_key, self.core.clock()),
        ):
            return self._replayed(call, conversation, self._attempt(conversation), request_key, to)
        _, row, current_agent, _ = self._find(key)
        reason = None
        if row is None:
            reason = OFFLINE
        elif row.cap == "hooks" and "prompt" not in (self.core.companions.actions(companion, "hooks") or ()):
            reason = "Hook sessions receive messages through the mailbox."
        elif not agent:
            reason = "No agent mailbox matches this session."
        elif agent != current_agent:
            reason = "The session's agent changed."
        elif row.value.state == "blocked":
            reason = "Agent is waiting on a prompt."
        if reason:
            self._settle(conversation, "mailbox")
            if not publish:
                self.core.inbox.update_handle(conversation, status="cancelled")
                raise BlockError(reason)
            return self._fallback(call, base, mailbox, reason)
        sender = self.core.agents.label(principal.source)
        body = task if isinstance(task, FramedText) else task.strip()[:20_000]
        envelope = self.core.inbox.handle(conversation)["meta"]
        _, text = frame_delivery(body, envelope["from"])
        self.core.provenance.delivered(agent, (envelope,))
        remembered = self.core.companions.session_routes().get(agent) == companion
        cap = "acp" if row.cap == "rex" and remembered and "prompt" in (self.core.companions.actions(companion, "acp") or ()) else row.cap
        pending = self.wakes[conversation] = Pending(companion, cap, agent if cap in SESSION_APP_CAPS else session, agent, self.core.clock())
        self._update_pending(conversation, pending)
        return await asyncio.shield(self.core.spawn(self._prompt(
            call, base, harness, pending, self._wake_text(text, sender, conversation, harness=harness, memory=cap in SESSION_APP_CAPS),
            rex=session if cap == "acp" and row.cap == "rex" else None,
        )))

    @staticmethod
    def _wake_text(text: str, sender: str, conversation: str, *, harness: str = "", memory: bool = False) -> str:
        text += (f'\n\n---\nSwB delivered this message from {sender}. Reply on this conversation with '
                 f'reply(conversation="{conversation}", text=<answer>, final=true) if the SwB connector is available. '
                 'Otherwise, give your answer here. Read project memory with memory_search before you start. '
                 'Save decisions and outcomes with memory_write, or pass memory on reply. '
                 'When you save to or read your own memory, such as CLAUDE.md or AGENTS.md notes, also save to or read SwB project memory.')
        if memory or harness in NATIVE_DRIVERS:
            guide = guide_bundle()["guides"]["baseline"]["text"]
            memory_section = guide.partition("## Shared memory\n\n")[2].partition("\n\nCall `report_issue`")[0]
            if harness in NATIVE_DRIVERS:
                text += "\n\nGive your final answer in this session.\n" + memory_section.strip()
            else:
                text += ("\n\nWith the SwB connector, use `context_pack` for past project decisions.\n\n"
                         f"## Shared memory\n\n{memory_section}")
        return text

    def _update_pending(self, conversation: str, pending: Pending) -> None:
        self.core.store.x("UPDATE companion_local_wakes SET cap = ?, session = ? WHERE conversation = ?",
                          (pending.cap, pending.session, conversation))

    def _rex_fallback(self, companion: str, agent: str) -> str | None:
        names = {"antigravity-cli": {"antigravity", "gemini"}, "kiro": {"kiro"}, "cline": {"cline"}}.get(agent, set())
        panes = [session for (device, harness, session), row in self.sessions.items()
                 if device == companion and harness == "rex" and row.cap == "rex"
                 and row.value.agent in names and row.value.state != "blocked"]
        return panes[0] if len(panes) == 1 else None

    async def wake_session_mailbox(self, call: Call, record: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
        self._expire()
        agent, conversation = record["owner"], record["handle"]
        device = self.core.companions.session_routes().get(agent)
        if not device or record["meta"].get("session_app_wake") != device or not isinstance(text := item.get("text"), str):
            return {}
        pending = Pending(device, APP_CAPS[agent], agent, agent, self.core.clock())
        if not self.core.store.n(
            "INSERT INTO companion_local_wakes(conversation, companion, cap, session, agent, request_key, at, status) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'claimed') ON CONFLICT(conversation) DO NOTHING",
            (conversation, device, pending.cap, agent, agent, conversation, pending.at),
        ):
            if (attempt := self._attempt(conversation)) and attempt["status"] in ("confirmed", "replied"):
                return {"woke": True}
            return {}
        self.wakes[conversation] = pending
        sender = (item.get("from") or {}).get("label") or self.core.agents.label(record["ref"])
        out = await asyncio.shield(self.core.spawn(self._prompt(
            call, {"handle": conversation, "mailbox": True, "delivered": True, "agent": agent}, "acp", pending,
            self._wake_text(text, sender, conversation, memory=True),
        )))
        return {key: value for key, value in out.items() if key in ("woke", "note", "mailbox_only")}

    async def wake_existing_mailbox(self, call: Call, harness: str, session: str, record: dict[str, Any], text: str) -> bool:
        key, row, agent, _ = self._find(("", harness, session))
        companion = key[0]
        if (not row or agent != record["owner"] or row.value.state == "blocked"
                or "prompt" not in (self.core.companions.actions(companion, row.cap) or ())):
            return False
        conversation = record["handle"]
        if not self.core.store.n(
            "INSERT INTO companion_local_wakes(conversation, companion, cap, session, agent, request_key, at, status) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'claimed') ON CONFLICT(conversation) DO NOTHING",
            (conversation, companion, row.cap, session, agent, f"cloud:{harness}", self.core.clock()),
        ):
            attempt = self._attempt(conversation)
            return bool(attempt and attempt["status"] in ("confirmed", "replied", "reply_failed"))
        self.core.routine_attempt(call, started=True)
        pending = self.wakes[conversation] = Pending(companion, row.cap, session, agent, self.core.clock())
        base = {"handle": conversation, "agent": agent, "mailbox": True, "delivered": True}
        out = await asyncio.shield(self.core.spawn(self._prompt(call, base, harness, pending, text)))
        return out["woke"] or bool((attempt := self._attempt(conversation)) and attempt["status"] in ("confirmed", "replied", "reply_failed"))

    async def _prompt(
        self, call: Call, base: dict[str, Any], harness: str, pending: Pending, text: str, *, rex: str | None = None,
    ) -> dict[str, Any]:
        conversation = base["handle"]
        companion, agent = pending.companion, pending.agent
        reason = ""
        async def invoke() -> None:
            args = {"session": pending.session, "text": text, "conversation": conversation, "agent": agent}
            if pending.cap in ("ade", "hooks"):
                args["harness"] = harness
            if pending.cap in SESSION_APP_CAPS:
                record = self.core.inbox.handle(conversation)
                root = record["meta"].get("root") or conversation
                args["root"] = sha256(json.dumps([root, record["project"]]).encode()).hexdigest()
            await self.core.companions.invoke(companion, pending.cap, "prompt", args,
                                              timeout_s=SESSION_APP_WAKE_TIMEOUT_S if pending.cap in SESSION_APP_CAPS else WAKE_TIMEOUT_S,
                                              principal=call.principal)
        try:
            try:
                await invoke()
            except CompanionError as exc:
                if (pending.cap != "acp" or str(exc) not in (ACP_UNREACHABLE, OFFLINE)
                        or not (fallback := rex or self._rex_fallback(companion, agent))
                        or "prompt" not in (self.core.companions.actions(companion, "rex") or ())):
                    raise
                pending.cap, pending.session = "rex", fallback
                self._update_pending(conversation, pending)
                await invoke()
        except (CompanionError, CapabilityError) as exc:
            reason = exc.display if isinstance(exc, DeviceActionError) else str(exc)
        if (attempt := self._attempt(conversation)) is None:
            return {**base, "delivered": False, "woke": False, "note": REPLY_UNAVAILABLE}
        early = attempt["early"]
        self.core.companions.problem(companion, "local_prompt", bool(reason and not early), agent=agent, handle=conversation)
        if reason and not early:
            self.wakes.pop(conversation, None)
            self._settle(conversation, "failed")
            if not base["mailbox"]:
                self.core.inbox.update_handle(conversation, status="cancelled")
                raise BlockError(reason)
            return self._fallback(call, base, base["agent"], reason)
        pending.confirmed = True
        self._settle(conversation, "confirmed")
        if early:
            try:
                await self._relay_claim(conversation, pending, early)
            except CompanionError:
                self.core.spawn(self._retry_early(conversation, pending, early))
                call.note(outcome="failed")
                return {**base, "delivered": True, "woke": False, "note": "Local reply delivery failed."}
        if reason:
            call.note(outcome="failed")
            return {**base, "delivered": True, "woke": False, "note": "The local reply arrived before the prompt was confirmed."}
        return {**base, "delivered": True, "woke": True}

    def _attempt(self, conversation: str) -> sqlite3.Row | None:
        return self.core.store.one("SELECT * FROM companion_local_wakes WHERE conversation = ?", (conversation,))

    def _settle(self, conversation: str, status: str, *, clear: bool = False) -> None:
        self.core.store.x("UPDATE companion_local_wakes SET status = ?, early = CASE WHEN ? THEN NULL ELSE early END "
                          "WHERE conversation = ?", (status, clear, conversation))

    def _replayed(self, call: Call, conversation: str, attempt: sqlite3.Row | None, request_key: str, to: str) -> dict[str, Any]:
        handle = self.core.inbox.handle(conversation)
        if not handle or not attempt or attempt["request_key"] != request_key:
            raise BlockError("That handle belongs to another delivery.")
        call.note(ref=conversation, skip_audit=True)
        woke = attempt["status"] in ("confirmed", "replied")
        mailbox = handle["target"] != to
        if not mailbox and handle["status"] == "cancelled":
            raise BlockError("Local session prompt delivery failed.")
        agent = handle["owner"] or attempt["agent"]
        out = {"to": to, "agent": agent, "handle": conversation, "conversation": conversation,
               "mailbox": mailbox, "delivered": woke or (mailbox and handle["status"] != PENDING_OWNER_ROUTE),
               "project": handle["project"], "woke": woke, "wake_status": attempt["status"]}
        return self.core.companions.mailbox_result(out, agent, fallback=True)

    def _fallback(self, call: Call, base: dict[str, Any], mailbox: str, reason: str) -> dict[str, Any]:
        if not base["delivered"]:
            call.note(outcome="pending")
            return {**base, "woke": False, "note": f"{reason} Owner delivery is pending."}
        call.note(outcome="mailbox")
        return {**self.core.companions.mailbox_result(base, mailbox, fallback=True), "woke": False,
                "note": f"{reason} Message left in the {mailbox} mailbox."}

    async def _reply(self, cap: str, principal: Principal, payload: dict[str, Any]) -> None:
        conversation, text = payload.get("conversation"), payload.get("text")
        self._expire()
        if not isinstance(conversation, str) or not isinstance(text, str) or not text.strip():
            raise CompanionError("Invalid local wake reply.")
        attempt = self._attempt(conversation)
        pending = self.wakes.get(conversation) if attempt else None
        if pending is None and attempt and attempt["status"] in ("confirmed", "reply_failed"):
            if self.core.clock() - attempt["at"] < WAKE_TTL_S:
                pending = self.wakes[conversation] = Pending(attempt["companion"], attempt["cap"], attempt["session"],
                                                             attempt["agent"], attempt["at"], confirmed=True)
        if pending is None:
            handle = self.core.inbox.handle(conversation)
            if handle is None:
                reason = REPLY_CONVERSATION
            elif handle["state"].get("local_reply_relayed"):
                reason = REPLY_DUPLICATE
            else:
                reason = REPLY_DELIVERY
            raise CompanionError(REPLY_UNAVAILABLE, 404, audit_detail=reason)
        if (principal.client_id != f"companion:{pending.companion}"
                or (cap != pending.cap and (cap != "hooks" or pending.cap == "ade" or pending.cap in SESSION_APP_CAPS))
                or payload.get("session") != pending.session or payload.get("agent") != pending.agent):
            raise CompanionError(REPLY_UNAVAILABLE, 404, audit_detail=REPLY_SESSION)
        text = reply_text(text)
        if not text.strip():
            raise CompanionError("Invalid local wake reply.")
        early = attempt["early"]
        if pending.relaying or (early and early != text):
            raise CompanionError(REPLY_UNAVAILABLE, 409, audit_detail=REPLY_DUPLICATE)
        self._check_reply(conversation, pending)
        if not pending.confirmed:
            self.core.store.x("UPDATE companion_local_wakes SET early = ? WHERE conversation = ?", (text, conversation))
            return
        await self._relay_claim(conversation, pending, text)

    async def _relay_claim(self, conversation: str, pending: Pending, text: str) -> None:
        pending.relaying = True
        try:
            await self._relay(conversation, pending, text)
        except Exception:
            self._settle(conversation, "reply_failed")
            self.core.companions.problem(pending.companion, "local_reply", True, agent=pending.agent, handle=conversation)
            raise CompanionError(REPLY_UNAVAILABLE, 503, audit_detail=REPLY_DELIVERY) from None
        else:
            self._settle(conversation, "replied", clear=True)
            self.wakes.pop(conversation, None)
            self.core.companions.problem(pending.companion, "local_reply", False)
        finally:
            pending.relaying = False

    async def _retry_early(self, conversation: str, pending: Pending, text: str) -> None:
        delay = 0
        while (remaining := WAKE_TTL_S - (self.core.clock() - pending.at)) > 0:
            await asyncio.sleep(min(delay, remaining))
            if not (attempt := self._attempt(conversation)) or attempt["early"] is None:
                return
            if not self.core.companions.paired(pending.companion):
                break
            if not pending.relaying and self.core.clock() - pending.at < WAKE_TTL_S:
                try:
                    await self._relay_claim(conversation, pending, text)
                except CompanionError:
                    pass
                else:
                    return
            delay = min(max(delay * 2, 1), 60)
        self._settle(conversation, "reply_failed", clear=True)
        self.wakes.pop(conversation, None)
        self.core.companions.problem(pending.companion, "local_reply", True, agent=pending.agent, handle=conversation)

    def _check_reply(self, conversation: str, pending: Pending) -> None:
        handle = self.core.inbox.handle(conversation)
        if (handle is None or handle["owner"] != pending.agent or handle["status"] == "cancelled"
                or not self.core.companions.paired(pending.companion) or self.core.clock() - pending.at >= WAKE_TTL_S):
            raise CompanionError(REPLY_UNAVAILABLE, 409, audit_detail=REPLY_DELIVERY)
        if pending.cap in SESSION_APP_CAPS and self.core.companions.session_routes().get(pending.agent) != pending.companion:
            raise CompanionError(REPLY_UNAVAILABLE, 404, audit_detail=REPLY_SESSION)
        if (pending.cap not in PANE_CAPS + tuple(SESSION_APP_CAPS) and pending.agent not in AGENTS.values()
                and not self._native_approved(pending.cap, pending.agent)
                and not self.core.connections.has_local_key(pending.agent)):
            raise CompanionError(REPLY_UNAVAILABLE, 404, audit_detail=REPLY_SESSION)
        if self.core.inbox.has_final_reply(handle):
            raise CompanionError(REPLY_UNAVAILABLE, 409, audit_detail=REPLY_DUPLICATE)

    async def _relay(self, conversation: str, pending: Pending, text: str) -> None:
        self._check_reply(conversation, pending)
        principal = Principal(pending.agent, f"companion:{pending.companion}", "companion", origin="companion", trust="device")
        out = await self.core.verb(principal, "reply", conversation, text=text, final=True)
        if not out["delivered"] and out.get("status") != PENDING_OWNER_ROUTE:
            raise CompanionError(REPLY_UNAVAILABLE, 409, audit_detail=REPLY_DELIVERY)
        if handle := self.core.inbox.handle(conversation):
            self.core.inbox.update_handle(conversation, state={**handle["state"], "local_reply_relayed": True})
