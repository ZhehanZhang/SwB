"""Sealed credentials delivered through the recipient's authenticated tools."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from cryptography.fernet import InvalidToken

from .refusals import PolicyRefusal

if TYPE_CHECKING:
    from sqlite3 import Connection
    from typing import Any

    from .auth import Principal
    from .core import Switchboard

SIGN_IN = "Use your agent sign-in to read secrets."
WAIT = "Wait for the current trigger to finish."
UNAVAILABLE = "Restore the original credential key."
CONNECT_PREFIX = "connect:"
PAIRING_PREFIX = "pairing:"
SCHEMA = """CREATE TABLE IF NOT EXISTS agent_secrets (
    name TEXT NOT NULL,
    agent TEXT NOT NULL,
    sealed BLOB NOT NULL,
    created_at REAL NOT NULL,
    created_by TEXT NOT NULL,
    delivered_at REAL,
    PRIMARY KEY (agent, name)
)"""
ACTIVE = """(name NOT GLOB 'pairing:ak_*' OR EXISTS (
    SELECT 1 FROM agent_keys WHERE id = substr(agent_secrets.name, 9) AND revoked_at IS NULL
))"""


class AgentSecrets:
    def __init__(self, core: Switchboard):
        self.core = core
        self.store = core.store
        self.store.x(SCHEMA)

    def pin(self, agent: str, name: str, value: str, by: str, *, connection: Connection | None = None) -> None:
        sealed = self.core.claims._encrypt(value)
        execute = self.store.x if connection is None else connection.execute
        execute(
            """INSERT INTO agent_secrets(agent, name, sealed, created_at, created_by) VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(agent, name) DO UPDATE SET sealed = excluded.sealed, created_at = excluded.created_at,
                   created_by = excluded.created_by, delivered_at = NULL""",
            (agent, name, sealed, self.store.clock(), by),
        )

    def _recipient(self, p: Principal) -> str | None:
        if p.tools is not None and "secrets_get" not in p.tools:
            return None
        if p.kind in {"key", "oauth"} and not p.source.startswith(CONNECT_PREFIX):
            return p.source
        if p.kind == "connect" and p.client_id.startswith(CONNECT_PREFIX):
            return p.client_id
        return None

    def suspended(self, source: str) -> bool:
        provenance = getattr(self.core, "provenance", None)
        return provenance is not None and isinstance(provenance.third_party_trigger(source), dict)

    def pending(self, principal: Principal) -> list[str]:
        recipient = self._recipient(principal)
        if recipient is None or self.suspended(principal.source):
            return []
        return [row["name"] for row in self.store.q(
                f"SELECT name FROM agent_secrets WHERE agent = ? AND {ACTIVE} AND delivered_at IS NULL ORDER BY name", (recipient,),
        )]

    def get(self, principal: Principal, name: str | None = None) -> dict[str, str]:
        recipient = self._recipient(principal)
        if recipient is None:
            raise PolicyRefusal(SIGN_IN)
        if self.suspended(principal.source):
            raise PolicyRefusal(WAIT)

        def deliver(db: Connection) -> dict[str, str]:
            rows = db.execute(
                f"SELECT name, sealed FROM agent_secrets WHERE agent = ? AND {ACTIVE} AND (? IS NULL OR name = ?) ORDER BY name",
                (recipient, name, name),
            ).fetchall()
            try:
                values = {row["name"]: self.core.claims._decrypt(row["sealed"]) for row in rows}
            except InvalidToken:
                raise PolicyRefusal(UNAVAILABLE) from None
            if rows:
                now = self.store.clock()
                db.executemany("UPDATE agent_secrets SET delivered_at = ? WHERE agent = ? AND name = ?",
                               ((now, recipient, key) for key in values))
                for key in values:
                    self.core.audit.record(origin=principal.origin, source=principal.source, client="-",
                                           destination="core", action="secret_delivered", outcome="ok", target=key)
            return values

        return self.store.tx(deliver)

    def pending_pairing(self, key_id: str) -> str | None:
        name = f"{PAIRING_PREFIX}{key_id}"
        return name if self.store.one(
            f"SELECT 1 FROM agent_secrets WHERE name = ? AND {ACTIVE} AND delivered_at IS NULL", (name,),
        ) else None

    def pairing_recipient(self, agent: str) -> str | None:
        agent = agent.strip().lower()
        core = self.core
        tools = core.cfg.key_tools.get(agent)
        if tools is not None and "secrets_get" not in tools:
            return None
        if agent not in core.cfg.inbox_keys and any(key.name == agent for key in core.cfg.static_keys):
            return agent
        if resources := core.auth.token_resources:
            if self.store.one(
                "SELECT 1 FROM oauth_tokens WHERE source = ? AND revoked_at IS NULL AND expires_at > ? "
                "AND resource IN (SELECT value FROM json_each(?)) LIMIT 1",
                (agent, self.store.clock(), json.dumps(resources)),
            ):
                return agent
        rows = self.store.q("SELECT id FROM agent_keys WHERE agent = ? AND revoked_at IS NULL AND last_used_at IS NOT NULL LIMIT 2", (agent,))
        return f"{CONNECT_PREFIX}{rows[0]['id']}" if len(rows) == 1 else None

    def pair(self, *, agent: str, project: str | None, client: str | None, by: str,
             local_tool: bool = False, recipient: str | None = None, deliver: bool = True) -> dict[str, Any]:
        recipient = (recipient or self.pairing_recipient(agent)) if deliver else None
        if recipient is None:
            return self.core.connections.mint(agent=agent, project=project, client=client, by=by, local_tool=local_tool)

        def pin(db: Connection, issued: dict[str, Any]) -> dict[str, Any]:
            name = f"{PAIRING_PREFIX}{issued['key_id']}"
            self.pin(recipient, name, issued.pop("key"), by, connection=db)
            return {**issued, "secret": name}

        return self.core.connections.issue(agent=agent, project=project, client=client, by=by, local_tool=local_tool, deliver=pin)
