import json
from dataclasses import replace

import pytest
import yaml
from starlette.testclient import TestClient

from conftest import CAPTAIN, CAPTAIN2, PUBLIC, SECOND_KEY, STATIC_KEY, Clock, access_verifier, base_config
from switchboard.app import create_app
from switchboard.blocks import BlockError
from switchboard.chat import Incoming
from switchboard.core import Switchboard
from switchboard.modes import ChatDrop, Mode
from test_chat_routing_e2e import BotAPIServer, native
from test_telegram import BOT, BOT_NAME, GROUP, OWNER_ID, STRANGER, TOKEN


@pytest.fixture
def review_chat(tmp_path, monkeypatch):
    bot = BotAPIServer()
    path = tmp_path / "switchboard.yaml"
    path.write_text(yaml.safe_dump(base_config(version=2, blocks={"mcp": {}, "capy": {}, "telegram": {
        "spaces": {"home": {"owner_ids": [OWNER_ID], "command_senders": [777], "chats": [GROUP]}},
        "ack_reaction": None,
    }}, visibility={"resources": {f"channel:home/{GROUP}": "shared", "target:claude": "shared"}})))
    core = Switchboard(path, tmp_path / "data", env={"TELEGRAM_BOT_TOKEN": TOKEN, "SWB_KEY_CLAUDE": STATIC_KEY, "SWB_KEY_SECOND": SECOND_KEY},
                       clock=Clock(), access_verifier=access_verifier, block_options={"telegram": {"connect": False, "transport": bot}})
    with TestClient(create_app(core), base_url=PUBLIC) as client:
        core.store.x("DELETE FROM routes")
        block = core.blocks["telegram"]
        client.portal.call(block.refresh)
        monkeypatch.setattr(block, "refresh_s", 3600)
        yield core, client, block, bot


def input_msg(message, text, *, sender="777", mention=True, **kw):
    return Incoming("home", str(GROUP), str(message), str(sender), text, mention=mention, **kw)


@pytest.mark.parametrize(("mode", "drop"), [("off", ChatDrop.OFF), ("work", ChatDrop.OWNER_REQUIRED)])
def test_telegram_command_role_can_use_a_command_without_gaining_work(review_chat, mode, drop):
    core, client, block, bot = review_chat
    core.modes.cfg = replace(core.modes.cfg, default=Mode(mode, target="claude"))
    client.portal.call(block.ingest, input_msg(1, "/use claude"))
    assert block.routing.main(block.name, "home", str(GROUP)) == "agent:claude"
    assert len(bot.calls["sendMessage"]) == 1
    client.portal.call(block.ingest, input_msg(2, "plain question"))
    client.portal.call(block.ingest, input_msg(3, "@claude another question"))
    assert core.modes.chat_drop_status(block.name)["drop_reasons"] == {drop: 2}
    assert not core.inbox.read(owner="claude")["items"] and len(bot.calls["sendMessage"]) == 1


def test_telegram_private_agent_targets_are_hidden_from_command_senders(review_chat):
    core, client, block, bot = review_chat
    core.modes.cfg = replace(core.modes.cfg, default=Mode("assist", target="claude"))
    client.portal.call(block.ingest, input_msg(1, "/agents"))
    assert bot.calls["sendMessage"][-1]["text"].startswith("Agents here are Claude.")
    assert "second" not in bot.calls["sendMessage"][-1]["text"]
    client.portal.call(block.ingest, input_msg(2, "/use second"))
    assert bot.calls["sendMessage"][-1]["text"] == "Send /agents to see who can answer."
    assert not block.routing.main(block.name, "home", str(GROUP))
    client.portal.call(block.ingest, input_msg(3, "@second Read my message"))
    assert not core.inbox.read(owner="second")["items"]
    assert not core.store.one("SELECT 1 FROM chat_relays")
    assert not core.audit.recent(action="context_noted")
    assert core.modes.chat_drop_status(block.name)["drop_reasons"] == {ChatDrop.TARGET_RESTRICTED: 1}
    client.portal.call(block.ingest, input_msg(4, "@claude Read the shared message"))
    [wake] = core.inbox.read(owner="claude")["items"]
    handle = core.inbox.handle(wake["handle"])
    assert handle["meta"]["channel_mode"]["mode"] == "assist"
    assert wake["from"]["trust"] == "external" and "Read the shared message" in wake["text"] and "raw_text" not in wake


def test_telegram_one_off_prefers_visible_candidate_over_private_exact_alias(review_chat):
    core, client, block, _ = review_chat
    core.modes.cfg = replace(core.modes.cfg, default=Mode("assist", target="second"))
    block.targets_by_slug["second-helper"] = block.targets_by_slug["claude"]
    client.portal.call(block.ingest, input_msg(1, "@second Use the visible target"))
    [item] = core.inbox.read(owner="claude")["items"]
    assert "Use the visible target" in item["text"] and "@second" not in item["text"]
    assert not core.inbox.read(owner="second")["items"]


def test_telegram_restricted_channel_is_silent_for_an_allowed_command_sender(review_chat):
    core, client, block, bot = review_chat
    core.visibility.set(f"channel:home/{GROUP}", "private", "test", core.clock())
    responses = []

    async def respond(text):
        responses.append(text)

    client.portal.call(lambda: block.ingest(input_msg(1, "/agents"), respond=respond))
    assert not responses and not bot.calls["sendMessage"] and not core.audit.recent(action="command_refused")
    assert core.modes.chat_drop_status(block.name)["drop_reasons"] == {ChatDrop.CHANNEL_RESTRICTED: 1}


def test_telegram_requires_an_address_and_only_refuses_a_resolved_one_off(review_chat):
    core, client, block, bot = review_chat
    principal = core.auth.verify_bearer(STATIC_KEY)
    client.portal.call(lambda: core.modes.set(principal, block.name, "home", "assist", str(GROUP), target="claude"))
    block.targets_by_slug["build"] = block.targets_by_slug["claude"]
    block.targets_by_slug["bundle"] = block.targets_by_slug["second"]
    client.portal.call(block.ingest, input_msg(1, "/use second", sender=OWNER_ID, mention=False))
    client.portal.call(block.ingest, input_msg(2, "/who", sender=STRANGER, mention=False))
    client.portal.call(block.ingest, input_msg(3, "@bu ambiguous", sender=STRANGER))
    client.portal.call(block.ingest, input_msg(4, "@unknown plain", sender=STRANGER))
    client.portal.call(block.ingest, input_msg(5, "@claude resolved", sender=STRANGER))
    [refused] = core.audit.recent(action="command_refused")
    assert refused["ref"].endswith(":5")
    assert not block.routing.main(block.name, "home", str(GROUP)) and not bot.calls["sendMessage"]
    items = core.inbox.read(owner="claude")["items"]
    assert [substring for substring in ("/who", "@bu ambiguous", "@unknown plain") if any(substring in item["text"] for item in items)] == [
        "/who", "@bu ambiguous", "@unknown plain",
    ]


@pytest.mark.parametrize("forwarded", [{"forward_date": 1}, {"forward_origin": {"type": "hidden_user"}}])
def test_telegram_forwarded_control_stays_text_without_raw_passthrough(review_chat, forwarded):
    core, client, block, bot = review_chat
    block.routing.set_main(block.name, "home", str(OWNER_ID), "agent:claude", "owner")
    raw = native("/use second", 1, chat=OWNER_ID, kind="private", **forwarded)["message"]
    client.portal.call(block._receive, raw, BOT, BOT_NAME)
    assert block.routing.main(block.name, "home", str(OWNER_ID)) == "agent:claude"
    [wake] = core.inbox.read(owner="claude")["items"]
    assert wake["text"] == "/use second" and wake.get("raw_text") is None
    assert not bot.calls["sendMessage"] and not core.audit.recent(action="chat_main_set")


@pytest.mark.parametrize("change", ["trust", "visibility", "project", "instance"])
def test_telegram_revalidates_queued_retries(review_chat, monkeypatch, change):
    core, client, block, _ = review_chat
    project = "review" if change == "project" else None
    if project:
        core.projects.create(slug=project, name="Review")
        block.spaces["home"] = replace(block.spaces["home"], project=project)
    core.routes.set(destination="capy", agent=None, project=project, target={"captain": CAPTAIN},
                    defaults=None, allow_override=False, note="", by="owner")
    calls = []

    async def offline(*args, **kwargs):
        calls.append(kwargs["handle"])
        raise RuntimeError("offline")

    monkeypatch.setattr(core, "send", offline)
    client.portal.call(block.ingest, input_msg(1, "Try this", sender=OWNER_ID))
    assert len(calls) == 1 and core.store.one("SELECT 1 FROM chat_pending")
    assert not block._typing_tasks
    if change == "trust":
        block.spaces["home"] = replace(block.spaces["home"], owner_ids=frozenset(), command_senders=frozenset({str(OWNER_ID)}))
    elif change == "visibility":
        monkeypatch.setattr(block, "_visible_target", lambda who, selector: False)
    else:
        core.routes.set(destination="capy", agent=None, project=project,
                        target={"captain": CAPTAIN if project else CAPTAIN2}, defaults={"delivery": "queue"},
                        allow_override=False, note="", by="owner")
    core.store.x("UPDATE chat_pending SET retry_at=0")
    client.portal.call(block._retry_pending)
    assert len(calls) == 1 and not core.store.one("SELECT 1 FROM chat_pending")
    assert core.modes.chat_drop_status(block.name)["drop_reasons"][ChatDrop.ROUTE_CHANGED] == 1


def test_telegram_typing_skips_offline_mailboxes(review_chat, monkeypatch):
    core, client, block, bot = review_chat
    block.routing.set_main(block.name, "home", str(GROUP), "agent:claude", "owner")
    monkeypatch.setattr(core, "mailbox_offline", lambda _: True)
    client.portal.call(block.ingest, input_msg(1, "While you're away", sender=OWNER_ID))
    assert not block._typing_tasks and not bot.calls["sendChatAction"]
    assert bot.calls["sendMessage"][0]["text"].startswith("Claude is away.")


def test_telegram_does_not_retry_an_already_published_mailbox(review_chat, monkeypatch):
    core, client, block, _ = review_chat
    core.routes.set(destination="capy", agent=None, project=None, target={"captain": CAPTAIN},
                    defaults=None, allow_override=False, note="", by="owner")
    calls = []

    async def offline(*args, **kwargs):
        calls.append(kwargs["handle"])
        raise RuntimeError("offline")

    monkeypatch.setattr(core, "send", offline)
    client.portal.call(block.ingest, input_msg(1, "Keep a single delivery", sender=OWNER_ID))
    queued = json.loads(core.store.one("SELECT payload FROM chat_pending")["payload"])
    handle = queued["reserved"]
    task = queued["dispatch"]
    client.portal.call(lambda: core.agent_send(block.principal, to="claude", text=task["task"], handle=handle,
                                               title=task["title"], handle_meta=task["handle_meta"]))
    core.store.x("UPDATE chat_pending SET retry_at=0")
    client.portal.call(block._retry_pending)
    assert calls == [handle] and not core.store.one("SELECT 1 FROM chat_pending")
    assert core.store.one("SELECT handle FROM chat_relays")["handle"] == handle
    assert len(core.inbox.read(owner="claude")["items"]) == 1


def test_telegram_typing_is_scoped_and_stops_after_terminal_or_undeliverable_replies(review_chat):
    core, client, block, _ = review_chat
    a, b = input_msg(1, "a", thread="11"), input_msg(2, "b", thread="12")
    client.portal.call(block._start_typing, a, "h_first")
    client.portal.call(block._start_typing, b, "h_second")
    assert set(block._typing_tasks) == {("home", str(GROUP), "11"), ("home", str(GROUP), "12")}
    client.portal.call(block.relay, {"kind": "status", "status": "working", "handle": "h_first"})
    assert len(block._typing_tasks) == 2
    client.portal.call(block.relay, {"kind": "error", "handle": "h_first"})
    assert set(block._typing_tasks) == {("home", str(GROUP), "12")}
    client.portal.call(block.relay, {"kind": "message", "handle": "h_second", "text": "Unknown relay", "final": False})
    assert not block._typing_tasks
    client.portal.call(block._start_typing, b, "h_third")
    core.store.x("INSERT INTO chat_relays VALUES (?,?,?,?,?,?,?,?,?)",
                 ("h_third", block.name, "home", str(GROUP), "2", "2", "claude", "owner", core.clock()))
    client.portal.call(block.relay, {"kind": "final", "handle": "h_third", "text": ""})
    assert not block._typing_tasks
    client.portal.call(block._start_typing, b, "h_fourth")
    client.portal.call(block.relay, {"kind": "status", "status": "cancelled", "handle": "h_fourth"})
    assert not block._typing_tasks


def test_telegram_pending_reply_survives_unsent_finals(review_chat, monkeypatch):
    core, client, block, bot = review_chat
    handle = "h_pending"
    core.store.x("INSERT INTO chat_relays VALUES (?,?,?,?,?,?,?,?,?)",
                 (handle, block.name, "home", str(GROUP), "10", "11", "claude", "owner", core.clock()))
    block._track_mailbox_reply(handle, "30", "31", {"target": "claude", "trust": "owner"})

    def reply(text):
        client.portal.call(block.relay, {"kind": "final", "handle": handle, "text": text})
        return core.store.one("SELECT message FROM chat_mailbox_replies WHERE handle=?", (handle,))

    assert reply("")["message"] == "31"
    with monkeypatch.context() as m:
        m.setattr(block, "_count_turn", lambda _: False)
        assert reply("Over the cap")["message"] == "31"
    with monkeypatch.context() as m:
        async def no_place(*args):
            return None

        m.setattr(block, "reply_place", no_place)
        assert reply("No destination")["message"] == "31"
    with monkeypatch.context() as m:
        async def fail(*args, **kw):
            raise BlockError("fake post failure")

        m.setattr(block, "_send_answer", fail)
        assert reply("Could not send")["message"] == "31"
    assert not bot.calls["sendMessage"]
    assert reply("Sent successfully") is None
    [post] = bot.calls["sendMessage"]
    assert str(post["chat_id"]) == str(GROUP) and post["reply_parameters"]["message_id"] == 31
    assert post["text"].endswith("Sent successfully")
