from __future__ import annotations

import asyncio
import hmac
import json
import logging
import re
import sqlite3
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

import aiohttp
import httpx
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from ...auth import Principal
from ...claims import NAME_RE as SECRET_NAME_RE
from ...block_env import GITHUB_SECRET as SECRET_ENV
from ...config import ConfigError
from ...guard import audit_client_ip
from ...inbox import CONTEXT_NOTE
from ...notice_title import NoticeTitle
from ...modes import GITHUB_CREDENTIAL_PROBLEM
from ...refusals import CONVERSATION_REQUIRED, MODE_REQUIRED, PolicyRefusal
from ...signing import HEADER_NAME_RE, STRIPE_SIGNATURE_HEADER
from ...sink_secrets import DEFAULT_OVERLAP_S, require_sink_owner
from ...subject import display_subject, subject, wake_text
from ...trust import AuthoredText, FramedText, frame_parts, join_parts, neutralize
from ...visibility import Who
from ...webhook_signing import signing_key
from .. import Action, Block, BlockError, BlockRefused, Call, Manifest
from . import delivery as deliveries
from .api import (
    API_URL,
    APP_ID_ENV,
    INSTALLATION_ID_ENV,
    PRIVATE_KEY_ENV,
    TOKEN_ENV,
    GitHubAPI,
    load_rsa_private_key,
    provider_id,
    repo_name,
    validate_app_id,
)
from .delivery import DELIVERY_TTL_S, MAX_DELIVERIES, MUTATION_ECHO_TTL_S, RETRY_DELAYS, Sink, initialize, wait_due

if TYPE_CHECKING:
    from ...core import Switchboard

CHECKS = {"check_run", "check_suite", "workflow_run"}
EVENTS = CHECKS | {"issues", "issue_comment", "pull_request", "pull_request_review",
                   "pull_request_review_comment", "pull_request_review_thread", "push"}
SUMMARY_ACTIONS = frozenset((
    "assigned auto_merge_disabled auto_merge_enabled closed completed converted_to_draft created deleted demilestoned "
    "dequeued dismissed edited enqueued in_progress labeled locked milestoned opened pinned ready_for_review reopened "
    "requested requested_action rerequested resolved review_request_removed review_requested submitted synchronize "
    "transferred typed unassigned unlabeled unlocked unpinned unresolved untyped"
).split())
SUMMARY_CONCLUSIONS = frozenset((
    "action_required cancelled failure neutral skipped stale startup_failure success timed_out"
).split())
WRITES = ("label", "comment", "open_issue", "link_duplicate", "notify_owner", "reply")
PERMISSION_TTL_S = 60
log = logging.getLogger("switchboard.github")


def _object(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _json(value: Any) -> bytes:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode("utf-8", "replace")


def _excerpt(value: str, budget: int) -> str:
    value = value[:budget]
    while len(_json(value)) > budget + 2:
        value = value[:len(value) // 2]
    return value


def trim(event: str, delivery: str, data: dict[str, Any]) -> tuple[dict[str, Any], dict[str, dict[str, Any]]] | None:
    """Bound the payload and retain the author object for each text part."""
    if event not in EVENTS:
        return None
    check = _object(data.get(event)) if event in CHECKS else {}
    if event in CHECKS and check.get("status") != "completed":
        return None
    item = {}
    if event in {"issues", "issue_comment"}:
        item = _object(data.get("issue"))
    elif event.startswith("pull_request"):
        item = _object(data.get("pull_request"))
    sender = _object(data.get("sender"))
    review = _object(data.get("review")) if event == "pull_request_review" else {}
    comment = _object(data.get("comment")) if event in {"issue_comment", "pull_request_review_comment"} else {}
    if event == "pull_request_review_thread":
        comments = _object(data.get("thread")).get("comments")
        if isinstance(comments, list) and comments:
            comment = _object(comments[0])
    detail = comment or review
    primary = detail if isinstance(detail.get("body"), str) else item
    head = _object(item.get("head"))
    push = event == "push"
    commits = data.get("commits") if push else None
    fields = {
        "delivery": delivery, "event": event, "action": data.get("action"),
        "repo": _object(data.get("repository")).get("full_name"), "number": item.get("number", data.get("number")),
        "title": item.get("title") or check.get("display_title") or check.get("name"),
        "url": data.get("compare") if push else detail.get("html_url") or item.get("html_url") or check.get("html_url"),
        "actor": sender.get("login"), "is_bot": sender.get("type") == "Bot" if sender else None,
        "state": check.get("status") if check else item.get("state"), "merged": item.get("merged"), "draft": item.get("draft"),
        "head_sha": data.get("after") if push else head.get("sha") or check.get("head_sha"),
        "base_ref": data.get("base_ref") if push else _object(item.get("base")).get("ref"),
        "head_ref": head.get("ref") or check.get("head_branch") or _object(check.get("check_suite")).get("head_branch"),
        "check": check.get("name"), "conclusion": check.get("conclusion"), "review_state": review.get("state"),
        "ref": data.get("ref") if push else None,
        "commits": data.get("size", len(commits) if isinstance(commits, list) else None) if push else None,
        "body": primary.get("body"),
    }
    authors = {"title": _object(item.get("user")), "body": _object(primary.get("user")), "check": {}}
    if primary is detail:
        context_field = "issue_body" if event == "issue_comment" else "pull_request_body"
        fields[context_field] = item.get("body")
        authors[context_field] = _object(item.get("user"))
    out = {}
    for key, value in fields.items():
        if key in {"number", "commits"}:
            if type(value) is int and 0 <= value < 2**64:
                out[key] = value
        elif key in {"is_bot", "merged", "draft"}:
            if isinstance(value, bool):
                out[key] = value
        elif isinstance(value, str):
            limit = {"url": 1024, "delivery": 256}.get(key, 240)
            out[key] = value[:500] if key.endswith("body") else _excerpt(value, limit)
    return out, {key: author for key, author in authors.items() if key in out}


def snapshot(event: str, delivery: str, data: dict[str, Any]) -> dict[str, Any]:
    repo = repo_name(_object(data.get("repository")).get("full_name"))
    action = data.get("action")
    out: dict[str, Any] = {"repo": repo, "action": action[:65] if isinstance(action, str) else None}
    if (trimmed := trim(event, delivery, data)) is None:
        return out
    payload, authors = trimmed
    issue, comment = _object(data.get("issue")), _object(data.get("comment"))
    if event == "pull_request_review_thread":
        comments = _object(data.get("thread")).get("comments")
        comment = _object(comments[0]) if isinstance(comments, list) and comments else {}
    echo = provider_id(issue.get("id")) if event == "issues" and action == "opened" else (
        provider_id(comment.get("id")) if event in {"issue_comment", "pull_request_review_comment"} and action == "created" else None
    )
    mutation = None
    if event in {"issues", "pull_request"}:
        item = issue if event == "issues" else _object(data.get("pull_request"))
        number = provider_id(item.get("number"))
        if number and action == "labeled":
            name = _object(data.get("label")).get("name")
            if isinstance(name, str) and 0 < len(name) <= 50:
                mutation = (number, name)
        elif number and action == "closed" and item.get("state") == "closed":
            mutation = (number, "closed")
    return {**out, "payload": payload,
            "authors": {key: {"id": provider_id(author.get("id")), "bot": author.get("type") == "Bot"} for key, author in authors.items()},
            "user_id": provider_id(_object(data.get("sender")).get("id")), "echo": echo, "mutation_echo": mutation,
            "pull_request": event.startswith("pull_request") or bool(issue.get("pull_request")),
            "review_comment": provider_id(comment.get("in_reply_to_id") or comment.get("id"))
            if event in {"pull_request_review_comment", "pull_request_review_thread"} else None}


class GitHubBlock(Block):
    connect_kinds = ("github",)
    manifest = Manifest(id="github", title="GitHub", kind="source", level_in="webhook",
                        speaks=("event",), secrets=(SECRET_ENV, APP_ID_ENV, INSTALLATION_ID_ENV, PRIVATE_KEY_ENV, TOKEN_ENV),
                        tools=tuple(f"github_{name}" for name in (*WRITES, "status", "sink_secret")))

    def __init__(self, core: Switchboard, config: dict[str, Any]):
        super().__init__(core, config)
        secret_env = config.get("secret_env", SECRET_ENV)
        if not isinstance(secret_env, str):
            raise ConfigError(f"{self.name}.secret_env must name an environment variable")
        self.secret_env = secret_env
        sinks, routes = config.get("sinks") or {}, config.get("routes") or {}
        if not isinstance(sinks, dict) or any(not isinstance(s, dict) for s in sinks.values()):
            raise ConfigError(f"{self.name}.sinks must map names to settings")
        if not isinstance(routes, dict):
            raise ConfigError(f"{self.name}.routes must map repositories to sink lists")
        self.sinks = {}
        for name, sink in sinks.items():
            where = f"{self.name}.sinks.{name}"
            url_env = sink.get("url_env")
            if not isinstance(name, str) or url_env is not None and not isinstance(url_env, str):
                raise ConfigError(f"{self.name}.sinks needs string names and URL settings")
            url = core.secret(url_env) if url_env else sink.get("url")
            if url is not None and not isinstance(url, str):
                raise ConfigError(f"{self.name}.sinks needs string names and URL settings")
            signature = sink.get("signature")
            if signature not in (None, "stripe", "standard"):
                raise ConfigError(f"{where}.signature accepts stripe or standard")
            envelope = sink.get("signature_envelope")
            if envelope not in (None, "body"):
                raise ConfigError(f"{where}.signature_envelope accepts body")
            header = secret = None
            sink_secret_env = sink.get("secret_env")
            if signature == "stripe":
                if not isinstance(sink_secret_env, str) or not sink_secret_env.strip():
                    raise ConfigError(f"{where}.secret_env is required for Stripe signing")
                header = sink.get("header")
                if header is not None and (not isinstance(header, str) or HEADER_NAME_RE.fullmatch(header) is None
                                           or header.lower() in {"content-type", "idempotency-key", "user-agent"}):
                    raise ConfigError(f"{where}.header must be a valid, non-reserved HTTP header name")
                header = header if header is not None else STRIPE_SIGNATURE_HEADER
                secret = core.secret(sink_secret_env)
            elif signature == "standard" and sink_secret_env is not None:
                if not isinstance(sink_secret_env, str) or not sink_secret_env.strip():
                    raise ConfigError(f"{where}.secret_env must name an environment variable")
                secret = core.secret(sink_secret_env)
                if secret:
                    try:
                        signing_key(secret)
                    except ValueError:
                        raise ConfigError(f"{where}.secret_env must supply a Standard Webhooks signing key") from None
            self.sinks[name] = Sink(core, self.name, name, url, header, secret, signature=signature, envelope=envelope == "body")
        self.repo_routes: dict[str, set[str]] = {}
        for repo, names in routes.items():
            if not isinstance(repo, str) or not isinstance(names, list) or any(not isinstance(n, str) or n not in self.sinks for n in names):
                raise ConfigError(f"{self.name}.routes must map repository names to lists of configured sinks")
            self.repo_routes.setdefault(repo.casefold(), set()).update(names)
        self.space_config = config.get("spaces") or {}
        self.unrouted: dict[str, None] = {}
        self.repo_spaces: dict[str, tuple[str, str | None]] = {}
        if not isinstance(self.space_config, dict):
            raise ConfigError(f"{self.name}.spaces must map space labels to settings")
        for label, settings in self.space_config.items():
            if not isinstance(label, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?", label) or not isinstance(settings, dict):
                raise ConfigError(f"{self.name}.spaces must map space labels to settings")
            channels = settings.get("channels") or {}
            if not isinstance(channels, dict):
                raise ConfigError(f"{self.name}.spaces.{label}.channels must map GitHub repositories to modes")
            default_repo = settings.get("repo", label)
            if "repo" in settings and repo_name(default_repo) is None:
                raise ConfigError(f"{self.name}.spaces.{label}.repo must be an owner/repo name")
            entries = {**({default_repo: {}} if repo_name(default_repo) else {}), **channels}
            for repo, settings_for_repo in entries.items():
                key = repo_name(repo)
                if key is None or (key in self.repo_spaces and self.repo_spaces[key][0] != label):
                    raise ConfigError(f"{self.name}.spaces.{label} must use unique owner/repo channel names")
                project = _object(settings_for_repo).get("project", settings.get("project"))
                if project is not None and not isinstance(project, str):
                    raise ConfigError(f"{self.name}.spaces.{label}.project must be a project slug")
                self.repo_spaces[key] = (label, project)
        self.owner_ids = self._owners(config)
        self.space_owners = {space: self._owners(settings) for space, settings in self.space_config.items() if "owner_ids" in settings}
        for field in ("app_id", "installation_id"):
            if config.get(field) is not None and provider_id(config[field]) is None:
                raise ConfigError(f"{self.name}.{field} must be a numeric GitHub ID")
        app_id_env = config.get("app_id_env", APP_ID_ENV)
        private_key_env = config.get("private_key_env", PRIVATE_KEY_ENV)
        token_env = config.get("token_env", TOKEN_ENV)
        if any(not isinstance(name, str) or not SECRET_NAME_RE.fullmatch(name) for name in (app_id_env, private_key_env, token_env)):
            raise ConfigError(f"{self.name}.app_id_env, private_key_env, and token_env must name environment variables")
        if len({app_id_env, private_key_env, secret_env, token_env, INSTALLATION_ID_ENV}) < 5:
            raise ConfigError(f"{self.name} needs distinct environment variables for its GitHub credentials")
        self.api = GitHubAPI(core, provider_id(config.get("app_id")), provider_id(config.get("installation_id")),
                             app_id_env, private_key_env, token_env, block=self)
        self.installation: dict[str, str] = {}
        self.installations: dict[str, dict[str, Any]] = {}
        self.missing_installations: dict[str, str] = {}
        self.pat_capabilities: dict[str, Any] | None = None
        self.checked_at: float | None = None
        self.installation_problem: str | None = None
        self._last_check: tuple[tuple[str, ...], tuple[str, ...]] | None = None
        self._refresh_lock = asyncio.Lock()
        self._senders: OrderedDict[str, list[float]] = OrderedDict()
        self._delivery_changed = asyncio.Event()
        self._inflight: dict[str, asyncio.Event] = {}
        self._echo_writes: dict[str, tuple[int, asyncio.Event]] = {}
        self.dropped = 0
        self.refused = 0
        self.http: aiohttp.ClientSession | None = None

    def _owners(self, config: dict[str, Any]) -> frozenset[str]:
        values = config.get("owner_ids", [])
        if not isinstance(values, list) or any(provider_id(value) is None for value in values):
            raise ConfigError(f"{self.name}.owner_ids must list numeric GitHub user IDs")
        return frozenset(str(value) for value in values)

    def registered_repositories(self) -> set[str]:
        return (set(self.repo_spaces) | {repo for repo in self.repo_routes if repo_name(repo)}
                | {repo for p in self.core.projects.list() for raw in p.links.get("repos", ()) if (repo := repo_name(raw))})

    def sink_names(self, repo: str) -> set[str]:
        return self.repo_routes.get(repo, set()) | self.repo_routes.get(f"{repo.split('/', 1)[0]}/*", set())

    def channel_resources(self, space: str, repo: str) -> list[str]:
        return list(dict.fromkeys((f"channel:{space}/{repo}", self.channel_resource(repo))))

    def channel_resource(self, repo: str) -> str:
        return f"channel:{self.name}/{repo}"

    def legacy_watch(self, repo: str) -> bool:
        return bool(self.sink_names(repo.casefold()))

    def space_for(self, repo: str) -> tuple[str, str | None] | None:
        key = repo_name(repo)
        if key is None:
            return None
        linked = [p.slug for p in self.core.projects.list() if any(repo_name(r) == key for r in p.links.get("repos", ()))]
        if key not in self.repo_spaces and key not in self.repo_routes and not self.legacy_watch(key) and not linked:
            return None
        space, project = self.repo_spaces.get(key, (key, None))
        return space, project or (linked[0] if len(linked) == 1 else None)

    def bind(self) -> None:
        if sum(block.manifest.id == self.manifest.id for block in self.core.blocks.values()) > 1:
            raise ConfigError("only one github block can serve /github/webhook")
        self.core.claims.register_name(self.api.app_id_env, validate_app_id)
        self.core.claims.register_name(self.api.private_key_env, load_rsa_private_key)
        initialize(self.core)
        for repo in self.registered_repositories():
            self._remember_repo(repo, (self.space_for(repo) or (None, None))[1])

    def routes(self) -> list[Route]:
        return [Route("/github/webhook", self.webhook, methods=["POST"])]

    async def start(self) -> None:
        deliveries.settle_removed_sinks(self.core, self.sinks)
        self.http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15))
        self.api.http = httpx.AsyncClient(base_url=API_URL, timeout=10, transport=self.core.http_transport,
                                          headers={"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2026-03-10",
                                                   "User-Agent": "SwB-GitHub"})
        self.core.spawn(self._recover_deliveries())
        for sink in self.sinks.values():
            self.core.spawn(sink.run(self.http))

    async def aclose(self) -> None:
        if self.http is not None:
            await self.http.close()
        if self.api.http is not None:
            await self.api.http.aclose()

    @property
    def online(self) -> bool:
        return bool(self.secret)

    def problems(self) -> list[str]:
        problems = [] if self.online else [f"{self.name}: webhook secret is missing"]
        if step := self._credential_step():
            problems.append(step)
        problems.extend(step for sink in self.sinks.values() if (step := sink.signing_setup_step()))
        return problems

    def has_write_credential(self) -> bool:
        return self.api.auth_type() is not None

    def _repository_counts(self, modes: dict[str, Any]) -> dict[str, int]:
        registered = self.registered_repositories()
        bound = {row["channel"] for row in modes["spaces"] if row["target"] and row["channel"] in registered}
        return {"repository_spaces": len(self.repo_spaces), "bound_repositories": len(bound),
                "sink_routes": sum(bool(sinks) for sinks in self.repo_routes.values())}

    def status(self) -> dict[str, Any]:
        credential = self.api.auth_type()
        modes = self.core.modes.status(block=self.name)
        online = self.online
        return {"configured": True, "state": "connected" if online else "disconnected", "secret_present": online,
                "routes": len(self.repo_routes),
                **self._repository_counts(modes),
                "dropped": self.dropped, "refused": self.refused,
                "sinks": {name: sink.status() for name, sink in self.sinks.items()},
                "credential": credential, "credential_problem": (
                    GITHUB_CREDENTIAL_PROBLEM if credential is None else "GitHub token account verification failed." if self.api.pat_problem else None
                ),
                "installation": dict(self.installation), "checked_at": self.checked_at,
                "installations": self.installations, "missing_installations": self.missing_installations,
                "installation_problem": self.installation_problem, "token_scopes": self.pat_capabilities["scopes"] if self.pat_capabilities else None,
                "modes": modes}

    def status_for(self, principal: Principal) -> dict[str, Any]:
        status = self.status()
        if principal.is_unrestricted_owner:
            status["repository_problems"] = {
                row["repo"]: row["problem"] for row in self.core.store.q("SELECT repo, problem FROM github_repo_state WHERE problem IS NOT NULL")
            }
        return status

    async def refresh_installation(self) -> None:
        async with self._refresh_lock:
            auth = self.api.auth_type()
            credentials = self.api.credentials()
            repos = tuple(sorted(self.registered_repositories())) if auth == "app" else ()
            now = self.core.clock()
            if self._last_check == (credentials, repos) and self.checked_at is not None and now - self.checked_at < PERMISSION_TTL_S:
                return
            installations, missing, problem, pat = {}, {}, None, None
            attempted = auth == "pat" or (auth == "app" and bool(repos or credentials[1]))
            if auth == "pat":
                try:
                    scopes = await self.api.verify_pat(credentials[3])
                except BlockError as exc:
                    pat = {"verified": False, "scopes": None, "scopes_exposed": None, "problem": str(exc)}
                else:
                    pat = {"verified": True, "scopes": scopes, "scopes_exposed": scopes is not None, "problem": None}
            elif attempted:
                try:
                    token = self.api.app_jwt()
                except BlockError as exc:
                    problem = str(exc)
                else:
                    key_tag = self.core.credential_tag(self.api.private_key_env, credentials[2])
                    limit = asyncio.Semaphore(8)

                    async def lookup(repo: str | None, installation_id: str | None = None) -> tuple[str, dict[str, str], str | None] | str:
                        async with limit:
                            try:
                                return await self.api.installation(repo, token, installation_id=installation_id, key_tag=key_tag)
                            except BlockError as exc:
                                return str(exc)

                    candidates = repos or (None,)
                    for repo, result in zip(candidates, await asyncio.gather(*(lookup(repo) for repo in candidates))):
                        if isinstance(result, str):
                            if repo is None:
                                problem = result
                            else:
                                missing[repo] = result
                            continue
                        ident, permissions, permissions_url = result
                        found = installations.setdefault(ident, {"permissions": permissions, "repositories": []})
                        if permissions_url:
                            found["permissions_url"] = permissions_url
                        if repo is not None:
                            found["repositories"].append(repo)
                    if repos:
                        ids = tuple(installations)
                        for ident, result in zip(ids, await asyncio.gather(*(lookup(None, ident) for ident in ids))):
                            if isinstance(result, str):
                                problem = result
                                installations[ident]["permissions"] = {}
                            else:
                                installations[ident]["permissions"] = result[1]
                                if result[2]:
                                    installations[ident]["permissions_url"] = result[2]
            permissions = [row["permissions"] for row in installations.values()]
            self.installation = {key: "write" if all(p[key] == "write" for p in permissions) else "read"
                                 for key in permissions[0] if all(key in p for p in permissions)} if permissions else {}
            self.installations, self.missing_installations = installations, missing
            self.installation_problem = problem or ("GitHub App installation access could not be verified for every repository." if missing else None)
            self.pat_capabilities = pat
            self.checked_at = now if attempted else None
            self._last_check = credentials, repos

    def drop(self, event: str, action: Any, repo: str | None, reason: str, ip: str, delivery: str | None) -> None:
        self.dropped += 1
        if reason == "unrouted repository" and repo and (key := repo_name(repo)):
            self.unrouted.pop(key, None)
            self.unrouted[key] = None
            while len(self.unrouted) > 20:
                self.unrouted.pop(next(iter(self.unrouted)))
        name = re.sub(r"[^\w.-]", "?", event[:64], flags=re.ASCII) or "-"
        if isinstance(action, str) and re.fullmatch(r"[\w.-]{1,64}", action, re.ASCII):
            name += f"/{action}"
        log.info("github: dropped %s for %s: %s", name, repo or "-", reason)
        self.core.audit.record(origin=self.name, source="github", client=ip, destination=self.name, action="webhook",
                               outcome="dropped", target=repo, ref=delivery, detail=reason)

    @property
    def secret(self) -> bytes:
        return (self.core.secret(self.secret_env) or "").encode()

    def config_step(self) -> str | None:
        if not self.secret:
            return "Save the GitHub webhook secret."
        if not self.registered_repositories() and not any(self.repo_routes.values()):
            return "Send a test delivery from the GitHub webhook settings. Then call connect again."
        return None

    def _credential_step(self) -> str | None:
        if self.installation_problem:
            return "Check the GitHub App credentials and repository access."
        if self.api.pat_problem or (self.pat_capabilities and not self.pat_capabilities["verified"]):
            return "Check the GitHub token and its repository access."
        return None

    def next_step(self) -> str | None:
        return self.config_step() or self._credential_step()

    async def connect_steps(self, kind: str, principal: "Principal", project: str | None, choose: dict[str, Any] | None) -> dict[str, Any]:
        choice = choose or {}
        replacement = choice.get("replace")
        if replacement is not None and replacement not in ("secret", "webhook_secret", "all"):
            raise BlockError("Use secret, webhook_secret or all for choose.replace.")
        present = bool(self.core.secret(self.secret_env))
        done = ["GitHub webhook secret present."] if present else []
        done.append(f"GitHub webhook endpoint {self.core.base_url}/github/webhook.")
        credential = choice.get("credential")
        steps = (self._replacement_steps(principal, replacement, credential) if replacement
                 else await self._setup_steps(kind, principal, present, credential, done))
        if principal.is_unrestricted_owner:
            steps.extend({"by": "person", "do": step} for sink in self.sinks.values()
                         if (step := sink.signing_setup_step()))
        slugs = await self.core.modes.status_slugs(principal)
        modes = self.core.modes.status(principal, self.name, slugs=slugs)
        counts = self._repository_counts(modes)
        for key, label in (("repository_spaces", "GitHub repository spaces"),
                           ("bound_repositories", "GitHub repositories with a target"),
                           ("sink_routes", "GitHub sink routes")):
            if counts[key]:
                done.append(f"{label} {counts[key]}.")
        return {"done": done, "next": steps,
                **counts,
                "installations": self.installations, "missing_installations": self.missing_installations,
                "pat_capabilities": self.pat_capabilities,
                "modes": {**modes, **self.core.modes.summary(self.name, principal, slugs=slugs)}}

    def _replacement_steps(self, principal: Principal, replacement: str, credential: Any) -> list[dict[str, str]]:
        fields = [(self.secret_env, "webhook_secret", "Webhook secret",
                   "Save the new GitHub webhook secret.")]
        if replacement == "all":
            auth = self.api.auth_type()
            if auth != "app" and (credential == "pat" or (auth == "pat" and credential != "app")):
                fields.append((self.api.token_env, "token", "",
                               "Save a fine-grained GitHub token with Issues write access for the triage repositories."))
            else:
                fields.extend([
                    (self.api.app_id_env, "id", "App ID", "Save the numeric App ID from your GitHub App settings."),
                    (self.api.private_key_env, "pem", "Private key", "Save the .pem file from your GitHub App settings."),
                ])
        steps = []
        for name, kind, label, instruction in fields:
            steps.append(self.token_step(principal, name, instruction, kind=kind, label=label))
        return steps

    async def _setup_steps(self, kind: str, principal: Principal, present: bool, credential: Any,
                           done: list[str]) -> list[dict[str, Any]]:
        step = self.config_step()
        steps = []
        unrouted = [repo for repo in reversed(self.unrouted) if repo not in self.registered_repositories()]
        if not present:
            steps.append(self.token_step(principal, self.secret_env, step, kind="webhook_secret", label="Webhook secret"))
        elif step and unrouted and principal.is_unrestricted_owner:
            repo = unrouted[0]
            projects = [p.slug for p in self.core.projects.list()]
            space = {"repo": repo, **({"project": projects[0]} if len(projects) == 1 else {})}
            steps.append(self.core.registrations.request(principal, block=self.name, kind="repository",
                                                         target={"settings": {"spaces": {repo: space}}}, label=f"the GitHub repository {repo}"))
        elif step:
            steps.append({"by": "person", "do": step})
        auth = self.api.auth_type()
        app_id, _, key, _ = self.api.credentials()
        valid_id = provider_id(app_id) is not None
        valid_key = self.api.app_key(key) is not None
        repair_app = (app_id and not valid_id) or (key and not valid_key)
        if auth == "app":
            await self.refresh_installation()
            if self.installation_problem:
                steps.append({"by": "person", "do": self.installation_problem})
            elif self.checked_at is not None:
                done.append("GitHub App credentials verified.")
                if self.installation.get("issues") != "write":
                    steps.append({"by": "person", "do": "Grant Issues: write to the GitHub App installation for the triage repositories."})
        elif auth == "pat" and (credential == "pat" or (credential != "app" and not repair_app)):
            await self.refresh_installation()
            pat = self.pat_capabilities
            if pat and pat["verified"]:
                scope_info = (f"Reported scopes: {', '.join(pat['scopes']) or 'none'}." if pat["scopes_exposed"] else
                              "GitHub does not expose scopes for this token.")
                done.append(f"GitHub token verified. {scope_info} GitHub checks repository permissions on every write.")
            elif pat:
                steps.append({"by": "person", "do": pat["problem"]})
        elif credential == "pat":
            steps.append(self.token_step(principal, self.api.token_env, "Save a fine-grained GitHub token for the triage repositories with Issues: write."))
        elif credential == "app" or repair_app or present or self.registered_repositories():
            if not valid_id:
                name = self.api.app_id_env
                instruction = "Save the numeric App ID from your GitHub App settings."
                steps.append(self.token_step(principal, name, instruction, kind="id", label="App ID"))
            if not valid_key:
                name = self.api.private_key_env
                instruction = "Save the .pem file from your GitHub App settings."
                steps.append(self.token_step(principal, name, instruction, kind="pem", label="Private key"))
            steps.append({"by": "you", "do": "For a fine-grained personal access token instead, call connect again with credential=pat.",
                          "call": {"tool": "connect", "arguments": {"what": kind, "choose": {"credential": "pat"}}}})
        return steps

    def actions(self) -> list[Action]:
        return [Action("status", "GitHub status", "Check the GitHub webhook, repository modes and installation permissions.", self.status_action, read_only=True),
                Action("sink_secret", "GitHub sink signing", "Mint or rotate a GitHub sink key or check its status.", self.sink_secret),
                Action("label", "Label an issue", "Add existing labels to an issue or pull request.", self.label, idempotent=True),
                Action("comment", "Comment on an issue", "Comment on an issue or pull request.", self.comment),
                Action("open_issue", "Open an issue", "Open a new issue on this project's GitHub repository.", self.open_issue),
                Action("link_duplicate", "Resolve a duplicate", "Comment with the canonical issue, add the duplicate label, and close as not planned.",
                       self.link_duplicate, destructive=True),
                Action("notify_owner", "Notify the owner", "Send a triage note and its link to the agent that serves the owner.", self.notify_owner),
                Action("reply", "Reply in a GitHub thread", "Post in the issue or pull request thread that woke this conversation.", self.reply)]

    def mcp_tools(self, mcp: Any, kit: Any) -> None:
        from .mcp_tools import register

        register(self, mcp, kit)

    async def sink_secret(self, call: Call, *, name: str, action: str = "status", overlap_s: int = DEFAULT_OVERLAP_S) -> dict[str, Any]:
        require_sink_owner(call)
        if (sink := self.sinks.get(name)) is None:
            raise BlockError("Choose a configured GitHub sink.")
        return sink.signing.manage(call, action, overlap_s, sink.notice_name, sink.signing_notice_key)

    async def status_action(self, call: Call) -> dict[str, Any]:
        principal = call.principal
        if principal.is_unrestricted_owner:
            await self.refresh_installation()
            return {**self.status_for(principal), "pat_capabilities": self.pat_capabilities}
        slugs = await self.core.modes.status_slugs(principal)
        return {"configured": True, "modes": self.core.modes.status(principal, self.name, slugs=slugs)}

    def _check(self, call: Call, handle: str | None, action: str, repo: str | None = None) -> dict[str, Any] | None:
        try:
            meta = self.core.modes.check(call.principal, handle, action, repo=repo)
        except PermissionError as exc:
            raise BlockRefused(MODE_REQUIRED, str(exc)) from exc
        except ValueError as exc:
            raise BlockError(str(exc)) from exc
        if meta is None and (handle or not call.principal.is_unrestricted_owner or (repo and self.space_for(repo) is None)):
            raise BlockRefused(CONVERSATION_REQUIRED, "Use your assist or triage conversation handle; only the owner can write to a registered repository without a handle")
        call.note(ref=meta.get("permalink") if meta else None, target=repo)
        return meta

    async def _record_echoes(self, repo: str, path: str, data: dict[str, Any], response: dict[str, Any],
                             actor: str | None, started: float, meta: dict[str, Any] | None) -> None:
        event = ("issues" if path == "/issues" else "pull_request_review_comment" if path.startswith("/pulls/")
                 else "issue_comment" if path.endswith("/comments") else None)
        resource = provider_id(response.get("id")) if event else None
        mutations = []
        requested = {label.casefold() for label in data.get("labels", ())} if actor else set()
        labels = response.get("labels") if requested else None
        canonical = {
            name for label in labels
            if isinstance(name := _object(label).get("name"), str) and name.casefold() in requested
        } if isinstance(labels, list) else set()
        if canonical and path == "/issues":
            if number := provider_id(response.get("number")):
                mutations.extend(("issues", "labeled", number, label) for label in canonical)
        elif actor and (match := re.fullmatch(r"/issues/([0-9]+)(/labels)?", path)):
            number = match[1]
            if match[2] and canonical:
                issue_event = ("pull_request" if meta.get("pull_request") else "issues") if (
                    meta and provider_id(meta.get("number")) == number
                ) else await self.api.issue_event(repo, number, actor)
                mutations.extend((issue_event, "labeled", number, label) for label in canonical)
            elif not match[2] and data.get("state") == response.get("state") == "closed":
                issue_event = "pull_request" if "pull_request" in response else "issues"
                mutations.append((issue_event, "closed", number, "closed"))
        if not resource and not mutations:
            return
        now = self.core.clock()

        def write(db: sqlite3.Connection) -> None:
            if resource:
                db.execute("DELETE FROM github_echoes WHERE at <= ?", (now - DELIVERY_TTL_S,))
                db.execute("INSERT OR REPLACE INTO github_echoes(repo, event, resource, at) VALUES (?, ?, ?, ?)",
                           (repo, event, resource, now))
                db.execute("DELETE FROM github_echoes WHERE rowid <= (SELECT max(rowid) - ? FROM github_echoes)", (MAX_DELIVERIES,))
            if mutations:
                db.execute("DELETE FROM github_mutation_echoes WHERE at <= ?", (now - DELIVERY_TTL_S,))
                db.executemany("INSERT INTO github_mutation_echoes(repo, event, action, number, value, actor, started, at) "
                               "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                               ((repo, *mutation, actor, started, now) for mutation in mutations))
                db.execute("DELETE FROM github_mutation_echoes WHERE rowid <= (SELECT max(rowid) - ? FROM github_mutation_echoes)",
                           (MAX_DELIVERIES,))

        self.core.store.tx(write)

    async def _write(self, call: Call, action: str, repo: str, path: str, data: dict[str, Any], handle: str | None,
                     *, permissions: tuple[str, ...] = ("issues",), meta: dict[str, Any] | None = None,
                     followups: tuple[tuple[str, str, dict[str, Any]], ...] = ()) -> dict[str, Any]:
        repo = repo_name(repo)
        if not repo:
            raise BlockError("Pass a GitHub repository as owner/repo")
        if meta is None:
            meta = self._check(call, handle, action, repo)

        async def send(method: str, endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
            started = self.core.clock()
            response, actor = await self.api.write(repo, endpoint, payload, permissions, method=method)
            try:
                await self._record_echoes(repo, endpoint, payload, response, actor, started, meta)
            except Exception as exc:
                log.warning("Could not record GitHub write echo: %s", type(exc).__name__)
            return response

        count, finished = self._echo_writes.get(repo) or (0, asyncio.Event())
        self._echo_writes[repo] = count + 1, finished
        try:
            response = await send("POST", path, data)
            for method, endpoint, payload in followups:
                response = await send(method, endpoint, payload)
        except BlockError:
            if meta:
                self.core.modes.audit_action(call.principal, meta, action, "error")
            raise
        finally:
            count, finished = self._echo_writes[repo]
            if count == 1:
                self._echo_writes.pop(repo)
                finished.set()
            else:
                self._echo_writes[repo] = count - 1, finished
        if meta:
            self.core.modes.audit_action(call.principal, meta, action)
        url = response.get("html_url")
        return {"ok": True, "repo": repo, **{key: response[key] for key in ("id", "number") if type(response.get(key)) is int},
                **({"url": url} if isinstance(url, str) and url.startswith("https://github.com/") else {})}

    @staticmethod
    def _number(number: int) -> int:
        if type(number) is not int or not provider_id(number):
            raise BlockError("Pass a positive GitHub issue or pull request number")
        return number

    @staticmethod
    def _text(value: str, limit: int, field: str = "text") -> str:
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise BlockError(f"{field} must contain between 1 and {limit} characters")
        return value.strip()

    def _labels(self, labels: list[str]) -> list[str]:
        if not isinstance(labels, list) or not 1 <= len(labels) <= 20:
            raise BlockError("Pass between 1 and 20 existing label names")
        return [self._text(name, 50, "label") for name in labels]

    async def label(self, call: Call, *, repo: str, number: int, labels: list[str], handle: str | None = None) -> dict[str, Any]:
        return await self._write(call, "label", repo, f"/issues/{self._number(number)}/labels", {"labels": self._labels(labels)}, handle)

    async def comment(self, call: Call, *, repo: str, number: int, body: str, handle: str | None = None) -> dict[str, Any]:
        return await self._write(call, "comment", repo, f"/issues/{self._number(number)}/comments", {"body": self._text(body, 65536, "body")}, handle)

    async def open_issue(self, call: Call, *, repo: str, title: str, body: str = "", labels: list[str] | None = None,
                         handle: str | None = None) -> dict[str, Any]:
        data = {"title": self._text(title, 256, "title"), **({"body": self._text(body, 65536, "body")} if body else {})}
        if labels:
            data["labels"] = self._labels(labels)
        return await self._write(call, "open_issue", repo, "/issues", data, handle)

    async def link_duplicate(self, call: Call, *, repo: str, number: int, duplicate_of: int, handle: str | None = None) -> dict[str, Any]:
        number, duplicate_of = self._number(number), self._number(duplicate_of)
        if number == duplicate_of:
            raise BlockError("An issue cannot duplicate itself")
        path = f"/issues/{number}"
        return await self._write(call, "link_duplicate", repo, f"{path}/comments", {"body": f"Duplicate of #{duplicate_of}"}, handle,
                                 followups=(("POST", f"{path}/labels", {"labels": ["duplicate"]}),
                                            ("PATCH", path, {"state": "closed", "state_reason": "not_planned"})))

    async def notify_owner(self, call: Call, *, handle: str, text: str) -> dict[str, Any]:
        return await self.core.notify_mode_owner(call.principal, handle, text)

    async def reply(self, call: Call, *, handle: str, text: str) -> dict[str, Any]:
        meta = self._check(call, handle, "reply")
        if not meta or meta["block"] != self.name or not meta.get("number"):
            raise BlockError("This conversation did not come from a GitHub issue or pull request thread")
        number, repo = self._number(meta["number"]), meta["repo"]
        limit = self.core.modes.assist_max_chars if meta["mode"] == "assist" else 65536
        if review_comment := meta.get("review_comment"):
            path, permissions = f"/pulls/{number}/comments/{self._number(review_comment)}/replies", ("pull_requests",)
        else:
            path = f"/issues/{number}/comments"
            permissions = ("issues", "pull_requests") if meta["pull_request"] else ("issues",)
        return await self._write(call, "reply", repo, path, {"body": self._text(text, limit)}, handle, permissions=permissions, meta=meta)

    def _remember_repo(self, repo: str, project: str | None) -> None:
        self.core.store.n("INSERT INTO github_repo_state(repo, project) VALUES (?, ?) "
                          "ON CONFLICT(repo) DO UPDATE SET project = excluded.project", (repo, project))

    def _repo_problem(self, repo: str, project: str | None, problem: str | None) -> None:
        key = f"github:{self.name}:repo:{repo}"
        overflow_key = f"{key}:overflow"
        if problem is None:
            self.core.store.n("UPDATE github_repo_state SET problem = NULL WHERE repo = ? AND problem IS NOT NULL", (repo,))
            self.core.owner_notice_clear(key)
            self.core.owner_notice_clear(overflow_key)
            return
        step = {
            "placement_missing": "Check the repository space or linked project.",
            "target_missing": "Choose a wake target for this repository.",
            "target_unavailable": "Check the wake target for this repository.",
            "not_woken": "Check the wake target connection.",
            "dispatch_exhausted": "Check the wake target and delivery status.",
            "dispatch_overflow": "The delivery queue is full. Check the wake target. Redeliver the failed event from GitHub.",
        }[problem]
        project = project if any(p.slug == project for p in self.core.projects.list()) else None
        self.core.owner_notice(overflow_key if problem == "dispatch_overflow" else key,
                               NoticeTitle("githubRepoAttention", "GitHub repository needs attention"),
                               f"GitHub delivery for {repo} needs attention. {step}", project=project)
        self.core.store.n("INSERT INTO github_repo_state(repo, project, problem) VALUES (?, ?, ?) "
                          "ON CONFLICT(repo) DO UPDATE SET project = excluded.project, problem = excluded.problem",
                          (repo, project, problem))

    def _accept(self, event: str, delivery: str, data: dict[str, Any], ip: str) -> str:
        repo = data["repo"]
        location = self.space_for(repo) if repo else None
        registered = bool(location and (repo in self.repo_spaces or repo in self.repo_routes or location[1]))
        now = self.core.clock()

        def write(db: sqlite3.Connection) -> tuple[str, bool, str | None]:
            db.execute("""DELETE FROM github_deliveries WHERE outcome IS NOT NULL AND
                accepted_at <= ? AND NOT EXISTS (
                SELECT 1 FROM github_sink_jobs j WHERE j.delivery = github_deliveries.delivery AND j.outcome IS NULL)""",
                       (now - DELIVERY_TTL_S,))
            db.execute("""DELETE FROM github_deliveries WHERE outcome IS NOT NULL AND
                rowid <= (SELECT max(rowid) - ? FROM github_deliveries) AND NOT EXISTS (
                SELECT 1 FROM github_sink_jobs j WHERE j.delivery = github_deliveries.delivery AND j.outcome IS NULL)""",
                       (MAX_DELIVERIES,))
            if db.execute("SELECT 1 FROM github_deliveries WHERE delivery = ?", (delivery,)).fetchone():
                return "duplicate", False, None
            known = db.execute("SELECT project FROM github_repo_state WHERE repo = ?", (repo,)).fetchone() if repo else None
            if known is None and repo:
                known = db.execute("SELECT project FROM space_modes WHERE block = ? AND (channel = ? OR (channel = '' AND space = ?)) "
                                   "LIMIT 1", (self.name, repo, repo)).fetchone()
            expected = location is not None or known is not None
            project = location[1] if location is not None else known["project"] if known is not None else None
            reason = "not completed" if "payload" not in data else "unrouted repository" if not expected else None
            if reason is None and db.execute("SELECT 1 FROM github_deliveries WHERE outcome IS NULL LIMIT 1 OFFSET ?",
                                             (deliveries.MAX_PENDING - 1,)).fetchone():
                return "overflow", expected, project
            if registered:
                db.execute("INSERT INTO github_repo_state(repo, project) VALUES (?, ?) "
                           "ON CONFLICT(repo) DO UPDATE SET project = excluded.project", (repo, project))
            db.execute("INSERT INTO github_deliveries(delivery, event, repo, ip, project, expected, accepted_at, due, payload, handle, outcome) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (delivery, event, repo, ip, project, expected, now, now, None if reason else _json(data),
                        self.core.inbox.new_handle(), "ignored" if reason else None))
            return reason or "accepted", expected, project

        outcome, expected, project = self.core.store.tx(write)
        if outcome == "accepted":
            self._delivery_changed.set()
        elif outcome == "overflow" and repo and expected:
            self._repo_problem(repo, project, "dispatch_overflow")
        elif outcome in {"not completed", "unrouted repository"}:
            self.drop(event, data["action"], repo, outcome, ip, delivery)
        return outcome

    async def _recover_deliveries(self) -> None:
        await self.core.updates.wait_until_live()
        while True:
            self._delivery_changed.clear()
            try:
                job = self.core.store.one("SELECT delivery, due FROM github_deliveries WHERE outcome IS NULL ORDER BY due, rowid LIMIT 1")
                now = self.core.clock()
                if job is None or job["due"] > now:
                    await wait_due(self._delivery_changed, job["due"] if job else None, now)
                    continue
                await self._run_delivery(job["delivery"])
            except sqlite3.Error as exc:
                log.warning("GitHub delivery storage unavailable: %s", type(exc).__name__)
                await asyncio.sleep(RETRY_DELAYS[1])

    async def _run_accepted(self, delivery: str) -> None:
        try:
            await self._run_delivery(delivery)
        except sqlite3.Error as exc:
            log.warning("GitHub delivery storage unavailable: %s", type(exc).__name__)
            self._delivery_changed.set()

    async def _run_delivery(self, delivery: str) -> None:
        if processing := self._inflight.get(delivery):
            await processing.wait()
            return
        job = self.core.store.one("SELECT * FROM github_deliveries WHERE delivery = ? AND outcome IS NULL AND due <= ?",
                                  (delivery, self.core.clock()))
        if job is None:
            return
        processing = self._inflight[delivery] = asyncio.Event()
        try:
            attempts = job["attempts"] + 1
            finalize_wake = None
            try:
                result = await self.dispatch(job)
                if isinstance(result, tuple):
                    state, finalize_wake = result
                else:
                    state = result
            except Exception as exc:
                try:
                    self.core.audit.record(origin=self.name, source="github", client=job["ip"], destination=self.name, action="webhook",
                                           outcome="error", target=job["repo"], ref=delivery, detail=type(exc).__name__)
                except sqlite3.Error as audit_error:
                    log.warning("GitHub delivery audit storage unavailable: %s", type(audit_error).__name__)
                state = None if attempts < len(RETRY_DELAYS) else "failed"
            storage_retries = 0
            while True:
                try:
                    if finalize_wake:
                        try:
                            await finalize_wake()
                        except sqlite3.Error:
                            raise
                        except Exception as exc:
                            log.warning("Could not reconcile GitHub wake: %s", type(exc).__name__)
                        finalize_wake = None
                    if state is None:
                        self.core.store.n("UPDATE github_deliveries SET due = ?, attempts = ? WHERE delivery = ?",
                                          (self.core.clock() + RETRY_DELAYS[attempts], attempts, delivery))
                    else:
                        if state == "failed" and job["expected"] and job["repo"]:
                            self._repo_problem(job["repo"], job["project"], "dispatch_exhausted")
                        self.core.store.n("UPDATE github_deliveries SET outcome = ?, attempts = ?, payload = NULL WHERE delivery = ?",
                                          (state, attempts + storage_retries, delivery))
                    return
                except sqlite3.Error as exc:
                    log.warning("GitHub delivery storage unavailable: %s", type(exc).__name__)
                    storage_retries += 1
                    await asyncio.sleep(RETRY_DELAYS[min(storage_retries, len(RETRY_DELAYS) - 1)])
        finally:
            self._inflight.pop(delivery)
            processing.set()
            self._delivery_changed.set()

    async def webhook(self, request: Request) -> Response:
        ip = audit_client_ip(request.scope)

        def refuse(error: str, status: int, *, detail: str | None = None) -> JSONResponse:
            self.refused += 1
            self.core.audit.record_refusal(origin=self.name, client=ip, destination=self.name, action="webhook",
                                           detail=detail or error)
            return JSONResponse({"error": error}, status)

        if not self.secret:
            return refuse("webhook secret unavailable", 503)
        signature = request.headers.get("x-hub-signature-256")
        if not signature:
            return refuse("invalid signature", 401, detail="missing signature")
        body = await request.body()
        expected = b"sha256=" + hmac.digest(self.secret, body, "sha256").hex().encode()
        if not hmac.compare_digest(signature.encode("latin-1"), expected):
            return refuse("invalid signature", 401)
        event = request.headers.get("x-github-event", "")
        delivery = request.headers.get("x-github-delivery", "")
        if not re.fullmatch(r"[!-~]{1,128}", delivery):
            delivery = None
        unsupported = event not in EVENTS and event != "ping"
        try:
            data = json.loads(body)
        except (ValueError, RecursionError):
            if not unsupported:
                return refuse("invalid JSON", 400)
            data = {}
        if unsupported:
            data = _object(data)
            self.drop(event, data.get("action"), repo_name(_object(data.get("repository")).get("full_name")), "unhandled event", ip, delivery)
            return JSONResponse({"ok": True})
        if not isinstance(data, dict):
            return refuse("expected a JSON object", 400)
        if event == "ping":
            zen = data.get("zen")
            return Response(_json({"ok": True, "zen": zen[:500] if isinstance(zen, str) else None}), media_type="application/json")
        if delivery is None:
            return refuse("invalid delivery id", 400)
        try:
            accepted = self._accept(event, delivery, snapshot(event, delivery, data), ip)
        except sqlite3.Error:
            return refuse("delivery storage unavailable", 503)
        if accepted == "overflow":
            return refuse("delivery queue full", 503)
        return JSONResponse({"ok": True}, background=BackgroundTask(self._run_accepted, delivery) if accepted == "accepted" else None)

    async def dispatch(self, job: sqlite3.Row) -> str | tuple[str, Callable[[], Awaitable[None]]]:
        from ...core import CoreError

        event, delivery, repo, ip = (job[k] for k in ("event", "delivery", "repo", "ip"))
        data = json.loads(job["payload"])
        action = data["action"]
        now = self.core.clock()

        def drop(reason: str) -> str:
            self.drop(event, action, repo, reason, ip, delivery)
            return "ignored"

        payload = data["payload"]
        authors = data["authors"]
        actionable = event not in CHECKS | {"push"} and bool(payload.get("number"))
        location = self.space_for(repo) if repo else None
        ambiguous = (location is not None and location[1] is None and repo not in self.repo_spaces and repo not in self.repo_routes
                     and not self.legacy_watch(repo))
        if location is None or ambiguous:
            drop("unrouted repository")
            if repo and (job["expected"] or ambiguous) and actionable:
                self._repo_problem(repo, job["project"], "placement_missing")
                return "setup_failed"
            return "ignored"
        space, project = location
        config_channel = next((key for key in self.space_config.get(space, {}).get("channels", {}) if repo_name(key) == repo), repo)
        mode, _, actions, to, project = self.core.modes.policy(self.name, space, repo, project, parent=config_channel, include_route=False)
        route = self.core.modes.project_route(self.name, project) if not to else None
        target = to or (str(route) if route else None)
        user_id = data["user_id"]
        owners = self.space_owners.get(space, self.owner_ids)
        actor_is_owner = user_id in owners and not payload.get("is_bot")
        sender_id = f"github:{user_id}" if user_id else None
        where = f"in GitHub {repo}"
        parts: dict[str, AuthoredText] = {}
        for key, author in authors.items():
            text = payload.pop(key)
            if not text:
                continue
            author_id = author["id"]
            parts[key] = {"text": text,
                          "author_id": f"github:{author_id}" if author_id else None,
                          "owner": author_id in owners and not author["bot"]}
        mixed_authors = any(part["owner"] != actor_is_owner for part in parts.values())
        trust = "owner" if actor_is_owner and not mixed_authors else "external"
        generated = {"event": event, "repo": repo, "delivery": neutralize(delivery)}
        if "number" in payload:
            generated["number"] = payload["number"]
        for key, allowed in (("action", SUMMARY_ACTIONS), ("conclusion", SUMMARY_CONCLUSIONS)):
            if payload.get(key) in allowed:
                generated[key] = payload[key]
        if metadata := {key: value for key, value in payload.items() if key not in generated}:
            parts = {"metadata": {"text": json.dumps(metadata, ensure_ascii=False), "author_id": sender_id or repo, "owner": False}, **parts}
        rendered = frame_parts(parts, where)
        details = join_parts(rendered)
        title_sender = "Mixed authors" if mixed_authors else f"User {user_id}" if user_id else "Unknown sender"
        event_name = "Issue" if event == "issues" else event.replace("_", " ").capitalize()
        summary = " ".join(filter(None, (event_name, generated.get("action"), generated.get("conclusion"))))
        number = provider_id(generated.get("number"))
        event_title = f"{summary} #{number}" if number else summary
        title = subject(title_sender, "GitHub", repo, event_title, verb="", trust="owner" if mixed_authors else trust)
        authored_title = display_subject(parts.get("title", {}).get("text"), parts.get("body", {}).get("text"), "")
        display_title = authored_title or display_subject(None, None, event_title)
        detail = " ".join(filter(None, (generated.get("action"), generated.get("conclusion"), f"#{number}" if number else "")))
        event_key = re.sub(r"_([a-z])", lambda match: match[1].upper(), event)
        title_meta = {} if authored_title else {
            "display_title_key": f"server.inbox.title.github.{event_key}", "display_title_args": {"detail": f" {detail}" if detail else ""},
        }
        delivery_note = f'GitHub delivery {generated["delivery"]}.'
        if mode == "watch":
            if sinks := self.sink_names(repo):
                text = wake_text(title, details, None, delivery_note)
                body = _json({**generated, **rendered, "subject": title, "text": text, "trust": trust})
                for sink in sinks:
                    self.sinks[sink].put(delivery, body)
            primary = parts.get("body") or parts.get("title")
            self.core.modes.watch(self.name, space, repo, delivery, (primary["author_id"] if primary else None) or sender_id or "",
                                  None, event_title, None, None if sinks and target and self.core.resolve_mailbox(target) is None else target,
                                  project=project, parts=parts)
            self._repo_problem(repo, project, None)
            return "watch"
        if mode == "off":
            return drop("channel mode off")
        if mode == "work" and not actor_is_owner:
            return drop("work mode requires an owner event")
        if not user_id or payload.get("is_bot"):
            return drop("sender ignored")
        resource, mutation = data.get("echo"), data.get("mutation_echo")
        if (resource or mutation) and (writing := self._echo_writes.get(repo)):
            await writing[1].wait()
        if resource and self.core.store.one("SELECT 1 FROM github_echoes WHERE repo = ? AND event = ? AND resource = ? AND at > ?",
                                           (repo, event, resource, self.core.clock() - DELIVERY_TTL_S)):
            return drop("SwB write echo")
        if mutation and self.core.store.n(
            "UPDATE github_mutation_echoes SET delivery = ? WHERE rowid = ("
            "SELECT rowid FROM github_mutation_echoes WHERE repo = ? AND event = ? AND action = ? AND number = ? AND value = ? "
            "AND actor = ? AND started <= ? AND at > ? AND (delivery IS NULL OR delivery = ?) ORDER BY delivery IS NULL, rowid LIMIT 1)",
            (delivery, repo, event, action, *mutation, user_id, job["accepted_at"], job["accepted_at"] - MUTATION_ECHO_TTL_S, delivery),
        ):
            return drop("SwB write echo")
        who = Who(owner=actor_is_owner, id=sender_id, workspace=space)
        if not self.core.visibility.allows(who, *self.channel_resources(space, repo)):
            return drop("channel access restricted")
        if not actor_is_owner and job["wake_target"] is None:
            recent = [seen for seen in self._senders.pop(user_id, []) if now - seen < 600]
            self._senders[user_id] = recent
            if len(recent) >= 5:
                return drop("sender rate limit")
            recent.append(now)
            if len(self._senders) > MAX_DELIVERIES:
                self._senders.popitem(last=False)
        text = FramedText(details) if trust == "external" else details

        async def note_context(address=None):
            item = {**generated, "subject": title, "text": wake_text(title, text, None, delivery_note),
                    "from": {"block": self.name, "space": space, "trust": trust}, "trust": trust,
                    "target": target, "note": CONTEXT_NOTE}
            agents = self.core.target_agents(address) if address else set()
            for agent in sorted(agents or {"owner"}):
                row = self.core.store.one("SELECT handle FROM handles WHERE owner = ? AND destination = ? AND ref = ? AND project IS ?",
                                          (agent, self.name, repo, project))
                handle = row["handle"] if row else self.core.inbox.open_handle(
                    owner=agent, destination=self.name, ref=repo, project=project, title=display_title, meta=title_meta, status="following")
                if not self.core.store.one("SELECT 1 FROM inbox WHERE handle = ? AND kind = 'context' AND json_extract(data, '$.delivery') = ?",
                                           (handle, generated["delivery"])):
                    await self.core.inbox.add(handle, "context", item)
            self.core.audit.record(origin=self.name, source=sender_id, client=ip, destination=self.name,
                                   action="context_noted", outcome="ok", ref=delivery, target=target)

        async def setup_failed(problem: str, address=None) -> str:
            await note_context(address)
            if actionable:
                self._repo_problem(repo, project, problem)
            return "setup_failed"

        if not target:
            drop(f"{mode} target is missing")
            return await setup_failed("target_missing")
        try:
            addr = await self.core.resolve_to(to) if to else route
        except (BlockError, CoreError, ValueError):
            addr = None
        if addr is None or (addr.block == "agent" and addr.id not in self.core.known_agents()):
            drop(f"{mode} target is unavailable")
            return await setup_failed("target_unavailable")
        try:
            slugs = self.core.slug_map(await self.core.targets()) if not actor_is_owner and addr.block != "agent" else {}
            resources = self.core.target_visibility_resources(target, addr, slugs=slugs)
            if not resources or not self.core.visibility.allows(who, *resources):
                await note_context(addr)
                return "context"
            if to is None and self.core.modes.project_route(self.name, project) != addr:
                return await setup_failed("target_unavailable", addr)
            handle = job["handle"]
            principal = Principal(self.name, ip, "github", origin=self.name, trust=trust, visibility_who=who)
            if job["wake_target"] is None:
                try:
                    self.core.turn(f"{self.name}:{repo}:{number or delivery}", principal)
                except CoreError:
                    await note_context(addr)
                    return "context"
                self.core.store.n("UPDATE github_deliveries SET wake_target = ?, wake_project = ? WHERE delivery = ?",
                                  (str(addr), project, delivery))
            elif (job["wake_target"], job["wake_project"]) != (str(addr), project):
                return await setup_failed("target_unavailable", addr)
            destination = self.core.blocks.get(addr.block)
            if job["wake_target"] is not None and destination and destination.manifest.id in {"capy", "local"}:
                verb = destination.verb("send")
                receipt = self.core.store.one("SELECT outcome FROM audit WHERE conversation = ? AND origin = ? "
                                              "AND destination = ? AND action = ? AND outcome IN ('ok', 'mailbox', 'pending', 'duplicate') "
                                              "ORDER BY id DESC LIMIT 1",
                                              (handle, self.name, addr.block, verb.name)) if verb else None
                if receipt and receipt["outcome"] == "mailbox":
                    self._repo_problem(repo, project, "not_woken")
                    return "not_woken"
                if receipt and receipt["outcome"] == "pending":
                    return "pending"
                if receipt and receipt["outcome"] in {"ok", "duplicate"}:
                    self._repo_problem(repo, project, None)
                    return "woke"
            link = neutralize(payload.get("url")) or None
            meta = self.core.modes.meta(self.name, space, repo, mode, actions, project, link, target)
            meta.update(repo=repo, number=int(number) if number else None, event=event,
                        pull_request=data["pull_request"])
            if reply_to := data["review_comment"]:
                meta["review_comment"] = int(reply_to)
            tail = delivery_note
            if mode in {"assist", "triage"}:
                tail += f"\n\n{self.core.modes.wake_note(meta, owner=trust == 'owner')} Use github_reply for the originating GitHub thread."
            out = await self.core.send(principal, to=to, task=wake_text(title, text, None, tail),
                                       project=project, title=title, handle=handle,
                                       handle_meta={"display_subject": display_title,
                                                    "display_from": {"kind": "github", "user": user_id,
                                                                     "user_name": payload.get("actor") or sender_id, "space": repo},
                                                    **title_meta,
                                                    **({"channel_mode": meta} if mode in {"assist", "triage"} else {}),
                                                    **({"boundary": project} if project and mode != "work" else {})})
        except PolicyRefusal:
            await note_context(addr)
            return "context"
        except (BlockError, CoreError, ValueError) as exc:
            await note_context(addr)
            log.warning("GitHub wake for %s failed: %s", repo, type(exc).__name__)
            self.core.audit.record(origin=self.name, source="github", client=ip, destination=self.name, action="webhook",
                                   outcome="error", target=repo, ref=delivery, detail=type(exc).__name__)
            if actionable:
                self._repo_problem(repo, project, "target_unavailable")
            return "not_woken"

        actual_handle = out.get("handle") or out.get("conversation") or handle
        if str(out.get("status", "")).startswith("pending"):
            state = "pending"
        elif out.get("woke") is False or (out.get("fired") is False and not out.get("already_fired")) or out.get("delivered") is False:
            state = "not_woken"
        else:
            state = "delivered" if out.get("mailbox") and not (out.get("woke") or out.get("fired") or out.get("already_fired")) else "woke"

        async def finalize_wake() -> None:
            if actual_handle != handle:
                self.core.store.n("UPDATE github_deliveries SET handle = ? WHERE delivery = ?", (actual_handle, delivery))
            if state == "pending":
                return
            if state == "not_woken":
                if not self.core.inbox.handle(actual_handle):
                    await note_context(addr)
                self._repo_problem(repo, project, "not_woken")
                self.core.audit.record(origin=self.name, source="github", client=ip, destination=self.name, action="webhook",
                                       outcome="not_woken", target=repo, ref=delivery, conversation=actual_handle)
            else:
                self._repo_problem(repo, project, None)

        return state, finalize_wake
