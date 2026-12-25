"""Owner-approved access for an authenticated agent."""

from __future__ import annotations

import hashlib
import html
import re
import secrets
from dataclasses import replace
from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from . import pages
from .i18n import t
from .sessions import login_redirect

if TYPE_CHECKING:
    from .auth import Auth, Principal
    from .core import Switchboard

REQUEST_TTL = 15 * 60
CALL_TTL = 10 * 60
MAX_OPEN = 3
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43}")


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class OwnerGrants:
    def __init__(self, auth: Auth):
        self.auth = auth
        self.store = auth.store
        self.core: Switchboard | None = None
        self.store.x(
            "CREATE TABLE IF NOT EXISTS owner_grants (agent TEXT NOT NULL, tool TEXT NOT NULL DEFAULT '', "
            "granted_by TEXT NOT NULL, granted_at REAL NOT NULL, expires_at REAL, PRIMARY KEY (agent, tool))"
        )
        self.store.x(
            "CREATE TABLE IF NOT EXISTS owner_grant_requests (token_hash TEXT PRIMARY KEY, agent TEXT NOT NULL, "
            "tool TEXT NOT NULL, expires_at REAL NOT NULL)"
        )
        self.store.x("CREATE INDEX IF NOT EXISTS owner_grant_requests_agent ON owner_grant_requests(agent, expires_at)")
        self.store.x("CREATE INDEX IF NOT EXISTS owner_grant_requests_expiry ON owner_grant_requests(expires_at)")
        self.store.x("CREATE TABLE IF NOT EXISTS agent_scope_defaults (agent TEXT PRIMARY KEY)")
        self.store.x("CREATE TABLE IF NOT EXISTS owner_access_off (agent TEXT PRIMARY KEY, set_by TEXT NOT NULL, set_at REAL NOT NULL)")

    def _audit(self, action: str, agent: str, *, actor: str | None = None, detail: str | None = None,
               outcome: str = "ok") -> None:
        if self.auth.audit is not None:
            self.auth.audit.record(origin="http" if actor else "mcp", source=actor or agent, client="-", destination="core",
                                   action=action, outcome=outcome, target=agent, detail=detail)

    def suspended(self, agent: str) -> bool:
        provenance = getattr(self.core, "provenance", None)
        return provenance is not None and isinstance(provenance.third_party_trigger(agent), dict)

    def access(self, agent: str) -> tuple[bool, str]:
        """Whether the agent holds owner access, and where that setting comes from."""
        cfg = self.auth.cfg
        if agent in cfg.owner_agents:
            return True, "config"
        if agent in cfg.scoped_agents:
            return False, "config"
        if self.store.one("SELECT 1 FROM owner_access_off WHERE agent = ?", (agent,)):
            return False, "stored"
        if self.store.one("SELECT 1 FROM owner_grants WHERE agent = ? AND tool = '' AND (expires_at IS NULL OR expires_at > ?)",
                          (agent, self.store.clock())):
            return True, "stored"
        return cfg.agent_owner_access, "default"

    def applies(self, agent: str) -> bool:
        """Whether the agent signs in with a credential that can hold owner access."""
        cfg = self.auth.cfg
        if agent in cfg.owner_agents or any(key.name == agent and key.name not in cfg.inbox_keys for key in cfg.static_keys):
            return True
        return self.store.one("SELECT 1 FROM oauth_tokens WHERE source = ? AND revoked_at IS NULL AND expires_at > ?",
                              (agent, self.store.clock())) is not None

    def durable_source(self, agent: str) -> str | None:
        if agent == "owner":
            return None
        allowed, source = self.access(agent)
        return source if allowed else None

    def reads_sinks(self, principal: Principal) -> bool:
        """Whether the caller holds owner access for sink reads. A third-party window leaves these reads open."""
        return principal.is_unrestricted_owner or (
            principal.can_receive_owner_grant and self.durable_source(principal.source) is not None)

    def resolve(self, principal: Principal) -> Principal:
        if principal.kind not in ("key", "oauth"):
            return principal
        if principal.source == "owner" and principal.kind == "key":
            return replace(principal, owner_grant=True)
        if (principal.can_receive_owner_grant and self.durable_source(principal.source)
                and not self.suspended(principal.source)):
            return replace(principal, owner_grant=True)
        if (self.auth.audit is not None and not self.store.one("SELECT 1 FROM agent_scope_defaults WHERE agent = ?", (principal.source,))
                and self.store.n("INSERT OR IGNORE INTO agent_scope_defaults(agent) VALUES (?)", (principal.source,))):
            self._audit("agent_scope_default", principal.source)
        return principal

    def for_call(self, principal: Principal, tool: str) -> Principal:
        if not principal.can_request_owner_grant:
            return principal
        if self.suspended(principal.source):
            return replace(principal, owner_grant=False) if principal.owner_grant else principal
        durable = self.durable_source(principal.source) is not None
        if durable:
            return principal if principal.owner_grant else replace(principal, owner_grant=True)
        used = self.store.n("DELETE FROM owner_grants WHERE agent = ? AND tool = ? AND tool <> '' AND expires_at > ?",
                            (principal.source, tool, self.store.clock()))
        granted = bool(used)
        return replace(principal, owner_grant=granted) if granted != principal.owner_grant else principal

    def request_link(self, principal: Principal, tool: str) -> str | None:
        base = self.auth.cfg.public_url
        if not base or not principal.can_request_owner_grant or self.suspended(principal.source):
            return None
        now = self.store.clock()
        token = secrets.token_urlsafe(32)

        def issue(db):
            db.execute("DELETE FROM owner_grant_requests WHERE expires_at <= ?", (now,))
            count = db.execute("SELECT COUNT(*) FROM owner_grant_requests WHERE agent = ?", (principal.source,)).fetchone()[0]
            if count >= MAX_OPEN:
                return False
            db.execute("INSERT INTO owner_grant_requests(token_hash, agent, tool, expires_at) VALUES (?, ?, ?, ?)",
                       (_hash(token), principal.source, tool, now + REQUEST_TTL))
            return True

        if not self.store.tx(issue):
            return None
        self._audit("owner_grant_requested", principal.source, detail=tool)
        return f"{base}/grant/{token}"

    def set_durable(self, agent: str, allowed: bool, actor: str) -> None:
        def write(db):
            db.execute("DELETE FROM owner_grants WHERE agent = ?", (agent,))
            db.execute("DELETE FROM owner_grant_requests WHERE agent = ?", (agent,))
            db.execute("DELETE FROM owner_access_off WHERE agent = ?", (agent,))
            if allowed:
                db.execute("INSERT INTO owner_grants(agent, granted_by, granted_at) VALUES (?, ?, ?)",
                           (agent, actor, self.store.clock()))
            else:
                db.execute("INSERT INTO owner_access_off(agent, set_by, set_at) VALUES (?, ?, ?)", (agent, actor, self.store.clock()))

        self.store.tx(write)
        self._audit("owner_grant_approved" if allowed else "owner_grant_revoked", agent, actor=actor)

    def _decide(self, token_hash: str, decision: str, actor: str) -> bool:
        now = self.store.clock()

        def write(db):
            row = db.execute("DELETE FROM owner_grant_requests WHERE token_hash = ? AND expires_at > ? RETURNING agent, tool",
                             (token_hash, now)).fetchone()
            if row is None:
                return None
            agent, tool = row
            if decision == "always" and agent in self.auth.cfg.scoped_agents:
                return False
            if decision == "always":
                db.execute("DELETE FROM owner_grants WHERE agent = ?", (agent,))
                db.execute("DELETE FROM owner_grant_requests WHERE agent = ?", (agent,))
                db.execute("DELETE FROM owner_access_off WHERE agent = ?", (agent,))
                db.execute("INSERT INTO owner_grants(agent, granted_by, granted_at) VALUES (?, ?, ?)", (agent, actor, now))
            elif decision == "once":
                db.execute("INSERT OR REPLACE INTO owner_grants(agent, tool, granted_by, granted_at, expires_at) VALUES (?, ?, ?, ?, ?)",
                           (agent, tool, actor, now, now + CALL_TTL))
            return row

        row = self.store.tx(write)
        if not row:
            return False
        denied = decision == "deny"
        self._audit("owner_grant_denied" if denied else "owner_grant_approved", row["agent"], actor=actor, detail=row["tool"],
                    outcome="refused" if denied else "ok")
        return True

    def routes(self) -> list[pages.PageRoute]:
        return [pages.PageRoute("/grant/{token}", self._approval, "Owner access", methods=["GET", "POST"])]

    async def _approval(self, request: Request) -> Response:
        if request.method == "POST":
            owner, refused = await self.auth.protect_owner(request)
            if refused is not None:
                return refused
        else:
            owner = await self.auth.owner(request)
            if owner is None:
                return login_redirect(request)
        assert owner is not None
        token = request.path_params["token"]
        token_hash = _hash(token) if TOKEN_RE.fullmatch(token) else ""
        unavailable = t("pages.login.newLink")
        if request.method == "POST":
            decision = (await request.form()).get("decision")
            if not isinstance(decision, str) or decision not in {"once", "always", "deny"}:
                return pages.page(t("pages.grant.choose"), status=400, referrer_policy="no-referrer")
            if not self._decide(token_hash, decision, f"admin:{owner.label}"):
                return pages.page(unavailable, status=410, referrer_policy="no-referrer")
            title = t("pages.grant.denied") if decision == "deny" else t("pages.grant.approved")
            return pages.page(title, referrer_policy="no-referrer")
        row = self.store.one("SELECT agent, tool FROM owner_grant_requests WHERE token_hash = ? AND expires_at > ?",
                             (token_hash, self.store.clock()))
        if row is None:
            return pages.page(unavailable, status=410, referrer_policy="no-referrer")
        agent, tool = row
        label = self.auth.agents.label(agent)
        csrf = self.auth.csrf(owner.csrf_key)
        once = html.escape(t("pages.grant.allowOnce"))
        always = html.escape(t("pages.grant.allowAlways"))
        deny = html.escape(t("pages.authorize.deny"))
        always_button = "" if agent in self.auth.cfg.scoped_agents else (
            f'<button type="submit" class="button secondary" name="decision" value="always">{always}</button>\n')
        body = f"""<form method="post">
<input type="hidden" name="csrf" value="{csrf}">
<p><code>{html.escape(tool)}</code></p>
<div class="actions consent-actions">
<button type="submit" class="button primary" name="decision" value="once">{once}</button>
{always_button}<button type="submit" class="button secondary" name="decision" value="deny">{deny}</button>
</div>
</form>"""
        return pages.page(label, body, mark=pages.requester_mark(agent), referrer_policy="no-referrer")
