"""Discord dispatch, the Gateway session, REST posts and owner provisioning, all without a network."""

import asyncio
import base64
import json
import sys
from collections import deque
from contextlib import asynccontextmanager, contextmanager
from functools import partial
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import aiohttp
import httpx
import pytest
import yaml
from PIL import Image
from starlette.testclient import TestClient

from conftest import OWNER, PUBLIC, STATIC_KEY, Clock, access_verifier, call, payload, use_capy
from switchboard.app import create_app
from switchboard.blocks import BlockError
from switchboard.blocks.discord import gateway
from switchboard.bot_identity import BotIdentity
from switchboard.chat import Persona
from switchboard.core import Switchboard

APP, GUILD, GUILD_2, BOT, USER = (str(100000000000000000 + n) for n in range(5))
CHANNEL, ROOT, DM, HOOK = "40", "100", "50", "75"
MOCK_TOKEN = ".".join(("A" * 24, "b" * 6, "C" * 35))
MOCK_WEBHOOK = "mock_" + "x" * 60
DEFAULT_INTENTS = (1 << 0) | (1 << 9) | (1 << 12) | (1 << 15)


class DiscordAPI:
    def __init__(self):
        self.calls, self.posts, self.reactions, self.routines = [], [], [], []
        self.webhooks = []
        self.channels = {CHANNEL: {"id": CHANNEL, "name": "builds", "type": 0, "guild_id": GUILD}, DM: {"id": DM, "type": 1}}
        self.responses = deque()
        self.application = {"id": APP, "owner": {"id": USER}}
        self.avatar_status = 200
        self.guild_avatar_error = None
        self.denied_webhooks = set()
        self.gateway_status = 200

    def handler(self, request):
        method, path = request.method, request.url.path.removeprefix("/api/v10")
        data = json.loads(request.content) if request.content else None
        self.calls.append((method, path, data))
        assert ("Authorization" in request.headers) == (not path.startswith("/webhooks/"))
        assert request.headers["User-Agent"].startswith("DiscordBot (")
        if path == "/gateway/bot":
            return httpx.Response(self.gateway_status, json={"url": "wss://gateway.discord.gg"})
        if path == "/oauth2/applications/@me":
            return httpx.Response(200, json=self.application)
        if path == "/users/@me" and method == "PATCH":
            return httpx.Response(self.avatar_status, json={"retry_after": 0} if self.avatar_status == 429 else {"id": BOT, **data})
        if path in (f"/guilds/{GUILD}/members/@me", f"/guilds/{GUILD_2}/members/@me") and method == "PATCH":
            if self.guild_avatar_error is not None and "avatar" in data:
                status, error = self.guild_avatar_error
                return httpx.Response(status, json=error)
            return httpx.Response(self.avatar_status, json={**data})
        if path == "/users/@me/channels":
            return httpx.Response(200, json=self.channels[DM])
        if "/reactions/" in path:
            self.reactions.append(request.url.raw_path)
            return httpx.Response(204)
        if "/thread-members/" in path:
            return httpx.Response(204)
        if path.endswith("/threads"):
            thread = self.channels[ROOT] = {"id": ROOT, "type": 11, "parent_id": CHANNEL, "name": data["name"]}
            return httpx.Response(201, json=thread)
        if path == f"/channels/{CHANNEL}/messages/{ROOT}":
            return httpx.Response(200, json={"content": f"<@!{BOT}> build-check check the build\nSecond line"})
        if path.endswith("/webhooks") and path.split("/")[2] in self.channels:
            if method in self.denied_webhooks:
                return httpx.Response(403)
            if method == "GET":
                return httpx.Response(200, json=self.webhooks)
            webhook = {"id": HOOK, "application_id": APP, "token": MOCK_WEBHOOK}
            self.webhooks.append(webhook)
            return httpx.Response(200, json=webhook)
        if "/messages" in path or path.startswith("/webhooks/"):
            if self.responses:
                return self.responses.popleft()
            ident = str(700 + len(self.posts))
            self.posts.append((path, data, dict(request.url.params)))
            return httpx.Response(200, json={"id": ident})
        channel = self.channels.get(path.removeprefix("/channels/"))
        return httpx.Response(200, json=channel) if channel else httpx.Response(404)

    def routine(self, request):
        self.routines.append(json.loads(request.content)["text"])
        return httpx.Response(200, json={"claude_code_session_id": "session_1", "claude_code_session_url": "https://agents.example.test/session/1"})


class Socket:
    def __init__(self, interval=60_000):
        self.incoming, self.outgoing = asyncio.Queue(), asyncio.Queue()
        self.closed = False
        self.feed(10, {"heartbeat_interval": interval})

    def feed(self, op, data=None, **kw):
        self.incoming.put_nowait(aiohttp.WSMessage(aiohttp.WSMsgType.TEXT, json.dumps({"op": op, "d": data, **kw}), ""))

    def disconnect(self, code):
        self.incoming.put_nowait(aiohttp.WSMessage(aiohttp.WSMsgType.CLOSE, code, ""))

    async def receive(self):
        return await self.incoming.get()

    async def send_json(self, data):
        await self.outgoing.put(data)

    async def close(self, **kw):
        self.closed = True


class Sockets:
    def __init__(self, *sockets):
        self.sockets, self.urls = deque(sockets), []

    @asynccontextmanager
    async def connect(self, url):
        self.urls.append(url)
        yield self.sockets.popleft()


@pytest.fixture
def discord(tmp_path):
    @contextmanager
    def build(*, settings=None, sockets=None, token=True, stored_token=None, access=True, slack=None, capy=None, public_url=PUBLIC, api=None):
        api = DiscordAPI() if api is None else api
        cfg = {"version": 2, "public_url": public_url,
               "auth": {"owner_agents": ["claude"], "owner_emails": ["owner@example.test"],
                        "cloudflare_access": {"team_domain": "access.example.test", "aud": "test"}},
               "blocks": {"mcp": {"use": "mcp"},
                          "claude-routine": {"use": "claude-routine", "routines": {"build-check": {"routine_id": "trig_EXAMPLE", "token_env": "EXAMPLE_ROUTINE_TOKEN"}}},
                          "discord": {"use": "discord", "agents": {"claude": ["home"]}, "spaces": {"home": {"guild_id": GUILD, "owner_ids": [USER]}},
                                      **(settings or {})}}}
        if not access:
            del cfg["auth"]["cloudflare_access"]
        if slack is not None:
            cfg["blocks"]["slack"] = {"use": "slack", **slack}
        path = tmp_path / "config.yaml"
        env = {"SWITCHBOARD_KEY_CLAUDE": STATIC_KEY, "EXAMPLE_ROUTINE_TOKEN": "mock-routine"}
        if token:
            env["DISCORD_BOT_TOKEN"] = MOCK_TOKEN
        options = {"discord": {"transport": httpx.MockTransport(api.handler), "connect": sockets is not None,
                               "gateway_connect": sockets.connect if sockets else None},
                   "claude-routine": {"transport": httpx.MockTransport(api.routine)}}
        use_capy(capy, cfg, env, options)
        path.write_text(yaml.safe_dump(cfg, sort_keys=False))
        core = Switchboard(path, tmp_path / "data", env=env, clock=Clock(),
                           oauth_http=httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(404))),
                           access_verifier=access_verifier,
                           destination_options=options)
        if stored_token is not None:
            core.claims.save_secret(core.blocks["discord"].token_env, stored_token)
        with TestClient(create_app(core), base_url=PUBLIC) as client:
            block = core.blocks["discord"]
            client.portal.call(block.refresh)
            yield core, client, block, api
    return build


def ready(**kw):
    return {"user": {"id": BOT, "username": "swb"}, "application": {"id": APP}, "guilds": [{"id": GUILD}],
            "session_id": "session_example", "resume_gateway_url": "wss://gateway-us-example.discord.gg", **kw}


def message(**kw):
    return {"guild_id": GUILD, "channel_id": CHANNEL, "id": ROOT, "author": {"id": USER, "username": "Owner"},
            "member": {"nick": "Tester"}, "content": f"<@!{BOT}> build-check check the build", "mentions": [], **kw}


@pytest.mark.parametrize(("settings", "permissions"), [({}, "309774584896"), ({"personas": False}, "309237713984"),
                                                       ({"threads": False, "ack_reaction": None}, "275414846464")])
def test_invite_uses_only_configured_bot_permissions(discord, settings, permissions):
    with discord(settings={"application_id": APP, **settings}) as (_, client, block, _):
        setup = payload(call(client, STATIC_KEY, "discord_status"))["setup"]
        invite = urlsplit(setup["invite_url"])
        assert (invite.scheme, invite.netloc, invite.path) == ("https", "discord.com", "/oauth2/authorize")
        assert parse_qs(invite.query) == {"client_id": [APP], "scope": ["bot"], "permissions": [str(int(permissions) | (1 << 26))], "guild_id": [GUILD],
                                         "disable_guild_select": ["true"]}
        assert setup["token_source"] == "env"


def test_dispatch_routes_owner_and_the_native_thread_keeps_the_target(discord):
    with discord() as (core, client, block, api):
        dispatch = lambda event, data: client.portal.call(block.dispatch, event, data)
        dispatch("READY", ready())
        dispatch("GUILD_CREATE", {"id": GUILD, "channels": [api.channels[CHANNEL]], "threads": []})
        event = dispatch("MESSAGE_CREATE", message())
        assert event["trust"] == "owner" and event["chat_kind"] == "mention" and event["target"] == "build-check"
        assert event["text"] == "check the build" and event["from"]["user_name"] == "Tester"
        assert event["from"]["link"] == f"https://discord.com/channels/{GUILD}/{CHANNEL}/{ROOT}"
        assert len(api.routines) == 1 and "check the build" in api.routines[0]
        assert api.reactions == [f"/api/v10/channels/{CHANNEL}/messages/{ROOT}/reactions/%F0%9F%91%80/@me".encode()]
        handle = core.store.one("SELECT handle FROM chat_relays")["handle"]
        client.portal.call(block.relay, {"kind": "final", "handle": handle, "text": "all green @everyone"})
        assert ("POST", f"/channels/{CHANNEL}/messages/{ROOT}/threads", {"name": "build-check check the build"}) in api.calls
        [(path, data, params)] = api.posts
        assert path.startswith(f"/webhooks/{HOOK}/") and params == {"wait": "true", "thread_id": ROOT}
        assert data == {"allowed_mentions": {"parse": []}, "content": "all green @everyone", "username": "build-check (Claude routine)"}
        follow = dispatch("MESSAGE_CREATE", message(channel_id=ROOT, id="101", content="and staging?"))
        assert follow["target"] == "build-check" and follow["chat_kind"] == "reply"
        assert follow["from"]["root"] == ROOT and follow["from"]["channel"] == CHANNEL and follow["from"]["channel_name"] == "builds"
        assert follow["from"]["link"] == f"https://discord.com/channels/{GUILD}/{ROOT}/101"
        assert len(api.routines) == 2 and "and staging?" in api.routines[-1]


def test_discord_event_and_delegate_share_the_ask_as_subject(discord):
    with discord() as (core, client, block, api):
        client.portal.call(block.dispatch, "READY", ready())
        client.portal.call(block.dispatch, "GUILD_CREATE", {"id": GUILD, "channels": [api.channels[CHANNEL]], "threads": []})
        event = client.portal.call(block.dispatch, "MESSAGE_CREATE", message(
            content=f"<@!{BOT}> build-check **check** the canary", member={"nick": "Dana"}))
        title = "Dana in Discord #builds asks: check the canary"
        entries = core.inbox.read(owner="claude", since=0)["items"]
        chat = next(item for item in entries if item["kind"] == "discord_event")
        task = next(item for item in entries if item["kind"] == "message")
        assert event["subject"] == chat["subject"] == task["subject"] == title
        assert core.inbox.handle(chat["handle"])["title"] is None
        assert core.inbox.handle(task["handle"])["title"] == "check the canary"
        assert task["text"].split("\n\n") == [
            title, "**check** the canary", event["from"]["link"],
            "Your final reply is posted back in that Discord thread as build-check (Claude routine).",
        ]
        assert api.routines[0].splitlines()[0] == title


def test_dispatch_filters_own_and_unknown_guild_messages_and_sends_dms_to_configured_space(discord):
    spaces = {"home": {"guild_id": GUILD, "owner_ids": [USER]},
              "direct": {"guild_id": GUILD_2, "owner_ids": [USER], "default_target": "build-check"}}
    with discord(settings={"dm_space": "direct", "spaces": spaces, "personas": True}) as (_, client, block, api):
        dispatch = lambda event, data: client.portal.call(block.dispatch, event, data)
        dispatch("READY", ready())
        client.portal.call(lambda: block.post("home", CHANNEL, "me", persona=Persona("helper", "Helper")))
        for dropped in (message(author={"id": BOT}), message(webhook_id=HOOK), message(application_id=APP), message(guild_id="99")):
            assert dispatch("MESSAGE_CREATE", dropped) is None
        assert not api.routines
        event = dispatch("MESSAGE_CREATE", message(guild_id=None, channel_id=DM, content="hello"))
        assert event["from"]["space"] == "direct" and event["chat_kind"] == "dm" and event["trust"] == "owner"
        assert event["from"]["link"] == f"https://discord.com/channels/@me/{DM}/{ROOT}" and len(api.routines) == 1
        assert "guild_id" not in parse_qs(urlsplit(block.setup()["invite_url"]).query)


def test_channel_cache_refreshes_from_gateway_and_loads_a_missing_parent(discord):
    with discord() as (_, client, block, api):
        dispatch = lambda event, data: client.portal.call(block.dispatch, event, data)
        dispatch("READY", ready())
        dispatch("THREAD_LIST_SYNC", {"threads": [{"id": ROOT, "type": 11, "parent_id": CHANNEL, "name": "thread"}]})
        dispatch("THREAD_UPDATE", {"id": ROOT, "type": 11, "parent_id": CHANNEL, "name": "updated thread"})
        event = dispatch("MESSAGE_CREATE", message(channel_id=ROOT, content="build-check hi", mentions=[{"id": BOT}]))
        assert event["from"]["channel_name"] == "builds" and event["from"]["root"] == ROOT
        assert ("GET", f"/channels/{CHANNEL}", None) in api.calls and ("GET", f"/channels/{ROOT}", None) not in api.calls
        dispatch("CHANNEL_UPDATE", {**api.channels[CHANNEL], "name": "new name"})
        event = dispatch("MESSAGE_CREATE", message(channel_id=ROOT, id="101", content="follow-up"))
        assert event["from"]["channel_name"] == "new name"


@pytest.mark.parametrize("existing", [False, True])
def test_persona_webhooks_are_reused_per_parent_and_do_not_leak_secrets(discord, caplog, existing):
    with discord(settings={"personas": True}) as (_, client, block, api):
        client.portal.call(block.dispatch, "READY", ready())
        api.webhooks = [{"id": "76", "application_id": "99", "token": "different"}]
        if existing:
            api.webhooks.append({"id": HOOK, "user": {"id": BOT}, "token": MOCK_WEBHOOK})
        caplog.set_level("INFO", logger="httpx")
        client.portal.call(lambda: block.post("home", CHANNEL, "hi", root=ROOT,
                                              persona=Persona("helper", "DiScOrD CLYDE " + "x" * 90, "https://assets.example.test/icon.png")))
        client.portal.call(lambda: block.post("home", CHANNEL, "again", root=ROOT, persona=Persona("h", "H", "http://assets.example.test/icon.png")))
        path, data, params = api.posts[0]
        assert path.startswith(f"/webhooks/{HOOK}/") and params == {"wait": "true", "thread_id": ROOT}
        assert len(data["username"]) == 80 and all(word not in data["username"].lower() for word in ("discord", "clyde"))
        assert data["avatar_url"] == "https://assets.example.test/icon.png" and data["allowed_mentions"] == {"parse": []}
        assert "avatar_url" not in api.posts[1][1]
        assert len([c for c in api.calls if c[1] == f"/channels/{CHANNEL}/webhooks"]) == (1 if existing else 2)
        assert MOCK_WEBHOOK not in caplog.text and MOCK_TOKEN not in caplog.text


def test_persona_webhooks_send_versioned_file_avatar_without_slack(discord):
    with discord(settings={"personas": True}) as (core, client, block, api):
        client.portal.call(block.dispatch, "READY", ready())
        core.avatar_cache.mkdir()
        image = core.avatar_cache / "captain-example.png"
        Image.new("RGB", (16, 16), "purple").save(image)
        client.portal.call(lambda: block.post("home", CHANNEL, "hi", root=ROOT, persona=Persona("captain", "Captain", avatar=image.name)))
        url = api.posts[0][1]["avatar_url"]
        assert url == f"{PUBLIC}/avatars/{image.name}?v={image.stat().st_mtime_ns}"
        response = client.get(url)
        assert response.status_code == 200 and response.content == image.read_bytes()


@pytest.mark.parametrize("persona", ["claude", "codex"])
def test_provider_personas_use_bundled_marks(discord, persona):
    with discord() as (core, client, block, api):
        client.portal.call(block.dispatch, "READY", ready())
        client.portal.call(lambda: block.post("home", CHANNEL, "hello", persona=Persona(persona, persona)))
        assert api.posts[0][1]["avatar_url"] == core.avatar_url(f"{persona}.png")
        assert client.get(api.posts[0][1]["avatar_url"]).status_code == 200


@pytest.mark.parametrize("failure", ["GET", "POST", "execute"])
@pytest.mark.parametrize("root", [None, ROOT])
def test_webhook_403_falls_back_in_place_and_connect_offers_reinvite(discord, failure, root):
    with discord() as (_, client, block, api):
        client.portal.call(block.dispatch, "READY", ready())
        if failure == "execute":
            api.responses.append(httpx.Response(403))
        else:
            api.denied_webhooks.add(failure)
        client.portal.call(lambda: block.post("home", CHANNEL, "hello", root=root, persona=Persona("claude", "Claude")))
        assert api.posts == [(f"/channels/{root or CHANNEL}/messages", {"allowed_mentions": {"parse": []}, "content": "hello"}, {})]
        status = payload(call(client, STATIC_KEY, "discord_status"))
        assert status["personas"] == "missing Manage Webhooks"
        connection = payload(call(client, STATIC_KEY, "connect", {"what": "discord"}))
        assert [s["do"] for s in connection["next"] if "Manage Webhooks" in s["do"]] == [
            f"Re-open the invite URL to grant Manage Webhooks: {status['setup']['invite_url']}"
        ]
        api.denied_webhooks.clear()
        client.portal.call(lambda: block.post("home", CHANNEL, "again", root=root, persona=Persona("claude", "Claude")))
        assert api.posts[-1][0].startswith(f"/webhooks/{HOOK}/")
        assert api.posts[-1][2] == {"wait": "true", **({"thread_id": root} if root else {})}
        assert "personas" not in payload(call(client, STATIC_KEY, "discord_status"))


def test_in_place_references_dm_open_and_message_split(discord):
    with discord(settings={"threads": False, "personas": True, "ack_reaction": None}) as (_, client, block, api):
        text = "a" * 2000 + "👀" * 1000 + "z"
        ids = client.portal.call(lambda: block.post("home", CHANNEL, text, root=ROOT, reply_to="102", persona=Persona("h", "Helper")))
        assert ids == ["700", "701", "702"] and [p[1]["content"] for p in api.posts] == ["a" * 2000, "👀" * 1000, "z"]
        assert all(p[0] == f"/channels/{CHANNEL}/messages" and p[1]["allowed_mentions"] == {"parse": []} for p in api.posts)
        assert api.posts[0][1]["message_reference"] == {"message_id": "102"} and "message_reference" not in api.posts[1][1]
        assert client.portal.call(block.open_dm, "home", USER) == DM
        assert ("POST", "/users/@me/channels", {"recipient_id": USER}) in api.calls
        client.portal.call(lambda: block.post("home", DM, "private", root=ROOT, reply_to=ROOT, persona=Persona("h", "Helper")))
        assert api.posts[-1] == (f"/channels/{DM}/messages", {"content": "private", "allowed_mentions": {"parse": []},
                                                              "message_reference": {"message_id": ROOT}}, {})


def test_native_reply_to_second_chunk_routes_to_the_original_target_without_a_discord_thread(discord):
    with discord(settings={"threads": False}) as (core, client, block, api):
        client.portal.call(block.dispatch, "READY", ready())
        client.portal.call(block.dispatch, "MESSAGE_CREATE", message())
        handle = core.store.one("SELECT handle FROM chat_relays")["handle"]
        client.portal.call(block.relay, {"kind": "final", "handle": handle, "text": "a" * 2000 + "second chunk"})
        assert [p[0] for p in api.posts] == [f"/channels/{CHANNEL}/messages"] * 2
        assert api.posts[1][1]["content"] == "second chunk"
        reference = {"type": 0, "channel_id": CHANNEL, "message_id": "701"}
        follow = client.portal.call(block.dispatch, "MESSAGE_CREATE", message(id="101", content="and staging?", message_reference=reference))
        assert follow["chat_kind"] == "reply" and follow["target"] == "build-check" and follow["from"]["root"] == ROOT
        assert len(api.routines) == 2 and "and staging?" in api.routines[-1]


def test_discord_channel_must_belong_to_the_requested_space(discord):
    with discord() as (_, client, block, api):
        api.channels["99"] = {"id": "99", "type": 0, "guild_id": GUILD_2}
        with pytest.raises(BlockError, match="does not belong to this space"):
            client.portal.call(block.post, "home", "99", "wrong server")
        assert not api.posts


def test_rest_retries_json_and_header_rate_limits_with_a_bound(discord):
    with discord() as (_, client, block, api):
        api.responses.extend([httpx.Response(429, json={"retry_after": 0}), httpx.Response(429, headers={"Retry-After": "0"})])
        assert client.portal.call(block.post, "home", CHANNEL, "hello") == "700"
        assert len([c for c in api.calls if c[0] == "POST"]) == 3
        api.responses.extend(httpx.Response(429, json={"retry_after": 0}) for _ in range(5))
        with pytest.raises(BlockError, match="HTTP 429"):
            client.portal.call(block.post, "home", CHANNEL, "hello again")
        assert len(api.responses) == 1


async def finish_ready(socket, block):
    async with asyncio.timeout(3):
        assert (await socket.outgoing.get())["op"] == 2
        socket.feed(0, ready(), t="READY", s=1)
        socket.feed(0, {"id": CHANNEL, "type": 0}, t="CHANNEL_CREATE", s=2)
        while CHANNEL not in block.channels:
            await asyncio.sleep(0)


def test_gateway_applies_avatar_only_when_the_resolved_file_changes(discord, tmp_path):
    uploaded = tmp_path / "data" / "avatars"
    configured = tmp_path / "branding"
    uploaded.mkdir(parents=True)
    configured.mkdir()
    name = "swb.png"
    Image.new("RGBA", (8, 8), "red").save(uploaded / name)
    Image.new("RGB", (8, 8), "blue").save(configured / name)
    for color, expected in (("blue", 1), ("blue", 0), ("green", 1)):
        image = configured / name
        Image.new("RGB", (8, 8), color).save(image)
        socket = Socket()
        with discord(settings={"avatar": name}, sockets=Sockets(socket), slack={"avatar_dirs": [str(configured)]}) as (_, client, block, api):
            client.portal.call(finish_ready, socket, block)
            status = payload(call(client, STATIC_KEY, "discord_status"))
            assert status["connected"] and status["avatar"] == {"file": name, "applied": True, "error": None}
            changes = [data["avatar"] for method, path, data in api.calls if (method, path) == ("PATCH", "/users/@me")]
            assert len(changes) == expected
            if expected:
                assert changes == ["data:image/png;base64," + base64.b64encode(image.read_bytes()).decode("ascii")]


def test_profile_identity_uses_global_and_guild_endpoints_and_can_reset(discord):
    with discord() as (core, client, block, api):
        icon = core.find_avatar("swb.png").read_bytes()
        avatar = "data:image/png;base64," + base64.b64encode(icon).decode("ascii")
        client.portal.call(block.update_bot_identity, "Release Bot", icon)
        assert block.bot_name == "Release Bot"
        client.portal.call(partial(block.update_bot_identity, "Builds", None, space="home"))
        client.portal.call(partial(block.update_bot_identity, None, icon, space="home"))
        core.bot_identities.set(block.name, "home", BotIdentity("Builds", "swb.png"))
        client.portal.call(block.post, "home", CHANNEL, "Build finished")
        assert api.posts == [(f"/channels/{CHANNEL}/messages", {"allowed_mentions": {"parse": []}, "content": "Build finished"}, {})]
        assert not any(path.endswith("/webhooks") for _, path, _ in api.calls)
        client.portal.call(partial(block.post, "home", CHANNEL, "Agent update", root=ROOT,
                                   persona=Persona("helper", "Helper", icon_url="https://assets.example.test/icon.png")))
        webhook, post, _ = api.posts[-1]
        assert webhook.startswith(f"/webhooks/{HOOK}/")
        assert post["username"] == "Helper" and post["avatar_url"] == "https://assets.example.test/icon.png"
        client.portal.call(partial(block.update_bot_identity, None, None, space="home", reset=True))
        client.portal.call(partial(block.update_bot_identity, "SwB", icon, reset=True))
        assert [call for call in api.calls if call[0] == "PATCH"] == [
            ("PATCH", "/users/@me", {"username": "Release Bot", "avatar": avatar}),
            ("PATCH", f"/guilds/{GUILD}/members/@me", {"nick": "Builds"}),
            ("PATCH", f"/guilds/{GUILD}/members/@me", {"avatar": avatar}),
            ("PATCH", f"/guilds/{GUILD}/members/@me", {"nick": None, "avatar": None}),
            ("PATCH", "/users/@me", {"username": "SwB", "avatar": avatar}),
        ]


def test_discord_profile_identity_resolves_one_owned_auto_guild_or_refuses(discord):
    with discord(settings={"spaces": {"home": {"owner_ids": [USER]}}}) as (_, client, block, api):
        edit = partial(block.update_bot_identity, "Builds", None, space="home")
        with pytest.raises(BlockError, match="Connect a Discord server"):
            client.portal.call(edit)
        client.portal.call(block.dispatch, "GUILD_CREATE", {"id": GUILD, "owner_id": USER})
        client.portal.call(edit)
        client.portal.call(block.dispatch, "GUILD_CREATE", {"id": GUILD_2, "owner_id": USER})
        with pytest.raises(BlockError, match="Connect a Discord server"):
            client.portal.call(edit)
        assert [call for call in api.calls if call[0] == "PATCH"] == [("PATCH", f"/guilds/{GUILD}/members/@me", {"nick": "Builds"})]


def test_discord_saved_icon_prevents_startup_yaml_from_replacing_it(discord):
    socket = Socket()
    with discord(settings={"avatar": "swb.png"}, sockets=Sockets(socket)) as (core, client, block, api):
        client.portal.call(core.bot_identities.set, "discord", "", BotIdentity("Release Bot", "bot-" + "a" * 48 + ".png"))
        client.portal.call(finish_ready, socket, block)
        assert not [call for call in api.calls if call[0] == "PATCH"]


def test_discord_uses_native_sender_only_in_opted_in_guild(discord):
    spaces = {"home": {"guild_id": GUILD, "owner_ids": [USER]}, "staging": {"guild_id": GUILD_2, "owner_ids": [USER]}}
    with discord(settings={"spaces": spaces, "agents": {"claude": "*"}, "application_id": APP}) as (core, client, _, api):
        api.channels["41"] = {"id": "41", "type": 0, "guild_id": GUILD_2}
        client.portal.call(core.bot_identities.set, "discord", "home", BotIdentity("Product", "swb.png", post_every_agent=True))
        for space, channel, text in (("home", CHANNEL, "Home"), ("staging", "41", "Staging"), ("home", DM, "DM")):
            assert payload(call(client, STATIC_KEY, "discord_post", {"space": space, "channel": channel, "text": text}))["message"]
        assert [p for p, _, _ in api.posts] == [f"/channels/{CHANNEL}/messages", f"/webhooks/{HOOK}/{MOCK_WEBHOOK}", f"/channels/{DM}/messages"]
        assert [p.get("username") for _, p, _ in api.posts] == [None, "claude", None]
        audit = client.get("/api/audit?action=post", headers=OWNER)
        assert audit.status_code == 200
        assert [(row["source"], row["destination"], row["target"], row["outcome"]) for row in audit.json()["items"]] == [
            ("claude", "discord", f"home/{DM}", "ok"),
            ("claude", "discord", "staging/41", "ok"),
            ("claude", "discord", f"home/{CHANNEL}", "ok"),
        ]


@pytest.mark.parametrize(("status", "error"), [(403, {"code": 50101}), (400, {"code": 50035, "errors": {"avatar": {"_errors": []}}})])
def test_discord_guild_avatar_rejection_falls_back_to_webhook_and_reset_clears_nick(discord, status, error):
    with discord(settings={"application_id": APP}) as (core, client, block, api):
        api.guild_avatar_error = status, error
        icon = core.find_avatar("swb.png").read_bytes()
        file = client.portal.call(core.bot_identities.save_icon, icon)
        update = partial(block.update_bot_identity, "Product", icon, space="home", allow_webhook_fallback=True)
        assert client.portal.call(update) is True
        client.portal.call(core.bot_identities.set, "discord", "home",
                           BotIdentity("Product", file, post_every_agent=True, webhook_avatar=True))
        assert payload(call(client, STATIC_KEY, "discord_post", {"space": "home", "channel": CHANNEL, "text": "Product reply"}))["message"]
        assert api.posts[0] == (f"/webhooks/{HOOK}/{MOCK_WEBHOOK}",
                                {"allowed_mentions": {"parse": []}, "content": "Product reply", "username": "Product",
                                 "avatar_url": f"{PUBLIC}/avatars/{file}"}, {"wait": "true"})
        api.responses.append(httpx.Response(403))
        assert payload(call(client, STATIC_KEY, "discord_post", {"space": "home", "channel": CHANNEL, "text": "Native reply"}))["message"]
        assert api.posts[1] == (f"/channels/{CHANNEL}/messages",
                                {"allowed_mentions": {"parse": []}, "content": "Native reply"}, {})
        audit = client.get("/api/audit?action=post", headers=OWNER)
        assert audit.status_code == 200
        assert [(row["source"], row["target"]) for row in audit.json()["items"]] == [("claude", f"home/{CHANNEL}")] * 2
        assert client.portal.call(partial(block.update_bot_identity, None, None, space="home", reset=True)) is False
        patches = [(path, body) for method, path, body in api.calls if method == "PATCH"]
        avatar = "data:image/png;base64," + base64.b64encode(icon).decode("ascii")
        assert patches == [(f"/guilds/{GUILD}/members/@me", body) for body in (
            {"nick": "Product", "avatar": avatar}, {"nick": "Product"}, {"nick": None, "avatar": None}, {"nick": None}
        )]


def test_discord_guild_webhook_avatar_stays_for_bot_voice_when_switch_is_off(discord):
    with discord(settings={"application_id": APP}) as (core, client, block, api):
        client.portal.call(core.bot_identities.set, "discord", "home", BotIdentity("Product", "swb.png", webhook_avatar=True))
        assert payload(call(client, STATIC_KEY, "discord_post", {"space": "home", "channel": CHANNEL, "text": "Agent"}))["message"]
        client.portal.call(block.post, "home", CHANNEL, "Bot voice")
        client.portal.call(partial(block.post, "home", CHANNEL, "Referenced bot voice", reply_to=ROOT))
        assert [path for path, _, _ in api.posts] == [f"/webhooks/{HOOK}/{MOCK_WEBHOOK}"] * 2 + [f"/channels/{CHANNEL}/messages"]
        assert [body.get("username") for _, body, _ in api.posts] == ["claude", "Product", None]
        assert api.posts[1][1]["avatar_url"] == f"{PUBLIC}/avatars/swb.png"
        assert api.posts[2][1]["message_reference"] == {"message_id": ROOT}


@pytest.mark.parametrize(("settings", "public_url", "opt_in", "failure"), [
    ({}, PUBLIC, True, (403, {"code": 50013})),
    ({}, PUBLIC, True, (400, {"code": 50035, "errors": {"nick": {"_errors": []}}})),
    ({}, PUBLIC, True, (429, {"retry_after": 0})),
    ({}, PUBLIC, False, (403, {"code": 50101})),
    ({"personas": False}, PUBLIC, True, (403, {"code": 50101})),
    ({}, "http://localhost:8000", True, (403, {"code": 50101})),
])
def test_discord_does_not_retry_unrelated_errors_or_when_webhook_fallback_is_disabled(discord, settings, public_url, opt_in, failure):
    with discord(settings=settings, public_url=public_url) as (core, client, block, api):
        api.guild_avatar_error = failure
        icon = core.find_avatar("swb.png").read_bytes()
        with pytest.raises(BlockError, match=f"Discord REST returned HTTP {failure[0]}"):
            client.portal.call(partial(block.update_bot_identity, "Product", icon, space="home", allow_webhook_fallback=opt_in))
        assert len([call for call in api.calls if call[0] == "PATCH"]) == 1


@pytest.mark.parametrize(("file", "patches", "error"), [
    (None, 0, None),
    ("missing-avatar.png", 0, "avatar file not found"),
    ("swb.png", 1, "Discord REST returned HTTP 429"),
])
def test_gateway_avatar_failure_does_not_break_connection_or_retry(discord, caplog, file, patches, error):
    socket = Socket()
    with discord(settings={"avatar": file} if file else {}, sockets=Sockets(socket)) as (_, client, block, api):
        api.avatar_status = 429
        client.portal.call(finish_ready, socket, block)
        status = payload(call(client, STATIC_KEY, "discord_status"))
        assert status["connected"] and status["avatar"] == {"file": file, "applied": False, "error": error}
        assert sum((method, path) == ("PATCH", "/users/@me") for method, path, _ in api.calls) == patches
        if error:
            assert caplog.text.count(error) == 1


def test_gateway_identifies_heartbeats_resumes_and_reports_fatal_intents(discord):
    first, second = Socket(), Socket()
    sockets = Sockets(first, second)
    with discord(sockets=sockets) as (_, client, block, _):
        async def drive():
            async with asyncio.timeout(3):
                identify = await first.outgoing.get()
                assert identify["op"] == 2 and identify["d"]["intents"] == DEFAULT_INTENTS
                assert identify["d"]["properties"] == {"os": sys.platform, "browser": "swb", "device": "swb"}
                first.feed(0, ready(), t="READY", s=42)
                first.feed(1)
                assert await first.outgoing.get() == {"op": 1, "d": 42}
                first.feed(11)
                first.feed(7)
                resume = await second.outgoing.get()
                assert resume["op"] == 6 and resume["d"]["session_id"] == "session_example" and resume["d"]["seq"] == 42
                assert sockets.urls == ["wss://gateway.discord.gg/?v=10&encoding=json", "wss://gateway-us-example.discord.gg/?v=10&encoding=json"]
                second.feed(0, {}, t="RESUMED", s=43)
                while not block.connected():
                    await asyncio.sleep(0)
                assert block.missing() == [] and block.setup()["bot_user_id"] == BOT
                second.disconnect(4014)
                await block._gateway_task
                assert not block.connected() and "Turn on Message Content Intent under Bot" in block.missing()[0]
                assert first.closed and second.closed
        client.portal.call(drive)


def test_gateway_reconnects_on_missed_ack_and_honors_invalid_session(discord, monkeypatch):
    bounds = []

    def uniform(lo, hi):
        bounds.append((lo, hi))
        return 0

    monkeypatch.setattr(gateway, "random", SimpleNamespace(random=lambda: 0, uniform=uniform))
    first, second, third, fourth = Socket(interval=100), Socket(), Socket(), Socket()
    with discord(sockets=Sockets(first, second, third, fourth)) as (_, client, _, _):
        async def drive():
            async with asyncio.timeout(3):
                assert (await first.outgoing.get())["op"] == 2
                assert await first.outgoing.get() == {"op": 1, "d": None}
                first.feed(0, ready(), t="READY", s=42)
                assert (await second.outgoing.get())["op"] == 6
                second.feed(9, True)
                assert (await third.outgoing.get())["op"] == 6
                third.feed(9, False)
                assert (await fourth.outgoing.get())["op"] == 2
                assert bounds.count((1, 5)) == 2
        client.portal.call(drive)


def test_gateway_retries_dispatch_without_resuming_past_pending_events(discord, monkeypatch):
    first, second, third = Socket(), Socket(), Socket()
    monkeypatch.setattr(gateway, "_DISPATCH_RETRY_DELAYS", (0, 0))
    with discord(sockets=Sockets(first, second, third)) as (core, client, block, api):
        async def drive():
            async with asyncio.timeout(3):
                await finish_ready(first, block)
                channel = block._channel
                retrying, release = asyncio.Event(), asyncio.Event()
                attempts = []
                new_channel = "41"
                api.channels[new_channel] = {**api.channels[CHANNEL], "id": new_channel}

                async def get_channel(channel_id):
                    attempts.append(channel_id)
                    if len(attempts) == 1:
                        raise gateway.DiscordHTTPError(503)
                    if len(attempts) == 2:
                        retrying.set()
                        await release.wait()
                    return await channel(channel_id)

                monkeypatch.setattr(block, "_channel", get_channel)
                event = message(channel_id=new_channel)
                later_channel = {"id": "42", "type": 0}
                first.feed(0, event, t="MESSAGE_CREATE", s=3)
                first.feed(0, later_channel, t="CHANNEL_CREATE", s=4)
                await retrying.wait()
                first.feed(1)
                assert await first.outgoing.get() == {"op": 1, "d": 4}
                first.feed(7)
                resume = await second.outgoing.get()
                assert resume["op"] == 6 and resume["d"]["seq"] == 2
                second.feed(0, event, t="MESSAGE_CREATE", s=3)
                second.feed(0, later_channel, t="CHANNEL_CREATE", s=4)
                second.feed(0, [], t="UNSUPPORTED", s=5)
                second.feed(0, {}, t="RESUMED", s=6)
                second.feed(1)
                assert await second.outgoing.get() == {"op": 1, "d": 6}
                assert "42" not in block.channels
                release.set()
                while block._gateway._session.processed_seq != 6:
                    await asyncio.sleep(0)
                assert attempts == [new_channel, new_channel]
                assert "42" in block.channels and len(api.routines) == 1
                assert core.owner_notices() == []
                second.feed(7)
                resume = await third.outgoing.get()
                assert resume["op"] == 6 and resume["d"]["seq"] == 6

        client.portal.call(drive)


def test_gateway_reports_first_exception_and_retries_released_chat_claim(discord, monkeypatch):
    socket = Socket()
    monkeypatch.setattr(gateway, "_DISPATCH_RETRY_DELAYS", (0, 0))
    with discord(sockets=Sockets(socket)) as (core, client, block, api):
        async def drive():
            async with asyncio.timeout(3):
                await finish_ready(socket, block)
                dispatch = block.dispatch
                record = block.record_message
                retrying, release = asyncio.Event(), asyncio.Event()
                recorded = []

                def fail_after_claim(msg):
                    recorded.append(msg.message)
                    if len(recorded) == 1:
                        raise RuntimeError("post-claim failure")
                    record(msg)

                async def hold_retry(event, data):
                    if recorded:
                        retrying.set()
                        await release.wait()
                    return await dispatch(event, data)

                monkeypatch.setattr(block, "record_message", fail_after_claim)
                monkeypatch.setattr(block, "dispatch", hold_retry)
                socket.feed(0, message(), t="MESSAGE_CREATE", s=3)
                await retrying.wait()
                assert block._gateway._session.processed_seq == 2
                assert not core.store.one("SELECT message FROM chat_events WHERE block = ? AND message = ?", (block.name, ROOT))
                assert [notice["key"] for notice in core.owner_notices()] == ["discord:discord:dispatch"]
                release.set()
                while block._gateway._session.processed_seq != 3:
                    await asyncio.sleep(0)
                assert recorded == [ROOT, ROOT] and len(api.routines) == 1
                assert core.store.one("SELECT message FROM chat_events WHERE block = ? AND message = ?", (block.name, ROOT))
                assert core.owner_notices() == []

        client.portal.call(drive)


@pytest.mark.parametrize("notice_storage_failure", [None, "record", "clear"])
def test_gateway_dedupes_metadata_only_dispatch_notices_until_a_success(discord, monkeypatch, caplog, notice_storage_failure):
    first, second = Socket(), Socket()
    monkeypatch.setattr(gateway, "_DISPATCH_RETRY_DELAYS", (0, 0))
    private_text = "private Discord body"
    failure = "private exception detail"
    with discord(sockets=Sockets(first, second)) as (core, client, block, _):
        core.routes.set(destination="agent", agent="owner", project=None, target={"agent": "claude"}, defaults=None,
                        allow_override=True, note="", by="owner")

        async def drive():
            async with asyncio.timeout(3):
                await finish_ready(first, block)
                attempts, watermarks = [], []
                notice, clear = core.owner_notice, core.owner_notice_clear

                async def fail_channel(channel_id):
                    attempts.append(channel_id)
                    raise RuntimeError(failure)

                def record_failure(*args, **kwargs):
                    watermarks.append(block._gateway._session.processed_seq)
                    if notice_storage_failure == "record":
                        raise RuntimeError(failure)
                    return notice(*args, **kwargs)

                def clear_failure(key):
                    if block._gateway._session.processed_seq == 4 and notice_storage_failure == "clear":
                        raise RuntimeError(failure)
                    return clear(key)

                monkeypatch.setattr(block, "_channel", fail_channel)
                monkeypatch.setattr(core, "owner_notice", record_failure)
                monkeypatch.setattr(core, "owner_notice_clear", clear_failure)
                first.feed(0, message(content=private_text), t="MESSAGE_CREATE", s=3)
                first.feed(0, message(id="101", content=private_text), t="MESSAGE_CREATE", s=4)
                while block._gateway._session.processed_seq != 4:
                    await asyncio.sleep(0)
                assert attempts == [CHANNEL] * 6 and watermarks == [2, 3]
                active = core.owner_notices()
                assert [row["key"] for row in active] == ([] if notice_storage_failure == "record" else ["discord:discord:dispatch"])
                first.feed(0, {"id": "42", "type": 0}, t="CHANNEL_CREATE", s=5)
                while block._gateway._session.processed_seq != 5:
                    await asyncio.sleep(0)
                assert "42" in block.channels
                last_seq = 5
                if notice_storage_failure == "clear":
                    assert core.owner_notices() == active
                    first.feed(0, {"id": "43", "type": 0}, t="CHANNEL_CREATE", s=6)
                    while block._gateway._session.processed_seq != 6:
                        await asyncio.sleep(0)
                    assert "43" in block.channels
                    last_seq = 6
                assert core.owner_notices() == []
                first.feed(7)
                resume = await second.outgoing.get()
                assert resume["op"] == 6 and resume["d"]["seq"] == last_seq

        client.portal.call(drive)
        for value in (private_text, failure, MOCK_TOKEN, ready()["session_id"]):
            assert value not in caplog.text
        items = core.store.q("SELECT owner, data FROM inbox WHERE destination = 'mailbox'")
        if notice_storage_failure == "record":
            assert items == []
            assert "dispatch failure notice could not be stored" in caplog.text
            return
        if notice_storage_failure == "clear":
            assert "dispatch failure notice could not be cleared" in caplog.text
        [item] = items
        assert item["owner"] == "claude"
        data = json.loads(item["data"])
        assert data["subject"] == "Discord dispatch failed"
        assert f"Gateway sequence 3. Discord message {ROOT}." in data["text"]
        assert "failed on attempt 1 of 3" in data["text"]
        for value in (private_text, failure, MOCK_TOKEN, ready()["session_id"]):
            assert value not in item["data"]


def test_gateway_replays_queue_overflow_from_the_processed_sequence(discord, monkeypatch):
    first, second = Socket(), Socket()
    monkeypatch.setattr(gateway, "random", SimpleNamespace(random=lambda: 0.5, uniform=lambda *_: 0))
    with discord(sockets=Sockets(first, second)) as (_, client, block, _):
        async def drive():
            async with asyncio.timeout(3):
                await finish_ready(first, block)
                dispatch = block.dispatch
                started, release = asyncio.Event(), asyncio.Event()

                async def hold_message(event, data):
                    if event == "MESSAGE_CREATE":
                        started.set()
                        await release.wait()
                    return await dispatch(event, data)

                monkeypatch.setattr(block, "dispatch", hold_message)
                first.feed(0, message(author={"id": BOT}), t="MESSAGE_CREATE", s=3)
                await started.wait()
                for seq in range(4, 1028):
                    first.feed(0, {}, t="TYPING_START", s=seq)
                last_channel = {"id": "42", "type": 0}
                first.feed(0, last_channel, t="CHANNEL_CREATE", s=1028)
                resume = await second.outgoing.get()
                assert resume["op"] == 6 and resume["d"]["seq"] == 2
                assert "42" not in block.channels
                release.set()
                while block._gateway._session.processed_seq != 1027:
                    await asyncio.sleep(0)
                second.feed(0, last_channel, t="CHANNEL_CREATE", s=1028)
                while "42" not in block.channels:
                    await asyncio.sleep(0)
                assert block._gateway._session.processed_seq == 1028

        client.portal.call(drive)


def test_gateway_does_not_resume_new_session_from_old_dispatch_progress(discord, monkeypatch):
    first, second, third = Socket(), Socket(), Socket()
    monkeypatch.setattr(gateway, "random", SimpleNamespace(random=lambda: 0.5, uniform=lambda *_: 0))
    with discord(sockets=Sockets(first, second, third)) as (_, client, block, _):
        async def drive():
            async with asyncio.timeout(3):
                await finish_ready(first, block)
                dispatch = block.dispatch
                old_started, new_started = asyncio.Event(), asyncio.Event()
                release_old, release_new = asyncio.Event(), asyncio.Event()

                async def hold_dispatch(event, data):
                    if event == "MESSAGE_CREATE":
                        old_started.set()
                        await release_old.wait()
                    if event == "READY":
                        new_started.set()
                        await release_new.wait()
                    return await dispatch(event, data)

                monkeypatch.setattr(block, "dispatch", hold_dispatch)
                first.feed(0, message(author={"id": BOT}), t="MESSAGE_CREATE", s=8)
                await old_started.wait()
                first.feed(9, False)
                assert (await second.outgoing.get())["op"] == 2
                second.feed(0, ready(session_id="new_session"), t="READY", s=1)
                second.feed(7)
                while not second.closed:
                    await asyncio.sleep(0)
                release_old.set()
                await new_started.wait()
                assert block._gateway._session.processed_seq is None
                assert third.outgoing.empty()
                release_new.set()
                resume = await third.outgoing.get()
                assert resume["op"] == 6 and resume["d"]["session_id"] == "new_session" and resume["d"]["seq"] == 1

        client.portal.call(drive)


def test_gateway_skips_optional_intent_and_reconnects_after_claim_rotation(discord):
    first, second = Socket(), Socket()
    sockets = Sockets(first, second)
    with discord(settings={"message_content": False}, sockets=sockets, token=False) as (core, client, block, _):
        def status():
            return payload(call(client, STATIC_KEY, "discord_status"))

        def save(token):
            provision = payload(call(client, STATIC_KEY, "discord_provision"))
            assert status()["setup"]["claim_pending"]
            link = urlsplit(provision["link"]).path
            assert link.rsplit("/", 1)[0] == "/claims/discord"
            page = client.get(link, headers=OWNER)
            assert page.status_code == 200, page.text
            csrf = page.text.split('name="csrf" value="')[1].split('"')[0]
            assert client.post(link, headers=OWNER, data={"csrf": csrf, "token": token}).status_code == 200

        async def identify(socket, value):
            async with asyncio.timeout(3):
                event = await socket.outgoing.get()
                assert event["op"] == 2 and event["d"]["intents"] == DEFAULT_INTENTS & ~(1 << 15)
                assert event["d"]["token"] == value

        before = status()
        assert not before["connected"] and before["setup"]["token_source"] is None
        assert "discord_provision" in before["missing"][0] and "DISCORD_BOT_TOKEN" not in before["missing"][0]
        assert "application_id" in before["missing"][1]
        save(MOCK_TOKEN)
        client.portal.call(identify, first, MOCK_TOKEN)
        assert status()["setup"]["token_source"] == "stored" and not status()["setup"]["claim_pending"]
        assert MOCK_TOKEN not in core.store.one("SELECT sealed FROM block_secrets")["sealed"]
        rotated = MOCK_TOKEN[::-1]
        save(rotated)
        client.portal.call(identify, second, rotated)
        assert first.closed
    assert second.closed


@pytest.mark.parametrize(("settings", "key"), [({"spaces": {"home": {"guild_id": "bad"}}}, "spaces.home.guild_id"),
                                               ({"dm_space": "missing"}, "dm_space"), ({"application_id": -1}, "application_id"),
                                               ({"personas": "true"}, "personas"), ({"avatar": "../swb.png"}, "avatar")])
def test_invalid_discord_config_names_the_path(discord, settings, key):
    with pytest.raises(BlockError, match=rf"blocks\.discord\.{key}"):
        with discord(settings=settings):
            pytest.fail("invalid Discord configuration was accepted")


def test_a_space_without_guild_id_binds_the_owners_server_and_trusts_the_application_owner(discord):
    spaces = {"spaces": {"home": {"project": None}}, "agents": {"claude": ["home"]}}
    with discord(settings=spaces) as (core, client, block, api):
        dispatch = lambda event, data: client.portal.call(block.dispatch, event, data)
        dispatch("READY", ready(guilds=[{"id": GUILD}, {"id": GUILD_2}]))
        client.portal.call(block._load_owner)
        assert block.app_owner_ids == {USER}
        dispatch("GUILD_CREATE", {"id": GUILD, "name": "Home", "owner_id": USER, "channels": [api.channels[CHANNEL]], "threads": []})
        dispatch("GUILD_CREATE", {"id": GUILD_2, "name": "Elsewhere", "owner_id": "999", "channels": [], "threads": []})
        event = dispatch("MESSAGE_CREATE", message())
        assert event["trust"] == "owner" and event["from"]["space"] == "home"
        assert dispatch("MESSAGE_CREATE", message(guild_id=GUILD_2, channel_id="41", id="102")) is None
        status = payload(call(client, STATIC_KEY, "discord_status"))
        assert status["spaces"]["home"]["owners"] == 1
        assert status["discovered"]["application_owner_ids"] == [USER]
        assert [(g["id"], g["name"], g["space"]) for g in status["discovered"]["guilds"]] == [(GUILD, "Home", "home"), (GUILD_2, "Elsewhere", None)]
        assert status["discovered"]["guilds"][0]["channels"] == [{"id": CHANNEL, "name": "builds", "type": 0}]
        assert not any("owner_ids" in m for m in status["missing"])


def test_the_auto_space_binds_nothing_when_two_owned_servers_are_joined(discord):
    with discord(settings={"spaces": {"home": {}}, "agents": {}}) as (_, client, block, _api):
        dispatch = lambda event, data: client.portal.call(block.dispatch, event, data)
        dispatch("READY", ready(guilds=[{"id": GUILD}, {"id": GUILD_2}]))
        client.portal.call(block._load_owner)
        for guild in (GUILD, GUILD_2):
            dispatch("GUILD_CREATE", {"id": guild, "name": guild, "owner_id": USER, "channels": [], "threads": []})
        assert block.space_for(GUILD) is None and block.space_for(GUILD_2) is None
        assert dispatch("MESSAGE_CREATE", message()) is None


def test_configured_owner_ids_win_and_a_team_owner_is_read(discord):
    with discord(settings={"spaces": {"home": {"guild_id": GUILD, "owner_ids": ["555"]}}, "agents": {}}) as (_, client, block, api):
        api.application = {"id": APP, "owner": {"id": "1"}, "team": {"owner_user_id": USER}}
        client.portal.call(block.dispatch, "READY", ready())
        client.portal.call(block._load_owner)
        assert block.app_owner_ids == {USER}
        assert block.owners(block.spaces["home"]) == {"555"}
        assert block.trust_of(block.spaces["home"], USER) == "external"


def test_dms_are_listed_as_candidates_but_never_trusted(discord):
    with discord(settings={"spaces": {"home": {"guild_id": GUILD, "owner_ids": [USER]}}}) as (_, client, block, api):
        api.application = {"id": APP, "owner": {}}
        client.portal.call(block.dispatch, "READY", ready())
        client.portal.call(block._load_owner)
        client.portal.call(block.dispatch, "MESSAGE_CREATE", message(guild_id=None, channel_id=DM, id="103", author={"id": "777", "username": "someone"}))
        discovered = payload(call(client, STATIC_KEY, "discord_status"))["discovered"]
        assert discovered["dm_users"] == [{"id": "777", "name": "someone"}] and discovered["application_owner_ids"] == []
        assert block.trust_of(block.spaces["home"], "777") == "external"


def test_only_one_space_may_leave_out_guild_id(discord):
    with pytest.raises(BlockError, match="only one space"):
        with discord(settings={"spaces": {"a": {}, "b": {}}, "agents": {}}):
            pass


def test_connect_discord_hands_out_the_token_link_then_the_invite(discord):
    with discord(token=False, settings={"spaces": {"home": {}}, "agents": {}}) as (_, client, block, _api):
        out = payload(call(client, STATIC_KEY, "connect", {"what": "discord"}))
        assert out["what"] == "discord" and "/claims/discord/" in out["next"][0]["link"]
    with discord(settings={"spaces": {"home": {}}, "agents": {}}) as (_, client, block, _api):
        client.portal.call(block.dispatch, "READY", ready(guilds=[]))
        client.portal.call(block._load_owner)
        block._gateway.ready = True
        steps = [s["do"] for s in payload(call(client, STATIC_KEY, "connect", {"what": "discord"}))["next"]]
        assert any(s.startswith("Invite the bot to a server you own for space home: https://discord.com/oauth2/authorize?") for s in steps)


def test_guild_ownership_transfer_unbinds_the_auto_space(discord):
    with discord(settings={"spaces": {"home": {}}, "agents": {}}) as (_, client, block, _api):
        dispatch = lambda event, data: client.portal.call(block.dispatch, event, data)
        dispatch("READY", ready(guilds=[{"id": GUILD}]))
        client.portal.call(block._load_owner)
        dispatch("GUILD_CREATE", {"id": GUILD, "name": "Home", "owner_id": USER, "channels": [], "threads": []})
        assert block.space_for(GUILD) == "home"
        dispatch("GUILD_UPDATE", {"id": GUILD, "name": "Home", "owner_id": "999"})
        assert block.space_for(GUILD) is None


def test_an_owner_lookup_for_a_replaced_token_is_discarded(discord, monkeypatch):
    with discord(settings={"spaces": {"home": {}}, "agents": {}}) as (_, client, block, _api):
        tokens = iter(["old", "old", "new"])
        monkeypatch.setattr(block, "token", lambda: next(tokens))
        client.portal.call(block._load_owner)
        assert block.app_owner_ids == frozenset()


def test_connect_discord_keeps_a_rejected_env_token_step(discord):
    socket = Socket()
    with discord(sockets=Sockets(socket), settings={"spaces": {"home": {"guild_id": GUILD, "owner_ids": [USER]}}, "agents": {}}) as (
        core, client, block, _
    ):
        async def reject():
            async with asyncio.timeout(3):
                assert (await socket.outgoing.get())["op"] == 2
                socket.disconnect(4004)
                await block._gateway_task
        client.portal.call(reject)
        steps = [s["do"] for s in payload(call(client, STATIC_KEY, "connect", {"what": "discord"}))["next"]]
        assert any(s.startswith("Discord rejected the bot token.") for s in steps)
        assert "Replace the DISCORD_BOT_TOKEN credential for discord." not in core.status()["next_steps"]


@pytest.mark.parametrize("discovery", [False, True])
def test_discord_gateway_auth_rejection_survives_restart(discord, discovery, caplog):
    socket, api = Socket(), DiscordAPI()
    if discovery:
        api.gateway_status = 401
    step = "Replace the DISCORD_BOT_TOKEN credential for discord."
    with discord(sockets=Sockets(socket), token=False, stored_token=MOCK_TOKEN, access=False, api=api) as (core, client, block, _):
        async def reject():
            async with asyncio.timeout(3):
                if not discovery:
                    assert (await socket.outgoing.get())["op"] == 2
                    socket.disconnect(4004)
                await block._gateway_task
        client.portal.call(reject)
        assert not block.connected()
        assert step in core.status()["next_steps"]
        assert MOCK_TOKEN not in str(core.status())
    with discord(token=False, access=False) as (core, client, block, _):
        assert step in core.status()["next_steps"]
        client.portal.call(block.post, "home", CHANNEL, "accepted")
        assert step not in core.status()["next_steps"]
    assert MOCK_TOKEN not in caplog.text


@pytest.mark.parametrize(("status", "webhook"), [(401, True), (403, False), (404, False), (429, False), (502, False)])
def test_discord_rest_signals_only_bot_auth_rejection(discord, status, webhook):
    step = "Replace the DISCORD_BOT_TOKEN credential for discord."
    with discord(token=False, stored_token=MOCK_TOKEN, access=False) as (core, client, block, api):
        persona = Persona("claude", "Claude") if webhook else None
        api.responses.append(httpx.Response(status, json={"retry_after": 60}))
        with pytest.raises(BlockError, match=f"HTTP {status}"):
            client.portal.call(partial(block.post, "home", CHANNEL, "send failed", persona=persona))
        assert step not in core.status()["next_steps"]
        api.responses.append(httpx.Response(401))
        with pytest.raises(BlockError, match="HTTP 401"):
            client.portal.call(block.post, "home", CHANNEL, "token rejected")
        assert step in core.status()["next_steps"]


def test_discord_ignores_a_rest_rejection_for_a_replaced_token(discord, monkeypatch):
    with discord(token=False, stored_token=MOCK_TOKEN, access=False) as (core, client, block, api):
        def reject_old_token(request):
            if request.method == "POST" and request.url.path.endswith("/messages"):
                core.claims.save_secret(block.token_env, MOCK_TOKEN[::-1])
                return httpx.Response(401)
            return api.handler(request)

        monkeypatch.setattr(block, "_transport", httpx.MockTransport(reject_old_token))
        with pytest.raises(BlockError, match="HTTP 401"):
            client.portal.call(block.post, "home", CHANNEL, "stale request")
        assert "Replace the DISCORD_BOT_TOKEN credential for discord." not in core.status()["next_steps"]
        assert all("rejected" not in step for step in block.missing())


@pytest.mark.parametrize(("content", "mentions", "name"), [
    (f"<@{BOT}> ping", [], "ping"),
    (f"<@!{BOT}>  ask <@{USER}> about <#{CHANNEL}> and <@&9>\nmore", [{"id": USER, "global_name": "Ana"}], "ask @Ana about #builds and"),
    (f"<@{BOT}>", [], "Reply to Owner"),
])
def test_thread_names_drop_raw_mentions_and_the_author_joins_the_thread(discord, content, mentions, name):
    with discord() as (_, client, block, api):
        client.portal.call(block.dispatch, "READY", ready())
        client.portal.call(block.dispatch, "GUILD_CREATE", {"id": GUILD, "channels": [api.channels[CHANNEL]], "threads": []})
        original = {"content": content, "mentions": mentions, "author": {"id": USER, "username": "Owner"}}
        block_request = block.request

        async def request(method, path, **kw):
            if method == "GET" and path == f"/channels/{CHANNEL}/messages/{ROOT}":
                return original
            return await block_request(method, path, **kw)

        block.request = request
        thread = client.portal.call(block._thread, CHANNEL, ROOT, True)
        assert thread == ROOT and api.channels[ROOT]["name"] == name
        assert ("PUT", f"/channels/{ROOT}/thread-members/{USER}", None) in api.calls
