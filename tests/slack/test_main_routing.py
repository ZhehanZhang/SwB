import itertools
import json
from dataclasses import asdict, replace
from functools import partial

import httpx
import pytest
import yaml
from starlette.testclient import TestClient

from conftest import CAPTAIN, call, payload
from slackfix import BOT_USER, ENV, KEY_FIXED, KEY_FULL, OWNER_A, ROOT, TEAM_A, Clock, FakeWorld, Hooks, base_config
from switchboard.app import create_app
from switchboard.blocks._routine_retry import POST_ATTEMPTS
from switchboard.chat_routing import TRANSPORT_FAILURE_S, problem_key, relay_batch
from switchboard.core import Switchboard
from test_listen import ingest, opened

CHANNEL = "CPUBLIC01"
APP = "ASWB00001"
ALLOWED = "UALLOWED01"
GUEST = "UGUEST0001"


@pytest.fixture
def slack_app(tmp_path, monkeypatch):
    world, hooks = FakeWorld(), Hooks()
    settings = base_config()
    ws = settings["workspaces"]["a2a"]
    ws.pop("sinks")
    ws.update(app_id=APP, command_senders=[ALLOWED])
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump({"slack": settings, "visibility": {"defaults": {"target": "shared", "channel": "shared"}}}))
    env = {**ENV, "SWITCHBOARD_KEY_FULL": KEY_FULL, "SWITCHBOARD_KEY_FIXED": KEY_FIXED}
    core = Switchboard(path, tmp_path / "data", env=env, slack_options={
        "client_factory": world.factory, "http": httpx.AsyncClient(transport=httpx.MockTransport(hooks.handler)),
        "own_post_grace": 0, "connect": False,
    })
    pair = core.connections.mint(agent="paired", project=None, client=None, by="owner")
    paired = core.connections.redeem(pair["code"])["key"]
    with TestClient(create_app(core)) as client:
        client.portal.call(core.blocks["slack"].refresh)
        monkeypatch.setattr(core, "mailbox_offline", lambda _: False)
        requests = itertools.count()

        def command(text, *, user=OWNER_A, team=TEAM_A, app=APP, trigger=None, channel=CHANNEL):
            client.portal.call(core.slack.handle_socket, "a2a", "slash_commands", {
                "command": "/swb", "text": text, "team_id": team, "channel_id": channel,
                **({"api_app_id": app} if app is not None else {}),
                "user_id": user, "trigger_id": str(next(requests)) if trigger is None else trigger,
                "response_url": "https://hooks.slack.com/commands/test",
            })

        def message(text, *, user=OWNER_A, thread=None, mention=True, channel=CHANNEL):
            ts = f"1700000500.{next(requests) + 1:06d}"
            out = client.portal.call(core.slack.ingest, "a2a", {
                "type": "app_mention" if mention else "message", "channel": channel, "user": user, "ts": ts,
                "text": f"<@{BOT_USER}> {text}" if mention else text, "thread_ts": thread,
            })
            return ts, out

        yield core, client, world, hooks, paired, command, message


def addressed(core, agent):
    return [item for item in core.inbox.read(owner=agent, since=0)["items"]
            if item.get("addressed_to_us") and item.get("target") == agent]


def set_mode(core, client, mode, *, actions=None, target=None):
    principal = replace(core.auth.verify_bearer(KEY_FULL), owner_grant=True)
    return client.portal.call(partial(core.modes.set, principal, "slack", "a2a", mode, CHANNEL, actions=actions, target=target))


def test_slack_commands_and_one_off_relay_through_mcp(slack_app):
    core, client, world, hooks, paired, command, message = slack_app
    default = core.slack.targets["full"].name
    command("use full")
    command("who")
    assert hooks.bodies() == [
        {"response_type": "ephemeral", "replace_original": False, "text": f"{default} answers here now."},
        {"response_type": "ephemeral", "replace_original": False, "text": f"{default} answers here."},
    ]

    ts, selected = message("@paired Check *this*")
    assert selected["target"] == "paired"
    [item] = payload(call(client, paired, "wait", {"timeout_s": 0}))["items"]
    assert item["raw_text"] == "Check *this*" and item["from"]["trust"] == "owner"
    reply = payload(call(client, paired, "reply", {"conversation": item["handle"], "text": "*Done*"}))
    assert reply["posted_in"] == CHANNEL and reply["thread_ts"] == ts
    assert core.slack.store.sent_target(TEAM_A, CHANNEL, reply["ts"]) == "agent:paired"
    [post] = [kwargs for _, method, kwargs in world.calls if method == "chat_postMessage"]
    assert post["text"] == "*Done*" and post["thread_ts"] == ts
    assert post["username"] == core.slack.targets["paired"].name

    assert message("A new request")[1]["target"] == "full"
    assert message("A second request")[1]["target"] == "full"
    assert len({item["handle"] for item in addressed(core, "full") if "raw_text" in item}) == 1
    assert message("Follow up in the original thread", thread=ts, mention=False)[1]["target"] == "paired"
    assert addressed(core, "paired")[-1]["handle"] != item["handle"]
    command("who")
    assert hooks.bodies()[-1]["text"] == f"{default} answers here."
    command("agents")
    assert f"{default} answers now." in hooks.bodies()[-1]["text"]


def test_slack_reply_to_an_old_bot_root_takes_precedence_over_the_main(slack_app):
    core, client, _, _, _, command, message = slack_app
    sent = payload(call(client, KEY_FULL, "slack_post", {"workspace": "a2a", "channel": CHANNEL, "text": "Old answer"}))
    command("use fixed")
    assert message("Question about your old answer", thread=sent["ts"], mention=False)[1]["target"] == "full"
    assert message("@fixed A one-off", thread=sent["ts"])[1]["target"] == "fixed"
    command("who")
    assert core.blocks["slack"].routing.main("slack", "a2a", CHANNEL) == "agent:fixed"


def test_slack_socket_auth_and_allowed_senders(slack_app):
    core, _, world, hooks, _, command, message = slack_app
    command("use paired", team="TOTHER000", trigger="wrong-team")
    command("use full", app="AOTHER000", trigger="allowed")
    command("use full", app=None, trigger="allowed")
    command("use paired", user=GUEST, trigger="guest")
    assert message("@paired Do something", user=GUEST)[1] is None
    assert not hooks.bodies()
    assert not {"chat_postEphemeral", "chat_postMessage", "reactions_add"}.intersection(world.names())
    assert len(core.audit.recent(action="command_refused")) == 2
    assert not addressed(core, "paired")

    command("use paired", user=ALLOWED, trigger="allowed")
    command("who", user=ALLOWED, trigger="allowed")
    assert len(hooks.bodies()) == 1
    assert hooks.bodies()[0]["text"] == f"{core.slack.targets['paired'].name} answers here now."
    assert core.blocks["slack"].routing.main("slack", "a2a", CHANNEL) == "agent:paired"


def test_slack_socket_allows_missing_app_id_when_unconfigured(slack_app):
    core, _, _, hooks, _, command, _ = slack_app
    core.slack.runtime("a2a").bot_app_id = None
    command("use paired", app=None)
    assert hooks.bodies()[0]["text"] == f"{core.slack.targets['paired'].name} answers here now."


def test_slack_legacy_agent_wakes_limit_non_owner_senders(slack_app, monkeypatch):
    core, _, _, _, _, _, message = slack_app
    rt = core.slack.runtime("a2a")
    rt.cfg = replace(rt.cfg, sender_rate=(1, 600))
    woken = []

    async def wake(principal, handle, cursor):
        woken.append((principal.trust, cursor))

    monkeypatch.setattr(core, "wake_chat_item", wake)
    for text in ("full First guest request", "full Second guest request"):
        assert message(text, user=GUEST)[1]["target"] == "full"
    for text in ("full First owner request", "full Second owner request"):
        assert message(text)[1]["target"] == "full"
    first, limited, owner_first, owner_second = addressed(core, "full")
    assert limited["from"]["user"] == GUEST
    assert woken == [("external", first["cursor"]), ("owner", owner_first["cursor"]), ("owner", owner_second["cursor"])]


@pytest.mark.parametrize(("mode", "reason"), [("off", "channel mode off"), ("work", "work mode requires an owner event")])
def test_slack_command_sender_cannot_bypass_off_or_work(slack_app, mode, reason):
    core, client, world, hooks, _, command, message = slack_app
    command("use paired", user=ALLOWED)
    set_mode(core, client, mode, target="paired")
    for text in ("An ordinary request", "paired Legacy request", "@paired Explicit request"):
        assert message(text, user=ALLOWED)[1] is None
    command("send /agent-command", user=ALLOWED)
    assert not core.inbox.read(owner="paired")["items"]
    assert not core.slack.store.recent_events(["a2a"])
    assert not core.store.q("SELECT * FROM watch_events")
    assert not {"chat_postEphemeral", "chat_postMessage", "reactions_add"}.intersection(world.names())
    assert len(hooks.bodies()) == 1
    assert core.blocks["slack"].status()["drop_reasons"] == {reason: 4}


def test_slack_command_sender_one_off_keeps_triage_limits(slack_app):
    core, client, _, _, _, _, message = slack_app
    set_mode(core, client, "triage", target="full", actions=["notify_owner"])
    _, push = message("@paired Review the queue", user=ALLOWED)
    assert push["target"] == "paired" and push["trust"] == "external"
    assert push["channel_mode"]["mode"] == "triage" and push["channel_mode"]["actions"] == ["notify_owner"]
    [item] = core.inbox.read(owner="paired")["items"]
    assert "Review the queue" in item["text"] and "raw_text" not in item
    assert core.inbox.handle(item["handle"])["meta"]["channel_mode"] == push["channel_mode"]
    assert not core.inbox.read(owner="full")["items"]


def test_slack_one_off_ambiguity_only_considers_visible_targets_in_shared_channels(slack_app):
    core, client, world, _, _, _, message = slack_app
    set_mode(core, client, "assist", target="paired")
    core.slack.targets.update({
        "helpdesk": replace(core.slack.targets["full"], slug="helpdesk"),
        "hel": replace(core.slack.targets["fixed"], slug="hel"),
    })
    core.visibility.set("target:hel", "private", "test", core.clock())
    _, push = message("@hel Help in this channel", user=ALLOWED)
    assert push["target"] == "helpdesk" and push["channel_mode"]["mode"] == "assist"
    [item] = core.inbox.read(owner="full")["items"]
    assert "Help in this channel" in item["text"]
    assert not core.inbox.read(owner="paired")["items"] and not core.inbox.read(owner="fixed")["items"]

    core.visibility.set("target:hel", "shared", "test", core.clock())
    core.visibility.set(f"channel:a2a/{CHANNEL}", "private", "test", core.clock())
    assert message("@hel Help in a private channel", user=ALLOWED)[1] is None
    assert "chat_postEphemeral" not in world.names()


def test_slack_one_off_commands_preserve_watch_for_plain_text(slack_app):
    core, client, world, _, _, _, message = slack_app
    set_mode(core, client, "watch")
    core.slack.targets.update({
        "helpdesk": replace(core.slack.targets["full"], slug="helpdesk"),
        "helpline": replace(core.slack.targets["fixed"], slug="helpline"),
    })
    for user, text in [(GUEST, "@unknown Some text"), (GUEST, "@hel Ambiguous text"), (ALLOWED, "@paired A watch event")]:
        assert message(text, user=user)[1]["trust"] == "external"
    assert message("@paired A restricted command", user=GUEST)[1] is None
    assert len(core.audit.recent(action="command_refused")) == 1
    rows = core.store.q("SELECT author_id, excerpt FROM watch_events WHERE channel=? ORDER BY rowid", (CHANNEL,))
    assert [(row["author_id"], row["excerpt"].split(" ", 1)[-1]) for row in rows] == [
        (GUEST, "@unknown Some text"), (GUEST, "@hel Ambiguous text"), (ALLOWED, "@paired A watch event"),
    ]
    assert not core.inbox.read(owner="paired")["items"]
    assert "chat_postEphemeral" not in world.names()


def test_slack_command_sender_cannot_select_private_target_but_can_leave_legacy_context(slack_app):
    core, client, world, hooks, _, command, message = slack_app
    core.visibility.set("target:paired", "private", "test", core.clock())
    command("agents", user=ALLOWED)
    command("use paired", user=ALLOWED)
    assert all(core.slack.targets["paired"].name not in body["text"] for body in hooks.bodies())
    assert hooks.bodies()[-1]["text"] == "Send /swb agents to see who can answer."
    assert not core.blocks["slack"].routing.main("slack", "a2a", CHANNEL)

    set_mode(core, client, "assist", target="full")
    _, push = message("@paired A restricted request", user=ALLOWED)
    assert push is None
    assert not core.inbox.read(owner="full")["items"] and not core.inbox.read(owner="paired")["items"]
    assert core.blocks["slack"].status()["drop_reasons"] == {"target access restricted": 1}

    set_mode(core, client, "inherit")
    _, push = message("paired Some private context", user=ALLOWED)
    assert push["context"] and push["target"] == "paired" and push["trust"] == "external"
    [item] = core.inbox.read(owner="paired", since=0)["items"]
    assert item["kind"] == "context" and "Some private context" in item["text"]
    assert [kwargs["text"] for _, method, kwargs in world.calls if method == "chat_postEphemeral"] == ["Noted."]
    assert "chat_postMessage" not in world.names()


def test_slack_slash_passthrough_and_offline_notice(slack_app, monkeypatch):
    core, client, world, _, paired, command, message = slack_app
    monkeypatch.setattr(core, "mailbox_offline", lambda agent: agent == "paired")
    command("use paired")
    command("send /paths   --raw  ")
    message("/agent-command   *value*  ")
    assert [item["raw_text"] for item in addressed(core, "paired")] == ["/paths   --raw  ", "/agent-command   *value*  "]
    assert world.names().count("chat_postEphemeral") == 1
    latest = addressed(core, "paired")[-1]
    payload(call(client, paired, "reply", {"conversation": latest["handle"], "text": "Answer"}))
    message("Back?")
    assert world.names().count("chat_postEphemeral") == 2


def test_slack_no_route_notice_is_rate_limited(slack_app):
    core, _, world, _, _, _, message = slack_app
    for text in ("First question", "Second question"):
        assert message(text)[1]["target"] is None
    [notice] = [kwargs["text"] for _, method, kwargs in world.calls if method == "chat_postEphemeral"]
    assert notice == "Send /swb use and an agent name to choose who answers here."
    assert core.blocks["slack"].status()["drop_reasons"] == {"work needs a target": 2}


def test_slack_retries_a_failed_block_send_once_after_recovery(tmp_path, monkeypatch):
    from test_slack_replies import build, mention

    core, world, routine = build(tmp_path)
    clock = Clock()
    monkeypatch.setattr(core.store, "clock", clock)
    original_send = core.send
    attempts = []

    async def send(*args, **kwargs):
        attempts.append(kwargs)
        if len(attempts) <= 4:
            raise RuntimeError("fake offline delivery")
        return await original_send(*args, **kwargs)

    monkeypatch.setattr(core, "send", send)
    with TestClient(create_app(core)) as client:
        intake = core.blocks["slack"]
        client.portal.call(intake.refresh)
        first = mention("claude First request")
        second = mention("claude Second request", ts="1700000500.000002")
        client.portal.call(core.slack.ingest, "a2a", first)
        client.portal.call(core.slack.ingest, "a2a", second)
        assert not routine
        assert world.names().count("chat_postEphemeral") == 1
        assert len(core.store.q("SELECT * FROM chat_pending")) == 2
        monkeypatch.setattr("switchboard.blocks.slack.intake.wake_text", lambda *_: "Changed wake template")
        clock.t += 60
        client.portal.call(intake._retry_pending)
        client.portal.call(intake._retry_pending)
        assert not routine
        assert len(core.audit.recent(action="delivery_queued")) == 2
        assert len([row for row in core.slack.store.recent_audit() if row["action"] == "route_failed"]) == 2
        clock.t += 60
        client.portal.call(intake._retry_pending)
        [first_handle, second_handle, *retried] = [attempt["handle"] for attempt in attempts]
        assert first_handle != second_handle and retried == [first_handle, second_handle] * 2
        assert attempts[2:] == attempts[:2] * 2
        assert len(routine) == 2
        assert all(core.inbox.handle(handle) for handle in (first_handle, second_handle))
        assert not core.store.q("SELECT * FROM chat_pending")


def test_slack_pending_delivery_refuses_a_stale_nonowner_route(slack_app, monkeypatch):
    core, client, _, _, _, _, message = slack_app
    intake = core.blocks["slack"]
    clock = Clock()
    monkeypatch.setattr(core.store, "clock", clock)
    set_mode(core, client, "watch")
    _, push = message("An old pending instruction", user=ALLOWED)
    target = core.slack.targets["paired"]
    push.update(target=target.slug, target_kind=target.kind)
    intake.routing.queue("slack", "a2a", CHANNEL, push["id"],
                         {"push": push, "target": asdict(target), "route": None, "global_route": False})
    set_mode(core, client, "work")
    clock.t += 60
    client.portal.call(intake._retry_pending)
    assert not core.inbox.read(owner="paired")["items"]
    assert not core.store.q("SELECT * FROM chat_pending")
    assert intake.status()["drop_reasons"] == {"project route changed": 1}


def test_slack_pending_delivery_refuses_a_retargeted_slug(tmp_path, monkeypatch):
    from test_slack_replies import build, mention

    core, _, routine = build(tmp_path)
    attempts = []

    async def offline(*args, **kwargs):
        attempts.append(kwargs["handle"])
        raise RuntimeError("fake offline delivery")

    monkeypatch.setattr(core, "send", offline)
    with TestClient(create_app(core)) as client:
        intake = core.blocks["slack"]
        client.portal.call(intake.refresh)
        client.portal.call(core.slack.ingest, "a2a", mention("claude Try this first"))
        assert len(attempts) == 1 and core.store.one("SELECT 1 FROM chat_pending")
        core.slack.targets["claude"] = replace(core.slack.targets["claude"], address=core.slack.targets["explicit"].address)
        core.store.x("UPDATE chat_pending SET retry_at=0")
        client.portal.call(intake._retry_pending)
        assert len(attempts) == 1 and not routine and not core.store.one("SELECT 1 FROM chat_pending")
        assert intake.status()["drop_reasons"] == {"project route changed": 1}


def test_slack_audits_a_published_delegate_as_queued_when_routine_did_not_fire(tmp_path, monkeypatch):
    from test_slack_replies import build, mention

    core, _, _ = build(tmp_path)
    fire = core.blocks["claude-routine"].http

    async def unavailable(*args, **kw):
        return httpx.Response(503)

    monkeypatch.setattr(fire, "post", unavailable)
    with TestClient(create_app(core)) as client:
        intake = core.blocks["slack"]
        client.portal.call(intake.refresh)
        client.portal.call(core.slack.ingest, "a2a", mention("claude Route this"))
        [queued] = core.audit.recent(action="routed", outcome="queued")
        [item] = [item for item in core.inbox.read(owner="full")["items"] if item["kind"] == "message" and item["from"].get("kind") != "system"]
        [audit] = [row for row in core.slack.store.recent_audit() if row["action"] == "routed"]
        assert audit["detail"]["outcome"] == "queued" and queued["ref"] == audit["detail"]["handle"] == item["handle"]
        assert not core.store.one("SELECT 1 FROM chat_pending")


def test_slack_selected_agent_wakes_on_work_but_not_passive_items(tmp_path):
    from test_slack_replies import build, mention

    core, _, routine = build(tmp_path)
    with TestClient(create_app(core)) as client:
        intake = core.blocks["slack"]
        client.portal.call(intake.refresh)
        set_mode(core, client, "watch", target="full")
        client.portal.call(core.slack.ingest, "a2a", {**mention("full Passive watch"), "user": GUEST})
        assert not routine and core.store.one("SELECT 1 FROM watch_events WHERE channel=?", (CHANNEL,))
        set_mode(core, client, "inherit")

        first = mention("full First addressed work", ts="1700000500.000002")
        client.portal.call(core.slack.ingest, "a2a", first)
        client.portal.call(core.slack.ingest, "a2a", first)
        client.portal.call(core.slack.ingest, "a2a", mention("full Second addressed work", ts="1700000500.000003"))
        [request] = routine
        [item, followup] = addressed(core, "full")
        handle = item["handle"]
        assert handle == followup["handle"] and core.inbox.handle(handle)["destination"] == "slack"
        text = json.loads(request.content)["text"]
        assert "First addressed work" in text and handle in text

        out = payload(call(client, KEY_FULL, "reply", {"conversation": handle, "text": "Work finished"}))
        assert out["status"] == "sent" and out["thread_ts"] == "1700000500.000003"
        client.portal.call(core.slack.ingest, "a2a", mention("full New addressed work", ts="1700000500.000004"))
        assert len(routine) == 2 and handle in json.loads(routine[-1].content)["text"]


def test_slack_addressed_routine_retries_without_a_second_inbox_item(tmp_path, monkeypatch):
    from test_slack_replies import build, mention

    core, _, routine = build(tmp_path)
    clock = Clock(core.clock())
    monkeypatch.setattr(core, "clock", clock)
    monkeypatch.setattr(core.store, "clock", clock)
    http = core.blocks["claude-routine"].http
    post = http.post
    attempts = []

    async def exhaust_provider_retries(*args, **kw):
        attempts.append(1)
        return httpx.Response(503) if len(attempts) <= POST_ATTEMPTS else await post(*args, **kw)

    monkeypatch.setattr(http, "post", exhaust_provider_retries)
    with TestClient(create_app(core)) as client:
        intake = core.blocks["slack"]
        client.portal.call(intake.refresh)
        rt = core.slack.runtime("a2a")
        rt.cfg = replace(rt.cfg, default_target="agent:full")
        event = mention("Wake the selected agent")
        client.portal.call(core.slack.ingest, "a2a", event)
        client.portal.call(core.slack.ingest, "a2a", event)
        [item] = addressed(core, "full")
        assert len(attempts) == POST_ATTEMPTS and not routine
        assert core.owner_notices()[0]["key"] == problem_key("slack", "a2a", "wake")
        clock.t += 61
        client.portal.call(intake._retry_pending)
        assert len(attempts) == POST_ATTEMPTS + 1 and len(routine) == 1 and item["handle"] in json.loads(routine[0].content)["text"]
        client.portal.call(core.slack.ingest, "a2a", event)
        clock.t += 61
        client.portal.call(intake._retry_pending)
        assert len(attempts) == POST_ATTEMPTS + 1 and addressed(core, "full") == [item] and not core.owner_notices()


def test_slack_releases_an_owner_claim_after_an_intake_exception(slack_app, monkeypatch):
    from test_slack_replies import mention

    core, client, _, _, _, _, _ = slack_app
    intake = core.blocks["slack"]
    deliver = intake.deliver

    async def fail_once(*args, **kw):
        monkeypatch.setattr(intake, "deliver", deliver)
        raise RuntimeError("temporary write failure")

    monkeypatch.setattr(intake, "deliver", fail_once)
    event = mention("full Try again")
    with pytest.raises(RuntimeError, match="temporary write failure"):
        client.portal.call(core.slack.ingest, "a2a", event)
    assert client.portal.call(core.slack.ingest, "a2a", event)["target"] == "full"
    assert client.portal.call(core.slack.ingest, "a2a", event) is None
    assert len(addressed(core, "full")) == 1


def test_slack_captain_falls_back_after_unconfirmed_ephemeral(slack_app, monkeypatch):
    core, _, world, _, _, _, message = slack_app
    monkeypatch.delitem(core.slack.targets, "captain", raising=False)
    world.canned["chat_postEphemeral"] = lambda *_: {"ok": False}
    message("captain first private request")
    message("captain second private request")
    [notice] = core.owner_notices()
    assert notice["key"] == problem_key("slack", "a2a", "captain")
    [post] = [kw for _, method, kw in world.calls if method == "chat_postEphemeral"]
    assert "Captain" in post["text"] and "private request" not in post["text"]


def test_slack_bare_captain_uses_the_global_capy_default_and_matches_sink(opened, capy):
    hooks = Hooks()
    with opened(channels=[], mapped=None, workspace_project=None, capy=capy, hooks=hooks, sink_targets=("captain",)) as (core, client, _, _):
        core.routes.set(destination="capy", agent=None, project=None, target={"captain": CAPTAIN},
                        defaults=None, allow_override=True, note="", by="owner")
        client.portal.call(core.blocks["slack"].refresh)
        push = ingest(core, client, type="app_mention", text=f"<@{BOT_USER}> captain Check the build", user=OWNER_A)
        assert (push["target"], push["target_kind"], push["raw_text"]) == ("captain", "captain", "Check the build")
        assert core.slack.targets["captain"].address == f"capy:captain:{CAPTAIN}"
        assert core.slack.sink_accepts("team", push) == ["feed"]


def test_slack_no_target_hints_are_limited_to_their_channel(slack_app):
    core, _, world, _, _, command, message = slack_app
    other = "COTHER1234"
    message("Find a target")
    message("Find another target", channel=other)
    message("Still need a target", channel=other)
    command("use full")
    message("Use configured full")
    message("Still waiting here", channel=other)
    channels = [kw["channel"] for _, method, kw in world.calls if method == "chat_postEphemeral" and "/swb use" in kw["text"]]
    assert channels == [CHANNEL, other]
    assert not core.owner_notices()


def test_slack_relay_acknowledges_pending_approval_as_terminal(slack_app, monkeypatch):
    core, client, _, _, _, _, _ = slack_app
    block = core.blocks["slack"]
    reader = "test-slack-relay"
    thread = "1700000500.000001"

    async def exercise():
        handle = core.inbox.open_handle(owner=reader, destination="slack", ref=thread, project=None, title=None, meta={"slack_trust": "owner"})
        cursors = [await core.inbox.add(handle, "final", {"text": text}) for text in ("requires approval", "sent afterward")]
        core.slack.store.add_relay(handle, "a2a", CHANNEL, thread, "full")
        posts = []

        async def submit(key, workspace, identity, action, params, **kw):
            posts.append(params["text"])
            return {"status": "pending_approval", "request_id": "test_approval"} if len(posts) == 1 else {"status": "sent"}

        monkeypatch.setattr(core.slack.gate, "submit", submit)
        await relay_batch(core, reader, reader, block.relay)
        assert posts == ["requires approval", "sent afterward"]
        assert core.inbox.read(owner=reader, reader=reader, advance=False)["cursor"] == cursors[-1]
        [notice] = core.store.q("SELECT handle FROM owner_notices WHERE key=?", (problem_key("slack", "a2a", "reply_pending"),))
        row = core.store.one("SELECT data FROM inbox WHERE handle=? UNION ALL SELECT data FROM owner_delivery_pending WHERE handle=?",
                             (notice["handle"], notice["handle"]))
        assert "requires approval" not in row["data"] and "owner approval required" in row["data"]

    client.portal.call(exercise)


@pytest.mark.parametrize("legacy_item", [False, True])
def test_slack_relay_progresses_after_an_item_or_post_follow_up_fails(slack_app, monkeypatch, caplog, legacy_item):
    core, client, _, _, _, _, _ = slack_app
    block = core.blocks["slack"]
    reader = "test-slack-relay"
    thread = "1700000500.000001"

    async def exercise():
        meta = {"slack_trust": "owner"}
        if legacy_item:
            meta.update(channel_mode={"mode": "triage"}, slack_thread={"workspace": "a2a", "target": "full", "channel": CHANNEL})
        first = core.inbox.open_handle(owner=reader, destination="slack", ref=thread, project=None, title=None, meta=meta)
        last = core.inbox.open_handle(owner=reader, destination="slack", ref=thread, project=None, title=None, meta={"slack_trust": "owner"})
        for handle in (first, last):
            core.slack.store.add_relay(handle, "a2a", CHANNEL, thread, "full")
        await core.inbox.add(first, "final", {"text": "first reply"})
        cursor = await core.inbox.add(last, "final", {"text": "last reply"})
        posts, receipts = [], []
        ack = core.inbox.ack

        async def submit(key, workspace, identity, action, params, **kw):
            posts.append(params["text"])
            return {"status": "sent"}

        def verify_receipt(reader, cursor):
            receipts.append(core.store.one("SELECT disposition FROM chat_relay_receipts WHERE reader=? AND cursor=?", (reader, cursor))["disposition"])
            return ack(reader, cursor)

        def fail_cleanup(key):
            raise RuntimeError("private transport detail")

        monkeypatch.setattr(core.slack.gate, "submit", submit)
        monkeypatch.setattr(core.inbox, "ack", verify_receipt)
        if not legacy_item:
            monkeypatch.setattr(core, "owner_notice_clear", fail_cleanup)
        await relay_batch(core, reader, reader, block.relay, on_error=block._relay_failed)
        assert posts == (["last reply"] if legacy_item else ["first reply", "last reply"])
        assert receipts == (["error", "sent"] if legacy_item else ["sent", "sent"])
        assert core.inbox.read(owner=reader, reader=reader, advance=False) == {"items": [], "cursor": cursor}

    client.portal.call(exercise)
    assert "private transport detail" not in caplog.text
    assert ("stopped relaying" if legacy_item else "relay follow-up failed") in caplog.text


def test_slack_poll_health_marks_only_the_failed_workspace(slack_app, monkeypatch):
    core, _, _, _, _, _, _ = slack_app
    block = core.blocks["slack"]
    clock = Clock(core.clock())
    monkeypatch.setattr(core, "clock", clock)
    block._poll_result("a2a", False)
    assert not core.owner_notices()
    failed_at = clock()
    clock.t += TRANSPORT_FAILURE_S
    block._poll_result("private", True)
    block._poll_result("a2a", False)
    block._poll_result("a2a", False)
    assert block.status()["poll_health"] == {
        "a2a": {"last_success": None, "error_since": failed_at, "degraded": True},
        "private": {"last_success": clock(), "error_since": None, "degraded": False},
    }
    [notice] = core.owner_notices()
    assert notice["key"] == problem_key("slack", "a2a", "poll")
    block._poll_result("a2a", True)
    assert not core.owner_notices()
    assert block.status()["poll_health"]["a2a"] == {"last_success": clock(), "error_since": None, "degraded": False}


def test_slack_uses_locked_global_route_instead_of_an_explicit_send(opened, capy):
    with opened(channels=[], mapped=None, workspace_project=None, capy=capy) as (core, client, _, fires):
        core.routes.set(destination="capy", agent=None, project=None, target={"captain": CAPTAIN},
                        defaults={"delivery": "steer"}, allow_override=False, note="", by="owner")
        ingest(core, client, type="app_mention", text=f"<@{BOT_USER}> Can you check this?", user=OWNER_A)
        [sent] = [body for method, path, body in capy.requests if method == "POST" and path == f"/api/v1/threads/{CAPTAIN}/message"]
        assert sent["delivery"] == "steer" and "Can you check this?" in sent["text"]
        [handle] = core.inbox.handles(owner="slack", destination="capy")
        assert handle["meta"]["route"] == "global" and not fires


def test_slack_bot_manifest_registers_swb_for_socket_mode():
    files = ROOT / "manifests"
    app = yaml.safe_load((files / "workspace-a-agent.yaml").read_text())
    assert app["settings"]["socket_mode_enabled"]
    assert "commands" in app["oauth_config"]["scopes"]["bot"]
    [command] = app["features"]["slash_commands"]
    assert command["command"] == "/swb" and "url" not in command
    user_app = yaml.safe_load((files / "workspace-b-user-only.yaml").read_text())
    assert "slash_commands" not in user_app.get("features", {})
