from __future__ import annotations

import base64
import hashlib
import json
import secrets
import sqlite3
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from .blocks import BlockError, BlockRefused
from .claims import ClaimError
from .notice_title import NoticeTitle
from .refusals import OWNER_REQUIRED
from .webhook_signing import signing_key

if TYPE_CHECKING:
    from .blocks import Call
    from .claims import Claims

DEFAULT_OVERLAP_S = 86400
MAX_OVERLAP_S = 30 * 86400
SCHEMA = """
CREATE TABLE IF NOT EXISTS sink_signing (
    name TEXT PRIMARY KEY,
    created_at REAL NOT NULL,
    previous_until REAL
)
"""
STATE = """
SELECT state.created_at, state.previous_until, current.sealed, previous.sealed AS previous
FROM sink_signing state
LEFT JOIN secrets current ON current.name = state.name
LEFT JOIN secrets previous ON previous.name = state.name || '_PREVIOUS'
WHERE state.name = ?
"""


def require_sink_owner(call: Call) -> None:
    if not call.principal.is_unrestricted_owner and not (
        call.principal.kind == "owner_session" and call.principal.trust == "owner"
    ):
        raise BlockRefused(OWNER_REQUIRED, OWNER_REQUIRED)


class SinkSigning:
    def __init__(self, identity: tuple[str | int, ...], secret: str | None, mode: str | None,
                 claims: Claims | None = None):
        self.name = "SWB_SINK_" + hashlib.sha256(json.dumps(identity).encode()).hexdigest().upper()
        self.claims = claims
        self.clock = claims.store.clock if claims is not None else time.time
        self.secret, self.mode = secret, mode
        if claims is not None:
            claims.store.x(SCHEMA)

    def state(self) -> sqlite3.Row | None:
        return None if self.claims is None else self.claims.store.one(STATE, (self.name,))

    def fallback_format(self) -> str | None:
        return (self.mode or "legacy") if self.secret else None

    def missing(self) -> bool:
        return self.mode in {"stripe", "standard"} and not self.secret and self.state() is None

    def keys(self, now: float) -> tuple[bytes, ...]:
        if self.claims is not None and (row := self.state()) is not None:
            keys = (signing_key(self.claims._decrypt(row["sealed"])),)
            if row["previous_until"] is not None and now < row["previous_until"]:
                keys += (signing_key(self.claims._decrypt(row["previous"])),)
            return keys
        return (signing_key(self.secret),) if self.mode == "standard" and self.secret else ()

    def status(self) -> dict[str, Any]:
        row, now = self.state(), self.clock()
        signing_format = "standard" if row is not None else self.fallback_format()
        until = row["previous_until"] if row is not None else None
        overlap = until is not None and now < until
        return {
            "signed": signing_format is not None,
            "signature": signing_format,
            "key_age_seconds": max(0, int(now - row["created_at"])) if row is not None else None,
            "rotation_state": "overlap" if overlap else "stable" if row is not None else "unmanaged",
            "previous_valid_until": until if overlap else None,
        }

    def setup_step(self, label: str) -> str | None:
        if self.status()["signed"]:
            return None
        return f"Set up signing for sink {label}."

    def report_setup(self, notice: Callable[[str, str, str], bool] | None, clear: Callable[[str], None] | None,
                     key: str, title: NoticeTitle, label: str) -> None:
        if step := self.setup_step(label):
            if notice is not None:
                notice(key, title, step)
        elif clear is not None:
            clear(key)

    def manage(self, call: Call, action: str, overlap_s: int, label: str, notice_key: str) -> dict[str, Any]:
        require_sink_owner(call)
        if action == "status":
            return self.status()
        if action not in {"mint", "rotate"}:
            raise BlockError("Choose mint, rotate or status.")
        if type(overlap_s) is not int or not 0 <= overlap_s <= MAX_OVERLAP_S:
            raise BlockError(f"Choose a whole overlap in seconds from 0 to {MAX_OVERLAP_S}.")
        claims = self.claims
        if claims is None:
            raise BlockError("Use the SwB server to manage sink signing.")
        secret = "whsec_" + base64.b64encode(secrets.token_bytes(32)).decode()
        now = self.clock()
        previous_name = self.name + "_PREVIOUS"

        def write(db: sqlite3.Connection) -> str:
            row = db.execute(STATE, (self.name,)).fetchone()
            if action == "mint" and row is not None:
                raise BlockError("Choose rotate to replace the managed signing key.")
            old = claims._decrypt(row["sealed"]) if row is not None else self.secret if self.mode == "standard" else None
            if action == "rotate" and not old:
                raise BlockError("Choose mint to create the first signing key.")
            if action == "mint" or not overlap_s:
                old = None
            claims.save_secret(self.name, secret, connection=db)
            claims.save_secret(previous_name, old, connection=db)
            db.execute("INSERT INTO sink_signing(name, created_at, previous_until) VALUES (?, ?, ?) "
                       "ON CONFLICT(name) DO UPDATE SET created_at=excluded.created_at, previous_until=excluded.previous_until",
                       (self.name, now, now + overlap_s if old else None))
            db.execute("DELETE FROM claim_links WHERE name = ?", (self.name,))
            return claims.mint(self.name, call.core.base_url, kind="reveal", label=f"Webhook secret for {label}", connection=db)

        try:
            link = claims.store.tx(write)
        except ClaimError as exc:
            raise BlockError(str(exc)) from None
        call.core.owner_notice_clear(notice_key)
        call.core.changed()
        call.note(target=label)
        return {**self.status(), "next": [{"by": "person", "do": "Open the link and save the signing key in the receiver.", "link": link}]}
