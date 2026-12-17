import asyncio
import json
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest
import yaml
from starlette.testclient import TestClient

from conftest import CAPTAIN, CAPTAIN2, PUBLIC, SECOND_KEY, STATIC_KEY, Clock, access_verifier, base_config
from switchboard.app import create_app
from switchboard.auth import Principal
from switchboard.blocks import BlockError
from switchboard.chat import Incoming
from switchboard.chat_routing import CHANNEL_NOTICE_COOLDOWN_S, WAKE_RETRY_TTL_S, problem_key, prune_channel_notices, relay_batch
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


def notice_data(core, handle):
    return core.store.one("SELECT data FROM inbox WHERE handle=? UNION ALL SELECT data FROM owner_delivery_pending WHERE handle=?",
                          (handle, handle))["data"]


def test_chat_provider_retry_releases_the_failed_intake_claim(review_chat, monkeypatch):
    core, client, block, _ = review_chat
    block.routing.set_main(block.name, "home", str(GROUP), "agent:claude", str(OWNER_ID))
    record = block.record_message
    msg = input_msg(20, "Recover this message", sender=OWNER_ID)

    def fail_once(event):
        monkeypatch.setattr(block, "record_message", record)
        raise RuntimeError("temporary store failure")

    monkeypatch.setattr(block, "record_message", fail_once)
    with pytest.raises(RuntimeError, match="temporary store failure"):
        client.portal.call(block.ingest, msg)
    assert not core.store.one("SELECT 1 FROM chat_events WHERE message='20'")
    assert client.portal.call(block.ingest, msg)["target"] == "agent:claude"
    assert client.portal.call(block.ingest, msg) is None
    [item] = core.inbox.read(owner="claude", advance=False)["items"]
    assert item["event_id"] == f"home:{GROUP}:20"


def test_chat_target_notice_is_private_deduped_and_clears_on_routing(review_chat, monkeypatch):
    core, client, block, bot = review_chat
    send = AsyncMock(return_value=False)
    monkeypatch.setattr(block, "_tell_owner", send)
    for mid in (21, 22):
        client.portal.call(block.ingest, input_msg(mid, "private owner request", sender=OWNER_ID))
    client.portal.call(block.ingest, input_msg(23, "stranger request", sender=STRANGER))
    send.assert_awaited_once()
    [notice] = core.owner_notices()
    assert notice["key"] == problem_key("telegram", "home", "work_target")
    data = notice_data(core, notice["handle"])
    assert "Send /use" in data and "private owner request" not in data and not bot.calls["sendMessage"]

    block.routing.set_main(block.name, "home", str(GROUP), "agent:claude", str(OWNER_ID))
    client.portal.call(block.ingest, input_msg(24, "route this", sender=OWNER_ID))
    assert not core.owner_notices()


def test_chat_no_target_hints_are_limited_to_their_chat(review_chat, monkeypatch):
    _, client, block, _ = review_chat
    send = AsyncMock(return_value=True)
    monkeypatch.setattr(block, "_tell_owner", send)
    other = str(GROUP - 1)

    def receive(mid, channel):
        client.portal.call(block.ingest, replace(input_msg(mid, "Please route", sender=OWNER_ID), channel=channel))

    receive(25, str(GROUP))
    receive(26, other)
    receive(27, other)
    block.routing.set_main(block.name, "home", str(GROUP), "agent:claude", str(OWNER_ID))
    receive(28, str(GROUP))
    receive(29, other)
    assert [call.args[0].channel for call in send.await_args_list] == [str(GROUP), other]


def test_chat_captain_choice_falls_back_when_owner_dm_fails(review_chat, monkeypatch):
    core, client, block, _ = review_chat
    monkeypatch.delitem(block.targets_by_slug, "captain", raising=False)
    monkeypatch.setattr(block, "open_dm", AsyncMock(return_value=None))
    for mid in (31, 32):
        client.portal.call(block.ingest, input_msg(mid, "captain private request", sender=OWNER_ID))
    [notice] = core.owner_notices()
    assert notice["key"] == problem_key("telegram", "home", "captain")
    data = notice_data(core, notice["handle"])
    assert "Choose a Captain" in data and "private request" not in data


def test_chat_bare_captain_uses_the_global_capy_default(review_chat, monkeypatch):
    core, client, block, _ = review_chat
    monkeypatch.setattr(core.blocks["capy"], "targets", AsyncMock(return_value=[
        {"kind": "captain", "id": CAPTAIN, "name": "Beacon", "slugs": ["beacon"]},
        {"kind": "captain", "id": CAPTAIN2, "name": "Orbit", "slugs": ["orbit"]},
    ]))
    core.routes.set(destination="capy", agent=None, project=None, target={"captain": CAPTAIN2},
                    defaults=None, allow_override=True, note="", by="owner")
    client.portal.call(block.refresh)
    send = AsyncMock(return_value={"handle": "h_test"})
    monkeypatch.setattr(core, "send", send)
    event = client.portal.call(block.ingest, input_msg(31, "captain Check the build", sender=OWNER_ID))
    assert (event["target"], event["raw_text"]) == ("captain", "Check the build")
    assert send.await_args.kwargs["to"] == f"capy:captain:{CAPTAIN2}"


def test_chat_turn_cap_falls_back_when_owner_dm_fails(review_chat, monkeypatch):
    core, client, block, _ = review_chat
    monkeypatch.setattr(core, "cfg", replace(core.cfg, turn_cap=2))
    dm = AsyncMock(return_value=False)
    monkeypatch.setattr(block, "dm_owner", dm)
    key = block._thread_key("home", str(GROUP), "40")

    async def exercise():
        assert block._count_turn(key)
        assert not block._count_turn(key)
        assert not block._count_turn(key)
        await asyncio.sleep(0)

    client.portal.call(exercise)
    dm.assert_awaited_once()
    [notice] = core.owner_notices()
    assert notice["key"] == problem_key("telegram", "home", "turn_cap")
    prune_channel_notices(core)
    assert core.owner_notices()
    assert core.resume_conversation(Principal("owner", "session", "owner_session"), key)
    prune_channel_notices(core)
    assert not core.owner_notices()


def test_chat_repeated_reply_failure_respects_notice_cooldown(review_chat):
    core, client, block, _ = review_chat
    key = problem_key(block.name, "home", "reply_withheld")

    def fail():
        block._relay_problem("home", "h_once", "context expired")

    client.portal.call(fail)
    [first] = core.owner_notices()
    assert first["key"] == key
    core.clock.t += CHANNEL_NOTICE_COOLDOWN_S - 1
    client.portal.call(block._clear_relay_problems, "home")
    client.portal.call(fail)
    assert not core.owner_notices()
    assert core.store.one("SELECT handle FROM owner_notices WHERE key=?", (key,))["handle"] == first["handle"]
    core.clock.t += 1
    client.portal.call(fail)
    [second] = core.owner_notices()
    assert second["handle"] != first["handle"]


def test_chat_wake_notice_drops_from_status_at_retry_expiry(review_chat, monkeypatch):
    core, client, block, _ = review_chat
    monkeypatch.setattr(core, "wake_chat_item", AsyncMock(return_value={"fired": False}))

    async def fail():
        await block.routing.wake(core, block.principal, block.name, "home", "h_failed", 1)

    client.portal.call(fail)
    [notice] = core.owner_notices()
    assert notice["key"] == problem_key(block.name, "home", "wake")
    core.clock.t += WAKE_RETRY_TTL_S - 1
    prune_channel_notices(core)
    assert notice["subject"] in core.status()["problems"]
    assert block.routing.wake_retries(block.name)
    core.clock.t += 1
    prune_channel_notices(core)
    assert notice["subject"] not in core.status()["problems"]
    assert not block.routing.wake_retries(block.name)


@pytest.mark.parametrize(("failure", "disposition"), [(BlockError, "failed"), (RuntimeError, "error")])
def test_chat_relay_ack_follows_confirmed_post_or_terminal_disposition(review_chat, monkeypatch, failure, disposition):
    core, client, block, _ = review_chat
    reader = "test-relay"

    async def exercise():
        handle = core.inbox.open_handle(owner=reader, destination="telegram", ref="41", project=None, title=None, meta={})
        cursors = [await core.inbox.add(handle, "final", {"text": text}) for text in ("first", "failed reply", "last")]
        core.store.x("INSERT INTO chat_relays VALUES (?,?,?,?,?,?,?,?,?)",
                     (handle, block.name, "home", str(GROUP), "41", "41", "claude", "owner", core.clock()))
        posted, receipts = [], []
        ack = core.inbox.ack

        async def post(space, channel, text, **kw):
            if text == "failed reply":
                raise failure("sensitive transport details")
            posted.append(text)

        def verify_receipt(reader, cursor):
            row = core.store.one("SELECT disposition FROM chat_relay_receipts WHERE reader=? AND cursor=?", (reader, cursor))
            receipts.append(row["disposition"])
            return ack(reader, cursor)

        monkeypatch.setattr(block, "_send_answer", post)
        monkeypatch.setattr(core.inbox, "ack", verify_receipt)
        await relay_batch(core, reader, reader, block.relay, on_error=block._relay_failed)
        assert posted == ["first", "last"]
        assert receipts == ["sent", disposition, "sent"]
        assert core.inbox.read(owner=reader, reader=reader, advance=False)["cursor"] == cursors[-1]
        [notice] = core.store.q("SELECT handle FROM owner_notices WHERE key=?", (problem_key(block.name, "home", "reply_failed"),))
        assert "sensitive transport details" not in notice_data(core, notice["handle"])

    client.portal.call(exercise)


def test_chat_relay_keeps_a_successful_post_when_the_follow_up_wake_fails(review_chat, monkeypatch, caplog):
    core, client, block, _ = review_chat
    reader = "test-relay"
    post = AsyncMock()
    finish = AsyncMock(side_effect=RuntimeError("private transport detail"))
    monkeypatch.setattr(block, "_send_answer", post)
    monkeypatch.setattr(core, "finish_wake", finish)

    async def exercise():
        handle = core.inbox.open_handle(owner=reader, destination="telegram", ref="41", project=None, title=None, meta={})
        cursor = await core.inbox.add(handle, "final", {"text": "Only send once"})
        core.store.x("INSERT INTO chat_relays VALUES (?,?,?,?,?,?,?,?,?)",
                     (handle, block.name, "home", str(GROUP), "41", "41", "claude", "owner", core.clock()))
        for message in ("41", "42"):
            block._track_mailbox_reply(handle, message, message, {"target": "claude", "trust": "owner"})
        await relay_batch(core, reader, reader, block.relay, on_error=block._relay_failed)
        assert core.inbox.read(owner=reader, reader=reader, advance=False) == {"items": [], "cursor": cursor}
        assert [row["message"] for row in core.store.q("SELECT message FROM chat_mailbox_replies WHERE handle=?", (handle,))] == ["42"]

    client.portal.call(exercise)
    post.assert_awaited_once()
    assert post.await_args.kwargs["reply_to"] == "41"
    finish.assert_awaited_once()
    assert "relay follow-up failed" in caplog.text and "private transport detail" not in caplog.text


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
    principal = replace(core.auth.verify_bearer(STATIC_KEY), owner_grant=True)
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
