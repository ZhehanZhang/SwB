from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import TYPE_CHECKING, Any, Callable, TypedDict

from slack_sdk.errors import SlackApiError
from slack_sdk.http_retry.builtin_async_handlers import AsyncRateLimitErrorRetryHandler
from slack_sdk.web.async_client import AsyncWebClient

from .config import WorkspaceConfig
from .events import ClassifyContext, permalink
from .personas import persona_post_args

if TYPE_CHECKING:
    from .engine import SlackEngine as Core

DEFAULT_ICON = "swb.png"
DEFAULT_EMOJI = ":electric_plug:"
"""The bundled neutral icon (no letters) for posts whose app has no picture of its own."""
CUSTOMIZE_SCOPE = "chat:write.customize"


class BotPostIdentity(TypedDict, total=False):
    username: str
    icon_url: str
    post_every_agent: bool
log = logging.getLogger("switchboard.slack")

# switchboard never adds anyone (itself included) to a conversation, in any workspace.
FORBIDDEN_METHODS = frozenset(
    {
        "conversations.join",
        "conversations.invite",
        "conversations.inviteShared",
        "channels.join",
        "channels.invite",
        "groups.invite",
        "admin.conversations.invite",
    }
)
CHANNEL_ID_RE = re.compile(r"^[CGD][A-Z0-9]{6,}$")
AUTH_REJECTIONS = frozenset({"invalid_auth", "token_revoked", "token_expired", "account_inactive"})
CredentialObserver = Callable[[str, str, str], Callable[[bool], None] | None]


class ForbiddenSlackMethod(RuntimeError):
    pass


class GuardedClient(AsyncWebClient):
    credential_result: Callable[[bool], None] | None = None
    app_credential = False

    async def api_call(self, api_method: str, **kwargs: Any) -> Any:  # type: ignore[override]
        if api_method in FORBIDDEN_METHODS:
            raise ForbiddenSlackMethod(f"switchboard never calls {api_method}")
        observe = self.credential_result
        if observe and (
            (api_method == "apps.connections.open") != self.app_credential
            or kwargs.get("auth") is not None
            or any(key.lower() == "authorization" for headers in (self.headers, kwargs.get("headers") or {}) for key in headers)
            or self.default_params.get("token", self.token) != self.token
            or any(isinstance(payload := kwargs.get(key), dict) and payload.get("token", self.token) != self.token
                   for key in ("params", "json", "data"))
        ):
            observe = None
        try:
            response = await super().api_call(api_method, **kwargs)
        except SlackApiError as exc:
            data = getattr(exc.response, "data", None)
            error = data.get("error") if isinstance(data, dict) else None
            if (observe and getattr(exc.response, "status_code", None) in (200, 401)
                    and isinstance(error, str) and error in AUTH_REJECTIONS):
                observe(False)
            raise
        if observe and isinstance(response.data, dict) and response.data.get("ok") is True:
            observe(True)
        return response


def make_client(token: str) -> GuardedClient:
    client = GuardedClient(token=token)
    client.retry_handlers.append(AsyncRateLimitErrorRetryHandler(max_retry_count=3))
    return client


def slack_error(exc: Exception) -> str:
    if isinstance(exc, SlackApiError):
        return str(exc.response.get("error") or "slack_error")
    return type(exc).__name__


class WorkspaceRuntime:
    def __init__(self, core: "Core", cfg: WorkspaceConfig, client_factory: Callable[[str], Any]):
        self.core = core
        self.cfg = cfg
        self.clients: dict[str, Any] = {}
        self.missing: list[str] = []
        for name, ident in cfg.identities.items():
            token = core.env.get(ident.token_env)
            if token:
                client = self.clients[name] = client_factory(token)
                if isinstance(client, GuardedClient) and core.credential_observer is not None:
                    client.credential_result = core.credential_observer(ident.token_env, token, name)
            else:
                self.missing.append(ident.token_env)
        self.app_token = core.env.get(cfg.app_token_env) if cfg.app_token_env else None
        if cfg.intake == "socket" and not self.app_token and cfg.app_token_env:
            self.missing.append(cfg.app_token_env)
        self.team_url: str | None = None
        self.bot_user_id: str | None = None
        self.bot_id: str | None = None
        self.bot_app_id = cfg.app_id
        self.bot_image: str | None = None
        self.bot_name: str | None = None
        self.bot_can_customize = False
        self.user_id: str | None = None
        self.errors: list[str] = []
        self.connected = False
        self.socket: Any = None
        self.tasks: list[asyncio.Task] = []
        self.inflight: set[asyncio.Task] = set()
        self.channel_names: dict[str, str] = {}
        self.channel_ids: dict[str, str] = {}
        self.user_profiles: dict[str, tuple[str, str | None]] = {}
        self.watched_ids: frozenset[str] = frozenset()
        self.listen_ids: frozenset[str] = frozenset()
        self.bot_channels: frozenset[str] = frozenset()
        self.unresolved_watched: list[str] = []
        self.last_event_at: float | None = None

    @property
    def label(self) -> str:
        return self.cfg.label

    @property
    def team_id(self) -> str:
        return self.cfg.team_id

    def client(self, identity: str) -> Any:
        client = self.clients.get(identity)
        if client is None:
            raise LookupError(f"workspace {self.label!r} has no usable {identity} token")
        return client

    def reader(self, identity: str | None = None) -> Any:
        if identity:
            return self.client(identity)
        for name in ("bot", "user"):
            if name in self.clients:
                return self.clients[name]
        raise LookupError(f"workspace {self.label!r} has no usable token")

    def classify_context(self) -> ClassifyContext:
        return ClassifyContext(
            has_bot="bot" in self.clients,
            bot_user_id=self.bot_user_id,
            bot_id=self.bot_id,
            app_id=self.cfg.app_id,
            watched=self.watched_ids,
            watch_all=self.cfg.watch_all,
            skip_user_ids=self.cfg.skip_user_ids,
        )

    async def validate(self) -> None:
        for name, client in list(self.clients.items()):
            try:
                info = await client.auth_test()
            except Exception as exc:
                self.errors.append(f"{name} token: auth.test failed ({slack_error(exc)})")
                self.clients.pop(name)
                continue
            if info.get("team_id") != self.team_id:
                self.errors.append(f"{name} token belongs to team {info.get('team_id')}, expected {self.team_id}")
                self.clients.pop(name)
                continue
            if name == "user" and info.get("bot_id"):
                self.errors.append("user identity was given a bot token; refusing it")
                self.clients.pop(name)
                continue
            self.team_url = info.get("url") or self.team_url
            if name == "bot":
                self.bot_user_id = info.get("user_id")
                self.bot_id = info.get("bot_id")
                headers = getattr(info, "headers", {}) or {}
                scopes = {scope.strip() for key, value in headers.items() if key.lower() == "x-oauth-scopes"
                          for scope in value.split(",")}
                self.bot_can_customize = CUSTOMIZE_SCOPE in scopes
                if self.bot_id and not self.bot_app_id and not self.bot_can_customize and "users:read" in scopes:
                    try:
                        bot = (await client.bots_info(bot=self.bot_id)).get("bot") or {}
                        app_id = bot.get("app_id")
                        if isinstance(app_id, str) and re.fullmatch(r"A[0-9A-Z]{6,}", app_id):
                            self.bot_app_id = app_id
                    except Exception as exc:
                        log.info("workspace %s: reading the bot app ID failed: %s", self.label, slack_error(exc))
                await self.refresh_identity()
            else:
                self.user_id = info.get("user_id")
        if self.clients:
            await self.resolve_watched()

    def start_intake(self) -> None:
        if not self.clients:
            return
        if self.cfg.intake == "socket" and self.app_token:
            self.tasks.append(asyncio.create_task(self._run_socket(), name=f"socket:{self.label}"))
        elif self.cfg.intake == "poll":
            self.tasks.append(asyncio.create_task(self._poll_loop(), name=f"poll:{self.label}"))

    async def stop(self) -> None:
        for task in self.tasks:
            task.cancel()
        for task in self.tasks:
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        self.tasks.clear()
        if self.socket is not None:
            try:
                await self.socket.close()
            except Exception:
                pass
            self.socket = None
        self.connected = False

    async def _list_channels(self) -> None:
        cursor = None
        reader = self.reader()
        while True:
            resp = await reader.conversations_list(
                types="public_channel,private_channel", exclude_archived=True, limit=500, cursor=cursor
            )
            for ch in resp.get("channels", []):
                self.channel_names[ch["id"]] = ch.get("name") or ch["id"]
                if ch.get("name"):
                    self.channel_ids[ch["name"]] = ch["id"]
            cursor = (resp.get("response_metadata") or {}).get("next_cursor")
            if not cursor:
                return

    async def resolve_watched(self) -> None:
        ids, unresolved = set(), []
        names = [w for w in (*self.cfg.watched, *self.cfg.listen_channels) if not CHANNEL_ID_RE.match(w)]
        if names:
            try:
                await self._list_channels()
            except Exception as exc:
                self.errors.append(f"conversations.list failed ({slack_error(exc)})")
        if (self.cfg.watch_all or (self.cfg.intake == "poll" and self.core.mode_poll_channels is not None)) and "bot" in self.clients:
            membership: set[str] = set()
            try:
                cursor = None
                while True:
                    resp = await self.clients["bot"].users_conversations(types="public_channel,private_channel", exclude_archived=True, limit=500, cursor=cursor)
                    for ch in resp.get("channels", []):
                        membership.add(ch["id"])
                        self.channel_names[ch["id"]] = ch.get("name") or ch["id"]
                        if ch.get("name"):
                            self.channel_ids[ch["name"]] = ch["id"]
                    cursor = (resp.get("response_metadata") or {}).get("next_cursor")
                    if not cursor:
                        break
            except Exception as exc:
                self.errors.append(f"users.conversations failed ({slack_error(exc)})")
            self.bot_channels = frozenset(membership)
            if self.cfg.watch_all:
                ids.update(membership)
        listen_ids: set[str] = set()
        for refs, selected in ((self.cfg.watched, ids), (self.cfg.listen_channels, listen_ids)):
            for w in refs:
                if CHANNEL_ID_RE.match(w):
                    selected.add(w)
                elif w.lstrip("#") in self.channel_ids:
                    selected.add(self.channel_ids[w.lstrip("#")])
                else:
                    unresolved.append(w)
        self.watched_ids = frozenset(ids)
        self.listen_ids = frozenset(listen_ids)
        self.unresolved_watched = unresolved

    async def resolve_channel(self, ref: str) -> str:
        if CHANNEL_ID_RE.match(ref):
            return ref
        name = ref.lstrip("#")
        if name not in self.channel_ids:
            await self._list_channels()
        if name not in self.channel_ids:
            raise LookupError(f"no channel named {ref!r} visible in {self.label}")
        return self.channel_ids[name]

    async def channel_name(self, channel: str) -> str | None:
        if channel in self.channel_names:
            return self.channel_names[channel]
        try:
            resp = await self.reader().conversations_info(channel=channel)
            ch = resp.get("channel") or {}
            name = ch.get("name") or (f"dm:{ch.get('user')}" if ch.get("is_im") else None)
        except Exception:
            name = None
        if name:
            self.channel_names[channel] = name
        return name

    async def user_name(self, user: str | None) -> str | None:
        return (await self.user_profile(user))[0]

    async def user_profile(self, user: str | None) -> tuple[str | None, str | None]:
        if not user or not re.fullmatch(r"[UW][A-Z0-9]+", user):
            return None, None
        if user in self.user_profiles:
            return self.user_profiles[user]
        try:
            resp = await self.reader().users_info(user=user)
            u = resp.get("user") or {}
            prof = u.get("profile") or {}
            name = prof.get("display_name") or prof.get("real_name") or u.get("name")
            image = prof.get("image_192") or prof.get("image_72")
        except Exception:
            return None, None
        result = (name if isinstance(name, str) else None, image if isinstance(image, str) else None)
        if result[0]:
            self.user_profiles[user] = (result[0], result[1])
        return result

    async def _run_socket(self) -> None:
        from slack_sdk.socket_mode.aiohttp import SocketModeClient
        from slack_sdk.socket_mode.response import SocketModeResponse

        async def on_request(client: Any, req: Any) -> None:
            await client.send_socket_mode_response(SocketModeResponse(envelope_id=req.envelope_id))
            self.last_event_at = time.time()
            task = asyncio.create_task(self.core.handle_socket(self.label, req.type, req.payload))
            self.inflight.add(task)
            task.add_done_callback(self.inflight.discard)

        web_client = GuardedClient(token=self.app_token)
        web_client.app_credential = True
        if self.core.credential_observer is not None and self.cfg.app_token_env and self.app_token:
            web_client.credential_result = self.core.credential_observer(self.cfg.app_token_env, self.app_token, "app")
        self.socket = SocketModeClient(app_token=self.app_token, web_client=web_client)
        self.socket.socket_mode_request_listeners.append(on_request)
        try:
            await self.socket.connect()
            self.connected = True
            log.info("workspace %s: socket mode connected", self.label)
            while True:
                await asyncio.sleep(3600)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.errors.append(f"socket mode failed ({slack_error(exc)})")
            log.error("workspace %s: socket mode failed: %s", self.label, slack_error(exc))
            self.connected = False

    async def _poll_loop(self) -> None:
        self.connected = True
        while True:
            legacy = self.watched_ids | self.listen_ids
            modes = self.core.mode_poll_channels(self) if self.core.mode_poll_channels is not None else set()
            for channel in sorted(legacy | modes):
                try:
                    await self.poll_channel(channel, bot_only=channel not in legacy and "bot" in self.clients)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    log.warning("workspace %s: poll %s failed: %s", self.label, channel, slack_error(exc))
                await asyncio.sleep(1)
            await asyncio.sleep(self.cfg.poll_seconds)

    async def poll_channel(self, channel: str, *, bot_only: bool = False) -> int:
        store = self.core.store
        cursor = store.get_cursor(self.label, channel)
        if cursor is None:
            store.set_cursor(self.label, channel, f"{self.core.clock():.6f}")
            return 0
        reader = self.reader("bot" if bot_only else "user" if "user" in self.clients else None)
        resp = await reader.conversations_history(channel=channel, oldest=cursor, inclusive=False, limit=100)
        messages = sorted(resp.get("messages", []), key=lambda m: float(m["ts"]))
        channel_type = {"D": "im", "G": "group"}.get(channel[0], "channel")
        for msg in messages:
            await self.core.ingest(self.label, {**msg, "type": "message", "channel": channel, "channel_type": channel_type})
        if messages:
            store.set_cursor(self.label, channel, messages[-1]["ts"])
            self.last_event_at = time.time()
        return len(messages)

    async def refresh_identity(self) -> None:
        """The app's own name and picture, read from its bot user: the default identity of posts without a persona.
        A Slack-generated picture (no custom image) doesn't count, so those posts get the bundled neutral icon instead."""
        if not self.bot_user_id or "bot" not in self.clients:
            return
        try:
            user = (await self.clients["bot"].users_info(user=self.bot_user_id)).get("user") or {}
        except Exception as exc:
            log.info("workspace %s: reading the bot's profile failed: %s", self.label, slack_error(exc))
            return
        profile = user.get("profile") or {}
        self.bot_name = profile.get("real_name") or profile.get("display_name") or user.get("real_name") or user.get("name")
        self.bot_image = (profile.get("image_192") or profile.get("image_72")) if profile.get("is_custom_image") else None

    def _saved_bot_identity(self) -> BotPostIdentity:
        if not self.bot_can_customize or self.core.bot_identity is None:
            return {}
        return self.core.bot_identity(self.label)

    def bot_identity_overrides(self) -> dict[str, str]:
        saved = self._saved_bot_identity()
        args = {"username": name} if (name := saved.get("username")) else {}
        if icon := saved.get("icon_url"):
            args["icon_url"] = icon
        return args

    def default_identity(self, persona: dict[str, Any] | None = None, *, saved: BotPostIdentity | None = None) -> dict[str, str]:
        if saved is None:
            saved = self._saved_bot_identity()
        fallback = persona_post_args(persona, self.core.avatar_url)
        cfg = self.cfg.default_identity
        out = {"username": saved.get("username") or fallback.get("username") or cfg.get("name") or self.bot_name or "SwB"}
        if icon := saved.get("icon_url") or fallback.get("icon_url"):
            out["icon_url"] = icon
        elif emoji := fallback.get("icon_emoji"):
            out["icon_emoji"] = emoji
        elif icon := cfg.get("icon_url") or self.bot_image or self.core.avatar_url(DEFAULT_ICON):
            out["icon_url"] = icon
        else:
            out["icon_emoji"] = DEFAULT_EMOJI
        return out

    async def execute(self, identity: str, action: str, params: dict[str, Any], persona: dict[str, Any] | None) -> dict[str, Any]:
        client = self.client(identity)
        if action == "post_message":
            args: dict[str, Any] = {"channel": params["channel"], "text": params["text"]}
            if params.get("thread_ts"):
                args["thread_ts"] = params["thread_ts"]
                if params.get("reply_broadcast"):
                    args["reply_broadcast"] = True
            if identity == "bot" and self.bot_can_customize:
                saved = self._saved_bot_identity()
                if saved.get("post_every_agent") and persona and not persona.get("workspace_default"):
                    persona = None
                if not persona or persona.get("workspace_default"):
                    args.update(self.default_identity(persona, saved=saved))
                else:
                    args.update(persona_post_args(persona, self.core.avatar_url))
                    if not (args.get("icon_url") or args.get("icon_emoji")):
                        args.update({k: v for k, v in self.default_identity(saved=saved).items() if k != "username"})
            resp = await client.chat_postMessage(**args)
            channel, ts = resp["channel"], resp["ts"]
            self.core.store.mark_sent(self.team_id, channel, ts, params.get("_target"))
            return {"channel": channel, "ts": ts, "permalink": permalink(self.team_url, channel, ts, params.get("thread_ts"))}
        if action == "add_reaction":
            await client.reactions_add(channel=params["channel"], timestamp=params["ts"], name=params["name"])
            return {"channel": params["channel"], "ts": params["ts"], "reaction": params["name"]}
        raise ValueError(f"unknown action {action!r}")

    def status(self) -> dict[str, Any]:
        return {
            "team_id": self.team_id,
            "user_only": self.cfg.user_only,
            "identities": sorted(self.clients),
            "missing_env": self.missing,
            "intake": self.cfg.intake,
            "connected": self.connected,
            "watched": len(self.watched_ids),
            "unresolved_watched": self.unresolved_watched,
            "errors": self.errors[-5:],
            "last_event_at": self.last_event_at,
        }
