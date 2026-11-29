"""Routing state and command grammar shared by chat transports."""
from __future__ import annotations

import contextlib
import difflib
import json
import re
from sqlite3 import Connection
from dataclasses import dataclass
from typing import Any

from .store import Store
from .targets import NOT_TARGETS, parse as parse_address

COMMAND_REFUSED_ANSWER = "Ask the owner to run this command here."
CHAT_WAKE_TTL_S = 15 * 60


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

    def finish_wake(self, handle: str, through: int | None = None) -> int | None:
        row = self.store.one(
            "UPDATE chat_wakes SET open=0 WHERE handle=? AND open=1 AND (? IS NULL OR cursor<=?) "
            "RETURNING CASE WHEN pending_cursor>cursor THEN pending_cursor END AS pending",
            (handle, through, through),
        )
        return row["pending"] if row else None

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


def joined(names: list[str] | tuple[str, ...], conjunction: str) -> str:
    return f"{', '.join(names[:-1])} {conjunction} {names[-1]}" if len(names) > 1 else "".join(names)


def ambiguous_answer(names: tuple[str, ...]) -> str:
    return f"Which one? {joined(names, 'or')}."


def no_route_answer(native: str | None) -> str:
    cmd = "/swb use" if native == "slack" else "/use"
    return f"Send {cmd} and an agent name to choose who answers here."


def away_answer(name: str) -> str:
    return f"{name} is away. Your message waits for {name}."


def answer_command(command: Use | Who | Agents, *, candidates: dict[str, dict[str, Any]], main: Selection,
                   native: str | None, set_target: Any, name_for: Any) -> str:
    if isinstance(command, Use):
        if command.name.casefold() == "default":
            main = set_target("")
            if not main.target:
                return no_route_answer(native)
            place = "in this thread" if command.scope else "here"
            return f"{name_for(main.target)} answers {place} again."
        match resolve_name(command.name, candidates):
            case Hit(slug):
                set_target(slug)
                place = "in this thread" if command.scope else "here"
                return f"{name_for(slug)} answers {place} now."
            case Ambiguous(names):
                return ambiguous_answer(names)
            case Miss():
                cmd = "/swb agents" if native == "slack" else "/agents"
                return f"Send {cmd} to see who can answer."
    if isinstance(command, Agents):
        names = sorted({str(t.get("name") or slug) for slug, t in candidates.items() if t.get("kind") != "project"}, key=str.casefold)
        if names:
            suffix = f"{name_for(main.target)} answers now." if main.target else no_route_answer(native)
            return f"Agents here are {joined(names, 'and')}. {suffix}"
    if not main.target:
        return no_route_answer(native)
    place = "in this thread" if main.level == "thread" else "here"
    return f"{name_for(main.target)} answers {place}."


async def continue_conversation(core: Any, principal: Any, handle: str | None, text: str) -> bool:
    if not handle or not (row := core.inbox.handle(handle)):
        return False
    if row["status"] in ("final", "done", "completed", "failed", "cancelled", "closed", "expired"):
        return False
    if row.get("meta", {}).get("mode") == "message" and row["meta"].get("client_key"):
        return False
    block = core.blocks.get(row["destination"])
    if not block or not block.verb("reply"):
        return False
    with contextlib.suppress(Exception):
        result = await core.verb(principal, "reply", handle, text=text)
        return not isinstance(result, dict) or result.get("delivered") is not False
    return False
