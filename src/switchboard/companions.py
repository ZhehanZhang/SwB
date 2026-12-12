"""The companion registry and the running deployment's outbound job channel."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import json
import re
import secrets
import sqlite3
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field, replace
from functools import partial
from typing import TYPE_CHECKING, Any

from .audit import Audit, iso
from .auth import COMPANION_KEY_PREFIX, Principal, sha
from .blocks import BlockError
from .companion import (
    COMPANION_ID,
    DEVICE_PROBLEMS,
    LEGACY_PROTOCOL,
    MIN_PROTOCOL,
    UPDATE_REQUIRED,
    WEBHOOK_ROUTE_LIMIT,
    WEBHOOK_ROUTES_EVENT,
    webhook_agent,
)
from .companion.memory import MEMORY_CONTENT_LIMIT, MEMORY_FRAME_LIMIT, MEMORY_SYNC_EVENT, MEMORY_SYNC_SOURCE, memory_source_key
from .config import REQUEST_BASE
from .connect import AGENT_RE, CODE_TTL_S, KEY_PREFIX, new_code, normalize_code
from .guard import COMPANION_EMIT_LIMIT
from .memory import MemoryRefused
from .notice_title import NoticeTitle
from .store import Store, dumps
from .trust import wrap

if TYPE_CHECKING:
    from .core import Switchboard

SLUG = re.compile(r"[a-z][a-z0-9_-]{0,31}")
OFFLINE = "Companion offline."
UNKNOWN_JOB = "Companion job expired or unavailable."
DISCONNECTED = "Companion disconnected."
FAILED = "Companion action failed."
GRANT_CAPABILITIES_STEP = "Review pending capabilities. Use companion_grant to grant the selected IDs."
DEVICE_OUTPUT_LIMIT = 1024 * 1024
DEVICE_OUTPUT_ERROR = "Companion output exceeds 1 MiB. Request less data."
ONLINE_S = 45
MAX_TIMEOUT_S = 900
RESULT_RECEIPT_S = 900
RESULT_RECEIPT_LIMIT = 1024
NOTICE_COOLDOWN_S = 1800
WEBHOOK_WAKE_TIMEOUT_S = 40
SCHEMA = """
CREATE TABLE IF NOT EXISTS companion_codes (
  code_hash TEXT PRIMARY KEY,
  expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS companions (
  id TEXT PRIMARY KEY,
  key_hash TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  platform TEXT NOT NULL,
  version TEXT NOT NULL,
  capabilities TEXT NOT NULL,
  granted_capabilities TEXT,
  pending_capabilities TEXT NOT NULL DEFAULT '[]',
  capabilities_changed INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL,
  last_seen REAL,
  revoked_at REAL
);
CREATE TABLE IF NOT EXISTS companion_session_owners (
  harness TEXT NOT NULL,
  session TEXT NOT NULL,
  companion TEXT NOT NULL REFERENCES companions(id),
  expires_at REAL NOT NULL,
  PRIMARY KEY (harness, session)
);
CREATE INDEX IF NOT EXISTS companion_session_expires ON companion_session_owners(expires_at);
"""
WEBHOOK_ROUTE_SCHEMA = """
CREATE TABLE IF NOT EXISTS companion_webhook_routes (
  agent TEXT PRIMARY KEY,
  companion TEXT NOT NULL REFERENCES companions(id),
  key_id TEXT NOT NULL REFERENCES agent_keys(id)
);
CREATE INDEX IF NOT EXISTS companion_webhook_routes_companion ON companion_webhook_routes(companion);
CREATE INDEX IF NOT EXISTS companion_webhook_routes_key ON companion_webhook_routes(key_id);
CREATE TRIGGER IF NOT EXISTS companion_webhook_key_changed
AFTER UPDATE OF revoked_at, agent ON agent_keys
WHEN NEW.revoked_at IS NOT NULL OR NEW.agent != OLD.agent
BEGIN
  DELETE FROM companion_webhook_routes WHERE key_id = OLD.id;
END;
"""

Progress = Callable[[dict[str, Any]], Awaitable[None] | None]
Claim = Callable[[Principal, dict[str, Any]], Awaitable[dict[str, Any]]]
Event = Callable[[Principal, dict[str, Any]], Awaitable[dict[str, Any] | None]]


class CompanionError(BlockError):
    def __init__(self, message: str, status: int = 400, *, audit_ref: str | None = None, audit_detail: str | None = None):
        super().__init__(message)
        self.status = status
        self.audit_ref = audit_ref
        self.audit_detail = audit_detail or message


class InvalidCode(CompanionError):
    def __init__(self):
        super().__init__("Pairing code expired or invalid.", 401)


class WebhookRoutesRefused(CompanionError):
    def __init__(self, agents: list[str]):
        super().__init__("Use the active paired keys for the webhook routes.", 403, audit_ref=dumps(agents))
        self.agents = agents


class DeviceActionError(CompanionError):
    def __init__(self, message: str, companion_id: str):
        super().__init__(message)
        self.display = wrap(message, "companion", companion_id, "external")


async def _sync_memory(core: Switchboard, principal: Principal, payload: dict[str, Any]) -> dict[str, Any]:
    dir_, items = payload.get("dir"), payload.get("items")
    if (payload.get("source") != MEMORY_SYNC_SOURCE or not isinstance(dir_, str) or len(dir_) > 64
            or (dir_ and not dir_.isprintable()) or any(char in dir_ for char in "/\\")
            or not isinstance(items, list) or len(items) != 1 or not isinstance(item := items[0], dict)
            or item.keys() != {"source_key", "title", "body", "tags"} or not memory_source_key(item["source_key"])
            or not isinstance(title := item["title"], str) or not title.strip() or len(title) > 200
            or not isinstance(text := item["body"], str) or len(text) > MEMORY_CONTENT_LIMIT
            or not isinstance(tags := item["tags"], list) or len(tags) > 1
            or any(not isinstance(tag, str) or not tag.isprintable() for tag in tags)):
        raise CompanionError("Send one Claude Code auto memory file.")
    hint = dir_.lower()
    project = None
    if hint:
        projects = core.projects.list()
        project = next((p for p in projects if p.slug == hint), None)
        if project is None:
            matches = [p for p in projects if any(repo.rsplit("/", 1)[-1] == hint for repo in p.links.get("repos", []))]
            project = matches[0] if len(matches) == 1 else None
    scopes = ("agent:claude-code",)
    if project is not None and not project.private:
        scopes += (project.scope,)
    writer = replace(principal, source="claude-code", scopes=scopes, credential=principal.client_id)
    try:
        return core.sync_memory(writer, MEMORY_SYNC_SOURCE, items, project=project.slug if project else None, scope=None)
    except MemoryRefused as exc:
        raise CompanionError(str(exc), 403) from None


def _label(value: object, max_length: int, *, optional: bool = False) -> str:
    if isinstance(value, str) and len(value) <= max_length and (not value or value.isprintable()):
        text = value.strip()
        if text or optional:
            return text
    raise CompanionError("Invalid companion declaration.")


def _declaration(body: dict[str, Any]) -> tuple[str, str, str, str]:
    name, platform = _label(body.get("name"), 120), _label(body.get("platform"), 64)
    version = _label(body.get("version", ""), 32, optional=True)
    caps = body.get("capabilities")
    if not isinstance(caps, list) or len(caps) > 32:
        raise CompanionError("Invalid companion capabilities.")
    by_id = {}
    for cap in caps:
        if not isinstance(cap, dict):
            raise CompanionError("Invalid companion capability.")
        ident = cap.get("id")
        actions = cap.get("actions")
        if not isinstance(ident, str) or not SLUG.fullmatch(ident) or ident in by_id or not isinstance(actions, list) or len(actions) > 32:
            raise CompanionError("Invalid companion capability.")
        names = set()
        action_specs = []
        for action in actions:
            spec = action if isinstance(action, dict) else {"name": action}
            action_name = spec.get("name")
            if not isinstance(action_name, str) or not SLUG.fullmatch(action_name) or action_name in names:
                raise CompanionError("Invalid companion action.")
            out = {"name": action_name}
            if "description" in spec:
                out["description"] = _label(spec["description"], 240, optional=True)
            if "schema" in spec:
                if not isinstance(spec["schema"], dict):
                    raise CompanionError("Invalid companion action.")
                out["schema"] = spec["schema"]
            names.add(action_name)
            action_specs.append(out)
        by_id[ident] = {"id": ident, "version": _label(cap.get("version"), 32), "title": _label(cap.get("title"), 80),
                        "actions": action_specs}
    try:
        return name, platform, version, json.dumps(list(by_id.values()), separators=(",", ":"), allow_nan=False)
    except (ValueError, RecursionError):
        raise CompanionError("Invalid companion declaration.") from None


@dataclass(eq=False)
class Stream:
    events: asyncio.Queue[tuple[str, str, str | None]] = field(default_factory=lambda: asyncio.Queue(maxsize=32))
    webhook_agents: frozenset[str] = frozenset()
    webhook_tasks: set[asyncio.Task[Any]] = field(default_factory=set)

    def close(self, event: str) -> None:
        for task in self.webhook_tasks:
            task.cancel()
        while not self.events.empty():
            self.events.get_nowait()
        self.events.put_nowait((event, "{}", None))


@dataclass
class Job:
    companion_id: str
    capability: str
    action: str
    stream: Stream
    future: asyncio.Future[dict[str, Any]]
    progress: Progress | None
    webhook_route: tuple[str, str] | None = None


def session_routes(store: Store) -> dict[str, str]:
    return {row["key"].removeprefix("session.route."): row["value"] for row in store.q(
        "SELECT key, value FROM settings WHERE key GLOB 'session.route.*' AND value IN "
        "(SELECT id FROM companions WHERE revoked_at IS NULL)"
    )}


class Companions:
    def __init__(self, store: Store, audit: Audit, core: Switchboard):
        self.store, self.audit = store, audit
        self.core = core
        self._streams: dict[str, Stream] = {}
        self._jobs: dict[str, Job] = {}
        self._receipts: dict[tuple[str, str], tuple[float, str]] = {}
        self._claims: dict[str, tuple[Claim, str | None, str | None]] = {}
        self._events: dict[str, tuple[str, Event]] = {}
        self.register_event(MEMORY_SYNC_EVENT, partial(_sync_memory, core), capability="hooks")
        self.register_event(WEBHOOK_ROUTES_EVENT, self._webhook_routes, capability="webhook")
        core.inbox.listeners.append(self._webhook_wake)
        self.on_disconnect: list[Callable[[str], None]] = []
        with store._lock:
            store.db.executescript(SCHEMA)
            route_columns = {row[1] for row in store.db.execute("PRAGMA table_info(companion_webhook_routes)")}
            if route_columns and "key_id" not in route_columns:
                store.db.execute("DROP TABLE companion_webhook_routes")
            store.db.executescript(WEBHOOK_ROUTE_SCHEMA)
            columns = {row[1] for row in store.db.execute("PRAGMA table_info(companions)")}
            if "granted_capabilities" not in columns:
                store.db.execute("ALTER TABLE companions ADD COLUMN granted_capabilities TEXT")
            if "pending_capabilities" not in columns:
                store.db.execute("ALTER TABLE companions ADD COLUMN pending_capabilities TEXT NOT NULL DEFAULT '[]'")
            if "capabilities_changed" not in columns:
                store.db.execute("ALTER TABLE companions ADD COLUMN capabilities_changed INTEGER NOT NULL DEFAULT 0")
            if "public_url" not in columns:
                store.db.execute("ALTER TABLE companions ADD COLUMN public_url TEXT")
            store.db.execute("UPDATE companions SET granted_capabilities = capabilities WHERE granted_capabilities IS NULL")

    def mint(self, url: str, *, origin: str, source: str, client: str) -> dict[str, Any]:
        code, code_hash = new_code()
        now = self.store.clock()
        self.store.n("DELETE FROM companion_codes WHERE expires_at <= ?", (now,))
        self.store.x("INSERT INTO companion_codes(code_hash, expires_at) VALUES (?, ?)", (code_hash, now + CODE_TTL_S))
        self.audit.record(origin=origin, source=source, client=client, destination="core", action="companion_code", outcome="ok")
        return {"code": code, "url": url, "expires_in_s": CODE_TTL_S}

    def pair(self, body: dict[str, Any], *, client: str) -> dict[str, str]:
        code = body.get("code")
        if not isinstance(code, str) or len(code) > 32 or len(raw := normalize_code(code)) != 10:
            raise InvalidCode()
        now, code_hash = self.store.clock(), sha(raw)

        def redeem(db: sqlite3.Connection) -> dict[str, str]:
            if not db.execute("DELETE FROM companion_codes WHERE code_hash = ? AND expires_at > ?", (code_hash, now)).rowcount:
                raise InvalidCode()
            name, platform, version, caps = _declaration(body)
            companion_id, key = "cmp_" + secrets.token_hex(12), COMPANION_KEY_PREFIX + secrets.token_urlsafe(32)
            db.execute("INSERT INTO companions(id, key_hash, name, platform, version, capabilities, granted_capabilities, created_at, public_url) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (companion_id, sha(key), name, platform, version, caps, caps, now, self.core.cfg.issuer))
            return {"companion_id": companion_id, "device_key": key}

        out = self.store.tx(redeem)
        self.audit.record(origin="http", source="-", client=client, destination="core", action="companion_pair", outcome="ok", target=out["companion_id"])
        return out

    def problems(self, companion_id: str) -> list[str]:
        prefix = f"companion:{companion_id}:"
        return [problem for row in self.store.q("SELECT key FROM owner_notices WHERE active = 1 AND key LIKE ?",
                                               (prefix + "%",))
                if (problem := row["key"].removeprefix(prefix)) in DEVICE_PROBLEMS]

    def authenticate(self, token: str) -> Principal | None:
        if not token.startswith(COMPANION_KEY_PREFIX):
            return None
        row = self.store.one("SELECT id, name FROM companions WHERE key_hash = ? AND revoked_at IS NULL", (sha(token),))
        if row is None:
            return None
        return Principal(row["name"], f"companion:{row['id']}", "companion", origin="companion",
                         trust="device", scopes=(), tools=(), targets=())

    def key_id(self, token: str) -> str | None:
        if not token.startswith(COMPANION_KEY_PREFIX):
            return None
        row = self.store.one("SELECT id FROM companions WHERE key_hash = ?", (sha(token),))
        return row["id"] if row else None

    def hello(self, companion_id: str, body: dict[str, Any], *, client: str) -> None:
        protocol = body.get("protocol", LEGACY_PROTOCOL)
        if type(protocol) is not int:
            raise CompanionError("Send an integer companion protocol version.")
        if protocol < MIN_PROTOCOL:
            raise CompanionError(UPDATE_REQUIRED, 426)
        name, platform, version, declared = _declaration(body)
        caps = {cap["id"]: cap for cap in json.loads(declared)}

        def update(db: sqlite3.Connection) -> str | None:
            row = db.execute("SELECT capabilities, granted_capabilities, pending_capabilities FROM companions "
                             "WHERE id = ? AND revoked_at IS NULL",
                             (companion_id,)).fetchone()
            if row is None:
                raise CompanionError(DISCONNECTED, 401)
            old = {cap["id"]: cap for column in ("capabilities", "pending_capabilities") for cap in json.loads(row[column])}
            granted = {cap["id"] for cap in json.loads(row["granted_capabilities"])}
            changed = old != caps
            active = [cap for ident, cap in caps.items() if ident in granted]
            pending = [cap for ident, cap in caps.items() if ident not in granted]
            db.execute("UPDATE companions SET name = ?, platform = ?, version = ?, capabilities = ?, pending_capabilities = ?, "
                       "capabilities_changed = capabilities_changed OR ?, last_seen = ?, public_url = coalesce(?, public_url) WHERE id = ?",
                       (name, platform, version, dumps(active), dumps(pending), changed, self.store.clock(), REQUEST_BASE.get(),
                        companion_id))
            return dumps({"old": sorted(old), "new": sorted(caps)}) if changed else None

        if (ref := self.store.tx(update)) is not None:
            self.audit.record(origin="companion", source=companion_id, client=client, destination="core",
                              action="companion_capabilities", outcome="ok", target=companion_id, ref=ref)

    def grant(self, companion_id: str, capabilities: list[str], *, origin: str, source: str, client: str) -> list[str]:
        requested = set(capabilities)

        def grant_pending(db: sqlite3.Connection) -> list[str]:
            row = db.execute("SELECT capabilities, granted_capabilities, pending_capabilities FROM companions "
                             "WHERE id = ? AND revoked_at IS NULL", (companion_id,)).fetchone()
            if row is None:
                raise CompanionError("Select a paired device from companion_list.", 404)
            pending = {cap["id"]: cap for cap in json.loads(row["pending_capabilities"])}
            if not requested or not requested <= pending.keys():
                raise CompanionError("Select pending capability IDs from companion_list.")
            added = [pending.pop(ident) for ident in sorted(requested)]
            db.execute("UPDATE companions SET capabilities = ?, granted_capabilities = ?, pending_capabilities = ? WHERE id = ?",
                       (dumps(json.loads(row["capabilities"]) + added), dumps(json.loads(row["granted_capabilities"]) + added),
                        dumps(list(pending.values())), companion_id))
            return [cap["id"] for cap in added]

        granted = self.store.tx(grant_pending)
        self.audit.record(origin=origin, source=source, client=client, destination="core",
                          action="companion_grant", outcome="ok", target=companion_id, ref=dumps(granted))
        return granted

    def list(self, *, details: bool = False) -> list[dict[str, Any]]:
        now = self.store.clock()
        out = []
        routes: dict[str, list[str]] = {}
        problems: dict[str, list[str]] = {}
        for notice in self.store.q("SELECT key FROM owner_notices WHERE active = 1 AND key GLOB 'companion:cmp_*:*' ORDER BY key"):
            _, companion, problem = notice["key"].split(":", 2)
            if problem in DEVICE_PROBLEMS:
                problems.setdefault(companion, []).append(problem)
        if details:
            for route in self.store.q("SELECT companion, agent FROM companion_webhook_routes ORDER BY agent"):
                routes.setdefault(route["companion"], []).append(route["agent"])
        for row in self.store.q("SELECT id, name, platform, version, capabilities, last_seen, capabilities_changed, "
                                "pending_capabilities FROM companions WHERE revoked_at IS NULL ORDER BY created_at, id"):
            caps, seen = json.loads(row["capabilities"]), row["last_seen"]
            pending = [cap["id"] for cap in json.loads(row["pending_capabilities"])]
            out.append({"id": row["id"], "name": row["name"], "platform": row["platform"],
                        "online": row["id"] in self._streams or (seen is not None and now - seen < ONLINE_S),
                        "last_seen": iso(seen), "capabilities": caps if details else [cap["id"] for cap in caps],
                        **({"problems": problems[row["id"]]} if row["id"] in problems else {}),
                        **({"pending_capabilities": pending} if pending else {}),
                        **({"version": row["version"], "capabilities_changed": bool(row["capabilities_changed"]),
                            "webhook_routes": routes.get(row["id"], [])} if details else {})})
        return out

    def problem(self, companion_id: str, problem: str, failed: bool, *, agent: str | None = None,
                handle: str | None = None) -> None:
        key = f"companion:{companion_id}:{problem}"
        if not failed:
            self.core.owner_notice_clear(key)
            return
        if not self.paired(companion_id):
            return
        subject = NoticeTitle("device" + problem.title().replace("_", ""), f"{DEVICE_PROBLEMS[problem]} Device {companion_id}.",
                              device=companion_id)
        h = self.core.inbox.handle(handle) if handle else None
        detail = subject
        if agent and AGENT_RE.fullmatch(agent):
            detail += f" Agent {agent}."
        if handle and re.fullmatch(r"h_[a-zA-Z0-9_-]{1,64}", handle):
            detail += f" Conversation {handle}."
        self.core.owner_notice(key, subject, detail, project=h["project"] if h else None, cooldown_s=NOTICE_COOLDOWN_S)

    def mailbox_result(self, result: dict[str, Any], agent: str, *, fallback: bool = False) -> dict[str, Any]:
        if not result.get("mailbox") or not result.get("delivered") or result.get("fired") or result.get("woke"):
            return result
        local = next((block for block in self.core.blocks.values() if block.manifest.id == "local"), None)
        route = self._webhook_route(agent)
        if not (fallback or route or self.core.connections.has_agent(agent) or (local and local.recognizes_agent(agent))):
            return result
        if route and (stream := self._streams.get(route[0])) and agent in stream.webhook_agents:
            return result
        if not self.core.mailbox_offline(agent, recipient_only=True, local_sessions=not fallback):
            return result
        return {**result, "mailbox_only": True}

    def _close(self, companion_id: str, stream: Stream, event: str) -> None:
        stream.close(event)
        if self._streams.get(companion_id) is stream:
            del self._streams[companion_id]
            for disconnected in self.on_disconnect:
                disconnected(companion_id)
        for job in self._jobs.values():
            if job.stream is stream and not job.future.done():
                job.future.set_exception(CompanionError(DISCONNECTED if event == "revoked" else OFFLINE))

    def connected(self, companion_id: str) -> bool:
        return companion_id in self._streams

    def paired(self, companion_id: str) -> bool:
        return self.store.one("SELECT 1 FROM companions WHERE id = ? AND revoked_at IS NULL", (companion_id,)) is not None

    async def _webhook_routes(self, principal: Principal, payload: dict[str, Any]) -> dict[str, Any]:
        companion = principal.client_id.removeprefix("companion:")
        routes = payload.get("routes")
        agents = [route["agent"] for route in routes[:WEBHOOK_ROUTE_LIMIT]
                  if isinstance(route, dict) and webhook_agent(route.get("agent"))] if isinstance(routes, list) else []

        def audit(outcome: str, names: list[str], detail: str | None = None) -> None:
            self.audit.record(origin="companion", source=companion, client=principal.client_id, destination="core",
                              action="companion_webhook_route", outcome=outcome, target=companion, ref=dumps(names), detail=detail)

        def claim(db: sqlite3.Connection) -> tuple[list[str], list[str], list[tuple[str, str]]]:
            claims, refused, moved = [], [], []
            for route in routes:
                agent, key = route["agent"], route.get("key")
                proof = self.core.auth.verify_bearer(key) if (
                    isinstance(key, str) and key.startswith(KEY_PREFIX) and len(key) <= 128 and key.isascii()
                ) else None
                if proof is None or proof.kind != "connect" or proof.source != agent:
                    refused.append(agent)
                    continue
                claims.append((agent, companion, proof.client_id.removeprefix("connect:")))
                owner = db.execute("SELECT companion FROM companion_webhook_routes WHERE agent = ?", (agent,)).fetchone()
                if owner is not None and owner["companion"] != companion:
                    moved.append((agent, owner["companion"]))
            db.execute("DELETE FROM companion_webhook_routes WHERE companion = ?", (companion,))
            db.executemany("INSERT INTO companion_webhook_routes(agent, companion, key_id) VALUES (?, ?, ?) "
                           "ON CONFLICT(agent) DO UPDATE SET companion = excluded.companion, key_id = excluded.key_id", claims)
            return [agent for agent, _, _ in claims], refused, moved

        try:
            if (stream := self._streams.get(companion)) is None:
                raise CompanionError("Open the companion event stream first.", 409)
            if (payload.keys() != {"routes"} or not isinstance(routes, list) or len(agents) != len(routes)
                    or len(set(agents)) != len(agents) or not all(route.keys() <= {"agent", "key"} for route in routes)):
                raise CompanionError("Send valid webhook routes with paired agent keys.")
        except CompanionError as exc:
            audit("refused", agents, exc.audit_detail)
            raise

        accepted, refused, moved = self.store.tx(claim)
        stream.webhook_agents = frozenset(accepted)
        for agent in refused:
            audit("refused", [agent], "Use the active paired key for this route.")
        if refused and not accepted:
            raise WebhookRoutesRefused(refused)
        audit("ok", accepted)
        for agent, previous in moved:
            if (old_stream := self._streams.get(previous)) is not None:
                old_stream.webhook_agents -= {agent}
            audit("replaced", [agent], f"Previous companion {previous}.")
        return {"ok": True, "accepted": accepted, "refused": refused}

    def _webhook_route(self, agent: str) -> tuple[str, str] | None:
        row = self.store.one("SELECT companion, key_id FROM companion_webhook_routes WHERE agent = ?", (agent,))
        return (row["companion"], row["key_id"]) if row is not None else None

    def _webhook_wake(self, agent: str, cursor: int, handle: str, kind: str, _data: dict[str, Any], _at: float) -> None:
        if kind != "message":
            return
        route = self._webhook_route(agent)
        if route is None:
            return
        companion, key_id = route
        if (row := self.core.inbox.handle(handle)) and (
            row["meta"].get("local_wake_companion") == companion or row["meta"].get("session_app_wake")
        ):
            return

        def dropped(detail: str) -> None:
            self.audit.record(origin="core", source=agent, client="core", destination="core",
                              action="companion_webhook_wake", outcome="dropped", target=companion,
                              ref=self.core.inbox.message_id(cursor), detail=detail)

        if (stream := self._streams.get(companion)) is None or agent not in stream.webhook_agents:
            dropped(OFFLINE)
            return
        if stream.events.full() or len(stream.webhook_tasks) >= stream.events.maxsize:
            dropped("Companion busy.")
            return

        async def wake() -> None:
            if agent not in stream.webhook_agents or self._webhook_route(agent) != route:
                return
            tools = self.core.cfg.key_tools.get(agent)
            if tools is not None and "inbox" not in tools:
                return
            scopes = self.core.cfg.key_scopes.get(agent)
            item = self.core.inbox.item(cursor, scopes=scopes)
            if item is None or item["owner"] != agent or item["handle"] != handle or item["kind"] != "message":
                return
            if not isinstance(item.get("from"), dict) or not isinstance(item.get("text"), str):
                return
            if (row := self.core.inbox.handle(handle)) is None:
                return
            root = self.core.inbox.thread_root(row)
            root_scope = f"project:{root['project']}" if root["project"] is not None else "general"
            conversation = root["handle"] if scopes is None or "*" in scopes or root_scope in scopes else handle
            args = {"agent": agent, "conversation": conversation, "handle": handle,
                    "message_id": item["message_id"], "from": item["from"],
                    "subject": item.get("subject") or "", "text": item["text"]}
            if stream.events.full():
                dropped("Companion busy.")
                return
            try:
                self.core.provenance.delivered(agent, (item,))
                await self.invoke(companion, "webhook", "wake", args, timeout_s=WEBHOOK_WAKE_TIMEOUT_S, webhook_route=(agent, key_id))
            except CompanionError:
                dropped("Webhook delivery failed.")

        def settled(task: asyncio.Task[Any]) -> None:
            stream.webhook_tasks.discard(task)
            if task.cancelled():
                dropped(OFFLINE)

        task = self.core.spawn(wake())
        stream.webhook_tasks.add(task)
        task.add_done_callback(settled)

    def has_session_claims(self) -> bool:
        return self.store.one("SELECT 1 FROM companion_session_owners WHERE expires_at > ? LIMIT 1", (self.store.clock(),)) is not None

    def session_routes(self) -> dict[str, str]:
        return session_routes(self.store)

    def bind_session_app(self, agent: str, companion_id: str, *, source: str) -> None:
        from .companion.caps._session_apps import APP_CAPS

        capability = APP_CAPS.get(agent)
        if capability is None or not any(
            device["id"] == companion_id and capability in (*device["capabilities"], *device.get("pending_capabilities", []))
            for device in self.list()
        ):
            raise CompanionError("Choose a paired device with the agent's capability.")
        if "prompt" not in (self.actions(companion_id, capability) or ()):
            self.grant(companion_id, [capability], origin="approval", source=source, client="owner")
        self.store.x("INSERT INTO settings(key, value, updated_at, updated_by) VALUES (?, ?, ?, ?) "
                     "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at, "
                     "updated_by = excluded.updated_by", (f"session.route.{agent}", companion_id, self.store.clock(), source))
        self.core.changed()

    def session_owner(self, harness: str, session: str) -> str | None:
        row = self.store.one("SELECT companion FROM companion_session_owners WHERE harness = ? AND session = ? AND expires_at > ?",
                             (harness, session, self.store.clock()))
        return row["companion"] if row else None

    def claim_session(self, companion: str, harness: str, session: str, ttl: float, *, ending: bool) -> None:
        now = self.store.clock()
        self.store.n("DELETE FROM companion_session_owners WHERE expires_at <= ?", (now,))
        if ending:
            if (owner := self.session_owner(harness, session)) is None:
                return
            claimed = owner == companion
        else:
            claimed = self.store.n(
                "INSERT INTO companion_session_owners(harness, session, companion, expires_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(harness, session) DO UPDATE SET expires_at = excluded.expires_at "
                "WHERE companion_session_owners.companion = excluded.companion", (harness, session, companion, now + ttl))
        if not claimed:
            raise CompanionError("Local session belongs to another companion.", 409)

    def revoke(self, companion_id: str, *, origin: str, source: str, client: str) -> bool:
        def revoke(db: sqlite3.Connection) -> bool:
            if not db.execute("UPDATE companions SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
                              (self.store.clock(), companion_id)).rowcount:
                return False
            db.execute("DELETE FROM companion_session_owners WHERE companion = ?", (companion_id,))
            db.execute("DELETE FROM companion_webhook_routes WHERE companion = ?", (companion_id,))
            return True

        if not self.store.tx(revoke):
            return False
        if (stream := self._streams.get(companion_id)) is not None:
            self._close(companion_id, stream, "revoked")
        for problem in self.problems(companion_id):
            self.problem(companion_id, problem, False)
        self.audit.record(origin=origin, source=source, client=client, destination="core", action="companion_revoke",
                          outcome="ok", target=companion_id)
        return True

    async def events(self, companion_id: str, heartbeat_s: float) -> AsyncIterator[tuple[str, str]]:
        def touch() -> bool:
            return bool(self.store.n("UPDATE companions SET last_seen = ? WHERE id = ? AND revoked_at IS NULL",
                                     (self.store.clock(), companion_id)))

        if not touch():
            yield "revoked", "{}"
            return
        if (old := self._streams.get(companion_id)) is not None:
            self._close(companion_id, old, "closed")
        stream = self._streams[companion_id] = Stream()
        loop = asyncio.get_running_loop()
        next_ping = loop.time() + heartbeat_s
        try:
            yield "ping", "{}"
            while True:
                if loop.time() >= next_ping and self._streams.get(companion_id) is stream:
                    event, data, job_id = ("ping" if touch() else "revoked"), "{}", None
                    next_ping = loop.time() + heartbeat_s
                else:
                    try:
                        async with asyncio.timeout_at(next_ping):
                            event, data, job_id = await stream.events.get()
                    except TimeoutError:
                        continue
                if job_id is not None:
                    if (job := self._jobs.get(job_id)) is None or job.future.done():
                        continue
                    if job.webhook_route is not None:
                        agent, key_id = job.webhook_route
                        if self._webhook_route(agent) != (companion_id, key_id):
                            job.future.set_exception(CompanionError("The webhook route changed."))
                            continue
                if event != "closed":
                    yield event, data
                if event in ("closed", "revoked"):
                    return
        finally:
            self._close(companion_id, stream, "closed")

    def actions(self, companion_id: str, capability: str) -> tuple[str, ...] | None:
        row = self.store.one("SELECT capabilities FROM companions WHERE id = ? AND revoked_at IS NULL", (companion_id,))
        if row is None:
            return None
        return tuple(spec["name"] for cap in json.loads(row["capabilities"]) if cap["id"] == capability
                     for spec in cap["actions"])

    async def invoke(self, companion_id: str, capability: str, action: str, args: dict[str, Any], timeout_s: float = 30,
                     on_progress: Progress | None = None, *, principal: Principal | None = None,
                     webhook_route: tuple[str, str] | None = None) -> dict[str, Any]:
        target = companion_id if COMPANION_ID.fullmatch(companion_id) else None
        ref, outcome, job_id = None, "refused", None
        try:
            if not 0 < timeout_s <= MAX_TIMEOUT_S:
                raise CompanionError(f"Choose a companion timeout between 0 and {MAX_TIMEOUT_S} seconds.")
            stream = self._streams.get(companion_id)
            if stream is None:
                raise CompanionError(OFFLINE)
            actions = self.actions(companion_id, capability)
            if actions is None:
                raise CompanionError(OFFLINE)
            if action not in actions:
                raise CompanionError("Companion action unavailable.")
            ref = f"{capability}.{action}"
            if stream.events.full():
                raise CompanionError("Companion busy.")
            new_id = "cj_" + secrets.token_hex(16)
            try:
                data = json.dumps({"job_id": new_id, "capability": capability, "action": action, "args": args},
                                  separators=(",", ":"), allow_nan=False)
            except (ValueError, TypeError, RecursionError):
                raise CompanionError("Invalid companion action arguments.") from None
            future = asyncio.get_running_loop().create_future()
            job_id = new_id
            self._jobs[job_id] = Job(companion_id, capability, action, stream, future, on_progress, webhook_route)
            stream.events.put_nowait(("job", data, job_id))
            outcome = "failed"
            result = await asyncio.wait_for(future, timeout_s)
            outcome = "ok"
            return result
        except TimeoutError:
            raise CompanionError("Companion action timed out.") from None
        finally:
            if job_id is not None:
                self._jobs.pop(job_id, None)
            self.audit.record(origin=principal.origin if principal else "core", source=principal.source if principal else "core",
                              client=principal.client_id if principal else "core", destination="core", action="companion_invoke",
                              outcome=outcome, target=target, ref=ref)

    def _job(self, companion_id: str, body: dict[str, Any]) -> Job:
        if not self.paired(companion_id):
            raise CompanionError(DISCONNECTED, 401)
        job_id = body.get("job_id")
        job = self._jobs.get(job_id) if isinstance(job_id, str) else None
        if job is None or job.companion_id != companion_id or job.future.done():
            raise CompanionError(UNKNOWN_JOB, 404)
        return job

    async def result(self, companion_id: str, body: dict[str, Any]) -> None:
        now = self.store.clock()
        ident = body.get("job_id")
        final = ("progress" not in body and type(body.get("ok")) is bool
                 and (body["ok"] is False or isinstance(body.get("result"), dict)))
        receipt = (companion_id, ident) if isinstance(ident, str) and final else None
        while self._receipts and next(iter(self._receipts.values()))[0] <= now:
            del self._receipts[next(iter(self._receipts))]
        if receipt is not None and (stored := self._receipts.get(receipt)):
            if not self.paired(companion_id):
                raise CompanionError(DISCONNECTED, 401)
            if sha(dumps(body)) != stored[1]:
                raise CompanionError("Companion result already recorded.", 409)
            return
        job = self._job(companion_id, body)
        if "progress" in body:
            if not isinstance(data := body["progress"], dict) or "ok" in body:
                raise CompanionError("Invalid companion progress.")
            if job.progress is not None:
                try:
                    if inspect.isawaitable(done := job.progress(data)):
                        await done
                except Exception:
                    raise CompanionError("Companion progress failed.", 500) from None
        elif body.get("ok") is True and isinstance(result := body.get("result"), dict):
            if (job.capability, job.action) != ("drop", "get"):
                try:
                    size = len(json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8"))
                except (ValueError, RecursionError):
                    raise CompanionError("Invalid companion result.") from None
                if size > DEVICE_OUTPUT_LIMIT:
                    exc = CompanionError(DEVICE_OUTPUT_ERROR, 413, audit_ref=f"{job.capability}.{job.action}")
                    job.future.set_exception(exc)
                    raise exc
            job.future.set_result(result)
        elif body.get("ok") is False:
            error = body.get("error")
            safe = isinstance(error, str) and 0 < len(error) <= 200 and error.isprintable()
            job.future.set_exception(DeviceActionError(error, companion_id) if safe else CompanionError(FAILED))
        else:
            raise CompanionError("Invalid companion result.")
        if receipt is not None:
            if len(self._receipts) >= RESULT_RECEIPT_LIMIT:
                del self._receipts[next(iter(self._receipts))]
            self._receipts[receipt] = (now + RESULT_RECEIPT_S, sha(dumps(body)))

    def register_claim(self, kind: str, handler: Claim, *, capability: str | None = None, action: str | None = None) -> None:
        if kind in self._claims:
            raise ValueError("Companion claim kind already registered.")
        self._claims[kind] = handler, capability, action

    async def claim(self, principal: Principal, body: dict[str, Any]) -> dict[str, Any]:
        kind = body.get("kind")
        registration = self._claims.get(kind) if isinstance(kind, str) else None
        if registration is None:
            raise CompanionError("Unknown companion claim.", 404)
        companion_id = principal.client_id.removeprefix("companion:")
        job = self._job(companion_id, body)
        handler, capability, action = registration
        if (capability is not None and capability != job.capability) or (action is not None and action != job.action):
            raise CompanionError("Unknown companion claim.", 404)
        if not isinstance(payload := body.get("payload"), dict):
            raise CompanionError("Invalid companion claim.")
        task = asyncio.create_task(handler(principal, payload))
        try:
            done, _ = await asyncio.wait((task, job.future), return_when=asyncio.FIRST_COMPLETED)
            if job.future in done:
                raise CompanionError(UNKNOWN_JOB, 404)
            try:
                result = task.result()
            except Exception:
                raise CompanionError("Companion claim failed.") from None
            self.audit.record(origin="companion", source=companion_id, client=principal.client_id, destination="core",
                              action="companion_claim", outcome="ok", target=companion_id, ref=kind)
            return result
        finally:
            if not task.done():
                task.cancel()
            with contextlib.suppress(Exception, asyncio.CancelledError):
                await task

    def register_event(self, kind: str, handler: Event, *, capability: str) -> None:
        if not kind or len(kind) > 96 or not SLUG.fullmatch(capability) or kind in self._events:
            raise ValueError("Invalid or duplicate companion event kind.")
        self._events[kind] = capability, handler

    async def emit(self, principal: Principal, body: dict[str, Any]) -> dict[str, Any]:
        companion_id = principal.client_id.removeprefix("companion:")
        row = self.store.one("SELECT capabilities FROM companions WHERE id = ? AND revoked_at IS NULL", (companion_id,))
        if row is None:
            raise CompanionError(DISCONNECTED, 401)
        capability, kind = body.get("capability"), body.get("kind")
        if not any(cap["id"] == capability for cap in json.loads(row["capabilities"])):
            raise CompanionError("Companion capability unavailable.", 403)
        registration = self._events.get(kind) if isinstance(kind, str) else None
        if registration is None or registration[0] != capability:
            raise CompanionError("Unknown companion event.", 404)
        try:
            payload = body.get("payload")
            if not isinstance(payload, dict):
                raise ValueError
            size = len(json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8"))
        except (ValueError, RecursionError):
            raise CompanionError("Invalid companion event.") from None
        if kind == MEMORY_SYNC_EVENT and size > MEMORY_FRAME_LIMIT:
            raise CompanionError("Send up to 128 KiB per memory sync event.", 413)
        if kind != MEMORY_SYNC_EVENT and size > COMPANION_EMIT_LIMIT:
            raise CompanionError("Companion event payloads are limited to 16 KiB.", 413)
        try:
            out = await registration[1](principal, payload)
            return out if out is not None else {"ok": True}
        except CompanionError:
            raise
        except Exception:
            raise CompanionError("Companion event failed.") from None
