"""One-time links where the owner enters a block's token, the same pattern as routine claims.

An owner-only tool opens a claim for a named secret (a bot token). The link works once, for 30 minutes, and only for the
signed-in owner; the token is stored sealed (AES-GCM, key in the data dir) and never shown again. A token
in the environment always wins over a stored one.
"""

from __future__ import annotations

import base64
import hashlib
import os
import secrets
from collections.abc import Awaitable
from typing import TYPE_CHECKING, Any, Callable

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from ..config import ConfigError
from ..sealed import CIPHER_ERRORS, block_aad, key_material, open_aes

if TYPE_CHECKING:
    from ..core import Switchboard

CLAIM_TTL_S = 1800
SCHEMA = """
CREATE TABLE IF NOT EXISTS block_secrets (block TEXT NOT NULL, name TEXT NOT NULL, sealed TEXT NOT NULL, set_at REAL NOT NULL, set_by TEXT NOT NULL,
  PRIMARY KEY (block, name));
CREATE TABLE IF NOT EXISTS block_claims (code_hash TEXT PRIMARY KEY, block TEXT NOT NULL, name TEXT NOT NULL, created_by TEXT NOT NULL,
  created_at REAL NOT NULL, expires_at REAL NOT NULL, used_at REAL, replacement_tag BLOB);
"""


class ClaimError(Exception):
    pass


def _sha(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


class Claims:
    def __init__(self, core: "Switchboard", block: str):
        self.core, self.block = core, block
        core.store.db.executescript(SCHEMA)
        if "replacement_tag" not in {r["name"] for r in core.store.q("PRAGMA table_info(block_claims)")}:
            core.store.x("ALTER TABLE block_claims ADD COLUMN replacement_tag BLOB")

    def _key(self) -> bytes:
        return key_material(self.core.store, self.core.data_dir / "block-secrets-key", lambda: secrets.token_bytes(32))

    def _decrypt(self, name: str, sealed: str) -> bytes | None:
        try:
            raw = base64.b64decode(sealed)
            return open_aes(AESGCM(self._key()), raw, block_aad(self.block, name))
        except (ConfigError, OSError, *CIPHER_ERRORS):
            return None

    def get(self, name: str) -> str | None:
        row = self.core.store.one("SELECT sealed FROM block_secrets WHERE block = ? AND name = ?", (self.block, name))
        if row is not None and (value := self._decrypt(name, row["sealed"])) is not None:
            return value.decode()
        return None

    def credential_tag(self, name: str, value: str | None = None) -> bytes | None:
        row = self.core.store.one("SELECT sealed FROM block_secrets WHERE block = ? AND name = ?", (self.block, name))
        if row is None:
            return None
        sealed = row["sealed"]
        if value is not None and not secrets.compare_digest(self._decrypt(name, sealed) or b"", value.encode()):
            return None
        return hashlib.sha256(sealed.encode()).digest()

    def put(self, name: str, value: str, actor: str) -> None:
        nonce = os.urandom(12)
        try:
            sealed = base64.b64encode(nonce + AESGCM(self._key()).encrypt(nonce, value.encode(), block_aad(self.block, name))).decode()
        except (ConfigError, OSError, ValueError):
            raise ClaimError("Restore the original block-secrets-key file and restart SwB.") from None
        self.core.store.x("INSERT INTO block_secrets(block, name, sealed, set_at, set_by) VALUES (?,?,?,?,?) ON CONFLICT(block, name) DO UPDATE SET "
                          "sealed = excluded.sealed, set_at = excluded.set_at, set_by = excluded.set_by", (self.block, name, sealed, self.core.clock(), actor))

    def stored(self, name: str) -> dict[str, Any] | None:
        row = self.core.store.one("SELECT set_at, set_by FROM block_secrets WHERE block = ? AND name = ?", (self.block, name))
        return dict(row) if row else None

    def open(self, name: str, actor: str, *, replacement_tag: bytes | None = None, connection: Any = None) -> dict[str, Any]:
        """A fresh one-time link for this secret; it replaces any link still open for the same secret."""
        if not self.core.cfg.owner_sign_in:
            raise ClaimError("token links need owner sign-in configured; set the token in the environment instead")
        code, now = secrets.token_urlsafe(24), self.core.clock()

        def tx(db: Any) -> None:
            if replacement_tag is None:
                db.execute("UPDATE block_claims SET used_at = ? WHERE block = ? AND name = ? AND used_at IS NULL", (now, self.block, name))
            db.execute("INSERT INTO block_claims(code_hash, block, name, created_by, created_at, expires_at, replacement_tag) "
                       "VALUES (?,?,?,?,?,?,?)", (_sha(code), self.block, name, actor, now, now + CLAIM_TTL_S, replacement_tag))

        if connection is None:
            self.core.store.tx(tx)
        else:
            tx(connection)
        base = (self.core.base_url if replacement_tag is not None else self.core.cfg.public_url or "").rstrip("/")
        return {"link": f"{base}/claims/{self.block}/{code}", "expires_in_s": CLAIM_TTL_S, "secret": name,
                "next": "Give the owner this link. They sign in, paste the token and save; it never goes through chat or MCP."}

    def pending(self, name: str) -> bool:
        return self.core.store.one("SELECT 1 FROM block_claims WHERE block = ? AND name = ? AND used_at IS NULL AND expires_at > ?",
                                   (self.block, name, self.core.clock())) is not None

    def check(self, code: str) -> dict[str, Any]:
        row = self.core.store.one("SELECT * FROM block_claims WHERE code_hash = ? AND block = ?", (_sha(code or ""), self.block))
        if row is None:
            raise ClaimError("Request a new link")
        if row["used_at"] is not None:
            raise ClaimError("Request a new link")
        if row["expires_at"] <= self.core.clock():
            raise ClaimError("Link expired")
        if row["replacement_tag"] is not None and row["replacement_tag"] != self.credential_tag(row["name"]):
            raise ClaimError("Request a new link")
        return dict(row)

    def complete(self, code: str, value: str, actor: str, valid: Callable[[str], bool]) -> str:
        value = (value or "").strip()

        def write(db: Any) -> str:
            row = self.check(code)
            if not valid(value):
                raise ClaimError("Use a bot token")
            db.execute("UPDATE block_claims SET used_at = ? WHERE code_hash = ?", (self.core.clock(), _sha(code)))
            self.put(row["name"], value, actor)
            return row["name"]

        return self.core.store.tx(write)

    def routes(self, title: str, hint: Callable[[str], str], valid: Callable[[str], bool],
               check_online: Callable[[str], Awaitable[str | None]], saved: Callable[[str], Any]) -> list[Route]:
        from .. import pages
        from ..sessions import login_redirect

        async def claim(request: Request) -> Response:
            if request.method in ("GET", "HEAD"):
                owner = await self.core.auth.owner(request)
                if owner is None:
                    return login_redirect(request)
            else:
                owner, refused = await self.core.auth.protect_owner(request)
                if refused is not None:
                    return refused
            code = request.path_params["code"]
            try:
                row = self.check(code)
            except ClaimError as e:
                return pages.claim_message_page(str(e), 410)
            if request.method in ("GET", "HEAD"):
                return pages.claim_page(title, f"For {self.block}.",
                                        self.core.auth.csrf(owner.csrf_key), requester=title.removesuffix(" bot token"),
                                        host=request.url.hostname or "", expires_at=row["expires_at"], now=self.core.clock())
            form_data = await request.form()
            token = str(form_data.get("token") or "").strip()
            if valid(token) and (error := await check_online(token)):
                return pages.claim_message_page(error, 400)
            try:
                name = self.complete(code, token, f"admin:{owner.label}", valid)
            except ClaimError as e:
                return pages.claim_message_page(str(e), 400)
            self.core.audit.record(origin="http", source=f"admin:{owner.label}", client="claim", destination=self.block, action="secret_claim", outcome="ok", target=name)
            await saved(name)
            return pages.claim_message_page("Token saved", 200)

        return [Route(f"/claims/{self.block}/{{code}}", claim, methods=["GET", "POST"])]
