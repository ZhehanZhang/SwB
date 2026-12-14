from __future__ import annotations

import hashlib
import hmac
import json
import re
from typing import TYPE_CHECKING, Any

from .guard import RateLimiter
from .provenance import source_hop

if TYPE_CHECKING:
    from .auth import Principal
    from .core import Switchboard

FRESH_SECONDS = 300
DELIVERY_READERS = frozenset({"key", "oauth", "connect"})
DELIVERY_NOT_FOUND = "Delivery unavailable."
_HASH = re.compile(r"[0-9a-fA-F]{64}")


class DeliveryLog:
    def __init__(self, core: Switchboard):
        self.core = core
        self.store = core.store
        self.limiter = RateLimiter(clock=core.clock, limits={"verify": (120, 60)})
        self.store.x("""CREATE TABLE IF NOT EXISTS signed_webhook_deliveries (
            webhook_id TEXT PRIMARY KEY, kind TEXT NOT NULL, agent TEXT, body_sha256 TEXT NOT NULL,
            body BLOB, sent_at REAL NOT NULL)""")
        self.store.x("CREATE INDEX IF NOT EXISTS signed_webhook_deliveries_age ON signed_webhook_deliveries(sent_at)")
        self.store.x("""CREATE INDEX IF NOT EXISTS signed_webhook_delivery_bodies_age
            ON signed_webhook_deliveries(sent_at) WHERE body IS NOT NULL""")

    def record(self, webhook_id: str, kind: str, body: bytes, *, agent: str | None, at: float) -> None:
        cfg, now = self.core.cfg.delivery_log, self.core.clock()
        digest = hashlib.sha256(body).hexdigest()

        def write(db: Any) -> bool:
            db.execute("DELETE FROM signed_webhook_deliveries WHERE sent_at <= ?", (now - cfg.hash_seconds,))
            db.execute("UPDATE signed_webhook_deliveries SET body = NULL WHERE sent_at <= ? AND body IS NOT NULL",
                       (now - cfg.body_seconds,))
            if db.execute("""INSERT INTO signed_webhook_deliveries VALUES (?,?,?,?,?,?) ON CONFLICT(webhook_id) DO NOTHING""",
                          (webhook_id, kind, agent, digest, body if at > now - cfg.body_seconds else None, at)).rowcount:
                return False
            first = db.execute("SELECT body_sha256 FROM signed_webhook_deliveries WHERE webhook_id = ?", (webhook_id,)).fetchone()
            return not hmac.compare_digest(first["body_sha256"], digest)

        if self.store.tx(write):
            self.core.audit.record(origin="system", source="switchboard", client="", destination="webhook",
                                   action="delivery_id_reused", outcome="refused")

    def verify(self, webhook_id: str, *, body_sha256: str | None = None, body: str | None = None) -> dict[str, Any]:
        if (body_sha256 is None) == (body is None):
            raise ValueError("Provide either body or body_sha256.")
        if body is not None:
            try:
                digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
            except UnicodeEncodeError:
                return {"authentic": False}
        elif body_sha256 is not None and _HASH.fullmatch(body_sha256):
            digest = body_sha256.lower()
        else:
            return {"authentic": False}
        now = self.core.clock()
        row = self.store.one("""SELECT body_sha256, kind, sent_at FROM signed_webhook_deliveries
            WHERE webhook_id = ? AND sent_at > ?""", (webhook_id, now - self.core.cfg.delivery_log.hash_seconds))
        matched = hmac.compare_digest(digest, row["body_sha256"] if row else "0" * 64)
        if not matched or row is None:
            return {"authentic": False}
        return {"authentic": True, "fresh": 0 <= now - row["sent_at"] <= FRESH_SECONDS,
                "kind": row["kind"], "sent_at": row["sent_at"]}

    def get(self, principal: Principal, webhook_id: str) -> dict[str, Any] | None:
        now, cfg = self.core.clock(), self.core.cfg.delivery_log
        row = self.store.one("""SELECT kind, sent_at, body_sha256,
                CASE WHEN sent_at > ? THEN body END AS retained_body
            FROM signed_webhook_deliveries WHERE webhook_id = ? AND sent_at > ? AND (? OR agent = ?)""",
            (now - cfg.body_seconds, webhook_id, now - cfg.hash_seconds, principal.is_unrestricted_owner, principal.source))
        if row is None:
            return None
        out = {"webhook_id": webhook_id, "kind": row["kind"], "sent_at": row["sent_at"]}
        if row["retained_body"] is None:
            return {**out, "expired": True, "body_sha256": row["body_sha256"]}
        text = row["retained_body"].decode("utf-8", errors="replace")
        try:
            payload = json.loads(text, parse_constant=_invalid_json_constant)
        except (ValueError, RecursionError):
            payload = text
        if row["kind"] != "sink":
            self.core.provenance.delivered(principal.source, self._triggers(payload))
        return {**out, "payload": payload}

    @staticmethod
    def _triggers(payload: Any) -> list[dict[str, Any]]:
        if not isinstance(payload, dict):
            return []
        items = [payload, payload.get("data")]
        if isinstance(events := payload.get("events"), list):
            items.extend(events)
        out = []
        for item in items:
            if not isinstance(item, dict):
                continue
            sender = item.get("from") or item.get("sender")
            sender = sender if isinstance(sender, dict) else {}
            if "trust" not in item and "trust" not in sender:
                continue
            trust = item.get("trust", sender.get("trust"))
            if trust == "owner":
                continue
            fields = {key: str(value)[:180] for key, value in sender.items() if isinstance(value, (str, int))}
            level = trust if trust in ("agent", "known", "external") else "external"
            out.append({"chain": [source_hop(fields, level, "webhook")]})
        return out


def _invalid_json_constant(_: str) -> Any:
    raise ValueError
