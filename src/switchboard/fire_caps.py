from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from .notice_title import NoticeTitle

if TYPE_CHECKING:
    from .auth import Principal
    from .blocks import Call
    from .core import Switchboard
    from .targets import Address

log = logging.getLogger("switchboard.fire_caps")
ROUTINE_BLOCKS = frozenset({"claude-routine", "grok-routine"})
CHAT_KINDS = frozenset({"discord", "imessage", "lark", "matrix", "slack", "telegram", "wechat"})
MAX_COUNT = 2**31 - 1
MAX_WINDOW = 86400
LEASE_SECONDS = 300
NOTICE_PREFIX = "fire-cap:"
_BATCH_ID_SQL = "CASE WHEN json_valid(state) THEN json_extract(state, '$.routine_fire_batch') END"


@dataclass(frozen=True)
class Burst:
    count: int = 300
    window_seconds: int = 600


@dataclass(frozen=True)
class Limits:
    burst: Burst | None = Burst()
    daily: int | None = 5000


@dataclass(frozen=True)
class FireCapsConfig:
    defaults: Limits = Limits()
    routines: dict[str, dict[str, Any]] = field(default_factory=dict)


def _positive(value: Any, maximum: int) -> int:
    if type(value) is not int or not 1 <= value <= maximum:
        raise ValueError(f"Choose an integer from 1 to {maximum}.")
    return value


def _limits(raw: dict[str, Any], base: Limits) -> Limits:
    if set(raw) - {"burst", "daily"}:
        raise ValueError("Use burst and daily.")
    default_burst = base.burst or Burst()
    burst = raw.get("burst")
    if "burst" not in raw:
        burst = base.burst
    elif burst is not None:
        if not isinstance(burst, dict) or set(burst) - {"count", "window_seconds"}:
            raise ValueError("Use a burst with count and window_seconds.")
        burst = Burst(_positive(burst.get("count", default_burst.count), MAX_COUNT),
                      _positive(burst.get("window_seconds", default_burst.window_seconds), MAX_WINDOW))
    daily = raw.get("daily", base.daily)
    return Limits(burst, _positive(daily, MAX_COUNT) if daily is not None else None)


def parse_config(raw: Any) -> FireCapsConfig:
    if raw is None:
        return FireCapsConfig(Limits(None, None))
    if not isinstance(raw, dict):
        raise ValueError("Use a fire_caps mapping.")
    defaults = _limits({key: value for key, value in raw.items() if key != "routines"}, Limits())
    routines = raw.get("routines", {})
    if not isinstance(routines, dict):
        raise ValueError("Use a mapping of routine overrides.")
    for name, limits in routines.items():
        if not isinstance(name, str) or not name or not isinstance(limits, dict):
            raise ValueError("Use routine names and cap mappings.")
        _limits(limits, defaults)
    return FireCapsConfig(defaults, routines)


def owner_input(principal: Principal) -> bool:
    return principal.kind == "owner_session" or (
        principal.kind in CHAT_KINDS and principal.origin == principal.kind and principal.trust == "owner"
        and principal.visibility_who is not None and bool(principal.visibility_who.id) and principal.visibility_who.owner
    )


class FireCaps:
    def __init__(self, core: Switchboard):
        self.core = core
        self.store = core.store
        self.changed = asyncio.Event()
        self.store.x("""CREATE TABLE IF NOT EXISTS routine_fire_events (
            target TEXT NOT NULL, at REAL NOT NULL, batch INTEGER UNIQUE)""")
        self.store.x("CREATE INDEX IF NOT EXISTS routine_fire_events_target ON routine_fire_events(target, at)")
        self.store.x("CREATE INDEX IF NOT EXISTS routine_fire_events_at ON routine_fire_events(at)")
        self.store.x("""CREATE TABLE IF NOT EXISTS routine_fire_batches (
            id INTEGER PRIMARY KEY AUTOINCREMENT, target TEXT NOT NULL, handle TEXT NOT NULL,
            count INTEGER NOT NULL, claimed_at REAL, started INTEGER NOT NULL DEFAULT 0)""")
        self.store.x("""CREATE UNIQUE INDEX IF NOT EXISTS routine_fire_batches_pending
            ON routine_fire_batches(target) WHERE claimed_at IS NULL""")
        self.store.x("DROP INDEX IF EXISTS handles_routine_fire_batch")
        self.store.x(f"""CREATE INDEX IF NOT EXISTS handles_valid_routine_fire_batch
            ON handles({_BATCH_ID_SQL}) WHERE {_BATCH_ID_SQL} IS NOT NULL""")

    def limits(self, address: Address) -> Limits:
        cfg = self.core.cfg.fire_caps
        limits = _limits(cfg.routines.get(address.id, {}), cfg.defaults)
        limits = _limits(cfg.routines.get(str(address), {}), limits)
        row = self.store.one("SELECT value FROM settings WHERE key = ?", (f"routine-fire-caps:{address}",))
        return _limits(json.loads(row["value"]), limits) if row else limits

    def save(self, address: Address, *, burst_count: int | None, daily: int | None, by: str) -> dict[str, Any]:
        raw = {"burst": {"count": burst_count} if burst_count is not None else None, "daily": daily}
        _limits(raw, self.limits(address))
        self.store.x("""INSERT INTO settings (key, value, updated_at, updated_by) VALUES (?,?,?,?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at, updated_by=excluded.updated_by""",
            (f"routine-fire-caps:{address}", json.dumps(raw), self.core.clock(), by))
        self.changed.set()
        return self.status(address)

    def _day(self, now: float) -> tuple[str, float]:
        local = datetime.fromtimestamp(now, self.core.audit.tz)
        return local.date().isoformat(), local.replace(hour=0, minute=0, second=0, microsecond=0, fold=0).timestamp()

    def _used(self, address: Address, limits: Limits, now: float) -> tuple[int, int]:
        start = self._day(now)[1]
        cutoff = now - (limits.burst or Burst()).window_seconds
        row = self.store.one("""SELECT COUNT(*) FILTER (WHERE at > ?) AS burst,
            COUNT(*) FILTER (WHERE at >= ?) AS daily FROM routine_fire_events WHERE target = ? AND at >= ?""",
            (cutoff, start, str(address), min(cutoff, start)))
        return row["burst"], row["daily"]

    def status(self, address: Address) -> dict[str, Any]:
        limits = self.limits(address)
        burst, daily = self._used(address, limits, self.core.clock())
        pending = self.store.one("SELECT COALESCE(SUM(count), 0) AS n FROM routine_fire_batches WHERE target = ?", (str(address),))
        return {"burst": {"count": limits.burst.count, "window_seconds": limits.burst.window_seconds} if limits.burst else None,
                "daily": limits.daily, "burst_used": burst, "daily_used": daily, "pending": pending["n"]}

    def statuses(self) -> dict[str, Any]:
        from .targets import Address

        return {str(address): self.status(address) for name, block in self.core.blocks.items()
                if block.manifest.id in ROUTINE_BLOCKS
                for row in block.routine_targets() if (address := Address(name, "routine", row["id"]))}

    def _hold(self, address: Address, now: float) -> str | None:
        limits = self.limits(address)
        burst, daily = self._used(address, limits, now)
        if limits.daily is not None and daily >= limits.daily:
            return "fire_deferred"
        if limits.burst is not None and burst >= limits.burst.count:
            return "fire_coalesced"
        return None

    def request(self, call: Call, address: Address, handle: str, *, mailbox_claim: str | None = None) -> bool:
        now = self.core.clock()
        key = str(address)
        bypass = owner_input(call.principal)

        def admit(db: sqlite3.Connection) -> str | None:
            reason = None
            if not bypass:
                reason = self._hold(address, now)
                if not reason and db.execute("SELECT 1 FROM routine_fire_batches WHERE target = ? AND claimed_at IS NULL",
                                             (key,)).fetchone():
                    reason = "fire_coalesced"
            if not reason:
                db.execute("INSERT INTO routine_fire_events(target, at) VALUES (?,?)", (key, now))
                return None
            row = db.execute("""INSERT INTO routine_fire_batches(target, handle, count) VALUES (?,?,1)
                ON CONFLICT(target) WHERE claimed_at IS NULL DO UPDATE SET count=count+1 RETURNING id, count""",
                (key, handle)).fetchone()
            if mailbox_claim is not None:
                db.execute("""UPDATE handles SET state = json_set(
                    json_remove(state, '$.routine_wake_claim', '$.routine_wake_started'),
                    '$.routine_wake', 'queued', '$.routine_fire_batch', ?) WHERE handle = ?
                    AND json_extract(state, '$.routine_wake_claim') = ?""", (row["id"], handle, mailbox_claim))
            day = self._day(now)[0]
            db.execute("""INSERT INTO audit(at, day, origin, source, client, destination, action, target, excerpt, outcome, detail)
                VALUES (?,?,'system','switchboard','',?,?,?,'','ok',?)""", (now, day, address.block, reason, f"routine:{address.id}", str(row["count"])))
            if reason == "fire_deferred":
                db.execute("INSERT OR IGNORE INTO settings(key, value, updated_at, updated_by) VALUES (?,?,?,'system')",
                           (f"{NOTICE_PREFIX}{key}:{day}", json.dumps(address.id), now))
            return reason

        reason = self.store.tx(admit)
        if reason:
            call.note(skip_audit=True)
            self.changed.set()
            if reason == "fire_deferred":
                self._notices(now)
        return reason is None

    def _notices(self, now: float) -> None:
        day, start = self._day(now)
        self.store.n("UPDATE owner_notices SET active=0, at=? WHERE active=1 AND key GLOB 'fire-cap:*' AND substr(key,-10)<?", (now, day))
        self.store.n("DELETE FROM settings WHERE key GLOB 'fire-cap:*' AND updated_at < ?", (start,))
        for row in self.store.q("""SELECT key, value FROM settings WHERE key GLOB 'fire-cap:*'
                AND key NOT IN (SELECT key FROM owner_notices)"""):
            name = json.loads(row["value"])
            self.core.owner_notice(row["key"], NoticeTitle("wakePending", "Routine wakes queued", block=name),
                                   f"Daily wakes for {name} reached the limit. Messages wait in the inbox.")

    def attempt(self, batch: int, lease: float, *, started: bool) -> bool:
        return bool(self.store.n("UPDATE routine_fire_batches SET started=? WHERE id=? AND claimed_at=?",
                                 (int(started), batch, lease)))

    def _finish(self, batch: int, lease: float | None, outcome: str, reason: str | None = None) -> None:
        def finish(db: sqlite3.Connection) -> None:
            if db.execute("DELETE FROM routine_fire_batches WHERE id=? AND claimed_at IS ?", (batch, lease)).rowcount:
                db.execute(f"""UPDATE handles SET state = json_patch(json_remove(state, '$.routine_fire_batch'),
                    json(?)) WHERE {_BATCH_ID_SQL}=?""",
                    (json.dumps({"routine_wake": outcome, "routine_wake_reason": reason}), batch))

        self.store.tx(finish)

    async def flush(self) -> None:
        from .auth import Principal
        from .blocks import Call
        from .targets import parse

        now = self.core.clock()
        self._notices(now)
        self.store.n("DELETE FROM routine_fire_events WHERE at < ?", (min(now - MAX_WINDOW, self._day(now)[1]),))
        for row in self.store.q("""SELECT * FROM routine_fire_batches WHERE claimed_at IS NULL OR claimed_at<=?
                                  ORDER BY id""", (now - LEASE_SECONDS,)):
            address = parse(row["target"], self.core.blocks)
            block = self.core.blocks.get(address.block) if address else None
            record = self.core.inbox.handle(row["handle"])
            if not (address and block and block.manifest.id in ROUTINE_BLOCKS and record and block.routine_agent(address) == record["owner"]
                    and self.core._routine_can_read(address, record["owner"], record["project"])):
                self._finish(row["id"], row["claimed_at"], "skipped")
                continue
            if row["started"]:
                self._finish(row["id"], row["claimed_at"], "ambiguous", "expired in-flight lease")
                continue
            now = self.core.clock()
            action = block.verb("send")

            def claim(db: sqlite3.Connection) -> int | None:
                if row["claimed_at"] is not None:
                    db.execute("""DELETE FROM routine_fire_events WHERE batch=? AND EXISTS
                        (SELECT 1 FROM routine_fire_batches WHERE id=? AND started=0 AND claimed_at=?)""",
                        (row["id"], row["id"], row["claimed_at"]))
                if self._hold(address, now) or (block.daily_cap is not None and
                        self.core.audit.count_today(block.name, action.name) >= block.daily_cap):
                    return None
                claimed = db.execute("""UPDATE routine_fire_batches SET claimed_at=? WHERE id=? AND claimed_at IS ?
                    AND NOT EXISTS (SELECT 1 FROM routine_fire_batches WHERE target=? AND id!=? AND claimed_at IS NOT NULL)
                    RETURNING count""", (now, row["id"], row["claimed_at"], row["target"], row["id"])).fetchone()
                if claimed:
                    db.execute("INSERT INTO routine_fire_events(target, at, batch) VALUES (?,?,?)", (str(address), now, row["id"]))
                    return claimed["count"]
                return None

            if (count := self.store.tx(claim)) is None:
                continue
            principal = Principal("switchboard", "", "system", origin="system", trust="system")
            call = Call(principal, self.core, block.name, action.name, handle=record["handle"])
            call.note(fire_batch=row["id"], fire_batch_lease=now)
            text = "1 item waits in your inbox." if count == 1 else f"{count} items wait in your inbox."
            item = {"subject": "Inbox digest", "text": f"{text} Read inbox() for these messages.",
                    "from": {"label": "SwB", "origin": "system", "trust": "system"}}
            try:
                result = await block.wake_mailbox(call, address.id, {**record, "meta": {}, "title": "Inbox digest"}, item)
            except asyncio.CancelledError:
                self.store.n("UPDATE routine_fire_batches SET claimed_at=? WHERE id=? AND claimed_at=? AND started=0",
                             (now - LEASE_SECONDS, row["id"], now))
                raise
            except Exception as exc:
                log.warning("Queued routine wake failed (%s)", type(exc).__name__)
                result = {"outcome": "ambiguous", "reason": "provider error"}
            outcome = "fired" if result.get("fired") else "ambiguous" if result.get("outcome") == "ambiguous" else "failed"
            self._finish(row["id"], now, outcome, result.get("reason"))
            self.core.audit.record(origin="system", source="switchboard", client="", destination=block.name, action=action.name,
                                   outcome="ok" if outcome == "fired" else outcome, target=f"routine:{address.id}", detail=str(count))

    async def run(self) -> None:
        while True:
            self.changed.clear()
            try:
                await self.flush()
            except Exception as exc:
                log.warning("Routine wake caps worker will retry (%s)", type(exc).__name__)
            try:
                await asyncio.wait_for(self.changed.wait(), timeout=5)
            except TimeoutError:
                pass
