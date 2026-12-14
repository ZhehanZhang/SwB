from __future__ import annotations

import base64
import hashlib
import sqlite3
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

if TYPE_CHECKING:
    from .store import Store

WEBHOOK_KEYS_PATH = "/.well-known/swb-webhook-keys"
DEFAULT_OVERLAP_S = 7 * 86400
PRIVATE_NAME = "SWB_INTERNAL_WEBHOOK_ED25519"
CURRENT = "SELECT kid, public, created_at FROM webhook_keys WHERE not_after IS NULL"


def _base64(value: bytes) -> str:
    return base64.b64encode(value).decode()


def _base64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


def signature(private: Ed25519PrivateKey, event_id: str, timestamp: int, body: bytes) -> str:
    return "v1a," + _base64(private.sign(f"{event_id}.{timestamp}.".encode() + body))


class WebhookKeys:
    def __init__(self, store: Store, seal: Callable[[str], bytes], unseal: Callable[[bytes], str]):
        self.store = store
        self._seal = seal
        self._unseal = unseal
        store.x("CREATE TABLE IF NOT EXISTS webhook_keys (kid TEXT PRIMARY KEY, public BLOB NOT NULL, "
                "created_at INTEGER NOT NULL, not_after INTEGER)")

    def _insert(self, db: sqlite3.Connection, now: int) -> None:
        private = Ed25519PrivateKey.generate()
        public = private.public_key().public_bytes_raw()
        kid = _base64url(hashlib.sha256(public).digest())[:16]
        db.execute("INSERT INTO webhook_keys(kid, public, created_at) VALUES (?, ?, ?)", (kid, public, now))
        db.execute("INSERT INTO secrets(name, sealed) VALUES (?, ?) "
                   "ON CONFLICT(name) DO UPDATE SET sealed = excluded.sealed",
                   (PRIVATE_NAME, self._seal(_base64(private.private_bytes_raw()))))

    def _ensure(self) -> None:
        if self.store.one(CURRENT) is not None:
            return

        def create(db: sqlite3.Connection) -> None:
            if db.execute(CURRENT).fetchone() is None:
                self._insert(db, int(self.store.clock()))

        self.store.tx(create)

    def signer(self) -> tuple[str, Callable[[str, int, bytes], str]]:
        self._ensure()
        row = self.store.one("SELECT k.kid, k.public, s.sealed FROM webhook_keys k "
                             "LEFT JOIN secrets s ON s.name = ? WHERE k.not_after IS NULL", (PRIVATE_NAME,))
        if row is None or row["sealed"] is None:
            raise ValueError("Restore the instance webhook signing key.")
        private = Ed25519PrivateKey.from_private_bytes(base64.b64decode(self._unseal(row["sealed"]), validate=True))
        if private.public_key().public_bytes_raw() != row["public"]:
            raise ValueError("Restore the matching instance webhook signing key.")
        return row["kid"], lambda event_id, timestamp, body: signature(private, event_id, timestamp, body)

    def sign(self, event_id: str, timestamp: int, body: bytes) -> str:
        _, sign = self.signer()
        return sign(event_id, timestamp, body)

    def current_kid(self) -> str:
        self._ensure()
        return self.store.one(CURRENT)["kid"]

    def published(self) -> list[dict[str, Any]]:
        self._ensure()
        rows = self.store.q("SELECT * FROM webhook_keys WHERE not_after IS NULL OR not_after > ? "
                            "ORDER BY not_after IS NOT NULL, created_at DESC, rowid DESC", (self.store.clock(),))
        return [{
            "kty": "OKP", "crv": "Ed25519", "alg": "EdDSA", "use": "sig", "kid": row["kid"],
            "x": _base64url(row["public"]), "whpk": "whpk_" + _base64(row["public"]),
            "status": "current" if row["not_after"] is None else "previous", "not_after": row["not_after"],
        } for row in rows]

    def rotate(self, overlap_s: int = DEFAULT_OVERLAP_S) -> dict[str, Any]:
        if type(overlap_s) is not int or not 0 <= overlap_s <= 30 * 86400:
            raise ValueError("Choose a whole overlap in seconds from 0 to 2592000.")
        now = int(self.store.clock())

        def change(db: sqlite3.Connection) -> None:
            db.execute("UPDATE webhook_keys SET not_after = ? WHERE not_after IS NULL", (now + overlap_s,))
            db.execute("DELETE FROM webhook_keys WHERE not_after <= ?", (now,))
            self._insert(db, now)

        self.store.tx(change)
        return self.status()

    def status(self) -> dict[str, Any]:
        self._ensure()
        row = self.store.one(CURRENT)
        return {"kid": row["kid"], "created_at": row["created_at"], "keys": self.published()}
