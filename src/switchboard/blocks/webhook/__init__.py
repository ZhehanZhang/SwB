"""Custom webhooks: any service that can POST a webhook reaches the owner's agents, and agents can POST out.

Inbound. The owner creates a named hook with webhook_create. SwB gives it an unguessable URL (/hooks/wh_<32 hex>) and a
claim link where the owner saves the secret: the provider's signing secret for a preset (Stripe, Linear, Sentry,
Standard Webhooks and Svix), or a secret he chose for HMAC, a bearer token or a secret in the path. Every request is
capped in size and verified on the raw body. Verification failures are limited per hook and client address
(as trusted_proxies resolves it). Refusals are audited. Bearer and path senders can set Idempotency-Key to reuse
an acceptance for the same body for 30 days. Requests without a replay key are accepted as separate events.
An accepted event passes
the same two visibility gates as a GitHub event: the hook's channel, then the target. A target that admits the hook gets
a wake framed as external content. A target that refuses it gets a passive context item, never a work item (E-41, E-52).

Outbound. A hook created with direction out is a send target, webhook:out:<name>. A send to it POSTs a JSON message to
the owner's HTTPS URL, signed with the Standard Webhooks scheme, so any receiver can check it with a stock library.

The default outbound signature uses the instance public key. Compatibility secrets stay sealed in the store.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import re
import secrets
import sqlite3
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from ipaddress import IPv6Address, ip_address
from socket import SOCK_STREAM, getaddrinfo
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl
from weakref import WeakValueDictionary

import httpx
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from ...auth import Principal
from ...claims import ClaimInputError, valid_webhook_url
from ...config import REQUEST_BASE, ConfigError
from ...connect import AGENT_RE
from ...guard import RateLimiter, client_ip
from ...inbox import CONTEXT_NOTE
from ...notice_title import NoticeTitle
from ...projects import ProjectError
from ...refusals import OWNER_REQUIRED
from ...store import dumps
from ...subject import display_subject, subject, wake_text
from ...trust import AuthoredText, FramedText, frame_parts, join_parts, neutralize
from ...visibility import Who
from .. import Action, Address, Block, BlockError, BlockRefused, Call, Manifest, TargetKind
from . import verify as v

if TYPE_CHECKING:
    from ...core import Switchboard

SCHEMA = """
CREATE TABLE IF NOT EXISTS webhooks (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  direction TEXT NOT NULL,
  verify TEXT NOT NULL,
  settings TEXT NOT NULL DEFAULT '{}',
  target TEXT,
  project TEXT,
  created_at REAL NOT NULL,
  created_by TEXT NOT NULL,
  rotated_at REAL,
  previous_until REAL,
  revoked_at REAL,
  events INTEGER NOT NULL DEFAULT 0,
  refused INTEGER NOT NULL DEFAULT 0,
  last_event_at REAL,
  last_refusal TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS webhooks_active_name ON webhooks(name) WHERE revoked_at IS NULL;
CREATE TABLE IF NOT EXISTS webhook_seen (hook TEXT NOT NULL, key TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY (hook, key));
CREATE TABLE IF NOT EXISTS webhook_deliveries (
  handle TEXT PRIMARY KEY,
  hook TEXT NOT NULL,
  replay_key TEXT,
  digest TEXT NOT NULL,
  delivery TEXT NOT NULL,
  client TEXT NOT NULL,
  event TEXT,
  payload TEXT,
  outcome TEXT,
  reason TEXT,
  conversation TEXT,
  attempts INTEGER NOT NULL DEFAULT 0,
  finished_at REAL,
  UNIQUE (hook, replay_key)
);
CREATE INDEX IF NOT EXISTS webhook_deliveries_finished ON webhook_deliveries(finished_at);
CREATE INDEX IF NOT EXISTS webhook_deliveries_hook ON webhook_deliveries(hook, finished_at);
"""

HOOK_PATH = "/hooks"
HOOK_ID_RE = re.compile(r"wh_[0-9a-f]{32}")
NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
FIELD_RE = re.compile(r"[A-Za-z0-9_-]{1,64}(?:\.[A-Za-z0-9_-]{1,64}){0,7}")
EVENT_RE = re.compile(r"[A-Za-z0-9_.:/-]{1,100}")
PLACEHOLDER_RE = re.compile(r"\{([A-Za-z0-9_.-]{1,120})\}")
DIRECTIONS = ("in", "out")
GENERATED = ("bearer", "path")
MAX_FIELDS = 20
TEMPLATE_LIMIT = 300
VALUE_LIMIT = 500
PAYLOAD_LIMIT = 4000
FORM_FIELDS = 200
DEFAULT_BODY_KB = 256
MAX_BODY_KB = 1024
MAX_PENDING_PER_HOOK = 1000
QUEUE_FULL = "delivery queue full"
QUEUE_RETRY_S = 5
SEEN_TTL_S = 30 * 86_400
MAX_GRACE_S = 7 * 86_400
RETRY_DELAYS = (0.0, 0.5, 1.0, 2.0)
STORAGE_RETRY_DELAYS = (0.25, 0.5, 1.0)
MAX_RETRY_AFTER_S = 60
LIMITS = {
    "webhook_unknown": (20, 600.0),
    "webhook_fail": (20, 600.0),
}
DESTINATION_REFUSED = "Choose an approved webhook receiver."
TARGET_NOT_FOUND = "No such target."
PRESET_EVENT = {"stripe": ("type",), "standard": ("type",)}
GENERIC_EVENT = ("type", "event", "event_type", "action")
log = logging.getLogger("switchboard.webhook")
SECRET_PATH_RE = re.compile(r"(/hooks/wh_[0-9a-f]{32})/[^?\s]*", re.IGNORECASE)


class _RedactHookSecrets(logging.Filter):
    """Keep path secrets out of the HTTP access log."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(SECRET_PATH_RE.sub(r"\1/<secret>", a) if isinstance(a, str) else a for a in record.args)
        return True


logging.getLogger("uvicorn.access").addFilter(_RedactHookSecrets())


def _json(value: Any) -> bytes:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode("utf-8", "replace")


def _iso(ts: float | None) -> str | None:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds") if ts else None


def _retry_after(value: str, now: float) -> float:
    value = value.strip()
    if re.fullmatch(r"[0-9]+", value):
        return min(MAX_RETRY_AFTER_S, int(value.lstrip("0")[:9] or "0"))
    try:
        date = parsedate_to_datetime(value)
        return min(MAX_RETRY_AFTER_S, max(0.0, (date if date.tzinfo else date.replace(tzinfo=timezone.utc)).timestamp() - now))
    except (ValueError, OverflowError):
        return 0.0


def _pick(data: Any, path: str) -> Any:
    for key in path.split("."):
        if isinstance(data, dict):
            data = data.get(key)
        elif isinstance(data, list) and key.isdigit() and int(key) < len(data):
            data = data[int(key)]
        else:
            return None
    return data


def _value(value: Any, limit: int = VALUE_LIMIT) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit] + "..."


def _text(value: Any) -> str:
    value = _value(value, 200)
    return "" if value is None else value if isinstance(value, str) else json.dumps(value)


def _standard_secret(value: str) -> None:
    try:
        v.standard_key(value)
    except v.VerifyError:
        raise ClaimInputError("Enter the whsec_ secret exactly as the sender shows it") from None


def _strong_secret(value: str) -> None:
    if len(value) < 32 or len(set(value)) < 10:
        raise ClaimInputError("Use a random secret with at least 32 characters and 10 distinct characters.")


def _public_ip(address: str) -> bool:
    ip = ip_address(address)
    if isinstance(ip, IPv6Address):
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        elif ip.is_site_local:
            return False
    return ip.is_global and not (
        ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast or ip.is_reserved
    )


def _secret_names(hook_id: str) -> tuple[str, str, str]:
    base = "WEBHOOK_" + hook_id.removeprefix("wh_").upper()
    return f"{base}_SECRET", f"{base}_PREVIOUS", f"{base}_URL"


class WebhookBlock(Block):
    manifest = Manifest(id="webhook", title="Webhooks", kind="both", level_in="webhook", level_out="L1",
                        speaks=("event", "message"), verbs={"send": "send"}, targets=(TargetKind("out"),),
                        tools=tuple(f"webhook_{name}" for name in ("create", "list", "rotate", "revoke", "test")),
                        config_schema={"type": "object", "properties": {
                            "max_body_kb": {"type": "integer", "default": DEFAULT_BODY_KB, "minimum": 1, "maximum": MAX_BODY_KB},
                        }})
    connect_kinds = ("webhook",)
    cache_targets = False

    def __init__(self, core: Switchboard, config: dict[str, Any]):
        super().__init__(core, config)
        size = config.get("max_body_kb", DEFAULT_BODY_KB)
        if type(size) is not int or not 1 <= size <= MAX_BODY_KB:
            raise ConfigError(f"{self.name}.max_body_kb must be a whole number from 1 to {MAX_BODY_KB}")
        self.max_body = size * 1024
        self.limiter = RateLimiter(clock=core.clock, limits=LIMITS)
        self.http: httpx.AsyncClient | None = None
        self._work_ready = asyncio.Event()
        self._work_locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()
        self._workers: set[str] = set()
        for statement in filter(str.strip, SCHEMA.split(";")):
            core.store.x(statement)
        if "attempts" not in {row["name"] for row in core.store.q("PRAGMA table_info(webhook_deliveries)")}:
            core.store.x("ALTER TABLE webhook_deliveries ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0")
        if "public_url" not in {row["name"] for row in core.store.q("PRAGMA table_info(webhooks)")}:
            core.store.x("ALTER TABLE webhooks ADD COLUMN public_url TEXT")
        for row in core.store.q("SELECT id, direction, verify FROM webhooks WHERE revoked_at IS NULL"):
            self._check_secret(dict(row))
            if row["direction"] == "out" or row["verify"] in GENERATED:
                core.store.tx(lambda db: self._close_links(db, _secret_names(row["id"])))

    def _check_secret(self, row: dict[str, Any]) -> None:
        if row["direction"] == "out":
            return
        if row["verify"] == "standard":
            self.core.claims.register_name(_secret_names(row["id"])[0], _standard_secret)
        elif row["verify"] in ("hmac-sha256", "hmac-sha1"):
            self.core.claims.register_name(_secret_names(row["id"])[0], _strong_secret)

    # Storage ------------------------------------------------------------------------------------

    def _active(self, name: str, direction: str | None = None) -> dict[str, Any]:
        row = self.core.store.one("SELECT * FROM webhooks WHERE name = ? AND revoked_at IS NULL", (str(name or "").strip().lower(),))
        if row is None or (direction and row["direction"] != direction):
            raise BlockError(f"no active {'inbound ' if direction == 'in' else 'outbound ' if direction == 'out' else ''}webhook named {name!r}; see webhook_list")
        return dict(row)

    def _secrets(self, row: dict[str, Any]) -> list[str]:
        current, previous, _ = _secret_names(row["id"])
        out = [s for s in (self.core.secret(current),) if s]
        if row["previous_until"] and row["previous_until"] > self.core.clock() and (old := self.core.secret(previous)) and old not in out:
            out.append(old)
        return out

    def _url(self, row: dict[str, Any]) -> str | None:
        if row["direction"] == "out":
            return None
        url = f"{self.core.base_url.rstrip('/')}{HOOK_PATH}/{row['id']}"
        return url + "/<secret>" if row["verify"] == "path" else url

    def _view(self, row: dict[str, Any]) -> dict[str, Any]:
        opts = json.loads(row["settings"] or "{}")
        current, _, url_name = _secret_names(row["id"])
        asymmetric = row["direction"] == "out" and row["verify"] == "v1a"
        ready = (asymmetric or bool(self.core.secret(current))) and (row["direction"] == "in" or bool(self.core.secret(url_name)))
        out = {"name": row["name"], "id": row["id"], "direction": row["direction"],
               "verify": row["verify"] if row["direction"] == "in" else "standard", "secret": "set" if ready else "waiting",
               "events": row["events"], "refused": row["refused"], "last_event_at": _iso(row["last_event_at"]),
               "last_refusal": row["last_refusal"], "created_at": _iso(row["created_at"]), "rotated_at": _iso(row["rotated_at"]),
               "previous_until": _iso(row["previous_until"]) if row["previous_until"] and row["previous_until"] > self.core.clock() else None,
               "revoked_at": _iso(row["revoked_at"])}
        if row["direction"] == "in":
            last = self.core.store.one(
                "SELECT outcome, reason FROM webhook_deliveries WHERE hook = ? AND finished_at IS NOT NULL "
                "ORDER BY finished_at DESC, rowid DESC LIMIT 1", (row["id"],))
            out.update(url=self._url(row), to=row["target"], project=row["project"],
                       last_dispatch=dict(last) if last is not None else None,
                       **{key: opts[key] for key in ("header", "prefix", "encoding", "tolerance_s", "fields", "template", "event_field") if key in opts})
        else:
            out.update(address=f"{self.name}:out:{row['name']}", allow_private=opts.get("allow_private", False),
                       senders=opts.get("senders", []), signing="dual" if row["verify"] == "standard" else row["verify"])
        return out

    def hook_views(self, *, include_revoked: bool = False) -> list[dict[str, Any]]:
        where = "" if include_revoked else "WHERE revoked_at IS NULL"
        return [self._view(dict(row)) for row in self.core.store.q(f"SELECT * FROM webhooks {where} ORDER BY name, created_at")]

    def _count(self, hook_id: str, *, refused: str | None = None) -> None:
        if refused:
            self.core.store.x("UPDATE webhooks SET refused = refused + 1, last_refusal = ? WHERE id = ?", (refused, hook_id))
        else:
            self.core.store.x("UPDATE webhooks SET events = events + 1, last_event_at = ? WHERE id = ?", (self.core.clock(), hook_id))

    # Lifecycle ----------------------------------------------------------------------------------

    def routes(self) -> list[Route]:
        return [Route(f"{HOOK_PATH}/{{hook}}", self.receive, methods=["POST"]),
                Route(f"{HOOK_PATH}/{{hook}}/{{secret}}", self.receive, methods=["POST"])]

    async def start(self) -> None:
        if self.http is not None:
            return
        self.http = httpx.AsyncClient(timeout=10, transport=self.core.http_transport, follow_redirects=False, trust_env=False,
                                      limits=httpx.Limits(max_connections=100, max_keepalive_connections=0),
                                      headers={"User-Agent": "SwB-Webhook"})
        self._work_ready.set()
        self.core.spawn(self._run_pending(), name=f"{self.name}-dispatch")

    async def aclose(self) -> None:
        if self.http is not None:
            await self.http.aclose()

    def status(self) -> dict[str, Any]:
        views = self.hook_views()
        return {"configured": True, "state": "connected", "inbound": sum(r["direction"] == "in" for r in views),
                "outbound": sum(r["direction"] == "out" for r in views), "waiting": [r["name"] for r in views if r["secret"] == "waiting"],
                "events": sum(r["events"] for r in views), "refused": sum(r["refused"] for r in views)}

    def status_for(self, principal: Principal) -> dict[str, Any]:
        return self.status() if self._is_owner(principal) else {"configured": True, "state": "connected"}

    async def targets(self) -> list[dict[str, Any]]:
        return [{"kind": "out", "id": r["name"], "name": f"Webhook {r['name']}", "slugs": [f"webhook-{r['name']}"]}
                for r in self.core.store.q("SELECT name FROM webhooks WHERE direction = 'out' AND revoked_at IS NULL ORDER BY name")]

    def filter_targets(self, principal: Principal, targets: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if self._is_owner(principal):
            return targets
        allowed = {r["name"] for r in self.core.store.q("SELECT name, settings FROM webhooks WHERE direction = 'out' AND revoked_at IS NULL")
                   if self._can_send(principal, r["settings"])}
        return [target for target in targets if target["id"] in allowed]

    def actions(self) -> list[Action]:
        return [Action("create", "Create a webhook", "Create a named inbound or outbound webhook.", self.create),
                Action("list", "List webhooks", "List webhooks with their URL, target, counts and secret state.", self.list_hooks, read_only=True),
                Action("rotate", "Rotate a webhook secret", "Ask for a new webhook secret, keeping the old one for a grace period.", self.rotate),
                Action("revoke", "Revoke a webhook", "Revoke a webhook and delete its secrets.", self.revoke, destructive=True, idempotent=True),
                Action("test", "Test a webhook", "Send a signed sample event through the webhook.", self.test),
                Action("send", "Send to a webhook", "POST a signed message to an outbound webhook.", self.send, capped=True)]

    def mcp_tools(self, mcp: Any, kit: Any) -> None:
        from .mcp_tools import register

        register(self, mcp, kit)

    async def connect_steps(self, kind: str, principal: Principal, project: str | None, choose: dict[str, Any] | None) -> dict[str, Any]:
        return {"done": [], "next": [{"by": "you", "do": f"Call {self.name}_create with the webhook settings."}]}

    # Owner tools --------------------------------------------------------------------------------

    @staticmethod
    def _is_owner(principal: Principal) -> bool:
        return principal.is_unrestricted_owner or (principal.kind == "owner_session" and principal.trust == "owner")

    def _owner(self, call: Call) -> None:
        if not self._is_owner(call.principal):
            raise BlockRefused(OWNER_REQUIRED, OWNER_REQUIRED)

    def _can_send(self, principal: Principal, settings: str) -> bool:
        return self._is_owner(principal) or (
            principal.kind in ("key", "oauth", "connect") and f"agent:{principal.source}" in json.loads(settings).get("senders", [])
        )

    @staticmethod
    def _outbound_settings(direction: str, opts: dict[str, Any], allow_private: bool | None,
                           senders: list[str] | None) -> dict[str, Any]:
        if allow_private is None and senders is None:
            return opts
        if direction != "out":
            raise BlockError("Set receiver access on an outbound webhook.")
        if allow_private is not None:
            if type(allow_private) is not bool:
                raise BlockError("Set allow_private to a Boolean.")
            opts["allow_private"] = allow_private
        if senders is not None:
            if not isinstance(senders, list) or any(
                not isinstance(s, str) or not s.startswith("agent:") or not AGENT_RE.fullmatch(s.removeprefix("agent:"))
                for s in senders
            ):
                raise BlockError("Use an agent address for each sender.")
            opts["senders"] = list(dict.fromkeys(senders))
        return opts

    @staticmethod
    def _receiver_url(url: Any, opts: dict[str, Any]) -> str:
        if not isinstance(url, str) or not valid_webhook_url(url, allow_private=opts.get("allow_private") is True):
            raise BlockError("Use an HTTPS receiver URL.")
        return url

    @staticmethod
    def _signing_secret() -> str:
        return "whsec_" + base64.b64encode(secrets.token_bytes(32)).decode()

    async def create(self, call: Call, *, name: str, direction: str = "in", verify: str | None = None, to: str | None = None,
                     project: str | None = None, header: str | None = None, prefix: str | None = None, encoding: str | None = None,
                     tolerance_s: int | None = None, fields: list[str] | None = None, template: str | None = None,
                     event_field: str | None = None, allow_private: bool | None = None, senders: list[str] | None = None,
                     url: str | None = None, signing: str | None = None) -> dict[str, Any]:
        self._owner(call)
        name = str(name or "").strip().lower()
        if not NAME_RE.fullmatch(name):
            raise BlockError("name must be 1 to 40 lowercase letters, digits or dashes, starting with a letter or digit")
        if direction not in DIRECTIONS:
            raise BlockError("direction must be in or out")
        if self.core.store.one("SELECT 1 FROM webhooks WHERE name = ? AND revoked_at IS NULL", (name,)):
            raise BlockError(f"webhook {name!r} exists; rotate or revoke it, or pick another name")
        hook_id = "wh_" + secrets.token_hex(16)
        current, _, url_name = _secret_names(hook_id)
        now = self.core.clock()
        actor = f"{call.principal.kind}:{call.principal.source}"
        opts = self._outbound_settings(direction, {}, allow_private, senders)
        if direction == "out":
            if any(value is not None for value in (verify, to, project, header, prefix, encoding, tolerance_s, fields, template, event_field)):
                raise BlockError("Use the outbound webhook settings.")
            mode = signing if signing is not None else "v1a"
            if mode not in ("v1a", "v1"):
                raise BlockError("Choose v1a or v1 signing.")
            address = self._receiver_url(url, opts)
            secret = self._signing_secret() if mode == "v1" else None

            def save(db: Any) -> None:
                db.execute("INSERT INTO webhooks(id, name, direction, verify, settings, created_at, created_by) VALUES (?, ?, 'out', ?, ?, ?, ?)",
                           (hook_id, name, mode, dumps(opts), now, actor))
                self.core.claims.save_secret(url_name, address, connection=db)
                if secret:
                    self.core.claims.save_secret(current, secret, connection=db)

            try:
                self.core.store.tx(save)
            except sqlite3.IntegrityError:
                raise BlockError("Choose an unused webhook name.") from None
            call.note(target=name, ref=hook_id)
            return {**self._view(self._active(name)), **({"signing_secret": secret} if secret else {})}
        if url is not None or signing is not None:
            raise BlockError("Use the outbound webhook settings for the receiver URL or signing mode.")
        try:
            verify = v.scheme(verify)
            opts = v.settings(verify, header=header, prefix=prefix, encoding=encoding, tolerance_s=tolerance_s)
        except ValueError as exc:
            raise BlockError(str(exc)) from None
        if fields is not None:
            if not isinstance(fields, list) or not 1 <= len(fields) <= MAX_FIELDS or any(not isinstance(f, str) or not FIELD_RE.fullmatch(f) for f in fields):
                raise BlockError(f"fields must list 1 to {MAX_FIELDS} dotted paths such as data.object.id")
            opts["fields"] = list(dict.fromkeys(fields))
        if template is not None:
            if not isinstance(template, str) or not template.strip() or len(template) > TEMPLATE_LIMIT or any(ord(c) < 32 for c in template):
                raise BlockError(f"template must be one line of up to {TEMPLATE_LIMIT} characters")
            if any(not FIELD_RE.fullmatch(path) for path in PLACEHOLDER_RE.findall(template)):
                raise BlockError("template placeholders look like {data.object.id}")
            opts["template"] = template.strip()
        if event_field is not None:
            if not isinstance(event_field, str) or not FIELD_RE.fullmatch(event_field):
                raise BlockError("event_field must be a dotted path such as event.type")
            opts["event_field"] = event_field
        if not isinstance(to, str) or not to.strip():
            raise BlockError("Pass to: an agent (agent:claude), a route, a session or another target from targets")
        to = to.strip()
        try:
            addr = await self.core.resolve_to(to)
        except Exception as exc:
            raise BlockError(str(exc)) from None
        if addr.block == self.name:
            raise BlockError("an inbound webhook can't target another webhook; choose an agent, route or session")
        if project is not None:
            try:
                project = self.core.projects.get(project).slug
            except ProjectError as exc:
                raise BlockError(str(exc)) from None
        self._insert("INSERT INTO webhooks(id, name, direction, verify, settings, target, project, created_at, created_by, public_url) "
                     "VALUES (?, ?, 'in', ?, ?, ?, ?, ?, ?, ?)", (hook_id, name, verify, dumps(opts), to, project, now, actor, self.core.base_url), name)
        self._check_secret({"id": hook_id, "direction": "in", "verify": verify})
        channel = f"channel:{self.name}/{name}"
        if self.core.visibility.explicit(channel) is None:
            self.core.visibility.set(channel, "shared", actor, now)
        secret = self._new_inbound_secret(current, verify)
        call.note(target=name, ref=hook_id)
        view = self._view(self._active(name))
        steps = ([{"by": "you", "do": "Set the credential and webhook URL on the sender."}] if secret else [
            {"by": "person", "do": self._secret_step(verify), "link": self._secret_link(current, name)},
            {"by": "person", "do": f"Paste {view['url']} into the provider's webhook settings."},
        ])
        if share := await self._target_step(name, to, addr):
            steps.append(share)
        steps.append({"by": "you", "do": f"Call webhook_test with name {name} when the sender is ready."})
        return {**view, "next": steps, **({"signing_secret": secret} if secret else {})}

    def _insert(self, sql: str, args: tuple[Any, ...], name: str) -> None:
        try:
            self.core.store.x(sql, args)
        except sqlite3.IntegrityError:
            raise BlockError(f"webhook {name!r} exists; rotate or revoke it, or pick another name") from None

    def _close_links(self, db: Any, names: tuple[str, ...]) -> None:
        marks = ", ".join("?" for _ in names)
        db.execute(f"DELETE FROM claim_links WHERE name IN ({marks})", names)
        db.execute(f"""DELETE FROM claim_groups WHERE EXISTS (
                         SELECT 1 FROM json_each(claim_groups.fields) AS field
                         WHERE json_extract(field.value, '$.name') IN ({marks})
                      )""", names)

    def _secret_link(self, current: str, name: str) -> str:
        return self.core.claims.mint(current, self.core.base_url, kind="webhook_secret", label=f"Webhook secret for {name}")

    def _new_inbound_secret(self, current: str, verify: str) -> str | None:
        if verify in GENERATED:
            secret = secrets.token_hex(32)
            self.core.claims.save_secret(current, secret)
            return secret
        return None

    @staticmethod
    def _secret_step(verify: str, *, rotated: bool = False) -> str:
        if rotated:
            return "Save the new secret here, then set it in the sender."
        if verify in v.PRESETS:
            return "Copy the signing secret from the provider and save it here."
        return "Save a long random secret here, and set the same secret in the sender."

    async def _target_step(self, name: str, to: str, addr: Address) -> dict[str, Any] | None:
        """The visibility_set call that lets this hook wake its target, when the target is private to it."""
        who = Who(owner=False, workspace=f"{self.name}-{name}")
        slugs = self.core.slug_map(await self.core.targets()) if addr.block != "agent" else {}
        resources = self.core.target_visibility_resources(to, addr, slugs=slugs)
        if not resources or self.core.visibility.allows(who, *resources):
            return None
        rule = self.core.visibility.rule(*resources)
        entry = f"workspace:{self.name}-{name}"
        value = sorted({*rule, entry}) if isinstance(rule, tuple) else [entry]
        return {"by": "you", "do": f"Events wait as context until {resources[0]} admits this webhook.",
                "call": {"tool": "visibility_set", "arguments": {"resource": resources[0], "visibility": value}}}

    async def list_hooks(self, call: Call, *, include_revoked: bool = False) -> dict[str, Any]:
        self._owner(call)
        return {"webhooks": self.hook_views(include_revoked=include_revoked)}

    async def rotate(self, call: Call, *, name: str, grace_s: int = 0, allow_private: bool | None = None,
                     senders: list[str] | None = None, url: str | None = None, signing: str | None = None) -> dict[str, Any]:
        self._owner(call)
        if type(grace_s) is not int or not 0 <= grace_s <= MAX_GRACE_S:
            raise BlockError(f"grace_s must be a whole number of seconds from 0 to {MAX_GRACE_S}")
        row = self._active(name)
        opts = self._outbound_settings(row["direction"], json.loads(row["settings"]), allow_private, senders)
        current, previous, url_name = _secret_names(row["id"])
        now = self.core.clock()
        if row["direction"] == "out":
            mode = signing if signing is not None else row["verify"]
            if signing is not None and signing not in ("v1", "v1a"):
                raise BlockError("Choose v1a or v1 signing.")
            address = self._receiver_url(url, opts) if url is not None else None
            secret = self._signing_secret() if mode != "v1a" else None
            old = self.core.secret(current) if grace_s and secret else None

            def save(db: Any) -> None:
                if address is not None:
                    self.core.claims.save_secret(url_name, address, connection=db)
                self.core.claims.save_secret(current, secret, connection=db)
                self.core.claims.save_secret(previous, old, connection=db)
                db.execute("UPDATE webhooks SET verify = ?, rotated_at = ?, previous_until = ?, settings = ? WHERE id = ?",
                           (mode, now, now + grace_s if old else None, dumps(opts), row["id"]))
                self._close_links(db, (current, url_name))

            self.core.store.tx(save)
            call.note(target=row["name"], ref=row["id"])
            return {**self._view(self._active(name)), **({"signing_secret": secret} if secret else {})}
        if url is not None or signing is not None:
            raise BlockError("Use the outbound webhook settings for the receiver URL or signing mode.")
        old = self.core.secret(current)
        if grace_s and old:
            self.core.claims.save_secret(previous, old)
        else:
            self.core.claims.save_secret(previous, None)
        self.core.store.x("UPDATE webhooks SET rotated_at = ?, previous_until = ?, settings = ? WHERE id = ?",
                          (now, now + grace_s if grace_s and old else None, dumps(opts), row["id"]))
        call.note(target=row["name"], ref=row["id"])
        self.core.store.tx(lambda db: self._close_links(db, (current, url_name)))
        if secret := self._new_inbound_secret(current, row["verify"]):
            return {**self._view(self._active(name)), "signing_secret": secret,
                    "next": [{"by": "you", "do": "Set the new credential on the sender."}]}
        link = self._secret_link(current, row["name"])
        return {**self._view(self._active(name)), "next": [
            {"by": "person", "do": self._secret_step(row["verify"], rotated=True), "link": link}]}

    async def revoke(self, call: Call, *, name: str) -> dict[str, Any]:
        self._owner(call)
        row = self._active(name)
        names = _secret_names(row["id"])

        entry = f"workspace:{self.name}-{row['name']}"

        def revoke(db: Any) -> None:
            db.execute("UPDATE webhooks SET revoked_at = ? WHERE id = ?", (self.core.clock(), row["id"]))
            db.execute("DELETE FROM secrets WHERE name IN (?, ?, ?)", names)
            self._close_links(db, names)
            db.execute("DELETE FROM visibility WHERE resource IN (?, ?)",
                       (f"channel:{self.name}/{row['name']}", f"target:{self.name}-{row['name']}"))
            for grant in db.execute("SELECT resource, value FROM visibility WHERE ',' || value || ',' LIKE ?", (f"%,{entry},%",)).fetchall():
                kept = [item for item in grant["value"].split(",") if item != entry]
                db.execute("UPDATE visibility SET value = ? WHERE resource = ?", (",".join(kept) or "private", grant["resource"]))

        self.core.store.tx(revoke)
        self.core.owner_notice_clear(self._notice_key(row["id"]))
        call.note(target=row["name"], ref=row["id"])
        return {"ok": True, "name": row["name"], "revoked": True}

    async def test(self, call: Call, *, name: str) -> dict[str, Any]:
        self._owner(call)
        row = self._active(name)
        if row["direction"] == "out":
            call.note(target=f"{self.name}:out:{row['name']}")
            return await self._deliver(row, {"type": "swb.test", "data": {"text": "SwB test message", "webhook": row["name"]}}, call=call)
        now = int(self.core.clock())
        found = self._secrets(row)
        if not found:
            raise BlockError(f"webhook {row['name']!r} waits for its secret; open the link from webhook_create or webhook_rotate")
        opts = json.loads(row["settings"] or "{}")
        body = _json(self._sample(row["verify"], now))
        headers = {k.lower(): val for k, val in v.sign(row["verify"], opts, found[0], body, now, msg_id=f"msg_{secrets.token_hex(8)}").items()}
        headers["content-type"] = "application/json"
        status, response, work = self._ingest(row, headers, body, "webhook_test", found[0] if row["verify"] == "path" else None)
        if work is None:
            return {"ok": False, "status": status, **response}
        outcome = await self._run_accepted(work, row["id"])
        return {"ok": outcome["outcome"] == "woke", "status": status, **outcome}

    @staticmethod
    def _sample(verify: str, now: int) -> dict[str, Any]:
        ident = secrets.token_hex(8)
        if verify == "stripe":
            return {"id": f"evt_test_{ident}", "object": "event", "type": "swb.test", "created": now,
                    "data": {"object": {"id": f"test_{ident}", "object": "test"}}}
        if verify == "linear":
            return {"type": "Test", "action": "create", "webhookTimestamp": now * 1000, "webhookId": ident,
                    "data": {"id": ident, "title": "SwB test event"}}
        if verify == "sentry":
            return {"action": "triggered", "data": {"event": {"event_id": ident, "title": "SwB test event"}}}
        return {"type": "swb.test", "id": ident, "timestamp": _iso(now), "data": {"text": "SwB test event"}}

    # Inbound ------------------------------------------------------------------------------------

    def _refuse(self, row: dict[str, Any] | None, ip: str, reason: str, status: int, *, retry_after: float | None = None,
                body: dict[str, Any] | None = None) -> JSONResponse:
        target = row["name"] if row else "unknown"
        if row:
            self._count(row["id"], refused=reason)
        self.core.audit.record_refusal(origin=self.name, client=ip, destination=self.name, action="webhook", target=target, detail=reason)
        headers = {"Retry-After": str(int(retry_after + 0.999))} if retry_after is not None else None
        return JSONResponse(body or {"error": reason}, status, headers=headers)

    async def receive(self, request: Request) -> Response:
        ip = client_ip(request.scope)
        hook_id, path_secret = request.path_params["hook"], request.path_params.get("secret")
        found = self.core.store.one("SELECT * FROM webhooks WHERE id = ?", (hook_id,)) if HOOK_ID_RE.fullmatch(hook_id) else None
        row = dict(found) if found is not None else None
        if row is None or row["direction"] != "in" or row["revoked_at"]:
            if (wait := self.limiter.blocked("webhook_unknown", ip)) is not None:
                return self._refuse(None, ip, "rate limit", 429, retry_after=wait)
            self.limiter.hit("webhook_unknown", ip)
            if row is not None and row["revoked_at"]:
                return self._refuse(row, ip, "revoked webhook", 410)
            return self._refuse(None, ip, "unknown webhook", 404)
        chunks, size = [], 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > self.max_body:
                return self._refuse(row, ip, "body too large", 413)
            chunks.append(chunk)
        headers = {k.lower(): val for k, val in request.headers.items()}
        try:
            status, response, work = self._ingest(row, headers, b"".join(chunks), ip, path_secret, public_url=REQUEST_BASE.get())
        except sqlite3.Error as exc:
            log.warning("webhook %s acceptance failed: %s", row["name"], type(exc).__name__)
            return JSONResponse({"error": "delivery storage unavailable"}, 503)
        if status in (401, 404):
            key = f"{row['id']}:{ip}"
            if (wait := self.limiter.blocked("webhook_fail", key)) is not None:
                return self._refuse(row, ip, "rate limit", 429, retry_after=wait)
            self.limiter.hit("webhook_fail", key)
        retry = {"Retry-After": str(QUEUE_RETRY_S)} if status == 503 and response.get("error") == QUEUE_FULL else None
        return JSONResponse(response, status, headers=retry, background=BackgroundTask(self._run_accepted, work, hook_id) if work else None)

    def _ingest(self, row: dict[str, Any], headers: dict[str, str], body: bytes, ip: str,
                path_secret: str | None, *, public_url: str | None = None) -> tuple[int, dict[str, Any], str | None]:
        found = self._secrets(row)
        if not found:
            self._refuse(row, ip, "secret not set", 503)
            return 503, {"error": "secret not set"}, None
        opts = json.loads(row["settings"] or "{}")
        try:
            verified = v.verify_any(row["verify"], opts, found, body, headers, self.core.clock(), path_secret=path_secret)
        except v.VerifyError as exc:
            if exc.reason == "unusable secret":
                self._refuse(row, ip, "secret unusable", 503)
                return 503, {"error": "secret unusable"}, None
            status = 404 if exc.reason == "unknown webhook" else 401
            self._refuse(row, ip, exc.reason, status)
            return status, {"error": "unknown webhook" if status == 404 else "invalid signature"}, None
        try:
            data = self._parse(body, headers.get("content-type", ""))
            payload = dumps(data)
        except (ValueError, RecursionError):
            self._refuse(row, ip, "invalid body", 400)
            return 400, {"error": "invalid body"}, None
        request_id = headers.get("idempotency-key") if row["verify"] in ("bearer", "path") else None
        if request_id is not None and not v.DELIVERY_RE.fullmatch(request_id):
            self._refuse(row, ip, "invalid request id", 400)
            return 400, {"error": "invalid request id"}, None
        digest = hashlib.sha256(body).hexdigest()
        key = f"request:{request_id}" if request_id is not None else verified.replay_key
        handle = self.core.inbox.new_handle()
        fallback_id = digest[:16] if key is not None else handle.removeprefix("h_")
        delivery = verified.delivery or request_id or f"d_{fallback_id}"
        event = self._event(row, opts, data, headers)
        hook_id, now = row["id"], self.core.clock()

        def accept(db: sqlite3.Connection) -> str:
            db.execute("DELETE FROM webhook_seen WHERE at <= ?", (now - SEEN_TTL_S,))
            db.execute("DELETE FROM webhook_deliveries WHERE replay_key IS NOT NULL AND finished_at <= ?", (now - SEEN_TTL_S,))
            if key is not None:
                prior = db.execute("SELECT digest FROM webhook_deliveries WHERE hook = ? AND replay_key = ?", (hook_id, key)).fetchone()
                if prior is not None:
                    return "conflict" if request_id is not None and prior["digest"] != digest else "duplicate"
                if db.execute("SELECT 1 FROM webhook_seen WHERE hook = ? AND key = ?", (hook_id, key)).fetchone():
                    return "duplicate"
            if db.execute("SELECT 1 FROM webhook_deliveries WHERE hook = ? AND finished_at IS NULL LIMIT 1 OFFSET ?",
                          (hook_id, MAX_PENDING_PER_HOOK - 1)).fetchone():
                return "overflow"
            db.execute("INSERT INTO webhook_deliveries(handle, hook, replay_key, digest, delivery, client, event, payload) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (handle, hook_id, key, digest, delivery, ip, event, payload))
            db.execute("UPDATE webhooks SET events = events + 1, last_event_at = ?, public_url = COALESCE(?, public_url) WHERE id = ?",
                       (now, public_url, hook_id))
            return "accepted"

        acceptance = self.core.store.tx(accept)
        if acceptance == "conflict":
            self._refuse(row, ip, "request id already used", 409)
            return 409, {"error": "request id already used"}, None
        if acceptance == "duplicate":
            self._refuse(row, ip, "duplicate delivery", 200)
            return 200, {"ok": True, "duplicate": True}, None
        if acceptance == "overflow":
            self._refuse(row, ip, QUEUE_FULL, 503)
            return 503, {"error": QUEUE_FULL}, None
        self._work_ready.set()
        return 200, {"ok": True}, handle

    async def _run_pending(self) -> None:
        await self.core.updates.wait_until_live()
        while True:
            await self._work_ready.wait()
            self._work_ready.clear()
            try:
                for row in self.core.store.q("SELECT DISTINCT hook FROM webhook_deliveries WHERE finished_at IS NULL"):
                    hook = row["hook"]
                    if hook not in self._workers:
                        self._workers.add(hook)
                        self.core.spawn(self._drain_hook(hook), name=f"{self.name}-hook-dispatch")
            except sqlite3.Error as exc:
                log.warning("webhook dispatch storage failed: %s", type(exc).__name__)
                await asyncio.sleep(1)
                self._work_ready.set()

    async def _drain_hook(self, hook: str) -> None:
        try:
            while (job := self.core.store.one(
                "SELECT handle FROM webhook_deliveries WHERE hook = ? AND finished_at IS NULL ORDER BY rowid LIMIT 1", (hook,)
            )):
                await self._process(job["handle"], hook)
        except sqlite3.Error as exc:
            log.warning("webhook dispatch storage failed: %s", type(exc).__name__)
            await asyncio.sleep(1)
        finally:
            self._workers.discard(hook)
            self._work_ready.set()

    async def _run_accepted(self, handle: str, hook: str) -> dict[str, Any]:
        try:
            return await self._process(handle, hook)
        except sqlite3.Error as exc:
            log.warning("webhook dispatch storage failed: %s", type(exc).__name__)
            self._work_ready.set()
            return {"outcome": "pending", "reason": "dispatch storage is unavailable"}

    def _notice_key(self, hook_id: str) -> str:
        return f"{self.name}:{hook_id}:dispatch"

    async def _process(self, handle: str, hook: str) -> dict[str, Any]:
        lock = self._work_locks.get(hook)
        if lock is None:
            self._work_locks[hook] = lock = asyncio.Lock()
        async with lock:
            job, result = None, None
            for attempt, delay in enumerate((*STORAGE_RETRY_DELAYS, None), start=1):
                try:
                    if job is None:
                        job = self.core.store.one("SELECT * FROM webhook_deliveries WHERE handle = ?", (handle,))
                    if job is None:
                        return {"outcome": "dropped", "reason": "delivery expired"}
                    if job["finished_at"] is not None:
                        return {key: job[key] for key in ("outcome", "reason", "delivery", "conversation") if job[key] is not None}
                    self.core.store.n("UPDATE webhook_deliveries SET attempts = ? WHERE handle = ?", (job["attempts"] + attempt, handle))
                    row = self.core.store.one("SELECT * FROM webhooks WHERE id = ?", (hook,))
                    if result is None:
                        if row is None or row["revoked_at"] is not None:
                            result = {"outcome": "dropped", "reason": "webhook revoked"}
                        else:
                            try:
                                result = await self._dispatch(dict(row), dict(job))
                            except sqlite3.Error:
                                if delay is not None:
                                    raise
                                result = {"outcome": "failed", "reason": "dispatch storage is unavailable"}
                            except Exception as exc:
                                log.warning("webhook %s dispatch failed: %s", row["name"], type(exc).__name__)
                                result = {"outcome": "failed", "reason": "dispatch failed"}
                    self._finish(job, row, result)
                    return {**result, "delivery": job["delivery"]}
                except sqlite3.Error as exc:
                    if delay is None:
                        raise
                    log.warning("webhook dispatch storage failed: %s", type(exc).__name__)
                    await asyncio.sleep(delay)
        raise RuntimeError("webhook dispatch did not reach an outcome")

    def _finish(self, job: sqlite3.Row, row: sqlite3.Row | None, result: dict[str, Any]) -> None:
        hook, handle = job["hook"], job["handle"]
        outcome, reason = result["outcome"], result.get("reason")
        failed = outcome in ("failed", "not_woken")
        if failed and row is not None and row["revoked_at"] is None:
            why = f"the {reason}" if reason.startswith("target ") else reason
            self.core.owner_notice(self._notice_key(hook), NoticeTitle("webhookAttention", f"Webhook {row['name']} needs attention", name=row["name"]),
                                   f"Webhook {row['name']} could not wake its target because {why}.", project=row["project"])
        elif outcome == "woke":
            self.core.owner_notice_clear(self._notice_key(hook))

        def finish(db: sqlite3.Connection) -> None:
            db.execute("UPDATE webhook_deliveries SET outcome = ?, reason = ?, conversation = ?, finished_at = ?, payload = NULL "
                       "WHERE handle = ?", (outcome, reason, result.get("conversation"), self.core.clock(), handle))
            db.execute("DELETE FROM webhook_deliveries WHERE hook = ? AND replay_key IS NULL AND finished_at IS NOT NULL AND rowid != "
                       "(SELECT rowid FROM webhook_deliveries WHERE hook = ? AND finished_at IS NOT NULL "
                       "ORDER BY finished_at DESC, rowid DESC LIMIT 1)", (hook, hook))
            if failed:
                db.execute("UPDATE webhooks SET refused = refused + 1, last_refusal = ? WHERE id = ?", (reason, hook))

        self.core.store.tx(finish)

    @staticmethod
    def _parse(body: bytes, content_type: str) -> Any:
        lead = body.lstrip()[:1]
        if lead in (b"{", b"[") or "json" in content_type.lower():
            if not body.strip():
                return {}
            try:
                return json.loads(body)
            except RecursionError:
                raise ValueError("nested too deep") from None
        text = body.decode("utf-8", "replace")
        if "application/x-www-form-urlencoded" in content_type.lower():
            return dict(parse_qsl(text, keep_blank_values=True, max_num_fields=FORM_FIELDS))
        return text if text.strip() else {}

    @staticmethod
    def _event(row: dict[str, Any], opts: dict[str, Any], data: Any, headers: dict[str, str]) -> str | None:
        verify = row["verify"]
        if verify == "linear":
            value = ".".join(str(x) for x in (_pick(data, "type"), _pick(data, "action")) if isinstance(x, str))
        elif verify == "sentry":
            value = ".".join(x for x in (headers.get("sentry-hook-resource"), _pick(data, "action")) if isinstance(x, str) and x)
        elif "event_field" in opts:
            value = _pick(data, opts["event_field"])
        else:
            value = next((x for path in PRESET_EVENT.get(verify, GENERIC_EVENT) if isinstance(x := _pick(data, path), str) and x), None)
        return value if isinstance(value, str) and EVENT_RE.fullmatch(value) else None

    def _parts(self, name: str, opts: dict[str, Any], data: Any) -> dict[str, AuthoredText]:
        author = f"{self.name}:{name}"
        parts: dict[str, AuthoredText] = {}
        if template := opts.get("template"):
            parts["summary"] = {"text": PLACEHOLDER_RE.sub(lambda m: _text(_pick(data, m[1])), template), "author_id": author, "owner": False}
        if fields := opts.get("fields"):
            picked = {path: _value(_pick(data, path)) for path in fields}
            parts["fields"] = {"text": json.dumps(picked, ensure_ascii=False, indent=1), "author_id": author, "owner": False}
        elif not template or data:
            raw = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
            parts["payload"] = {"text": raw if len(raw) <= PAYLOAD_LIMIT else raw[:PAYLOAD_LIMIT] + "...", "author_id": author, "owner": False}
        return parts

    async def _dispatch(self, row: dict[str, Any], job: dict[str, Any]) -> dict[str, Any]:
        from ...core import CoreError

        name, target, project = row["name"], row["target"], row["project"]
        event, delivery, ip, handle = job["event"], job["delivery"], job["client"], job["handle"]
        generated = {"webhook": name, "event": event, "delivery": neutralize(delivery)}
        parts = self._parts(name, json.loads(row["settings"]), json.loads(job["payload"]))
        rendered = frame_parts(parts, f"in webhook {name}")
        details = FramedText(join_parts(rendered))
        title = subject(f"Webhook {name}", "", None, event or "Event", verb="", trust="external")
        authored_title = display_subject(event, parts.get("summary", {}).get("text"), "")
        display_title = authored_title or "Webhook event"
        title_meta = {} if authored_title else {
            "display_title_key": "server.inbox.title.webhookEvent", "display_title_args": {},
        }
        tail = f"Webhook {name} delivery {generated['delivery']}."
        text = wake_text(title, details, None, tail)
        who = Who(owner=False, workspace=f"{self.name}-{name}")

        def audit(action: str, outcome: str, detail: str | None = None) -> None:
            self.core.audit.record(origin=self.name, source=f"{self.name}:{name}", client=ip, destination=self.name, action=action,
                                   outcome=outcome, target=target, ref=delivery, title=title, detail=detail)

        async def note_context(address: Address | None, reason: str, *, failed: bool = False) -> dict[str, Any]:
            item = {**generated, "subject": title, "text": text, "trust": "external", "target": target, "note": CONTEXT_NOTE,
                    "from": {"block": self.name, "space": f"{self.name}-{name}", "trust": "external"}}
            agents = self.core.target_agents(address) if address else set()
            for agent in sorted(agents or {"owner"}):
                found = self.core.store.one("SELECT handle FROM handles WHERE owner = ? AND destination = ? AND ref = ? AND project IS ?",
                                            (agent, self.name, name, project))
                handle = found["handle"] if found else self.core.inbox.open_handle(
                    owner=agent, destination=self.name, ref=name, project=project, title=display_title, meta=title_meta, status="following")
                await self.core.inbox.add(handle, "context", item)
            audit("context_noted", "ok", reason)
            return {"outcome": "failed" if failed else "context", "reason": reason}

        def drop(reason: str) -> dict[str, Any]:
            audit("webhook", "dropped", reason)
            return {"outcome": "dropped", "reason": reason}

        if not self.core.visibility.allows(who, f"channel:{self.name}/{name}"):
            return drop("channel access restricted")
        try:
            addr = await self.core.resolve_to(target)
        except (BlockError, CoreError, ValueError):
            return await note_context(None, "target is unavailable", failed=True)
        if addr.block == self.name or (addr.block == "agent" and addr.id not in self.core.known_agents()):
            return await note_context(None, "target is unavailable", failed=True)
        try:
            slugs = self.core.slug_map(await self.core.targets()) if addr.block != "agent" else {}
            resources = self.core.target_visibility_resources(target, addr, slugs=slugs)
            if not resources or not self.core.visibility.allows(who, *resources):
                return await note_context(addr, "target access restricted")
            principal = Principal(self.name, ip, self.name, origin=self.name, trust="external", visibility_who=who)
            prior = self.core.inbox.handle(handle) if addr.block == "agent" and addr.id == "owner" else None
            if prior is not None and prior["meta"].get("for_owner") and prior["ref"] == self.name:
                out = {"conversation": handle, "delivered": prior["status"] == "delivered"}
            else:
                out = await self.core.send(principal, to=target, task=text, project=project, title=title, handle=handle,
                                           handle_meta={"display_subject": display_title, **title_meta, **({"boundary": project} if project else {})})
        except (BlockError, CoreError, ValueError) as exc:
            log.warning("webhook %s wake failed: %s", name, type(exc).__name__)
            audit("webhook", "error", type(exc).__name__)
            return await note_context(addr, "target delivery failed", failed=True)
        conversation = out.get("conversation")
        if (out.get("woke") is False or (out.get("fired") is False and not out.get("already_fired"))
                or out.get("delivered") is False or out.get("ok") is False):
            reason = "target did not wake"
            audit("webhook", "error", reason)
            return {"outcome": "not_woken", "reason": reason, "conversation": conversation}
        audit("webhook", "ok", "woke")
        return {"outcome": "woke", "conversation": conversation}

    # Outbound -----------------------------------------------------------------------------------

    async def send(self, call: Call, *, task: str, target: str | None = None, title: str | None = None, project: str | None = None,
                   **_: Any) -> dict[str, Any]:
        kind, _, ident = (target or "").partition(":")
        if kind != "out" or not ident:
            raise BlockError(f"send to {self.name}:out:<name>; see webhook_list")
        principal = call.principal
        name = ident.strip().lower()
        call.note(target=f"{self.name}:out:{name}")
        try:
            row = self._active(name, "out")
        except BlockError:
            if self._is_owner(principal):
                raise
            raise BlockError(TARGET_NOT_FOUND) from None
        if not self._can_send(principal, row["settings"]):
            raise BlockError(TARGET_NOT_FOUND)
        if "from" not in call.handle_meta:
            task, call.handle_meta = self.core.prepare_delivery(principal, task, meta=call.handle_meta)
        envelope = call.handle_meta
        sender = {field: envelope["from"][field] for field in ("agent", "label", "origin", "trust", "requester", "chain")}
        call.note(title=title, excerpt=task)
        return await self._deliver(row, {"type": "swb.message", "data": {
            "subject": title, "text": task, "from": sender, "trust": sender["trust"], "project": project,
            "requester": sender["requester"], "chain": sender["chain"],
            "conversation": call.handle}}, call=call)

    async def _deliver(self, row: dict[str, Any], message: dict[str, Any], *, call: Call) -> dict[str, Any]:
        _, _, url_name = _secret_names(row["id"])
        url = self.core.secret(url_name)
        keys = self._secrets(row) if row["verify"] != "v1a" else []
        if not url or (row["verify"] != "v1a" and not keys):
            raise BlockError("Set the receiver URL and signing mode with webhook_rotate.")
        allow_private = json.loads(row["settings"]).get("allow_private") is True
        try:
            if not valid_webhook_url(url, allow_private=allow_private):
                raise ValueError
            receiver = httpx.URL(url)
            host = receiver.raw_host.decode("ascii").rstrip(".")
            port = receiver.port or 443
            own_url = httpx.URL(self.core.base_url)
            if (host == own_url.host.rstrip(".") and port == (own_url.port or 443)) or (port != 443 and not allow_private):
                raise ValueError
            resolved = await asyncio.wait_for(
                asyncio.to_thread(getaddrinfo, host, port, type=SOCK_STREAM), timeout=10,
            )
            addresses = [str(ip_address(result[4][0])) for result in resolved]
            if not addresses or (not allow_private and not all(_public_ip(ip) for ip in addresses)):
                raise ValueError
            pinned = receiver.copy_with(host=addresses[0])
        except (httpx.InvalidURL, OSError, ValueError, TimeoutError):
            self._count(row["id"], refused=DESTINATION_REFUSED)
            raise BlockError(DESTINATION_REFUSED) from None
        msg_id = "msg_" + secrets.token_hex(12)
        body = _json({"id": msg_id, **message, "timestamp": _iso(self.core.clock())})
        if self.http is None:
            await self.start()
        status, delivered, retry_after = None, False, 0.0
        recorded = False
        for delay in RETRY_DELAYS:
            if delay or retry_after:
                await asyncio.sleep(max(delay, retry_after))
            retry_after = 0.0
            stamp = int(self.core.clock())
            try:
                signature = " ".join(v.standard_signature(v.standard_key(k), msg_id, stamp, body) for k in keys)
            except v.VerifyError:
                raise BlockError(f"webhook {row['name']!r} has an unusable signing secret; rotate it") from None
            headers = {"content-type": "application/json", "webhook-id": msg_id, "webhook-timestamp": str(stamp),
                       "host": receiver.netloc.decode("ascii")}
            if row["verify"] != "v1":
                kid, sign = self.core.webhook_keys.signer()
                headers["webhook-key-id"] = kid
                primary = sign(msg_id, stamp, body)
                signature = f"{primary} {signature}" if signature else primary
            headers["webhook-signature"] = signature
            if not recorded and (deliveries := getattr(self.core, "deliveries", None)) is not None:
                deliveries.record(msg_id, "webhook", body, agent=row["created_by"].partition(":")[2] or None, at=stamp)
                recorded = True
            try:
                response = await self.http.post(pinned, content=body, headers=headers, extensions={"sni_hostname": host})
            except (httpx.TransportError, httpx.TimeoutException):
                status = None
                continue
            status = response.status_code
            if status == 429:
                retry_after = _retry_after(response.headers.get("Retry-After", ""), self.core.clock())
            elif status < 500:
                delivered = 200 <= status < 300
                break
        if delivered:
            self._count(row["id"])
        else:
            self._count(row["id"], refused=f"receiver status {status}" if status else "receiver unreachable")
        call.note(ref=msg_id, outcome="ok" if delivered else "error", detail=None if delivered else f"status {status}")
        return {"ok": delivered, "delivered": delivered, "status": status, "webhook": row["name"], "id": msg_id}
