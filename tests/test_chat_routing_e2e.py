import asyncio
from collections import defaultdict

import httpx
import yaml
from aiohttp import web
from aiohttp.test_utils import TestServer
from starlette.testclient import TestClient

from conftest import OWNER, PUBLIC, SECOND_KEY, STATIC_KEY, Clock, access_verifier, base_config, call, payload
from switchboard.app import create_app
from switchboard.chat import Incoming, Persona
from switchboard.chat_routing import CHAT_WAKE_TTL_S
from switchboard.core import Switchboard
from test_discord import APP as DISCORD_APP, DM as DISCORD_DM, USER as DISCORD_OWNER, message as discord_message, ready
from test_project_routines import Anthropic
from test_telegram import BOT_NAME, GROUP, OWNER_ID, STRANGER, TOKEN, until, update
from test_wechat import ACCOUNT, STATUS, message, state, writes

pytest_plugins = ("test_wechat", "test_discord")


class BotAPIServer(httpx.AsyncBaseTransport):
    def __init__(self):
        self.calls = defaultdict(list)
        self.queue = asyncio.Queue()
        app = web.Application()
        app.router.add_post("/bot{token}/{method}", self._handle)
        self.server = TestServer(app)
        self.http = httpx.AsyncHTTPTransport(trust_env=False)
        self.lock = asyncio.Lock()

    async def handle_async_request(self, request):
        async with self.lock:
            await self.server.start_server()
        request.url = httpx.URL(str(self.server.make_url(request.url.path)))
        return await self.http.handle_async_request(request)

    async def aclose(self):
        await self.http.aclose()
        await self.server.close()

    async def _handle(self, request):
        assert request.match_info["token"] == TOKEN
        method = request.match_info["method"]
        args = await request.json()
        self.calls[method].append(args)
        if method == "getMe":
            result = {"id": 123, "username": BOT_NAME, "can_read_all_group_messages": True}
        elif method == "getWebhookInfo":
            result = {"url": ""}
        elif method == "getChat":
            result = {"id": GROUP, "type": "supergroup"}
        elif method == "getUpdates":
            result = await self.queue.get()
            result = [item for item in result if item["update_id"] >= args["offset"]]
        elif method == "sendMessage":
            result = {"message_id": 8000 + len(self.calls[method])}
        else:
            assert method in {"sendChatAction", "setMyCommands", "setMessageReaction"}
            result = True
        return web.json_response({"ok": True, "result": result})

    async def deliver(self, *updates):
        count = await until(lambda: len(self.calls["getUpdates"]))
        self.queue.put_nowait(updates)
        await until(lambda: len(self.calls["getUpdates"]) > count)


def native(text, message_id, **kw):
    return update(message_id, text=text, entities=[{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}], **kw)


def test_telegram_real_poll_and_mcp_replies(tmp_path):
    bot = BotAPIServer()
    path = tmp_path / "switchboard.yaml"
    path.write_text(yaml.safe_dump(base_config(version=2, visibility={"resources": {f"channel:home/{GROUP}": "shared"}}, blocks={"mcp": {}, "telegram": {
        "spaces": {"home": {"owner_ids": [OWNER_ID], "command_senders": [777], "chats": [GROUP]}}, "ack_reaction": None,
    }})))
    core = Switchboard(path, tmp_path / "data", env={"TELEGRAM_BOT_TOKEN": TOKEN, "SWB_KEY_CLAUDE": STATIC_KEY, "SWB_KEY_SECOND": SECOND_KEY},
                       clock=Clock(), access_verifier=access_verifier, block_options={"telegram": {"transport": bot}})
    block = core.blocks["telegram"]
    dm = {"chat": OWNER_ID, "kind": "private"}

    with TestClient(create_app(core), base_url=PUBLIC) as client:
        client.portal.call(until, lambda: bot.calls["getUpdates"])
        [registration] = bot.calls["setMyCommands"]
        assert [row["command"] for row in registration["commands"]] == ["use", "who", "agents"]
        client.portal.call(bot.deliver, native("/use claude", 1, **dm), native("/who", 2, **dm), native("/agents", 3, **dm))
        replies = bot.calls["sendMessage"]
        assert replies[0]["text"].endswith("answers here now.")
        assert replies[1]["text"].endswith("answers here.")
        assert replies[2]["text"].startswith("Agents here are ")

        count = len(replies)
        client.portal.call(bot.deliver, native("/who", 4, user=STRANGER), native("/who", 5, user=777))
        assert len(replies) == count + 1
        [refused] = core.audit.recent(action="command_refused")
        assert refused["source"] == f"telegram:{STRANGER}" and not bot.calls["setMessageReaction"]

        own_command = "/private_agent_cmd  preserve  this\n"
        client.portal.call(bot.deliver, update(6, text=own_command, **dm))
        client.portal.call(until, lambda: bot.calls["sendChatAction"])
        [first] = payload(call(client, STATIC_KEY, "inbox"))["items"]
        assert first["raw_text"] == own_command and first["from"]["trust"] == "owner"
        assert block._typing_tasks
        payload(call(client, STATIC_KEY, "reply", {"conversation": first["handle"], "text": "first answer"}))
        first_post = 8000 + len(replies)
        assert replies[-1]["reply_parameters"]["message_id"] == 6 and replies[-1]["text"].endswith("first answer")
        assert not block._typing_tasks

        client.portal.call(bot.deliver, native("/use second", 7, **dm),
                           update(8, text="ask the prior agent", reply=first_post, **dm),
                           update(9, text="//use for the agent", **dm))
        [follow] = payload(call(client, STATIC_KEY, "inbox"))["items"]
        [second] = payload(call(client, SECOND_KEY, "inbox"))["items"]
        assert follow["handle"] == first["handle"] and follow["route_level"] == "reply"
        assert second["handle"] != first["handle"] and second["raw_text"] == "/use for the agent"
        payload(call(client, SECOND_KEY, "reply", {"conversation": second["handle"], "text": "second answer"}))
        assert replies[-1]["text"].startswith("<b>") and replies[-1]["text"].endswith("second answer")
        payload(call(client, STATIC_KEY, "reply", {"conversation": follow["handle"], "text": "prior answers"}))
        assert replies[-1]["text"].startswith("<b>") and replies[-1]["reply_parameters"]["message_id"] == 8

        client.portal.call(bot.deliver, update(10, text="@claude one off", **dm), update(11, text="regular follow up", **dm))
        [off] = payload(call(client, STATIC_KEY, "inbox"))["items"]
        [regular] = payload(call(client, SECOND_KEY, "inbox"))["items"]
        assert off["route_level"] == "explicit" and off["raw_text"] == "one off"
        assert regular["handle"] == second["handle"] and regular["route_level"] == "chat"

        client.portal.call(bot.deliver, native(f"/use@{BOT_NAME} claude", 12, topic=42),
                           update(13, text="topic message", topic=42), native("/who", 14, topic=42))
        [topic] = payload(call(client, STATIC_KEY, "inbox"))["items"]
        assert topic["route_level"] == "thread" and topic["handle"] != first["handle"]
        assert replies[-1]["text"].endswith("answers in this thread.") and replies[-1]["message_thread_id"] == 42
        assert len(bot.calls["setMyCommands"]) == 1


def test_discord_registers_and_dispatches_native_commands(discord, monkeypatch):
    with discord() as (core, client, block, api):
        request = block.request
        native = []

        async def mock(method, path, **kw):
            if path == f"/applications/{DISCORD_APP}/commands" or path.startswith("/interactions/"):
                native.append((method, path, kw))
                return {}
            return await request(method, path, **kw)

        monkeypatch.setattr(block, "request", mock)
        client.portal.call(block.dispatch, "READY", ready())
        assert [row[2]["json"]["name"] for row in native] == ["use", "who", "agents"]
        option, = native[0][2]["json"]["options"]
        assert option["name"] == "agent" and option["autocomplete"] and option["type"] == 3
        client.portal.call(block.dispatch, "READY", ready())
        assert len(native) == 3

        def interaction(ident, kind, command, user=DISCORD_OWNER, agent=None):
            data = {"name": command}
            if agent is not None:
                data["options"] = [{"name": "agent", "value": agent, "focused": kind == 4}]
            client.portal.call(block.dispatch, "INTERACTION_CREATE", {
                "id": ident, "token": "example", "type": kind, "data": data, "channel_id": DISCORD_DM, "user": {"id": user},
            })

        interaction("101", 4, "use", agent="build")
        choice, = native[-1][2]["json"]["data"]["choices"]
        assert choice["value"] == "build-check" and native[-1][2]["json"]["type"] == 8
        interaction("102", 2, "use", agent="build-check")
        interaction("103", 2, "who")
        interaction("104", 2, "agents", user="123")
        assert len(native) == 7 and all(row[2]["webhook"] for row in native[3:])
        set_answer, who_answer, refused_answer = (row[2]["json"]["data"] for row in native[-3:])
        assert set_answer["flags"] == who_answer["flags"] == refused_answer["flags"] == 64
        assert set_answer["content"].endswith("answers here now.") and who_answer["content"].endswith("answers here.")
        assert refused_answer["content"] == "Ask the owner to run this command here."
        assert core.audit.recent(action="command_refused") and not api.posts

        client.portal.call(block.dispatch, "MESSAGE_CREATE", discord_message(id="105", guild_id=None, channel_id=DISCORD_DM, content="/use claude"))
        assert api.posts[-1][1]["content"] == "Claude answers here now."
        assert not block.caps_for(DISCORD_DM).persona and block.caps_for("40").persona


def _bind_wechat(client, block, claw):
    assert client.post(f"{STATUS}/login", headers=writes(client), json={}).status_code == 200
    claw.deliver(client, claw.qr, claw.confirmed())
    state(client, block, "confirmed")
    client.portal.call(until, lambda: claw.calls["getupdates"])


def _wechat_messages(client, claw, *messages):
    count = len(claw.calls["getupdates"])
    claw.deliver(client, claw.updates, {"msgs": list(messages), "get_updates_buf": f"cursor-{count}"})
    client.portal.call(until, lambda: len(claw.calls["getupdates"]) > count)


def _wechat_text(mid, text):
    return message(mid, item_list=[{"type": 1, "text_item": {"text": text}}])


def test_wechat_direct_agent_wakes_the_configured_routine_on_the_rolling_handle(run):
    anthropic = Anthropic()
    with run(routine=anthropic, default_target="agent:claude") as (core, client, block, claw):
        _bind_wechat(client, block, claw)
        _wechat_messages(client, claw, message(1), message(1))
        [first] = payload(call(client, STATIC_KEY, "inbox"))["items"]
        handle = first["handle"]
        assert core.inbox.handle(handle)["destination"] == "wechat"
        assert first["text"] == "hello 1"
        [(routine, text)] = anthropic.fired
        assert routine == "trig_01GENERAL" and handle in text and "hello 1" in text

        context = Incoming("owner", ACCOUNT, "90", ACCOUNT, "Context only", dm=True)
        note = {"text": "Context only", "trust": "owner", "event_id": "owner:context:90", "from": first["from"], "target": "claude"}
        client.portal.call(block.note_context, block.spaces["owner"], context, note, block.targets_by_slug["claude"])
        assert [item["kind"] for item in core.inbox.read(owner="claude", since=first["cursor"])["items"]] == ["context"]
        assert len(anthropic.fired) == 1

        payload(call(client, STATIC_KEY, "reply", {"conversation": handle, "text": "first answer", "final": False}))
        assert core.store.one("SELECT open FROM chat_wakes WHERE handle=?", (handle,))["open"]
        payload(call(client, STATIC_KEY, "reply", {"conversation": handle, "text": "final answer"}))
        [partial, final] = claw.calls["sendmessage"]
        assert partial[1]["msg"]["context_token"] == final[1]["msg"]["context_token"] == "fake-context-1"
        assert not core.store.one("SELECT open FROM chat_wakes WHERE handle=?", (handle,))["open"]
        client.portal.call(core.wake_chat_item, block.principal, handle, first["cursor"])
        assert len(anthropic.fired) == 1

        _wechat_messages(client, claw, message(3))
        assert len(anthropic.fired) == 2 and "hello 3" in anthropic.fired[-1][1] and handle in anthropic.fired[-1][1]


def test_wechat_final_reply_wakes_the_deferred_message(run):
    anthropic = Anthropic()
    with run(routine=anthropic, default_target="agent:claude") as (core, client, block, claw):
        _bind_wechat(client, block, claw)
        _wechat_messages(client, claw, message(1), message(2))
        first, second = payload(call(client, STATIC_KEY, "inbox"))["items"]
        handle = first["handle"]
        assert second["handle"] == handle and second["text"] == "hello 2"
        assert len(anthropic.fired) == 1
        payload(call(client, STATIC_KEY, "reply", {"conversation": handle, "text": "first answer"}))
        assert len(anthropic.fired) == 2 and "hello 2" in anthropic.fired[-1][1] and handle in anthropic.fired[-1][1]
        assert dict(core.store.one("SELECT open, cursor FROM chat_wakes WHERE handle=?", (handle,))) == {"open": 1, "cursor": second["cursor"]}


def test_wechat_wakes_again_after_an_unanswered_claim_expires(run, monkeypatch):
    anthropic = Anthropic()
    with run(routine=anthropic, default_target="agent:claude") as (core, client, block, claw):
        clock = Clock(core.clock())
        monkeypatch.setattr(core.store, "clock", clock)
        monkeypatch.setattr(core, "clock", clock)
        _bind_wechat(client, block, claw)
        _wechat_messages(client, claw, message(1))
        [first] = payload(call(client, STATIC_KEY, "inbox"))["items"]
        clock.t += CHAT_WAKE_TTL_S - 1
        _wechat_messages(client, claw, message(2))
        assert len(anthropic.fired) == 1

        clock.t += 2
        _wechat_messages(client, claw, message(3))
        assert len(anthropic.fired) == 2 and "hello 3" in anthropic.fired[-1][1] and first["handle"] in anthropic.fired[-1][1]


def test_wechat_audits_published_delegate_as_queued_when_routine_did_not_fire(run, monkeypatch):
    anthropic = Anthropic()
    monkeypatch.setattr(anthropic, "handler", lambda _: httpx.Response(503))
    with run(routine=anthropic, default_target="claude-routine:routine:claude") as (core, client, block, claw):
        _bind_wechat(client, block, claw)
        _wechat_messages(client, claw, message(1))
        [queued] = core.audit.recent(action="routed", outcome="queued")
        [item] = [item for item in payload(call(client, STATIC_KEY, "inbox"))["items"] if item["kind"] == "message"]
        assert item["handle"] == queued["ref"] and item["kind"] == "message"
        assert core.store.one("SELECT handle FROM chat_relays")["handle"] == item["handle"]
        assert not core.store.one("SELECT 1 FROM chat_pending")


def test_wechat_project_route_and_main_command_use_the_space_row(run):
    with run(project="beacon", agents={}) as (core, client, block, claw):
        core.projects.create(slug="beacon", name="Beacon")
        core.routes.set(destination="agent", agent=None, project="beacon", target={"agent": "claude"},
                        defaults=None, allow_override=False, note="", by="owner")
        _bind_wechat(client, block, claw)
        _wechat_messages(client, claw, message(1), message(2), _wechat_text(3, "/use second"), _wechat_text(4, "/who"))
        wake, next_wake = payload(call(client, STATIC_KEY, "inbox"))["items"]
        assert wake["project"] == next_wake["project"] == "beacon" and wake["raw_text"] == "hello 1"
        assert wake["handle"] == next_wake["handle"]
        payload(call(client, STATIC_KEY, "reply", {"conversation": wake["handle"], "text": "project answer"}))
        payload(call(client, STATIC_KEY, "reply", {"conversation": wake["handle"], "text": "next project answer"}))
        client.portal.call(until, lambda: len(claw.calls["sendmessage"]) >= 4)
        sent = {post[1]["msg"]["context_token"]: post[1]["msg"]["item_list"][0]["text_item"]["text"]
                for post in claw.calls["sendmessage"]}
        assert sent["fake-context-1"] == "Claude\nproject answer" and sent["fake-context-2"] == "next project answer"
        [entry] = client.get("/api/chat-routing", headers=OWNER).json()["blocks"]
        [space] = entry["spaces"]
        assert entry["caps"]["direct_only"] and space["space"] == "owner" and space["main"]["level"] == "space"
        assert space["main"]["target"] == "second" and space["chats"][0]["main"] == space["main"]
        assert block.routing.main(block.name, "owner", ACCOUNT) is None
        assert block.routing.main(block.name, "owner", "") == "agent:second"


def test_wechat_no_route_notices_once_per_hour(run):
    with run(agents={}) as (core, client, block, claw):
        _bind_wechat(client, block, claw)
        core.store.x("DELETE FROM routes")
        _wechat_messages(client, claw, message(1), message(2))
        assert core.modes.chat_drop_status(block.name)["dropped"] == 2
        assert len(core.audit.recent(action="chat_event", outcome="dropped")) == 1
        [post] = claw.calls["sendmessage"]
        assert post[1]["msg"]["item_list"][0]["text_item"]["text"] == "Send /use and an agent name to choose who answers here."
        assert not core.store.one("SELECT 1 FROM chat_conversations")


def test_block_delivery_retries_without_resending_a_returned_handle(run, monkeypatch):
    with run() as (core, client, block, claw):
        _bind_wechat(client, block, claw)
        fake_target = {"kind": "routine", "block": "routine", "id": "beta", "address": "routine:routine:beta", "name": "Beta"}
        block.targets_by_slug["beta"] = fake_target
        block.routing.set_main(block.name, "owner", "", "beta", "owner")
        calls = []
        dispatches = []

        async def send(principal, *, handle, **kw):
            calls.append(handle)
            dispatches.append(kw)
            if len(calls) <= 2:
                raise RuntimeError("offline")
            core.inbox.open_handle(owner=principal.source, destination="routine", ref="beta", project=None, title=None, meta={}, handle=handle)
            return {"handle": handle}

        monkeypatch.setattr(core, "send", send)
        _wechat_messages(client, claw, message(1), message(2))
        assert len(calls) == 2 and len(claw.calls["sendmessage"]) == 1
        assert len(core.audit.recent(action="delivery_queued")) == 2
        assert core.store.one("SELECT COUNT(*) AS n FROM chat_pending")["n"] == 2
        monkeypatch.setattr(block, "persona_for", lambda _: Persona("beta", "Renamed agent"))
        core.store.x("UPDATE chat_pending SET retry_at=0")
        client.portal.call(block._retry_pending)
        client.portal.call(block._retry_pending)
        assert len(calls) == 4 and not core.store.one("SELECT 1 FROM chat_pending")
        assert calls[2:] == calls[:2] and calls[0] != calls[1]
        assert dispatches[2:] == dispatches[:2]
        assert len(core.audit.recent(action="delivery_queued")) == 2
        assert block.routing.conversation(block.name, "owner", ACCOUNT, "", fake_target["address"]) == calls[-1]


def test_mailbox_offline_notice_resets_after_poll(run, monkeypatch):
    with run() as (core, client, block, claw):
        _bind_wechat(client, block, claw)
        clock = Clock(core.clock() + 301)
        monkeypatch.setattr(core.store, "clock", clock)
        monkeypatch.setattr(core, "clock", clock)
        _wechat_messages(client, claw, message(1), message(2))
        assert len(claw.calls["sendmessage"]) == 1
        assert core.store.one("SELECT COUNT(*) AS n FROM inbox WHERE kind='wechat_event'")["n"] == 2
        payload(call(client, STATIC_KEY, "inbox"))
        _wechat_messages(client, claw, message(3))
        assert len(claw.calls["sendmessage"]) == 1
        clock.t += 301
        _wechat_messages(client, claw, message(4))
        assert len(claw.calls["sendmessage"]) == 2


def test_wechat_expired_reply_context_does_not_block_a_later_reply(run):
    with run() as (_, client, block, claw):
        _bind_wechat(client, block, claw)
        _wechat_messages(client, claw, message(1))
        [first] = payload(call(client, STATIC_KEY, "inbox"))["items"]
        client.portal.call(block._contexts.clear)
        _wechat_messages(client, claw, message(2))
        [second] = payload(call(client, STATIC_KEY, "inbox"))["items"]
        assert first["handle"] == second["handle"]
        payload(call(client, STATIC_KEY, "reply", {"conversation": second["handle"], "text": "I can answer this one"}))
        [post] = claw.calls["sendmessage"]
        assert post[1]["msg"]["context_token"] == "fake-context-2"
