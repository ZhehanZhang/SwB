from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import re
import sqlite3
import time
import uuid
from collections import defaultdict
from collections.abc import Callable
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any

import httpx

from ..notice_title import NoticeTitle
from ..signing import STRIPE_SIGNATURE_HEADER, stripe_signature
from ..sink_secrets import SinkSigning
from ..webhook_signing import SIGNATURE_HEADERS
from .config import SinkConfig
from .events import render_payload

if TYPE_CHECKING:
    from ..claims import Claims
    from ..core import Switchboard
    from .store import Store

log = logging.getLogger("switchboard.slack.push")
_private_webhook_request = ContextVar("slack_private_webhook_request", default=False)
OwnerNotice = Callable[[str, str, str], bool]
OwnerNoticeClear = Callable[[str], None]
MAX_PENDING = 10000
SETUP_PROBLEMS = {
    "invalid destination URL": "setup:invalid-destination-URL",
    "missing or invalid destination URL": "setup:missing-or-invalid-destination-URL",
    "missing signing credential": "setup:missing-signing-credential",
    "queue capacity reached": "setup:queue-capacity-reached",
    "could not persist the event": "setup:could-not-persist-the-event",
}
DELIVERY_PROBLEMS = {
    "destination changed before delivery": "delivery:destination-changed",
    "invalid HTTP request": "delivery:invalid-request",
    "rejected": "delivery:rejected",
    "retry limit reached": "delivery:retry-exhausted",
    "delivery outcome could not be confirmed": "delivery:unconfirmed",
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS sink_deliveries (
    workspace TEXT NOT NULL,
    sink TEXT NOT NULL,
    event_id TEXT NOT NULL,
    endpoint TEXT,
    payload TEXT,
    batch_key TEXT,
    state TEXT NOT NULL,
    reason TEXT,
    notified INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL,
    UNIQUE (workspace, sink, event_id)
);
CREATE INDEX IF NOT EXISTS sink_deliveries_state ON sink_deliveries(workspace, sink, state);
"""


def _public_http_log(record: logging.LogRecord) -> bool:
    return not _private_webhook_request.get()


for _logger in ("httpx", "httpcore.connection", "httpcore.http11", "httpcore.http2", "httpcore.proxy", "httpcore.socks", "hpack.hpack"):
    logging.getLogger(_logger).addFilter(_public_http_log)


def sign(secret: str, stamp: str, body: bytes) -> str:
    """Hex HMAC-SHA256 of "<timestamp>.<body>" with the sink's secret: what X-SwB-Signature and X-Switchboard-Signature carry after "v1="."""
    return hmac.new(secret.encode(), stamp.encode() + b"." + body, hashlib.sha256).hexdigest()


def notice_label(label: str) -> str:
    return label if re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", label) else hashlib.sha256(label.encode(errors="replace")).hexdigest()[:12]


class WebhookSink:
    def __init__(self, workspace: str, cfg: SinkConfig, http: httpx.AsyncClient, retries: int = 4, *,
                 store: Store | None = None, owner_notice: OwnerNotice | None = None,
                 owner_notice_clear: OwnerNoticeClear | None = None, notice_namespace: str = "slack",
                 retention_days: int = 14, ordinal: int = 0, claims: Claims | None = None, block_name: str = "slack",
                 core: Switchboard | None = None):
        self.workspace = workspace
        self.cfg = cfg
        self.http = http
        self.retries = retries
        self.store = store
        self.owner_notice = owner_notice
        self.owner_notice_clear = owner_notice_clear
        self.retention_days = retention_days
        self._key = (workspace, json.dumps((cfg.name, ordinal)))
        self._notice_name = notice_label(cfg.name)
        self.ordinal = ordinal
        self._notice_prefix = f"{notice_namespace}:sink:{workspace}:{self._notice_name}" + (f":{ordinal}" if ordinal else "")
        self.core = core
        self.signing = SinkSigning(("slack", block_name, workspace, cfg.name, ordinal), cfg.secret, cfg.signature,
                                   claims, core.webhook_keys if core is not None else None)
        self.signing_notice_key = f"{self._notice_prefix}:setup:unsigned"
        self._notice_problems = set((*SETUP_PROBLEMS.values(), *DELIVERY_PROBLEMS.values())) if owner_notice_clear is not None else set()
        self._ready = asyncio.Event()
        self._url_error = self._destination_error()
        self._endpoint = hashlib.sha256(cfg.url.encode()).hexdigest() if cfg.url and not self._url_error else None
        self.delivered = 0
        self.failed = 0
        self._storage_error = False
        self._task: asyncio.Task | None = None
        if store is not None:
            store.db.executescript(SCHEMA)

    def _destination_error(self) -> str | None:
        try:
            url = httpx.URL(self.cfg.url or "")
        except (httpx.InvalidURL, ValueError):
            return "invalid destination URL"
        if url.scheme not in ("http", "https") or not url.host:
            return "missing or invalid destination URL"
        return None

    @property
    def _config_error(self) -> str | None:
        return self._url_error or ("missing signing credential" if self.signing.missing() else None)

    def accepts(self, event: dict[str, Any]) -> bool:
        if event["kind"] not in self.cfg.kinds:
            return False
        if self.cfg.targets and event.get("target") not in self.cfg.targets:
            return False
        if self.cfg.channels:
            names = {event["channel"], event.get("channel_name") or "", "#" + (event.get("channel_name") or "")}
            return bool(names & set(self.cfg.channels))
        return True

    def enqueued(self, event_id: str) -> bool:
        if self.store is None:
            return False
        try:
            row = self.store._exec("SELECT endpoint FROM sink_deliveries WHERE workspace=? AND sink=? AND event_id=?",
                                   (*self._key, event_id)).fetchone()
            return row is not None and row["endpoint"] is not None
        except sqlite3.Error:
            self._storage_error = True
            return False

    def put(self, event: dict[str, Any]) -> bool:
        store = self.store
        if store is None:
            return False
        event_id = event["id"]
        try:
            if not self._config_error:
                inserted = store._exec(
                    "INSERT OR IGNORE INTO sink_deliveries(workspace,sink,event_id,endpoint,payload,state,updated_at)"
                    " SELECT ?,?,?,?,?,'pending',? WHERE"
                    " (SELECT COUNT(*) FROM sink_deliveries WHERE workspace=? AND sink=? AND state='pending') < ?",
                    (*self._key, event_id, self._endpoint, json.dumps(event), store.clock(), *self._key, MAX_PENDING),
                ).rowcount
                if inserted or self.enqueued(event_id):
                    self._storage_error = False
                    self._ready.set()
                    return True
            store._exec(
                "INSERT OR IGNORE INTO sink_deliveries(workspace,sink,event_id,state,reason,updated_at) VALUES (?,?,?,'failed',?,?)",
                (*self._key, event_id, self._config_error or "queue capacity reached", store.clock()),
            )
            self._storage_error = False
            self._ready.set()
        except (sqlite3.Error, TypeError, ValueError):
            self._storage_error = True
            reason = "could not persist the event"
            self._notify(SETUP_PROBLEMS[reason], event_id, reason, 1)
        return False

    def start(self) -> None:
        if self._task is None and self.store is not None:
            if self.owner_notice_clear is not None:
                self.owner_notice_clear(self.signing_notice_key)
            self._task = asyncio.create_task(self.run(), name=f"sink:{self._notice_name}")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None

    async def next_batch(self, store: Store) -> tuple[str, list[sqlite3.Row]] | None:
        batch = store._exec(
            "SELECT event_id,endpoint,payload,batch_key FROM sink_deliveries WHERE workspace=? AND sink=? AND state='pending'"
            " ORDER BY rowid LIMIT 1", self._key,
        ).fetchone()
        if batch is None:
            return None
        if batch["batch_key"] is not None:
            key = batch["batch_key"]
            return key, store._exec(
                "SELECT event_id,endpoint,payload,batch_key FROM sink_deliveries WHERE workspace=? AND sink=? AND state='pending'"
                " AND batch_key=? ORDER BY rowid", (*self._key, key),
            ).fetchall()
        if batch["endpoint"] != self._endpoint:
            return batch["event_id"], [batch]
        batched = self.cfg.coalesce_seconds > 0
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.cfg.coalesce_seconds
        while True:
            self._ready.clear()
            rows = store._exec(
                "SELECT event_id,endpoint,payload,batch_key FROM sink_deliveries WHERE workspace=? AND sink=? AND state='pending'"
                " AND batch_key IS NULL AND endpoint=? ORDER BY rowid LIMIT ?",
                (*self._key, self._endpoint, self.cfg.max_batch if batched else 1),
            ).fetchall()
            remaining = deadline - loop.time()
            if len(rows) >= self.cfg.max_batch or remaining <= 0:
                break
            try:
                await asyncio.wait_for(self._ready.wait(), remaining)
            except asyncio.TimeoutError:
                break
        ids = [row["event_id"] for row in rows]
        key = f"batch:{ids[0]}:{ids[-1]}:{len(ids)}" if batched else ids[0]
        store._exec(
            f"UPDATE sink_deliveries SET batch_key=? WHERE workspace=? AND sink=? AND event_id IN ({','.join('?' for _ in ids)})",
            (key, *self._key, *ids),
        )
        return key, rows

    async def run(self) -> None:
        store = self.store
        if store is None:
            return
        prune_at = 0.0
        while True:
            try:
                self._ready.clear()
                pending_notices = False
                if self.owner_notice is not None:
                    failures = defaultdict(list)
                    for row in store._exec(
                        "SELECT event_id,reason FROM sink_deliveries WHERE workspace=? AND sink=? AND state='failed' AND notified=0"
                        " ORDER BY updated_at, rowid",
                        self._key,
                    ).fetchall():
                        reason = row["reason"] or "delivery outcome could not be confirmed"
                        group = "rejected" if reason.startswith("HTTP ") else (
                            "retry limit reached" if reason.startswith("retry limit reached") else reason)
                        problem = SETUP_PROBLEMS.get(group) or DELIVERY_PROBLEMS.get(group, "delivery:unconfirmed")
                        failures[problem].append((row["event_id"], reason))
                    for problem, events in failures.items():
                        event_id, reason = events[-1]
                        if not self._notify(problem, event_id, reason, len(events)):
                            pending_notices = True
                            continue
                        for reported_id, _ in events:
                            store._exec("UPDATE sink_deliveries SET notified=1 WHERE workspace=? AND sink=? AND event_id=?",
                                        (*self._key, reported_id))
                now = store.clock()
                if now >= prune_at:
                    store._exec(
                        "DELETE FROM sink_deliveries WHERE workspace=? AND sink=? AND updated_at < ?"
                        " AND (state='delivered' OR (state='failed' AND notified=1))",
                        (*self._key, now - self.retention_days * 86400),
                    )
                    prune_at = now + 3600
                batch = await self.next_batch(store)
                self._storage_error = False
                if batch is None:
                    try:
                        await asyncio.wait_for(self._ready.wait(), 5 if pending_notices else None)
                    except asyncio.TimeoutError:
                        pass
                    continue
                key, rows = batch
                if rows[0]["endpoint"] != self._endpoint:
                    reason = self._config_error or "destination changed before delivery"
                else:
                    try:
                        events = [json.loads(row["payload"]) for row in rows]
                        reason = await self._send(render_payload(events, batched=key.startswith("batch:")), key)
                    except Exception:
                        log.warning("sink %s delivery outcome could not be confirmed", self._notice_name)
                        reason = "delivery outcome could not be confirmed"
                ids = [row["event_id"] for row in rows]
                store._exec(
                    "UPDATE sink_deliveries SET state=?,reason=?,payload=NULL,updated_at=? WHERE workspace=? AND sink=?"
                    f" AND event_id IN ({','.join('?' for _ in ids)})",
                    ("failed" if reason else "delivered", reason, store.clock(), *self._key, *ids),
                )
                if reason is None:
                    self._clear_notices()
            except sqlite3.Error:
                self._storage_error = True
                log.warning("sink %s storage is temporarily unavailable", self._notice_name)
                await asyncio.sleep(5)

    def _notify(self, problem: str, event_id: str, reason: str, count: int) -> bool:
        if self.owner_notice is None:
            return False
        if self.owner_notice_clear is not None:
            self._notice_problems.add(problem)
        try:
            self.owner_notice(f"{self._notice_prefix}:{problem}", NoticeTitle("slackWebhookDelivery", "Slack webhook delivery issue"),
                              f"Workspace {self.workspace}, sink {self._notice_name}. Failed events {count}. "
                              f"Latest event {event_id}. Reason {reason}. Check the sink configuration.")
        except Exception:
            log.warning("sink %s owner notice is temporarily unavailable", self._notice_name)
            return False
        return True

    def _clear_notices(self) -> None:
        if self.owner_notice_clear is None:
            return
        for problem in sorted(self._notice_problems):
            try:
                self.owner_notice_clear(f"{self._notice_prefix}:{problem}")
            except Exception:
                log.warning("sink %s owner notice is temporarily unavailable", self._notice_name)
            else:
                self._notice_problems.discard(problem)

    async def deliver(self, payload: dict[str, Any], count: int = 1, idempotency_key: str | None = None) -> bool:
        if await self._send(payload, idempotency_key):
            self.failed += count
            return False
        self.delivered += count
        self._clear_notices()
        return True

    async def _send(self, payload: dict[str, Any], idempotency_key: str | None) -> str | None:
        if self._config_error or not self.cfg.url:
            return self._config_error or "missing destination URL"
        secret = self.cfg.secret
        stripe_header = (self.cfg.header or STRIPE_SIGNATURE_HEADER) if self.cfg.signature == "stripe" else None
        headers = dict(self.cfg.headers)
        if idempotency_key:
            headers["Idempotency-Key"] = f"slackgate:{self.workspace}:{idempotency_key}"
        event_id = idempotency_key or str(payload.get("id") or uuid.uuid4())
        body = json.dumps(payload, separators=(",", ":")).encode()
        headers["Content-Type"] = "application/json"
        if stripe_header:
            headers = {name: value for name, value in headers.items() if name.lower() != stripe_header.lower()}
        elif secret and self.cfg.signature is None:
            stamp = str(int(time.time()))
            signature = "v1=" + sign(secret, stamp, body)
            headers["X-SwB-Timestamp"] = headers["X-Switchboard-Timestamp"] = stamp
            headers["X-SwB-Signature"] = headers["X-Switchboard-Signature"] = signature
        delay = 1.0
        reason = "retry limit reached"
        for attempt in range(1, self.retries + 1):
            now = time.time()
            signing_now = self.signing.clock() if self.signing.claims is not None else now
            send_body, signed_headers = self.signing.request(event_id, signing_now, body, envelope=self.cfg.signature_envelope == "body")
            send_headers = dict(headers)
            if signed_headers:
                signing_headers = SIGNATURE_HEADERS | {"x-swb-timestamp", "x-swb-signature",
                                                       "x-switchboard-timestamp", "x-switchboard-signature"}
                send_headers = {name: value for name, value in send_headers.items() if name.lower() not in signing_headers}
                send_headers.update(signed_headers)
            elif stripe_header and secret:
                send_headers[stripe_header] = stripe_signature(secret, body, int(now))
            if signed_headers or secret and (stripe_header or "").lower() != "webhook-id":
                if not signed_headers:
                    send_headers = {name: value for name, value in send_headers.items() if name.lower() != "webhook-id"}
                    send_headers["webhook-id"] = event_id
                if attempt == 1 and (delivery_log := getattr(self.core, "deliveries", None)) is not None:
                    delivery_log.record(event_id, "sink", body, agent=self.cfg.receiver, at=signing_now)
            private = _private_webhook_request.set(True)
            try:
                resp = await self.http.post(self.cfg.url, content=send_body, headers=send_headers, timeout=15, follow_redirects=False)
                if resp.is_success:
                    return None
                reason = f"HTTP {resp.status_code}"
                if resp.status_code == 429:
                    try:
                        value = float(resp.headers.get("retry-after", delay))
                        delay = value if value >= 0 else delay
                    except ValueError:
                        pass
                elif resp.status_code < 500:
                    log.error("sink %s rejected payload: HTTP %d", self._notice_name, resp.status_code)
                    return reason
                log.warning("sink %s HTTP %d (attempt %d)", self._notice_name, resp.status_code, attempt)
            except (httpx.InvalidURL, httpx.LocalProtocolError, httpx.UnsupportedProtocol, ValueError):
                return "invalid HTTP request"
            except httpx.HTTPError as exc:
                reason = "network error"
                log.warning("sink %s error %s (attempt %d)", self._notice_name, type(exc).__name__, attempt)
            finally:
                _private_webhook_request.reset(private)
            if attempt < self.retries:
                await asyncio.sleep(min(delay, 60))
                delay *= 2
        return f"retry limit reached after {reason}"

    def status(self) -> dict[str, Any]:
        counts = {}
        last_failure = None
        if self.store is not None:
            try:
                counts = {row["state"]: row["n"] for row in self.store._exec(
                    "SELECT state,COUNT(*) AS n FROM sink_deliveries WHERE workspace=? AND sink=? GROUP BY state", self._key,
                ).fetchall()}
                row = self.store._exec(
                    "SELECT event_id,reason,updated_at FROM sink_deliveries WHERE workspace=? AND sink=? AND state='failed'"
                    " ORDER BY updated_at DESC, rowid DESC LIMIT 1", self._key,
                ).fetchone()
                if row is not None:
                    last_failure = dict(row)
            except sqlite3.Error:
                self._storage_error = True
        return {
            "name": self.cfg.name,
            "configured": self._config_error is None,
            "queued": counts.get("pending", 0),
            "delivered": self.delivered + counts.get("delivered", 0),
            "failed": self.failed + counts.get("failed", 0),
            "error": "storage unavailable" if self._storage_error else self._config_error,
            "last_failure": last_failure,
            "coalesce_seconds": self.cfg.coalesce_seconds,
            "ordinal": self.ordinal,
            **self.signing.status(),
        }
