"""Owner-console credential metadata. No credential is decrypted for this view."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from .api_display import DisplayText
from .api_identity import registrant
from .audit import iso
from .blocks.webhook import _secret_names
from .claims import CLAIM_TTL_S, NAME_RE
from .env import env_value

if TYPE_CHECKING:
    from .core import Switchboard


def _label(value: str | None) -> str | None:
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", value) else None


def _actor_fields(value: str | None, field: str) -> dict[str, Any]:
    kind, _, name = (value or "").partition(":")
    if kind == "admin" or (kind == "key" and name == "owner"):
        return DisplayText("you", "tokens.actor.you").fields(field)
    return {field: _label(name) if kind in ("connect", "inbox_key", "key", "oauth") else None}


def _credential_name(text: str, key: str, **args: str | int) -> DisplayText:
    return DisplayText(text, f"tokens.credential.{key}", args)


_CLAUDE_ROUTINE_TOKEN = _credential_name("Claude routine token", "routineToken", platform="Claude")
_WEBHOOK_URL = _credential_name("Webhook URL", "webhookUrl")
_TOKEN = _credential_name("Token", "token")


def _credential_refs(core: Switchboard) -> dict[str, tuple[str, DisplayText, list[str]]]:
    refs: dict[str, tuple[str, DisplayText, list[str]]] = {}

    def add(ref: str | None, kind: str, name: DisplayText, used_by: str | None) -> None:
        if not ref or not NAME_RE.fullmatch(ref):
            return
        _, _, uses = refs.setdefault(ref, (kind, name, []))
        if used_by and used_by not in uses:
            uses.append(used_by)

    for block in core.blocks.values():
        kind = block.manifest.id
        uses = _label(block.name)
        if kind == "capy":
            name = _credential_name("Capy API key", "apiKey", platform="Capy")
            add("CAPY_API_KEY", "capy", name, uses)
            for ref in sorted({block.send_key_env, *block.keys} - {"CAPY_API_KEY"}):
                add(ref, "capy", name, uses)
        elif kind == "slack":
            name = _credential_name("Slack token", "platformToken", platform="Slack")
            for workspace, names in block.token_names.items():
                for ref in names:
                    add(ref, "slack", name, _label(workspace))
        elif kind in ("discord", "telegram"):
            platform = block.manifest.title
            add(block.token_env, kind, _credential_name(f"{platform} bot token", "botToken", platform=platform), uses)
        elif kind == "matrix":
            add(block.token_env, kind, _credential_name("Matrix access token", "accessToken", platform="Matrix"), uses)
        elif kind == "github":
            add(block.secret_env, "github", _credential_name("GitHub webhook secret", "platformWebhookSecret", platform="GitHub"), uses)
            add(block.api.app_id_env, "github", _credential_name("GitHub App ID", "appId", platform="GitHub"), uses)
            add(block.api.private_key_env, "github", _credential_name("GitHub private key", "privateKey", platform="GitHub"), uses)
            for sink in (block.config.get("sinks") or {}).values():
                add(sink.get("url_env"), "github", _credential_name("GitHub sink URL", "sinkUrl", platform="GitHub"), uses)
                if sink.get("signature") in ("stripe", "standard"):
                    add(sink.get("secret_env"), "github",
                        _credential_name("GitHub sink signing secret", "sinkSigningSecret", platform="GitHub"), uses)
        elif kind == "claude-routine":
            for routine in block.configured.values():
                add(routine["token_env"], "claude", _CLAUDE_ROUTINE_TOKEN, _label(routine["project"]) or uses)
        elif kind == "grok-routine":
            for routine in block.routines().values():
                scope = _label(routine["project"]) or uses
                add(routine["url_env"], "grok", _credential_name("Grok webhook URL", "platformWebhookUrl", platform="Grok"), scope)
                add(routine["secret_env"], "grok", _credential_name("Grok webhook secret", "platformWebhookSecret", platform="Grok"), scope)
        elif kind == "webhook":
            for hook in core.store.q("SELECT id, name, direction FROM webhooks WHERE revoked_at IS NULL"):
                secret, previous, url = _secret_names(hook["id"])
                outbound = hook["direction"] == "out"
                name = (_credential_name("Webhook signing secret", "webhookSigningSecret") if outbound
                        else _credential_name("Webhook secret", "webhookSecret"))
                add(secret, kind, name, hook["name"])
                add(previous, kind, name, hook["name"])
                if outbound:
                    add(url, kind, _WEBHOOK_URL, hook["name"])
    return refs


async def tokens(request: Request) -> JSONResponse:
    core = request.app.state.core
    now = core.clock()
    refs = _credential_refs(core)
    claims = {r["name"]: r for r in core.store.q(
        """WITH pending AS (
             SELECT name, MAX(expires_at) AS pending_until, MAX(require_https) AS require_https
             FROM claim_links WHERE expires_at > ? AND resolved = 0 GROUP BY name
           )
           SELECT s.name, COALESCE(p.require_https, s.require_https) AS require_https, s.sealed IS NOT NULL AS stored, p.pending_until
             FROM secrets s LEFT JOIN pending p ON p.name = s.name
           UNION ALL
           SELECT name, require_https, 0, pending_until FROM pending WHERE name NOT IN (SELECT name FROM secrets)""",
        (now,),
    ) if NAME_RE.fullmatch(r["name"])}
    saved = {r["target"]: r for r in core.store.q(
        """SELECT target, at, source FROM audit
           WHERE id IN (SELECT MAX(id) FROM audit WHERE action = 'token_claim' AND outcome = 'ok' GROUP BY target)"""
    )}

    matrix_claims = {}
    for block in core.blocks.values():
        if block.manifest.id != "matrix":
            continue
        pending = core.store.one(
            """SELECT created_at, expires_at, created_by FROM block_claims
               WHERE block = ? AND name = 'bot_token' AND used_at IS NULL AND expires_at > ?
               ORDER BY created_at DESC LIMIT 1""",
            (block.name, now),
        )
        scoped = block.claims.stored("bot_token")
        matrix_claims[block.token_env] = (pending, {"source": scoped["set_by"], "at": scoped["set_at"]} if scoped else None)

    waiting: list[dict[str, Any]] = []
    stored: list[dict[str, Any]] = []
    for ref in sorted(refs.keys() | claims.keys()):
        claim = claims.get(ref)
        kind, name, used_by = refs.get(ref, ("generic", _WEBHOOK_URL if claim and claim["require_https"] else _TOKEN, []))
        item = {"id": f"credential:{ref}", **name.fields("name"), "label": ref, "kind": kind, "used_by": used_by}
        pending, scoped = matrix_claims.get(ref, (None, None))
        if claim and (expires := claim["pending_until"]) is not None:
            waiting.append({**item, "asked_by": None, "registrant": None,
                            "requested_at": iso(expires - CLAIM_TTL_S), "expires_at": iso(expires)})
        elif pending:
            waiting.append({**item, **_actor_fields(pending["created_by"], "asked_by"), "registrant": registrant(core, pending["created_by"]),
                            "requested_at": iso(pending["created_at"]), "expires_at": iso(pending["expires_at"])})
        from_env = bool(env_value(core.cfg.env, ref))
        global_stored = claim and claim["stored"] and (kind != "matrix" or not core.cfg.access_team_domain)
        if from_env or global_stored or scoped:
            last = None if from_env else saved.get(ref) if global_stored else scoped
            stored.append({**item, **_actor_fields(last["source"] if last else None, "added_by"),
                           "registrant": registrant(core, last["source"]) if last else None,
                           "added_at": iso(last["at"]) if last else None, "revoke_id": None})

    routine = next((b for b in core.blocks.values() if b.manifest.id == "claude-routine"), None)
    if routine:
        for pending in routine.pending(details=True):
            if label := _label(pending["name"]):
                project = _label(pending["project"])
                waiting.append({"id": f"routine:{label}", **_CLAUDE_ROUTINE_TOKEN.fields("name"), "label": label, "kind": "claude",
                                "used_by": [project] if project else [], **_actor_fields(pending["requested_by"], "asked_by"),
                                "registrant": registrant(core, pending["requested_by"]),
                                "requested_at": iso(pending["created_at"]), "expires_at": iso(pending["expires_at"])})
        for row in core.store.q("SELECT name, project, created_at, created_by FROM routines ORDER BY name"):
            if row["name"] not in routine.configured and (label := _label(row["name"])):
                project = _label(row["project"])
                stored.append({"id": f"routine:{label}", **_CLAUDE_ROUTINE_TOKEN.fields("name"), "label": label, "kind": "claude",
                               "used_by": [project] if project else [], **_actor_fields(row["created_by"], "added_by"),
                               "registrant": registrant(core, row["created_by"]),
                               "added_at": iso(row["created_at"]), "revoke_id": None, "routine_block": routine.name})

    for key in core.connections.list():
        project = _label(key["project"])
        stored.append({"id": key["id"], **_credential_name("Agent access key", "agentAccessKey").fields("name"),
                       "label": key["agent"], "kind": "generic", "used_by": [project] if project else [],
                       **_actor_fields(key["created_by"], "added_by"),
                       "registrant": registrant(core, key["created_by"], legacy_delegate=True),
                       "added_at": iso(key["created_at"]), "revoke_id": key["id"],
                       "memory_scopes": list(core.connections.memory_scopes(key["id"]))})

    for hook in core.hook_wake.rows():
        if agent := _label(hook["agent"]):
            stored.append({"id": f"hook:{agent}", **_credential_name("Muse hook", "hook", platform="Muse").fields("name"),
                           "label": agent, "kind": "muse", "used_by": [], **_actor_fields(hook["created_by"], "added_by"),
                           "registrant": registrant(core, hook["created_by"]),
                           "added_at": iso(hook["created_at"]), "revoke_id": f"hook:{agent}"})

    waiting.sort(key=lambda row: row["requested_at"] or "", reverse=True)
    return JSONResponse({"waiting": waiting, "stored": stored})


TOKEN_ROUTES = [
    Route("/tokens", tokens, methods=["GET"]),
]
