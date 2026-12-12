"""Routing state and command grammar shared by chat transports."""
from __future__ import annotations

import contextlib
import difflib
import json
import logging
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from sqlite3 import Connection
from typing import Any

from .i18n import t
from .notice_title import NoticeTitle
from .store import Store
from .targets import NOT_TARGETS, parse as parse_address

COMMAND_DESCRIPTIONS = {
    "use": "owner.chat.command.use",
    "who": "owner.chat.command.who",
    "agents": "owner.chat.command.agents",
}
CHAT_WAKE_TTL_S = 15 * 60
TRANSPORT_FAILURE_S = 120
WAKE_RETRY_S = 60
WAKE_RETRY_TTL_S = 6 * 3600
CHANNEL_NOTICE_COOLDOWN_S = 3600
CHANNEL_NOTICE_TTL_S = 86400
CHANNEL_NOTICE_SCHEMA = """CREATE TABLE IF NOT EXISTS chat_notice_expiries (
 key TEXT PRIMARY KEY, expires_at REAL NOT NULL, paused_root TEXT);"""
log = logging.getLogger(__name__)


def problem_key(block: str, space: str, kind: str) -> str:
    return f"chat:{block}:{space}:{kind}"


def channel_notice(core: Any, key: str, subject: str, text: str, *,
                   project: str | None = None, ttl_s: int = CHANNEL_NOTICE_TTL_S, paused_root: str | None = None) -> bool:
    now = core.clock()
    prior = core.store.one("SELECT COALESCE(h.created_at, n.at) AS sent_at FROM owner_notices n "
                           "LEFT JOIN handles h ON h.handle=n.handle WHERE n.key=?", (key,))
    if prior and now - prior["sent_at"] < CHANNEL_NOTICE_COOLDOWN_S:
        return False
    prune_channel_notices(core, key=key)
    if not core.owner_notice(key, subject, text, project=project):
        return False
    core.store.x("INSERT OR REPLACE INTO chat_notice_expiries VALUES (?,?,?)", (key, now + ttl_s, paused_root))
    return True


def prune_channel_notices(core: Any, *, key: str | None = None) -> None:
    rows = core.store.q("""SELECT key FROM chat_notice_expiries WHERE (? IS NULL OR key=?)
        AND (expires_at<=? OR (paused_root IS NOT NULL AND NOT EXISTS
             (SELECT 1 FROM conversation_turns WHERE root=paused_root AND paused_at IS NOT NULL)))""", (key, key, core.clock()))
    for row in rows:
        core.owner_notice_clear(row["key"])
        core.store.x("DELETE FROM chat_notice_expiries WHERE key=?", (row["key"],))


def wake_outcome(result: dict[str, Any]) -> str:
    if result.get("outcome") == "ambiguous":
        return "ambiguous"
    status = result.get("status")
    if (result.get("fired") is False or result.get("woke") is False
            or result.get("pending") or isinstance(status, str) and status.startswith(("pending", "queued"))):
        return "queued"
    return "ok"


@dataclass
class TransportHealth:
    core: Any
    block: str
    space: str
    operation: str
    last_success: float | None = None
    error_since: float | None = None
    degraded: bool = False

    def success(self) -> None:
        if self.last_success is None or self.degraded:
            self.core.owner_notice_clear(problem_key(self.block, self.space, self.operation))
        self.last_success = self.core.clock()
        self.error_since = None
        self.degraded = False

    def failure(self) -> None:
        now = self.core.clock()
        if self.error_since is None:
            self.error_since = now
        if not self.degraded and now - self.error_since >= TRANSPORT_FAILURE_S:
            self.degraded = True
            self.core.owner_notice(problem_key(self.block, self.space, self.operation), NoticeTitle("transportDelayed", f"{self.block} {self.operation} delayed", block=self.block, operation=self.operation),
                                   f"{self.block} {self.operation} has failed for {self.space}. Check the connection.")

    def status(self) -> dict[str, Any]:
        return {"last_success": self.last_success, "error_since": self.error_since, "degraded": self.degraded}


def relay_handle(item: dict[str, Any]) -> str | None:
    data = item.get("data")
    if not isinstance(data, dict):
        data = item
    handle = (data.get("in_reply_to") if item.get("kind") == "message" else None) or item.get("handle")
    return handle if isinstance(handle, str) else None


@contextlib.contextmanager
def relay_followup(block: str, handle: str) -> Iterator[None]:
    try:
        yield
    except Exception as exc:
        log.warning("%s relay follow-up failed for %s (%s)", block, handle, type(exc).__name__)


async def relay_batch(core: Any, owner: str, reader: str, relay: Any, *, on_error: Callable[[dict[str, Any]], None] | None = None) -> None:
    batch = await core.inbox.wait(owner=owner, timeout=60, reader=reader, advance=False)
    for item in batch.get("items", []):
        cursor = item["cursor"]
        if not core.store.one("SELECT 1 FROM chat_relay_receipts WHERE reader=? AND cursor=?", (reader, cursor)):
            try:
                result = await relay(item)
            except Exception as exc:
                log.warning("%s stopped relaying inbox item %s (%s)", reader, cursor, type(exc).__name__)
                if on_error is not None:
                    with relay_followup(reader, str(cursor)):
                        on_error(item)
                result = "error"
            core.store.x("INSERT INTO chat_relay_receipts VALUES (?,?,?)", (reader, cursor, result or "ignored"))
        core.inbox.ack(reader, cursor)
        core.store.x("DELETE FROM chat_relay_receipts WHERE reader=? AND cursor<=?", (reader, cursor))


@dataclass(frozen=True)
class ChannelCaps:
    dm: bool
    groups: bool
    threads: bool
    mentions: bool
    native_commands: str | None
    edit: bool
    reactions: bool
    attachments_in: bool
    attachments_out: bool
    typing: bool
    persona: bool
    owner_only: bool
    max_text: int

    @property
    def direct_only(self) -> bool:
        return self.dm and not self.groups


def use_for(block: Any, space: str, chat: str, dm: bool, *, mode: str | None = None) -> str:
    caps = block.caps
    if caps.direct_only or dm:
        return "assistant"
    if mode is None:
        mode = block.core.modes.policy(block.name, space, chat, include_route=False)[0]
    if mode in ("watch", "triage"):
        return "watcher"
    return "coordinator" if mode in ("assist", "work") else "off"


@dataclass(frozen=True)
class OneOff:
    name: str
    rest: str


@dataclass(frozen=True)
class Use:
    name: str
    scope: str = ""


@dataclass(frozen=True)
class Who:
    pass


@dataclass(frozen=True)
class Agents:
    pass


@dataclass(frozen=True)
class Literal:
    text: str


Command = OneOff | Use | Who | Agents | Literal
_ONE_OFF = re.compile(r"^@([^\s]+)(?:\s+|$)")
_SLASH = re.compile(r"^/([a-z]+)(?:@([\w]+))?(?=\s|$)", re.I)
LEGACY_SLUG = re.compile(r"\s*([A-Za-z0-9][A-Za-z0-9-]{0,39})(?:[:,]|\s+|$)")


def parse_command(text: str, *, native: str | None, bot_handle: str | None = None) -> Command | None:
    if native != "slack":
        if text.startswith("//"):
            return Literal(text[1:])
        if m := _ONE_OFF.match(text):
            return OneOff(m[1], text[m.end():])
        if not (m := _SLASH.match(text)):
            return None
        if m[2] and (native != "telegram" or not bot_handle or m[2].casefold() != bot_handle.lstrip("@").casefold()):
            return None
        verb, arg = m[1].casefold(), text[m.end():].lstrip()
    else:
        if not (m := re.match(r"^\s*(\S+)\s*", text)):
            return None
        verb, arg = m[1].casefold(), text[m.end():]
        if verb == "send" and arg.startswith("/"):
            return Literal(arg)
    if verb == "use":
        return Use(arg.strip())
    if verb == "who" and not arg.strip():
        return Who()
    if verb == "agents" and not arg.strip():
        return Agents()
    return None


@dataclass(frozen=True)
class Hit:
    slug: str


@dataclass(frozen=True)
class Ambiguous:
    names: tuple[str, ...]


@dataclass(frozen=True)
class Miss:
    pass


def resolve_name(name: str, candidates: dict[str, dict[str, Any]]) -> Hit | Ambiguous | Miss:
    def normalize(value: str) -> str:
        return "".join(c for c in value.casefold() if c.isalnum())

    key = normalize(name)
    if not key:
        return Miss()
    choices = [(slug, row.get("name") or slug, row.get("address") or slug) for slug, row in candidates.items()]

    def result(matches: list[tuple[str, str, str]]) -> Hit | Ambiguous | Miss:
        by_target = {}
        for slug, label, address in matches:
            by_target.setdefault(address, (slug, label))
        if not by_target:
            return Miss()
        if len(by_target) == 1:
            return Hit(next(iter(by_target.values()))[0])
        counts: dict[str, int] = {}
        for _, label in by_target.values():
            counts[label] = counts.get(label, 0) + 1
        labels = [label if counts[label] == 1 else slug for slug, label in by_target.values()]
        return Ambiguous(tuple(sorted(labels, key=str.casefold)[:5]))

    exact = [row for row in choices if key == normalize(row[0])]
    if not exact:
        exact = [row for row in choices if key == normalize(row[1])]
    if exact:
        return result(exact)
    if len(key) >= 2:
        prefix = [row for row in choices if any(normalize(s).startswith(key) for s in row[:2])]
        if prefix:
            return result(prefix)
    return result([row for row in choices if any(difflib.SequenceMatcher(None, key, normalize(s)).ratio() >= 0.75 for s in row[:2])])


SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_mains (
 block TEXT NOT NULL, space TEXT NOT NULL, chat TEXT NOT NULL, target TEXT NOT NULL, set_by TEXT NOT NULL, at REAL NOT NULL,
 PRIMARY KEY (block, space, chat));
CREATE TABLE IF NOT EXISTS chat_conversations (
 block TEXT NOT NULL, space TEXT NOT NULL, chat TEXT NOT NULL, scope TEXT NOT NULL, target TEXT NOT NULL, handle TEXT NOT NULL, at REAL NOT NULL,
 PRIMARY KEY (block, space, chat, scope, target));
CREATE TABLE IF NOT EXISTS chat_wakes (
 handle TEXT PRIMARY KEY, cursor INTEGER NOT NULL, open INTEGER NOT NULL, claimed_at REAL, pending_cursor INTEGER);
CREATE TABLE IF NOT EXISTS chat_wake_retries (
 block TEXT NOT NULL, handle TEXT PRIMARY KEY, cursor INTEGER NOT NULL, at REAL NOT NULL, retry_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS chat_relay_receipts (
 reader TEXT NOT NULL, cursor INTEGER NOT NULL, disposition TEXT NOT NULL, PRIMARY KEY (reader, cursor));
CREATE TABLE IF NOT EXISTS chat_notices (
 block TEXT NOT NULL, space TEXT NOT NULL, chat TEXT NOT NULL, kind TEXT NOT NULL, at REAL NOT NULL,
 PRIMARY KEY (block, space, chat, kind));
CREATE TABLE IF NOT EXISTS chat_channels (
 block TEXT NOT NULL, space TEXT NOT NULL, chat TEXT NOT NULL, name TEXT, dm INTEGER NOT NULL, at REAL NOT NULL,
 PRIMARY KEY (block, space, chat));
CREATE TABLE IF NOT EXISTS chat_pending (
 block TEXT NOT NULL, space TEXT NOT NULL, chat TEXT NOT NULL, message TEXT NOT NULL,
 payload TEXT NOT NULL, at REAL NOT NULL, retry_at REAL NOT NULL,
 PRIMARY KEY (block, space, chat, message));
"""


def migrate_sent(db: Connection, table: str) -> None:
    columns = {r["name"] for r in db.execute(f"PRAGMA table_info({table})")}
    if columns and "target" not in columns:
        db.execute(f"ALTER TABLE {table} ADD COLUMN target TEXT")


def migrate(store: Store) -> None:
    with store._lock:
        store.db.executescript(SCHEMA)
        columns = {r["name"] for r in store.db.execute("PRAGMA table_info(chat_wakes)")}
        if "claimed_at" not in columns:
            store.db.execute("ALTER TABLE chat_wakes ADD COLUMN claimed_at REAL")
        if "pending_cursor" not in columns:
            store.db.execute("ALTER TABLE chat_wakes ADD COLUMN pending_cursor INTEGER")
        migrate_sent(store.db, "chat_sent")


class RoutingStore:
    def __init__(self, store: Store):
        self.store = store

    def claim_wake(self, handle: str, cursor: int) -> bool:
        now = self.store.clock()

        def claim(db: Connection) -> bool:
            if db.execute(
                "INSERT INTO chat_wakes (handle, cursor, open, claimed_at) VALUES (?,?,1,?) ON CONFLICT(handle) "
                "DO UPDATE SET cursor=excluded.cursor, open=1, claimed_at=excluded.claimed_at "
                "WHERE chat_wakes.cursor<excluded.cursor AND (chat_wakes.open=0 OR chat_wakes.claimed_at IS NULL OR chat_wakes.claimed_at<=?)",
                (handle, cursor, now, now - CHAT_WAKE_TTL_S),
            ).rowcount:
                return True
            db.execute(
                "UPDATE chat_wakes SET pending_cursor=? WHERE handle=? AND cursor<? AND COALESCE(pending_cursor, cursor)<?",
                (cursor, handle, cursor, cursor),
            )
            return False

        return self.store.tx(claim)

    def finish_wake(self, handle: str, through: int | None = None, *, retry_failed: bool = True) -> int | None:
        row = self.store.one(
            "UPDATE chat_wakes SET open=0 WHERE handle=? AND open=1 AND (? IS NULL OR cursor<=?) "
            "RETURNING cursor, CASE WHEN pending_cursor>cursor THEN pending_cursor END AS pending",
            (handle, through, through),
        )
        if not retry_failed and through is not None:
            self.drop_wake_retry(handle, through)
        elif row and through == row["cursor"]:
            address = self.store.one("SELECT COALESCE(json_extract(meta, '$.chat_wake_block'), destination) AS block FROM handles WHERE handle=?",
                                     (handle,))
            if address:
                self._queue_wake(address["block"], handle, through)
        return row["pending"] if row else None

    async def add_event(self, inbox: Any, handle: str, kind: str, item: dict[str, Any]) -> int:
        prior = self.store.one("SELECT id FROM inbox WHERE handle=? AND kind=? AND json_extract(data, '$.event_id')=?",
                               (handle, kind, item["event_id"]))
        return prior["id"] if prior else await inbox.add(handle, kind, item)

    async def wake(self, core: Any, principal: Any, block: str, space: str, handle: str, cursor: int) -> dict[str, Any]:
        try:
            result = await core.wake_chat_item(principal, handle, cursor) or {}
        except Exception:
            self._queue_wake(block, handle, cursor)
            raise
        key = problem_key(block, space, "wake")
        if result.get("outcome") in ("ambiguous", "superseded") or result.get("wake_queued"):
            self.drop_wake_retry(handle, cursor)
        elif result.get("fired") is False and not result.get("already_fired"):
            self._queue_wake(block, handle, cursor)
            channel_notice(core, key, NoticeTitle("wakePending", f"{block} agent wake pending", block=block),
                           f"Agent work in {block} space {space} waits for a wake. Handle {handle}.", ttl_s=WAKE_RETRY_TTL_S)
        elif result.get("fired") is True or result.get("woke") is True:
            self.store.x("DELETE FROM chat_wake_retries WHERE handle=? AND cursor<=?", (handle, cursor))
            core.owner_notice_clear(key)
        return result

    def notice_ambiguous_wake(self, core: Any, record: dict[str, Any], item: dict[str, Any]) -> None:
        sender = item["from"]
        if space := sender.get("space") or sender.get("workspace"):
            block = record["meta"].get("chat_wake_block") or record["destination"]
            channel_notice(core, problem_key(block, space, "wake_ambiguous"), NoticeTitle("wakeUnconfirmed", f"{block} agent wake unconfirmed", block=block),
                           f"The wake for {block} space {space} and handle {record['handle']} could not be confirmed. Check the agent inbox.",
                           project=record["project"])

    def _queue_wake(self, block: str, handle: str, cursor: int) -> None:
        now = self.store.clock()
        self.store.x("""INSERT INTO chat_wake_retries VALUES (?,?,?,?,?) ON CONFLICT(handle)
                      DO UPDATE SET cursor=excluded.cursor, at=excluded.at, retry_at=excluded.retry_at
                      WHERE chat_wake_retries.cursor<excluded.cursor""", (block, handle, cursor, now, now + WAKE_RETRY_S))

    def wake_retries(self, block: str) -> list[Any]:
        now = self.store.clock()
        self.store.x("DELETE FROM chat_wake_retries WHERE block=? AND at<=?", (block, now - WAKE_RETRY_TTL_S))
        return self.store.q("SELECT handle,cursor FROM chat_wake_retries WHERE block=? AND retry_at<=? ORDER BY at", (block, now))

    async def retry_wake(self, core: Any, principal: Any, block: str, space: str, handle: str, cursor: int) -> None:
        if not self.store.n("UPDATE chat_wake_retries SET retry_at=? WHERE handle=? AND cursor=? AND retry_at<=?",
                            (self.store.clock() + WAKE_RETRY_S, handle, cursor, self.store.clock())):
            return
        current = self.store.one("SELECT cursor,open FROM chat_wakes WHERE handle=?", (handle,))
        if current and (current["cursor"] > cursor or current["open"]):
            self.drop_wake_retry(handle, cursor)
            return
        # Let claim_wake admit this failed cursor while keeping older items ineligible.
        self.store.n("UPDATE chat_wakes SET cursor=cursor-1 WHERE handle=? AND cursor=? AND open=0", (handle, cursor))
        result = await self.wake(core, principal, block, space, handle, cursor)
        if not result:
            self.drop_wake_retry(handle, cursor)

    def drop_wake_retry(self, handle: str, cursor: int) -> None:
        self.store.x("DELETE FROM chat_wake_retries WHERE handle=? AND cursor=?", (handle, cursor))

    def main(self, block: str, space: str, chat: str) -> str | None:
        row = self.store.one("SELECT target FROM chat_mains WHERE block=? AND space=? AND chat=?", (block, space, chat))
        return row["target"] if row else None

    def set_main(self, block: str, space: str, chat: str, target: str, set_by: str) -> None:
        if target:
            self.store.x("INSERT OR REPLACE INTO chat_mains VALUES (?,?,?,?,?,?)", (block, space, chat, target, set_by, self.store.clock()))
        else:
            self.store.x("DELETE FROM chat_mains WHERE block=? AND space=? AND chat=?", (block, space, chat))

    def conversation(self, block: str, space: str, chat: str, scope: str, target: str) -> str | None:
        row = self.store.one("SELECT handle FROM chat_conversations WHERE block=? AND space=? AND chat=? AND scope=? AND target=?",
                             (block, space, chat, scope, target))
        return row["handle"] if row else None

    def set_conversation(self, block: str, space: str, chat: str, scope: str, target: str, handle: str) -> None:
        self.store.x("INSERT OR REPLACE INTO chat_conversations VALUES (?,?,?,?,?,?,?)",
                     (block, space, chat, scope, target, handle, self.store.clock()))

    def notice(self, block: str, space: str, chat: str, kind: str, window: float | None = None) -> bool:
        now = self.store.clock()
        return bool(self.store.n(
            "INSERT INTO chat_notices VALUES (?,?,?,?,?) ON CONFLICT(block,space,chat,kind) "
            "DO UPDATE SET at=excluded.at WHERE chat_notices.at <= ?",
            (block, space, chat, kind, now, now - window if window is not None else None)))

    def clear_notice(self, block: str, space: str, chat: str, kind: str) -> None:
        self.store.x("DELETE FROM chat_notices WHERE block=? AND space=? AND chat=? AND kind=?", (block, space, chat, kind))

    def observe_chat(self, block: str, space: str, chat: str, name: str | None, dm: bool) -> None:
        self.store.x("INSERT INTO chat_channels VALUES (?,?,?,?,?,?) ON CONFLICT(block,space,chat) DO UPDATE SET "
                     "name=COALESCE(excluded.name,chat_channels.name), dm=excluded.dm, at=excluded.at",
                     (block, space, chat, name, int(dm), self.store.clock()))

    def queue(self, block: str, space: str, chat: str, message: str, payload: dict[str, Any]) -> None:
        now = self.store.clock()
        self.store.x("INSERT OR IGNORE INTO chat_pending VALUES (?,?,?,?,?,?,?)",
                     (block, space, chat, message, json.dumps(payload), now, now + 60))

    def pending(self, block: str):
        now = self.store.clock()
        self.store.x("DELETE FROM chat_pending WHERE block=? AND at<=?", (block, now - 6 * 3600))
        for row in self.store.q("SELECT * FROM chat_pending WHERE block=? AND retry_at<=? ORDER BY at", (block, now)):
            self.store.x("UPDATE chat_pending SET retry_at=? WHERE block=? AND space=? AND chat=? AND message=?",
                         (now + 60, block, row["space"], row["chat"], row["message"]))
            yield row, json.loads(row["payload"])

    def dequeue(self, block: str, space: str, chat: str, message: str) -> None:
        self.store.x("DELETE FROM chat_pending WHERE block=? AND space=? AND chat=? AND message=?", (block, space, chat, message))


@dataclass(frozen=True)
class Selection:
    target: str | None
    level: str | None


def target_for(core: Any, candidates: dict[str, dict[str, Any]], selector: str | None) -> dict[str, Any] | None:
    if not selector:
        return None
    target = candidates.get(selector) or next((t for t in candidates.values() if t["address"] == selector), None)
    if target is not None:
        return target
    if selector.startswith("agent:") and (agent := selector[6:]) in core.known_agents():
        return {"address": selector, "block": "agent", "kind": "agent", "id": agent, "name": core.agents.label(agent)}
    if (address := parse_address(selector, core.blocks)) and address.id and (block := core.blocks.get(address.block)):
        if block.verb("send") and any(kind.kind == address.kind for kind in block.manifest.targets):
            return {"address": str(address), "block": address.block, "kind": address.kind, "id": address.id}
    return None


def resolve_target(core: Any, *, block: str, space: str, chat: str = "", candidates: dict[str, dict[str, Any]],
                   explicit: str | None = None, reply: str | None = None, sticky: str | None = None,
                   default_target: str | None = None, project: str | None = None) -> Selection:
    provider = core.blocks.get(block)
    if (caps := getattr(provider, "caps", None)) and caps.direct_only:
        chat = ""
    store = RoutingStore(core.store)
    choices = ((explicit, "explicit"), (reply, "reply"), (sticky, "thread"),
               (store.main(block, space, chat) if chat else None, "chat"), (store.main(block, space, "") or default_target, "space"))
    for target, level in choices:
        if target:
            return Selection(target, level)
    destinations = core.route_destinations()
    if project:
        agent = getattr(getattr(provider, "principal", None), "source", block)
        route, _ = core.routes.resolve(destination=destinations, agent=agent, project=project)
        if route and route.project and (address := core.address_for_route(route)):
            return Selection(str(address), "project")
    route, _ = core.routes.resolve(destination=destinations, agent="", project=None)
    if route and (address := core.address_for_route(route)):
        return Selection(str(address), "instance")
    agents = core.known_agents()
    if len(agents) == 1:
        return Selection(f"agent:{agents[0]}", "instance")
    if credentials := getattr(core, "mailbox_credentials", None):
        connected = credentials() - NOT_TARGETS - {"owner"}
        if len(connected) == 1 and not any(t["kind"] not in ("agent", "project") for t in candidates.values()):
            return Selection(f"agent:{next(iter(connected))}", "instance")
    available = [agent for agent, labels in getattr(provider, "grants", {}).items()
                 if agent in agents and ("*" in labels or space in labels)]
    if len(available) == 1:
        return Selection(f"agent:{available[0]}", "instance")
    unique = {t.get("address") or slug: slug for slug, t in reversed(list(candidates.items())) if t["kind"] != "project"}
    if len(unique) == 1:
        return Selection(next(iter(unique.values())), "instance")
    return Selection(None, None)


def joined(names: list[str] | tuple[str, ...], key: str, *, locale: str) -> str:
    if len(names) < 2:
        return "".join(names)
    return t(key, locale=locale, first=t("owner.chat.listSeparator", locale=locale).join(names[:-1]), last=names[-1])


def ambiguous_answer(names: tuple[str, ...], *, locale: str) -> str:
    return t("owner.chat.ambiguous", locale=locale, names=joined(names, "owner.chat.listOr", locale=locale))


def no_route_answer(native: str | None, *, locale: str) -> str:
    cmd = "/swb use" if native == "slack" else "/use"
    return t("owner.chat.noRoute", locale=locale, command=cmd)


def away_answer(name: str, *, locale: str) -> str:
    return t("owner.chat.away", locale=locale, name=name)


def answer_command(command: Use | Who | Agents, *, candidates: dict[str, dict[str, Any]], main: Selection,
                   native: str | None, set_target: Any, name_for: Any, locale: str) -> str:
    if isinstance(command, Use):
        if command.name.casefold() == "default":
            main = set_target("")
            if not main.target:
                return no_route_answer(native, locale=locale)
            key = "owner.chat.restoredThread" if command.scope else "owner.chat.restoredHere"
            return t(key, locale=locale, name=name_for(main.target))
        match resolve_name(command.name, candidates):
            case Hit(slug):
                set_target(slug)
                key = "owner.chat.selectedThread" if command.scope else "owner.chat.selectedHere"
                return t(key, locale=locale, name=name_for(slug))
            case Ambiguous(names):
                return ambiguous_answer(names, locale=locale)
            case Miss():
                cmd = "/swb agents" if native == "slack" else "/agents"
                return t("owner.chat.sendAgents", locale=locale, command=cmd)
    if isinstance(command, Agents):
        names = sorted({str(t.get("name") or slug) for slug, t in candidates.items() if t.get("kind") != "project"}, key=str.casefold)
        if names:
            suffix = (t("owner.chat.currentAgent", locale=locale, name=name_for(main.target)) if main.target
                      else no_route_answer(native, locale=locale))
            return t("owner.chat.agentList", locale=locale, names=joined(names, "owner.chat.listAnd", locale=locale), suffix=suffix)
    if not main.target:
        return no_route_answer(native, locale=locale)
    key = "owner.chat.answersThread" if main.level == "thread" else "owner.chat.answersHere"
    return t(key, locale=locale, name=name_for(main.target))


async def continue_conversation(core: Any, principal: Any, handle: str | None, text: str) -> str | None:
    if not handle or not (row := core.inbox.handle(handle)):
        return None
    if row["status"] in ("final", "done", "completed", "failed", "cancelled", "closed", "expired"):
        return None
    if row.get("meta", {}).get("mode") == "message" and row["meta"].get("client_key"):
        return None
    block = core.blocks.get(row["destination"])
    if not block or not block.verb("reply"):
        return None
    with contextlib.suppress(Exception):
        result = await core.verb(principal, "reply", handle, text=text)
        if isinstance(result, dict):
            outcome = wake_outcome(result)
            return None if result.get("delivered") is False and outcome == "ok" else outcome
        return "ok"
    return None
