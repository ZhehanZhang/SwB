"""Self-registration: an agent asks to add a target, SwB keeps it pending, and the owner approves it from a one-time link.

On approval SwB calls the block's apply_registration with the target and any credential the owner pasted, and the
target works at once.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from typing import TYPE_CHECKING, Any

from cryptography.fernet import InvalidToken

from .agent_secrets import WAIT
from .refusals import PolicyRefusal

if TYPE_CHECKING:
    from .auth import Principal
    from .core import Switchboard

SCHEMA = ("CREATE TABLE IF NOT EXISTS registrations (id TEXT PRIMARY KEY, block TEXT NOT NULL, kind TEXT NOT NULL, target TEXT NOT NULL, "
          "label TEXT NOT NULL, created_by TEXT, created_at REAL NOT NULL, status TEXT NOT NULL DEFAULT 'pending')")
PREFIX = "SWB_REGISTER_"
APPROVAL = "approval"
APPROVE = "approve"
LOCAL_ADE_KEY = "local_ade_key"


class RegistrationError(Exception):
    pass


PAIRING_TTL_S = 30 * 60
SLACK_BOT = "slack_enable"
SLACK_USER = "slack_enable_user"


class Registrations:
    def __init__(self, core: "Switchboard"):
        self.core = core
        core.store.x(SCHEMA)
        columns = {r["name"] for r in core.store.q("PRAGMA table_info(registrations)")}
        for name in ("poll_hash", "result"):
            if name not in columns:
                core.store.x(f"ALTER TABLE registrations ADD COLUMN {name} TEXT")
        core.claims.register_kind(APPROVAL, self._check)
        core.claims.register_kind(LOCAL_ADE_KEY, self._check)
        core.claims.register_kind(SLACK_BOT, self._check_slack_bot, check_online=self._check_slack_online)
        core.claims.register_kind(SLACK_USER, self._check_slack_user, check_online=self._check_slack_online)

    def request_pairing(self, *, agent: str, project: str | None, client: str | None) -> dict[str, Any]:
        """An agent with no key asks to pair. It gets an approval link for the owner and a private poll token."""
        from .connect import AGENT_RE, RESERVED

        agent = (agent or "").strip().lower()
        if not AGENT_RE.match(agent) or agent in RESERVED:
            raise RegistrationError("Use an agent name of lowercase letters, digits and dashes.")
        if project:
            self.core.projects.get(project)
        if not self.core.cfg.public_url:
            raise RegistrationError("Set public_url so SwB can make an approval link.")
        token = secrets.token_urlsafe(32)
        rid = secrets.token_hex(8).upper()
        target = {"agent": agent, "project": project, "client": client}
        self.core.store.x("INSERT INTO registrations(id, block, kind, target, label, created_by, created_at, poll_hash) VALUES (?,?,?,?,?,?,?,?)",
                          (rid, "core", "pairing", json.dumps(target, sort_keys=True), agent, f"pairing:{agent}", self.core.clock(),
                           hashlib.sha256(token.encode()).hexdigest()))
        link = self.core.claims.mint(PREFIX + rid, self.core.cfg.public_url, kind=APPROVAL, label=f"Add the agent {agent}")
        base = self.core.cfg.public_url.rstrip("/")
        return {"approve_link": link, "poll_url": f"{base}/connect/register/{rid}", "poll_token": token, "expires_in_s": PAIRING_TTL_S}

    def poll_pairing(self, rid: str, token: str) -> dict[str, Any]:
        row = self.core.store.one("SELECT * FROM registrations WHERE id = ? AND kind = 'pairing'", (rid,))
        if row is None or not token or not secrets.compare_digest(row["poll_hash"] or "", hashlib.sha256(token.encode()).hexdigest()):
            raise RegistrationError("Unknown registration.")
        if row["status"] == "approved" and row["result"]:
            result = row["result"]
            try:
                code = self.core.claims._decrypt(result) if isinstance(result, bytes) else result
            except InvalidToken:
                raise RegistrationError("Request a new registration.") from None
            if self.core.store.n("UPDATE registrations SET result = NULL WHERE id = ? AND result = ?", (rid, result)):
                return {"status": "approved", "code": code}
        if row["status"] == "pending" and self.core.claims.pending(PREFIX + rid):
            return {"status": "pending"}
        return {"status": "expired" if row["status"] == "pending" else "used"}

    @staticmethod
    def _check_slack_bot(value: str) -> None:
        from .blocks.slack.credentials import validate_token

        validate_token("slack_bot", value)

    @staticmethod
    def _check_slack_user(value: str) -> None:
        from .blocks.slack.credentials import validate_token

        validate_token("slack_user", value)

    @staticmethod
    async def _check_slack_online(value: str) -> str | None:
        from .blocks.slack.credentials import slack_identity

        return None if await slack_identity(value) else "Slack did not confirm this token"

    @staticmethod
    def _check(value: str) -> None:
        if value != APPROVE:
            from .claims import ClaimInputError

            raise ClaimInputError("Approve the request")

    def request(self, principal: "Principal", *, block: str, kind: str, target: dict[str, Any],
                label: str, secret: str | None = None, secret_kind: str = "token") -> dict[str, Any]:
        """Keep the target pending and return the person step with its one-time approval link."""
        if not self.core.cfg.public_url:
            raise RegistrationError("Set public_url so SwB can make an approval link.")
        same = self.core.store.one("SELECT id FROM registrations WHERE block = ? AND kind = ? AND target = ? AND status = 'pending'",
                                   (block, kind, json.dumps(target, sort_keys=True)))
        rid = same["id"] if same else secrets.token_hex(8).upper()
        if same is None:
            self.core.store.x("INSERT INTO registrations(id, block, kind, target, label, created_by, created_at) VALUES (?,?,?,?,?,?,?)",
                              (rid, block, kind, json.dumps(target, sort_keys=True), label, principal.source, self.core.clock()))
        link = self.core.claims.mint(PREFIX + rid, self.core.cfg.public_url, kind=secret_kind if secret else APPROVAL,
                                     label=secret or f"Add {label}")
        do = f"Open this link and approve {label}." if secret is None else f"Open this link, paste the {secret} and approve {label}."
        return {"by": "person", "do": do, "link": link, "pending": rid}

    def status(self, rid: str) -> str:
        row = self.core.store.one("SELECT status FROM registrations WHERE id = ?", (rid,))
        if row is None:
            return "expired"
        if row["status"] == "pending" and not self.core.claims.pending(PREFIX + rid):
            return "expired"
        return row["status"]

    def owns(self, name: str) -> bool:
        return name.startswith(PREFIX)

    def local_ade_step(self, principal: "Principal", agent: str, project: str | None, label: str) -> dict[str, Any]:
        target = {"agent": agent, "project": project}
        row = self.core.store.one(
            "SELECT id FROM registrations WHERE block = 'core' AND kind = 'local-ade' AND target = ? "
            "AND status = 'approved' AND result IS NULL ORDER BY created_at DESC LIMIT 1", (json.dumps(target, sort_keys=True),),
        )
        if row is None:
            return self.request(principal, block="core", kind="local-ade", target=target, label=label)
        if recipient := self.core.agent_secrets.pairing_recipient(agent):
            issued = self._deliver_local_ade(row["id"], target, recipient)
            return {"by": "you", "do": f"Use secrets_get from the {agent} sign-in.", "secret": issued["secret"]}
        if self.core.agent_secrets.suspended(principal.source):
            raise PolicyRefusal(WAIT)

        def deliver(db: Any, key: dict[str, Any]) -> dict[str, Any]:
            db.execute("UPDATE registrations SET result = ? WHERE id = ?", (key["key_id"], row["id"]))
            return {"by": "you", "do": f"Save the key in the {label} private settings.", "key": key["key"]}

        issued = self.core.connections.issue(**target, client=None, by="approval:owner", local_tool=True, deliver=deliver)
        self.core.changed()
        return issued

    def _deliver_local_ade(self, rid: str, target: dict[str, Any], recipient: str) -> dict[str, Any]:
        key = self.core.agent_secrets.pair(**target, client=None, by="approval:owner", local_tool=True, recipient=recipient)
        self.core.store.x("UPDATE registrations SET result = ? WHERE id = ?", (key["key_id"], rid))
        self.core.changed()
        return key

    def close_local_ade_link(self, code: str) -> bool:
        name = self.core.claims.take_reveal(code, LOCAL_ADE_KEY)
        return bool(name and self.owns(name))

    async def approved(self, name: str) -> None:
        rid = name.removeprefix(PREFIX)
        row = self.core.store.one("SELECT * FROM registrations WHERE id = ? AND status = 'pending'", (rid,))
        if row is None:
            return
        secret = self.core.claims.secret(name)
        if row["block"] == "core" and row["kind"] == "enable-slack":
            from .blocks.slack.credentials import enable_from_token

            await enable_from_token(self.core, secret or "", row["created_by"], json.loads(row["target"]).get("identity", "bot"))
            self.core.store.x("UPDATE registrations SET status = 'approved' WHERE id = ?", (rid,))
            self.core.store.x("DELETE FROM secrets WHERE name = ?", (name,))
            return
        if row["block"] == "core" and row["kind"] == "enable":
            target = json.loads(row["target"])
            await self.core.add_block(target["name"], target["use"], target["settings"])
            self.core.store.x("UPDATE registrations SET status = 'approved' WHERE id = ?", (rid,))
            self.core.store.x("DELETE FROM secrets WHERE name = ?", (name,))
            return
        if row["block"] == "core" and row["kind"] in ("session-app", "local-ade"):
            target = json.loads(row["target"])
            if row["kind"] == "session-app":
                self.core.companions.bind_session_app(target["agent"], target["companion"], source=row["created_by"])
            elif recipient := self.core.agent_secrets.pairing_recipient(target["agent"]):
                self._deliver_local_ade(rid, target, recipient)
            self.core.store.x("UPDATE registrations SET status = 'approved' WHERE id = ?", (rid,))
            self.core.store.x("DELETE FROM secrets WHERE name = ?", (name,))
            return
        if row["block"] == "core" and row["kind"] == "pairing":
            target = json.loads(row["target"])
            code = self.core.connections.mint(agent=target["agent"], project=target["project"], client=target["client"],
                                              by="approval:owner", ttl_s=PAIRING_TTL_S)["code"]
            self.core.store.x("UPDATE registrations SET status = 'approved', result = ? WHERE id = ?", (self.core.claims._encrypt(code), rid))
            self.core.store.x("DELETE FROM secrets WHERE name = ?", (name,))
            return
        block = self.core.blocks.get(row["block"]) or self.core._on_demand.get(row["block"])
        if block is None or not hasattr(block, "apply_registration"):
            raise RegistrationError(f"SwB has no {row['block']} block to add this target.")
        await block.apply_registration(json.loads(row["target"]), None if secret == APPROVE else secret, created_by=row["created_by"])
        self.core.store.x("UPDATE registrations SET status = 'approved' WHERE id = ?", (rid,))
        if secret == APPROVE:
            self.core.store.x("DELETE FROM secrets WHERE name = ?", (name,))
        self.core.changed()
