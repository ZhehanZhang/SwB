from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import sqlite3
from email.utils import parsedate_to_datetime
from typing import TYPE_CHECKING

import aiohttp

from ...notice_title import NoticeTitle
from ...signing import stripe_signature
from ...sink_secrets import SinkSigning
from ...webhook_signing import signed_webhook

if TYPE_CHECKING:
    from ...core import Switchboard

DELIVERY_TTL_S = 86400
MUTATION_ECHO_TTL_S = 60
MAX_DELIVERIES = 100_000
MAX_PENDING = 1000
RETRY_DELAYS = (0.0, 0.5, 1.0, 2.0)
MAX_RETRY_AFTER_S = 60
log = logging.getLogger("switchboard.github")

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS github_deliveries (
        delivery TEXT PRIMARY KEY, event TEXT NOT NULL, repo TEXT, ip TEXT NOT NULL,
        project TEXT, expected INTEGER NOT NULL, accepted_at REAL NOT NULL,
        due REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, outcome TEXT,
        payload BLOB, handle TEXT NOT NULL, wake_target TEXT, wake_project TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS github_deliveries_pending ON github_deliveries(due) WHERE outcome IS NULL",
    "CREATE INDEX IF NOT EXISTS github_deliveries_finished ON github_deliveries(accepted_at) WHERE outcome IS NOT NULL",
    """CREATE TABLE IF NOT EXISTS github_sink_jobs (
        sink TEXT NOT NULL, delivery TEXT NOT NULL, endpoint TEXT, body BLOB, due REAL NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0, outcome TEXT, http_status INTEGER, failure TEXT,
        PRIMARY KEY(sink, delivery)
    )""",
    "CREATE INDEX IF NOT EXISTS github_sink_jobs_pending ON github_sink_jobs(sink, due) WHERE outcome IS NULL",
    "CREATE INDEX IF NOT EXISTS github_sink_jobs_delivery ON github_sink_jobs(delivery)",
    """CREATE TRIGGER IF NOT EXISTS github_deliveries_delete AFTER DELETE ON github_deliveries BEGIN
        DELETE FROM github_sink_jobs WHERE delivery = old.delivery;
    END""",
    """CREATE TABLE IF NOT EXISTS github_sink_state (
        sink TEXT PRIMARY KEY, delivered INTEGER NOT NULL, failed INTEGER NOT NULL, problem TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS github_repo_state (
        repo TEXT PRIMARY KEY, project TEXT, problem TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS github_echoes (
        repo TEXT NOT NULL, event TEXT NOT NULL, resource TEXT NOT NULL, at REAL NOT NULL,
        PRIMARY KEY(repo, event, resource)
    )""",
    "CREATE INDEX IF NOT EXISTS github_echoes_at ON github_echoes(at)",
    """CREATE TABLE IF NOT EXISTS github_mutation_echoes (
        repo TEXT NOT NULL, event TEXT NOT NULL, action TEXT NOT NULL, number TEXT NOT NULL,
        value TEXT NOT NULL, actor TEXT NOT NULL, started REAL NOT NULL, at REAL NOT NULL, delivery TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS github_mutation_echoes_match ON github_mutation_echoes(repo, event, action, number, value, actor)",
    "CREATE INDEX IF NOT EXISTS github_mutation_echoes_at ON github_mutation_echoes(at)",
)


def initialize(core: Switchboard) -> None:
    def write(db: sqlite3.Connection) -> None:
        for statement in SCHEMA:
            db.execute(statement)

    core.store.tx(write)


def settle_removed_sinks(core: Switchboard, sinks: dict[str, Sink]) -> None:
    configured_notices = {sink.notice_key for sink in sinks.values()}
    configured_notices.update(sink.signing_notice_key for sink in sinks.values() if not sink.setup_problem)

    def write(db: sqlite3.Connection) -> None:
        pending = {row["sink"] for row in db.execute("SELECT DISTINCT sink FROM github_sink_jobs WHERE outcome IS NULL")}
        db.executemany("UPDATE github_sink_jobs SET outcome = 'removed', body = NULL WHERE sink = ? AND outcome IS NULL",
                       ((name,) for name in pending - sinks.keys()))

    core.store.tx(write)
    for notice in core.owner_notices():
        key = notice["key"]
        if (key.startswith("github:") and key.removesuffix(":unsigned").rpartition(":")[0].endswith(":sink")
                and key not in configured_notices):
            core.owner_notice_clear(key)


async def wait_due(changed: asyncio.Event, due: float | None, now: float) -> None:
    try:
        await asyncio.wait_for(changed.wait(), timeout=max(0, due - now) if due is not None else None)
    except TimeoutError:
        pass


def _retry_after(value: str | None, now: float) -> float:
    if not value:
        return 0
    value = value.strip()
    if value.isascii() and value.isdecimal():
        return MAX_RETRY_AFTER_S if len(value.lstrip("0")) > 2 else min(MAX_RETRY_AFTER_S, int(value.lstrip("0") or "0"))
    try:
        timestamp = parsedate_to_datetime(value).timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        return 0
    return max(0, min(MAX_RETRY_AFTER_S, timestamp - now))


class Sink:
    def __init__(self, core: Switchboard, block: str, name: str, url: str | None,
                 signature_header: str | None = None, secret: str | None = None, *,
                 signature: str | None = None, envelope: bool = False):
        self.core, self.name = core, name
        self.url, self.signature_header, self.secret = url, signature_header, secret
        self.signing = SinkSigning(("github", block, name), secret, signature, core.claims)
        self.envelope = envelope
        self.endpoint = hashlib.sha256(url.encode(errors="replace")).hexdigest() if url else None
        self.notice_name = name if re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", name) else hashlib.sha256(name.encode(errors="replace")).hexdigest()[:12]
        self.notice_key = f"github:{block}:sink:{self.notice_name}"
        self.signing_notice_key = f"{self.notice_key}:unsigned"
        self.changed = asyncio.Event()
        self.settled = asyncio.Event()

    @property
    def setup_problem(self) -> str | None:
        if not self.url:
            return "receiver_missing"
        if self.signing.missing():
            return "signing_secret_missing"
        return None

    def signing_setup_step(self) -> str | None:
        return self.signing.setup_step(self.notice_name) if self.url else None

    def pending(self) -> int:
        return self.core.store.one("SELECT count(*) AS n FROM github_sink_jobs WHERE sink = ? AND outcome IS NULL", (self.name,))["n"]

    def status(self) -> dict:
        row = self.core.store.one("SELECT delivered, failed, problem FROM github_sink_state WHERE sink = ?", (self.name,))
        values = dict(row) if row else {"delivered": 0, "failed": 0, "problem": None}
        return {**values, "pending": self.pending(), "problem": self.setup_problem or values["problem"], **self.signing.status()}

    def _finish(self, delivery: str, problem: str | None, attempts: int, status: int | None = None) -> None:
        if problem:
            text = {
                "receiver_missing": f"Set the receiver URL for the GitHub sink {self.notice_name}.",
                "signing_secret_missing": f"Save the signing secret for the GitHub sink {self.notice_name}.",
                "destination_changed": f"The receiver changed for the GitHub sink {self.notice_name}. Send a new event to use the current receiver.",
                "overflow": f"The GitHub sink {self.notice_name} reached its queue limit. Check the receiver before sending more events.",
                "rejected": f"The GitHub sink {self.notice_name} rejected a delivery. Check the receiver configuration.",
                "exhausted": f"The GitHub sink {self.notice_name} reached its retry limit. Check the receiver connection.",
            }[problem]
            self.core.owner_notice(self.notice_key, NoticeTitle("githubSinkAttention", "GitHub sink needs attention"), text)

        def write(db: sqlite3.Connection) -> None:
            if not db.execute("UPDATE github_sink_jobs SET outcome = ?, attempts = ?, http_status = ?, body = NULL "
                              "WHERE sink = ? AND delivery = ? AND outcome IS NULL",
                              (problem or "delivered", attempts, status, self.name, delivery)).rowcount:
                return
            db.execute("INSERT INTO github_sink_state(sink, delivered, failed, problem) VALUES (?, ?, ?, ?) "
                       "ON CONFLICT(sink) DO UPDATE SET delivered = delivered + excluded.delivered, "
                       "failed = failed + excluded.failed, problem = CASE WHEN excluded.problem IS NOT NULL THEN excluded.problem "
                       "WHEN EXISTS (SELECT 1 FROM github_sink_jobs WHERE sink = excluded.sink AND outcome IS NULL) "
                       "THEN github_sink_state.problem END",
                       (self.name, int(problem is None), int(problem is not None), problem))

        self.core.store.tx(write)
        self.settled.set()

    def put(self, delivery: str, body: bytes) -> None:
        problem = self.setup_problem

        def write(db: sqlite3.Connection) -> str | None:
            if db.execute("SELECT 1 FROM github_sink_jobs WHERE sink = ? AND delivery = ?", (self.name, delivery)).fetchone():
                return None
            failure = problem
            if not failure and db.execute("SELECT 1 FROM github_sink_jobs WHERE sink = ? AND outcome IS NULL LIMIT 1 OFFSET ?",
                                          (self.name, MAX_PENDING - 1)).fetchone():
                failure = "overflow"
            db.execute("INSERT INTO github_sink_jobs(sink, delivery, endpoint, body, due, failure) VALUES (?, ?, ?, ?, ?, ?)",
                       (self.name, delivery, self.endpoint, None if failure else body, self.core.clock(), failure))
            return failure

        failure = self.core.store.tx(write)
        self.changed.set()
        if failure:
            self._finish(delivery, failure, 0)

    async def join(self) -> None:
        while True:
            self.settled.clear()
            if not self.pending():
                return
            await self.settled.wait()

    async def run(self, http: aiohttp.ClientSession) -> None:
        await self.core.updates.wait_until_live()
        self.signing.report_setup(self.core.owner_notice if not self.setup_problem else None,
                                  self.core.owner_notice_clear, self.signing_notice_key,
                                  NoticeTitle("githubSinkAttention", "GitHub sink needs attention"), self.notice_name)
        while True:
            try:
                self.changed.clear()
                row = self.core.store.one("SELECT * FROM github_sink_jobs WHERE sink = ? AND outcome IS NULL ORDER BY due, rowid LIMIT 1",
                                          (self.name,))
                now = self.core.clock()
                if row is None or (row["due"] > now and row["endpoint"] == self.endpoint and not self.setup_problem):
                    await wait_due(self.changed, row["due"] if row else None, now)
                    continue
                await self._send(http, row, now)
            except sqlite3.Error as exc:
                log.warning("GitHub sink storage unavailable: %s", type(exc).__name__)
                await asyncio.sleep(RETRY_DELAYS[1])

    async def _send(self, http: aiohttp.ClientSession, row: sqlite3.Row, now: float) -> None:
        delivery, body = row["delivery"], row["body"]
        changed = self.endpoint is not None and row["endpoint"] != self.endpoint
        if problem := row["failure"] or ("destination_changed" if changed else self.setup_problem):
            self._finish(delivery, problem, row["attempts"])
            return
        headers = {"Idempotency-Key": delivery, "User-Agent": "SwB-GitHub", "Content-Type": "application/json"}
        if keys := self.signing.keys(now):
            body, signed_headers = signed_webhook(keys, delivery, int(now), body, envelope=self.envelope)
            headers.update(signed_headers)
        elif self.signature_header and self.secret:
            headers[self.signature_header] = stripe_signature(self.secret, body, int(now))
        status, after = None, 0.0
        try:
            async with http.post(self.url, data=body, headers=headers, allow_redirects=False) as response:
                status = response.status
                if status == 429:
                    after = _retry_after(response.headers.get("Retry-After"), self.core.clock())
            retryable = status == 429 or status >= 500
        except (aiohttp.ClientConnectionError, TimeoutError):
            retryable = True
        except (aiohttp.ClientError, ValueError):
            retryable = False
        attempts = row["attempts"] + 1
        if retryable and attempts < len(RETRY_DELAYS):
            due = self.core.clock() + max(after, RETRY_DELAYS[attempts])
            self.core.store.n("UPDATE github_sink_jobs SET due = ?, attempts = ?, http_status = ? WHERE sink = ? AND delivery = ?",
                              (due, attempts, status, self.name, delivery))
        else:
            problem = "exhausted" if retryable else None if status is not None and 200 <= status < 300 else "rejected"
            self._finish(delivery, problem, attempts, status)
            if problem is None and not self.status()["problem"]:
                self.core.owner_notice_clear(self.notice_key)
