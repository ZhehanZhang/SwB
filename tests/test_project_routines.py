"""Project routines: a Claude Project's API-triggered task answers for one switchboard project, a general routine for the
rest, the mailbox when neither exists. Registered from the config, the root page or routine_add."""

import asyncio
import json
from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest
import yaml
from starlette.testclient import TestClient

from conftest import OWNER, PUBLIC, FakeCapy, STATIC_KEY, CIMDHost, Clock, access_verifier, base_config, call, default_env, error_text, eventually, payload, principal, sign_in, beacon
from switchboard.__main__ import cli_main
from switchboard import modes
from switchboard.app import create_app
from switchboard.blocks import BlockError
from switchboard.config import translate_v1
from switchboard.core import INACTIVE_NOTICE_RETENTION_S, CoreRefused, ROUTINE_WAKE_LEASE_S, Switchboard
from switchboard.delivery_health import record_push

TOKEN = "sk-ant-oat01-" + "t" * 20


class Anthropic:
    def __init__(self):
        self.fired = []

    def handler(self, request):
        self.fired.append((request.url.path.split("/")[-2], json.loads(request.content)["text"]))
        return httpx.Response(200, json={"claude_code_session_id": "session_1", "claude_code_session_url": "https://claude.ai/code/session_1"})


def build(tmp_path, routines, name="c"):
    anthropic = Anthropic()
    cfg = translate_v1(base_config())
    cfg["blocks"]["claude-routine"] = {"use": "claude-routine", "routines": routines}
    path = tmp_path / f"{name}.yaml"
    path.write_text(yaml.safe_dump(cfg))
    core = Switchboard(path, tmp_path / f"data-{name}", env={**default_env(), "GENERAL_TOKEN": TOKEN, "BEACON_TOKEN": TOKEN}, clock=Clock(),
                       oauth_http=httpx.AsyncClient(transport=httpx.MockTransport(CIMDHost().handler)), access_verifier=access_verifier,
                       destination_options={"claude-routine": {"transport": httpx.MockTransport(anthropic.handler)},
                                            "capy": {"transport": httpx.MockTransport(FakeCapy().handler)}})
    beacon(core)
    core.projects.create(slug="other", name="Other")
    client = TestClient(create_app(core), base_url=PUBLIC, follow_redirects=False)
    client.__enter__()
    return core, client, anthropic


BOTH = {"claude": {"routine_id": "trig_01GENERAL", "token_env": "GENERAL_TOKEN"},
        "claude-beacon": {"routine_id": "trig_BEACON", "token_env": "BEACON_TOKEN", "project": "beacon"}}


def test_project_first_then_general(tmp_path):
    core, c, anthropic = build(tmp_path, BOTH)
    try:
        assert payload(call(c, STATIC_KEY, "send", {"task": "deploy status?", "to": "claude", "project": "beacon"}))["routine"] == "claude-beacon"
        assert payload(call(c, STATIC_KEY, "send", {"task": "anything", "to": "claude", "project": "other"}))["routine"] == "claude"
        assert payload(call(c, STATIC_KEY, "send", {"task": "anything", "to": "claude"}))["routine"] == "claude"
        assert payload(call(c, STATIC_KEY, "send", {"task": "x", "to": "claude:beacon"}))["routine"] == "claude-beacon"
        assert payload(call(c, STATIC_KEY, "send", {"task": "x", "to": "claude-beacon"}))["routine"] == "claude-beacon"
        ids = [rid for rid, _ in anthropic.fired]
        assert ids == ["trig_BEACON", "trig_01GENERAL", "trig_01GENERAL", "trig_BEACON", "trig_BEACON"]
        note = anthropic.fired[0][1]
        assert "Call swb_guide with trigger=message and follow its guidance for the SwB project beacon." in note
        assert "final=true" in note and "claude-code-remote" not in note
        assert "SwB project beacon" not in anthropic.fired[1][1]
        routine = {t["id"]: t for t in payload(call(c, STATIC_KEY, "targets", {"block": "claude-routine"}))["targets"]}
        assert routine["claude-beacon"]["project"] == "beacon" and "claude-beacon" in routine["claude-beacon"]["slugs"]
        assert core.visibility.rule("target:claude-beacon") == "private"
    finally:
        c.__exit__(None, None, None)


def test_only_a_project_routine_and_the_mailbox_fallback(tmp_path):
    core, c, anthropic = build(tmp_path, {"claude-beacon": BOTH["claude-beacon"]})
    try:
        assert payload(call(c, STATIC_KEY, "send", {"task": "for beacon", "to": "claude", "project": "beacon"}))["routine"] == "claude-beacon"
        plain = payload(call(c, STATIC_KEY, "send", {"task": "no routine for this", "to": "claude", "project": "other"}))
        assert plain["mailbox"] and "routine" not in plain
        assert len(anthropic.fired) == 1
    finally:
        c.__exit__(None, None, None)


def test_explicit_agent_address_wakes_project_with_mailbox_grant(tmp_path):
    core, c, anthropic = build(tmp_path, {**BOTH, "claude-context": {**BOTH["claude-beacon"], "project": "context"}})
    try:
        core.projects.create(slug="context", name="Context")
        core.cfg.key_targets["capy"] = ("agent:claude",)
        out = payload(call(c, STATIC_KEY, "send", {"task": "Check the canary.", "to": "agent:claude", "project": "context"}))
        handle = out["handle"]
        assert out["to"] == "agent:claude" and out["delivered"] and out["mailbox"] and out["fired"]
        assert out["routine"] == "claude-context"
        (routine_id, text), = anthropic.fired
        assert routine_id == "trig_BEACON" and handle in text
        assert [(row["destination"], row["action"], row["target"]) for row in core.store.q(
            "SELECT destination, action, target FROM audit WHERE ref = ? ORDER BY id", (handle,)
        )] == [("mailbox", "send", "claude"), ("claude-routine", "fire", "routine:claude-context")]
        assert len(core.inbox.read(owner="claude", handle=handle, since=0)["items"]) == 1
    finally:
        c.__exit__(None, None, None)


async def test_direct_send_reply_forward_and_owner_wake_once_except_self_and_session(amake):
    cfg = translate_v1(base_config())
    cfg["blocks"]["claude-routine"] = {"routines": BOTH}
    core, _ = await amake(cfg, {**default_env(), "GENERAL_TOKEN": TOKEN, "BEACON_TOKEN": TOKEN})
    beacon(core)
    block = core.blocks["claude-routine"]
    await block.http.aclose()
    anthropic = Anthropic()
    block.http = httpx.AsyncClient(transport=httpx.MockTransport(anthropic.handler))
    capy, claude = principal("capy"), principal("claude")

    first = await core.agent_send(capy, to="agent:claude", text="Direct")
    assert first["fired"] and first["routine"] == "claude"
    original = await core.agent_send(claude, to="capy", text="Please check.", project="beacon")
    forwarded = await core.send(capy, task="Forward", to="agent:claude", project="beacon", forward=original["handle"])
    assert forwarded["fired"] and forwarded["routine"] == "claude-beacon"
    reply = await core.verb(capy, "reply", original["handle"], text="Checked.")
    assert reply["fired"] and reply["routine"] == "claude-beacon"
    assert [rid for rid, _ in anthropic.fired] == ["trig_01GENERAL", "trig_BEACON", "trig_BEACON"]
    assert [out["handle"] in text for out, (_, text) in zip((first, forwarded, reply), anthropic.fired)] == [True] * 3

    core.routes.set(destination="agent", agent="owner", project=None, target={"agent": "claude"}, defaults={},
                    allow_override=True, note="", by="owner")
    owner = await core.send(capy, task="Owner note", to="agent:owner")
    assert core.inbox.handle(owner["handle"])["owner"] == "claude"
    assert owner["delivered"] and owner["fired"] and owner["routine"] == "claude"
    assert (await core.wake_mailbox(owner["handle"]))["already_fired"]
    assert owner["handle"] in anthropic.fired[-1][1]
    self_send = await core.agent_send(claude, to="claude", text="Self", allow_self=True)
    self_reply = await core.verb(claude, "reply", self_send["handle"], text="Self answer")
    assert self_send["delivered"] and self_reply["delivered"] and "fired" not in self_reply
    session = await core.agent_send(capy, to="claude", text="Existing session", _session_target="local:session:abc")
    assert not session["mailbox"] and not (await core.wake_mailbox(session["handle"]))["fired"]
    assert len(anthropic.fired) == 4


async def test_concurrent_mailbox_retries_dedupe_on_handle(amake):
    cfg = translate_v1(base_config())
    cfg["blocks"]["claude-routine"] = {"routines": BOTH}
    core, _ = await amake(cfg, {**default_env(), "GENERAL_TOKEN": TOKEN})
    block = core.blocks["claude-routine"]
    await block.http.aclose()
    anthropic = Anthropic()
    firing, release = asyncio.Event(), asyncio.Event()

    async def handler(request):
        firing.set()
        await release.wait()
        return anthropic.handler(request)

    block.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    handle = core.inbox.new_handle()
    sender = principal("capy")
    args = {"to": "agent:claude", "task": "Check", "handle": handle}
    first = asyncio.create_task(core.send(sender, **args))
    await asyncio.wait_for(firing.wait(), 1)
    try:
        assert not (await core.send(sender, **args))["fired"]
    finally:
        release.set()
    assert (await first)["fired"]
    assert (await core.send(sender, **args))["already_fired"]
    assert (await core.wake_mailbox(handle))["already_fired"]
    assert len(anthropic.fired) == len(core.audit.recent(destination="claude-routine", action="fire")) == 1
    assert len(core.inbox.read(owner="claude", handle=handle, since=0)["items"]) == 1


def test_local_cli_wakes_existing_delivery_and_keeps_the_handle(tmp_path, monkeypatch, capsys):
    core, c, anthropic = build(tmp_path, BOTH)
    try:
        handle = c.portal.call(lambda: core.agent_send(principal("capy"), to="claude", text="Old delivery", project="beacon", _wake=False))["handle"]
        monkeypatch.setenv("SWB_CONFIG", str(tmp_path / "c.yaml"))
        monkeypatch.setenv("SWB_DATA_DIR", str(core.data_dir))
        monkeypatch.setenv("BEACON_TOKEN", TOKEN)

        async def post(_client, url, *, json, headers):
            return anthropic.handler(httpx.Request("POST", url, json=json, headers=headers))

        monkeypatch.setattr(httpx.AsyncClient, "post", post)
        cli_main(["routine", "wake", handle])
        assert capsys.readouterr().out == f"Woke claude-beacon for {handle}.\n"
        cli_main(["routine", "wake", handle])
        assert capsys.readouterr().out == "Routine already fired for this handle.\n"
        (_, text), = anthropic.fired
        assert "Old delivery" in text and handle in text and "Capy" in text
        with pytest.raises(SystemExit) as exitinfo:
            cli_main(["routine", "wake", "h_missing"])
        assert exitinfo.value.code == 1
    finally:
        c.__exit__(None, None, None)


def test_interim_and_final_replies_on_one_conversation(tmp_path):
    core, c, anthropic = build(tmp_path, BOTH)
    try:
        h = payload(call(c, STATIC_KEY, "send", {"task": "build the thing", "to": "claude", "project": "beacon"}))["conversation"]
        tok = sign_in(c)["access_token"]
        assert payload(call(c, tok, "reply", {"conversation": h, "text": "handed to the beacon coordinator", "final": False}))["final"] is False
        assert core.inbox.handle(h)["status"] == "working"
        assert payload(call(c, tok, "reply", {"conversation": h, "text": "built and deployed"}))["final"] is True
        assert core.inbox.handle(h)["status"] == "answered"
        got = payload(call(c, STATIC_KEY, "inbox", {"since_cursor": 0}))["items"]
        assert [(i["text"], i["final"], i["in_reply_to"]) for i in got] == [("handed to the beacon coordinator", False, h), ("built and deployed", True, h)]
        res = payload(call(c, STATIC_KEY, "result", {"conversation": h}))
        assert res["final"]["text"] == "built and deployed" and [r["final"] for r in res["replies"]] == [False, True]
        assert "replies to it come from the other side" in error_text(call(c, STATIC_KEY, "reply", {"conversation": h, "text": "x"}))
    finally:
        c.__exit__(None, None, None)


def test_routes_pick_the_routine_for_a_project(tmp_path):
    core, c, anthropic = build(tmp_path, BOTH)
    try:
        assert payload(call(c, STATIC_KEY, "send", {"task": "global goes to capy"}))["block"] == "capy"
        assert payload(call(c, STATIC_KEY, "routes_set", {"target": "claude-routine:routine:claude-beacon", "project": "beacon"}))["level"] == "project"
        out = payload(call(c, STATIC_KEY, "send", {"task": "routed by project", "project": "beacon"}))
        assert out["block"] == "claude-routine" and out["routine"] == "claude-beacon"
        assert payload(call(c, STATIC_KEY, "send", {"task": "other project", "project": "other"}))["block"] == "capy"
    finally:
        c.__exit__(None, None, None)


def test_routine_tools_register_list_and_remove_without_showing_tokens(tmp_path):
    core, c, anthropic = build(tmp_path, {"claude": BOTH["claude"]})
    try:
        url = "https://api.anthropic.com/v1/claude_code/routines/trig_01NEWPROJ/fire"
        added = payload(call(c, STATIC_KEY, "routine_add", {"fire_url": url, "token": TOKEN, "project": "beacon"}))
        assert added["name"] == "claude-beacon" and added["status"] == "untested" and added["routine_id"] == "trig_01NEWPROJ"
        assert TOKEN not in json.dumps(payload(call(c, STATIC_KEY, "routine_list")))
        assert not core.store.q("SELECT * FROM routines WHERE token LIKE ?", (f"%{TOKEN}%",))
        assert payload(call(c, STATIC_KEY, "send", {"task": "hi", "to": "claude", "project": "beacon"}))["fired"]
        assert anthropic.fired[-1][0] == "trig_01NEWPROJ"
        rows = {r["name"]: r for r in payload(call(c, STATIC_KEY, "routine_list"))["routines"]}
        assert rows["claude-beacon"]["status"] == "tested" and rows["claude"]["status"] == "untested"
        assert "config file" in error_text(call(c, STATIC_KEY, "routine_remove", {"name": "claude"}))
        assert "routine token" in error_text(call(c, STATIC_KEY, "routine_add", {"fire_url": url, "token": "nope"}))
        assert "no project" in error_text(call(c, STATIC_KEY, "routine_add", {"fire_url": url, "token": TOKEN, "project": "nope"}))
        assert payload(call(c, STATIC_KEY, "routine_remove", {"name": "claude-beacon"}))["removed"]
        assert "claude-beacon" not in {r["name"] for r in payload(call(c, STATIC_KEY, "routine_list"))["routines"]}
        code = payload(call(c, STATIC_KEY, "connect_code", {"agent": "codex"}))["code"]
        key = c.post("/connect", json={"code": code}).json()["key"]
        assert "connected agent" in error_text(call(c, key, "routine_add", {"fire_url": url, "token": TOKEN}))
    finally:
        c.__exit__(None, None, None)


def test_owner_adds_a_routine_and_console_shows_projects_across_systems(tmp_path):
    core, c, anthropic = build(tmp_path, {"claude": BOTH["claude"]})
    try:
        csrf = c.get("/auth/session", headers=OWNER).json()["csrf"]
        routine = {"fire_url": "https://api.anthropic.com/v1/claude_code/routines/trig_01PAGE/fire", "token": TOKEN, "project": "beacon"}
        assert payload(call(c, STATIC_KEY, "routine_add", routine))["name"] == "claude-beacon"
        agents = c.get("/api/agents", headers=OWNER)
        assert agents.status_code == 200 and TOKEN not in agents.text
        row = next(r for r in agents.json()["routines"] if r["name"] == "claude-beacon")
        assert row["routine_id"] == "trig_01PAGE" and row["status"] == "untested"
        systems = {s["slug"]: s["systems"] for s in c.get("/api/projects", headers=OWNER).json()["systems"]}
        assert systems["beacon"]["claude-routine routine"] == "Claude: beacon" and "capy" in systems["beacon"]
        path = "/api/routines/claude-beacon/remove"
        assert c.post(path, headers={**OWNER, "X-CSRF-Token": "bad"}).status_code == 403
        assert c.post(path, headers={**OWNER, "X-CSRF-Token": csrf}).status_code == 200
        assert "claude-beacon" not in {r["name"] for r in core.blocks["claude-routine"].rows()}
    finally:
        c.__exit__(None, None, None)


def test_a_target_limited_key_is_checked_after_the_project_picks_a_routine(tmp_path):
    core, c, anthropic = build(tmp_path, BOTH)
    try:
        core.cfg.key_targets["capy"] = ("claude",)
        assert "may send only to" in error_text(call(c, STATIC_KEY, "send", {"task": "x", "to": "claude", "project": "beacon"}))
        assert payload(call(c, STATIC_KEY, "send", {"task": "x", "to": "claude", "project": "other"}))["routine"] == "claude"
        core.cfg.key_targets["capy"] = ("claude-beacon",)
        assert payload(call(c, STATIC_KEY, "send", {"task": "x", "to": "claude-beacon", "project": "beacon"}))["routine"] == "claude-beacon"
        assert "may send only to" in error_text(call(c, STATIC_KEY, "send", {"task": "x", "to": "claude", "project": "other"}))
        assert "not a whole block" in error_text(call(c, STATIC_KEY, "send", {"task": "x", "to": "claude-routine", "project": "beacon"}))
        assert [rid for rid, _ in anthropic.fired] == ["trig_01GENERAL", "trig_BEACON"]
    finally:
        c.__exit__(None, None, None)


@pytest.fixture
async def wake_core(amake):
    cfg = translate_v1(base_config())
    cfg["blocks"]["claude-routine"] = {"routines": BOTH}
    clock = Clock()
    core, _ = await amake(cfg, {**default_env(), "GENERAL_TOKEN": TOKEN, "BEACON_TOKEN": TOKEN}, clock)
    beacon(core)
    core.projects.create(slug="other", name="Other")
    core.cfg.targets["aliases"] = {"reviewer": "agent:claude"}
    block = core.blocks["claude-routine"]
    await block.http.aclose()
    anthropic = Anthropic()
    block.http = httpx.AsyncClient(transport=httpx.MockTransport(anthropic.handler))
    return core, clock, anthropic


@pytest.mark.parametrize(("target", "project"), [
    ("claude", "other"), ("agent:claude", "other"), ("reviewer", "other"), ("claude:other", None),
    ("claude-routine:routine:claude", "other"),
])
async def test_mailbox_grant_covers_general_fallback_and_preview(wake_core, target, project):
    core, _, anthropic = wake_core
    sender = replace(principal("capy"), targets=("agent:claude",), scopes=("project:other",))
    plan = await core.send(sender, to=target, project=project, task="Check the release", dry_run=True)
    assert plan["wake_target"] == "claude-routine:routine:claude" and plan["project"] == "other"
    assert not anthropic.fired and not core.inbox.handles(owner="claude")
    sent = await core.send(sender, to=target, project=project, task="Check the release")
    handle = core.inbox.handle(sent["handle"])
    assert handle["owner"] == "claude" and handle["project"] == "other"
    assert sent["fired"] and sent["wake_target"] == plan["wake_target"]
    assert len(anthropic.fired) == 1


@pytest.mark.parametrize(("grant", "target", "project", "allowed"), [
    ("agent:claude", "claude", "beacon", True),
    ("agent:claude", "claude-routine:routine:claude-beacon", None, True),
    ("agent:claude", "agent:owner", None, False),
    ("claude", "agent:claude", "other", True),
    ("claude", "agent:claude", "beacon", False),
    ("claude-beacon", "agent:claude", "beacon", True),
    ("claude-beacon", "agent:claude", "other", False),
    ("agent:owner", "agent:owner", None, True),
    ("agent:owner", "agent:claude", None, False),
])
async def test_only_the_mailbox_or_its_effective_routine_grant_authorizes_the_send(wake_core, grant, target, project, allowed):
    core, _, _ = wake_core
    sender = replace(principal("capy"), targets=(grant,))
    if allowed:
        await core.check_target(sender, target, project)
    else:
        with pytest.raises(CoreRefused, match="may send only to"):
            await core.check_target(sender, target, project)


async def test_mailbox_grant_does_not_authorize_alternate_routine_or_override_scope(wake_core):
    core, _, anthropic = wake_core
    core.blocks["claude-routine"].add(fire="trig_ALT", token=TOKEN, project="beacon", name="alternate", agent="claude",
                                     actor="test", primary=False)
    limited = replace(principal("capy"), targets=("agent:claude",))
    with pytest.raises(CoreRefused, match="may send only to"):
        await core.send(limited, to="claude-routine:routine:alternate", task="Check the release")
    exact = replace(limited, targets=("claude-routine:routine:alternate",))
    assert (await core.send(exact, to="alternate", task="Check the release"))["fired"]
    scoped = replace(principal("capy"), scopes=("project:other",))
    with pytest.raises(BlockError, match="cannot send"):
        await core.send(scoped, to="alternate", task="Check the release")
    with pytest.raises(BlockError, match="different SwB project"):
        await core.send(principal("capy"), to="alternate", project="other", task="Check the release")
    assert len(anthropic.fired) == 1


async def test_forwarded_final_wakes_each_ancestor_copy_once(wake_core):
    core, _, anthropic = wake_core
    original = await core.send(principal("claude"), to="agent:capy", task="Review", project="other")
    forwarded = await core.send(principal("capy"), to="agent:second", task="Review", project="other", forward=original["handle"])
    for _ in range(2):
        await core.verb(principal("second"), "reply", forwarded["handle"], text="Reviewed")
    await eventually(lambda: bool(anthropic.fired))
    copies = core.inbox.handles(owner="claude")
    assert len(copies) == len(anthropic.fired) == 1
    assert copies[0]["meta"]["in_reply_to"] == original["handle"]
    assert copies[0]["state"]["routine_wake"] == "fired"
    assert copies[0]["handle"] in anthropic.fired[0][1]


async def test_resolved_owner_delivery_wakes_after_pending_release(wake_core):
    core, _, anthropic = wake_core
    out = await core.send(principal("capy"), to="agent:owner", task="A private owner message")
    assert not out["delivered"] and not anthropic.fired
    await core.set_route(principal("capy"), destination="agent", agent="owner", project=None, target={"agent": "claude"},
                         defaults=None, allow_override=True)
    core.inbox.flush_owner_delivery()
    await eventually(lambda: bool(anthropic.fired))
    core.inbox.flush_owner_delivery()
    assert (await core.wake_mailbox(out["handle"]))["already_fired"]
    assert len(anthropic.fired) == 1 and out["handle"] in anthropic.fired[0][1]
    assert "A private owner message" not in anthropic.fired[0][1]


@pytest.mark.parametrize("pending", [False, True])
async def test_owner_delivery_to_sender_does_not_wake_its_own_routine(wake_core, pending):
    core, _, anthropic = wake_core
    sender = principal("claude")

    async def route_owner(agent):
        await core.set_route(sender, destination="agent", agent="owner", project=None, target={"agent": agent},
                             defaults=None, allow_override=True)

    if not pending:
        await route_owner("claude")
        preview = await core.send(sender, to="agent:owner", task="Owner note", dry_run=True)
        assert preview["to"] == "agent:owner" and preview["status"] == "pending_owner_route" and "wake_target" not in preview
    out = await core.send(sender, to="agent:owner", task="Owner note")
    assert not out["delivered"] and out["status"] == "pending_owner_route"
    if pending:
        await route_owner("claude")
    core.inbox.flush_owner_delivery()
    record = core.inbox.handle(out["handle"])
    assert (record["owner"], record["ref"], record["status"]) == ("", "claude", "pending_owner_route")
    assert not (await core.wake_mailbox(out["handle"]))["fired"]
    await route_owner("capy")
    core.inbox.flush_owner_delivery()
    await asyncio.sleep(0)
    record = core.inbox.handle(out["handle"])
    assert (record["owner"], record["ref"], record["status"]) == ("capy", "claude", "delivered")
    assert not anthropic.fired and not record["state"]


@pytest.mark.parametrize("target", ["agent:claude", "claude", "claude-routine:routine:claude", "agent:owner"])
@pytest.mark.parametrize("target_limited", [False, True])
async def test_general_send_stores_an_out_of_scope_wake_without_calling_provider(wake_core, target, target_limited):
    core, clock, anthropic = wake_core
    sender = replace(principal("capy"), scopes=("project:beacon",), targets=("agent:claude", "agent:owner") if target_limited else None)
    await core.set_route(principal("capy"), destination="agent", agent="owner", project=None, target={"agent": "claude"},
                         defaults=None, allow_override=True)
    preview = await core.send(sender, to=target, task="Check release", dry_run=True)
    assert preview["outcome"] == "skipped" and preview["reason"] == "wake out of scope"
    assert not core.inbox.handles(owner="claude")
    out = await core.send(sender, to=target, task="Check release")
    assert out["delivered"] and not out["fired"]
    assert out["outcome"] == "skipped" and out["reason"] == "wake out of scope"
    assert not anthropic.fired
    with pytest.raises(CoreRefused, match="cannot send"):
        await core.send(sender, to="agent:claude", project="other", task="Outside project")
    clock.t += core.cfg.stuck_handle_s
    assert [(row["handle"], row["reason"]) for row in core.stuck_handles()] == [(out["handle"], "wake_out_of_scope")]
    [result] = await core.wake_stuck()
    assert result["fired"] and result["handle"] == out["handle"]
    assert len(anthropic.fired) == 1


async def test_target_limited_general_send_can_deliver_to_an_agent_without_a_routine(wake_core):
    core, _, anthropic = wake_core
    sender = replace(principal("capy"), scopes=("project:beacon",), targets=("agent:second",))
    out = await core.send(sender, to="agent:second", task="Check release")
    assert out["delivered"] and "fired" not in out
    assert core.inbox.handle(out["handle"])["owner"] == "second"
    assert not anthropic.fired


@pytest.mark.parametrize("has_routine", [False, True])
async def test_owner_route_change_after_planning_wakes_only_the_published_recipient(wake_core, monkeypatch, has_routine):
    core, _, anthropic = wake_core
    sender = principal("capy")
    if has_routine:
        core.blocks["claude-routine"].add(fire="trig_SECOND", token=TOKEN, project=None, name="second", agent="second",
                                         actor="test", primary=True)

    def route_to(agent):
        core.routes.set(destination="agent", agent="owner", project=None, target={"agent": agent}, defaults=None,
                        allow_override=True, note="", by="test")

    route_to("claude")
    send = core._send

    async def switch_route_after_planning(principal, plan, **kwargs):
        assert plan.wake.id == "claude"
        route_to("second")
        return await send(principal, plan, **kwargs)

    monkeypatch.setattr(core, "_send", switch_route_after_planning)
    out = await core.send(sender, to="agent:owner", task="Private owner note")
    assert out["delivered"] and core.inbox.handle(out["handle"])["owner"] == "second"
    if has_routine:
        [(wake, text)] = anthropic.fired
        assert wake == "trig_SECOND" and out["handle"] in text
        assert out["fired"] and out["routine"] == "second"
    else:
        assert not anthropic.fired and "fired" not in out


@pytest.mark.parametrize("target", ["claude", "agent:claude", "reviewer", "claude:other", "claude-routine:routine:claude"])
async def test_general_fallback_requires_recipient_project_access(wake_core, target):
    core, clock, anthropic = wake_core
    core.cfg.key_scopes["claude"] = ("general",)
    sender = replace(principal("capy"), targets=("agent:claude",))
    project = None if target == "claude:other" else "other"
    out = await core.send(sender, to=target, project=project, task="Check release")
    assert out["delivered"] and not out.get("fired")
    assert not anthropic.fired
    clock.t += core.cfg.stuck_handle_s
    assert [row["handle"] for row in core.stuck_handles()] == [out["handle"]]
    with pytest.raises(CoreRefused, match="may send only to"):
        await core.check_target(replace(sender, targets=("claude",)), "agent:claude", "other")
    assert core.wake_target("claude", "beacon").id == "claude-beacon"
    for allowed in (("project:other",), ("*",)):
        core.cfg.key_scopes["claude"] = allowed
        assert (await core.send(sender, to=target, project=project, task="Try in scope"))["fired"]
    assert len(anthropic.fired) == 2


@pytest.mark.parametrize("started", [False, True])
async def test_expired_claims_recover_only_if_the_provider_was_not_called(wake_core, started):
    core, clock, anthropic = wake_core
    out = await core.agent_send(principal("capy"), to="claude", text="Check release", _wake=False)
    handle = out["handle"]
    core.inbox.update_handle(handle, state={"routine_wake": "pending", "routine_wake_started": int(started),
                                            "routine_wake_at": clock.t - ROUTINE_WAKE_LEASE_S})
    recovered = await core.wake_mailbox(handle)
    assert recovered["outcome"] == ("ambiguous" if started else "fired")
    assert len(anthropic.fired) == (0 if started else 1)
    again = await core.wake_mailbox(handle)
    assert again.get("outcome") == "ambiguous" if started else again["already_fired"]
    assert len(anthropic.fired) == (0 if started else 1)


async def test_superseded_wake_attempt_keeps_replacement_state_and_skips_audit(wake_core, monkeypatch):
    core, clock, anthropic = wake_core
    block = core.blocks["claude-routine"]
    entering, release = asyncio.Event(), asyncio.Event()
    original = block.wake_mailbox

    async def delayed(call, *args):
        if not entering.is_set():
            entering.set()
            await release.wait()
        return await original(call, *args)

    monkeypatch.setattr(block, "wake_mailbox", delayed)
    handle = (await core.agent_send(principal("capy"), to="claude", text="Check release", _wake=False))["handle"]
    first = asyncio.create_task(core.wake_mailbox(handle))
    await asyncio.wait_for(entering.wait(), 1)
    clock.t += ROUTINE_WAKE_LEASE_S
    assert (await core.wake_mailbox(handle))["fired"]
    release.set()
    assert (await first)["outcome"] == "superseded"
    assert core.inbox.handle(handle)["state"]["routine_wake"] == "fired"
    assert len(anthropic.fired) == len(core.audit.recent(action="fire")) == 1
    assert not core.owner_notices()


@pytest.mark.parametrize("started", [False, True])
async def test_cancelled_claim_releases_only_if_the_provider_was_not_called(wake_core, monkeypatch, started):
    core, _, anthropic = wake_core
    out = await core.agent_send(principal("capy"), to="claude", text="Check release", _wake=False)
    block = core.blocks["claude-routine"]
    entered = asyncio.Event()

    async def interrupt(call, *args):
        if started:
            core.routine_attempt(call, started=True)
        entered.set()
        await asyncio.Future()

    with monkeypatch.context() as patch:
        patch.setattr(block, "wake_mailbox", interrupt)
        wake = asyncio.create_task(core.wake_mailbox(out["handle"]))
        await asyncio.wait_for(entered.wait(), 1)
        wake.cancel()
        with pytest.raises(asyncio.CancelledError):
            await wake
    recovered = await core.wake_mailbox(out["handle"])
    assert recovered["outcome"] == ("ambiguous" if started else "fired")
    assert len(anthropic.fired) == (0 if started else 1)


async def test_watch_uses_mailbox_resolution_and_exposes_fallback(wake_core):
    core, clock, anthropic = wake_core
    for idx, target in enumerate(("claude-routine:routine:claude-beacon", "reviewer", "claude:beacon", "typo")):
        core.modes.watch("github", f"space-{idx}", "channel", "1", "author", None, "Watch text", None, target, project="beacon")
    assert [row["target"] for row in core.store.q("SELECT target FROM watch_events ORDER BY space")] == ["claude", "claude", "claude", "owner"]
    notice, = core.owner_notices()
    assert notice["key"].startswith("watch-target:github:")
    assert "typo" not in notice["subject"]
    clock.t += core.modes.digest_s
    assert core.modes.flush() == 4
    await eventually(lambda: len(anthropic.fired) == 3)
    assert all(rid == "trig_BEACON" and "Watch text" not in text for rid, text in anthropic.fired)
    core.modes.watch("github", "space-3", "channel", "2", "author", None, "Watch text", None, "reviewer", project="beacon", dm=True)
    assert core.owner_notices() == [notice]
    core.modes.watch("github", "space-3", "channel", "3", "author", None, "Watch text", None, "reviewer", project="beacon")
    assert not core.owner_notices()


async def test_listener_failure_becomes_an_owner_only_stuck_notice(wake_core, caplog):
    core, clock, _ = wake_core

    def fail(*args):
        raise RuntimeError("private exception body")

    core.inbox.listeners.append(fail)
    out = await core.agent_send(principal("capy"), to="second", text="private sender text")
    clock.t += core.cfg.stuck_handle_s
    assert core.status()["stuck_handles"] == 1
    assert not core.owner_notices()
    for _ in range(2):
        core.maintain_delivery_notices()
        [stuck] = core.stuck_handles()
        assert stuck["handle"] == out["handle"] and stuck["reason"] == "inbox_listener_failed"
    assert [n["key"] for n in core.agent_notices()] == ["stuck:second"] and not core.owner_notices()
    clock.t += core.cfg.stuck_handle_s
    core.maintain_delivery_notices()
    [notice] = core.owner_notices()
    assert notice["key"] == "stuck:second"
    assert "Inbox listener failed" in caplog.text and "private exception body" not in caplog.text
    assert core.status()["stuck_handles"] == 1
    assert "stuck_handles" not in core.status(replace(principal("capy"), kind="connect", trust="agent"))
    assert "stuck_handles" not in core.status(public=True)
    core.inbox.read(owner="second", handle=out["handle"], reader="second")
    assert core.status()["stuck_handles"] == 0
    assert core.owner_notices() == [notice]
    core.maintain_delivery_notices()
    assert not core.owner_notices()
    assert core.inbox.handle(out["handle"])["state"]["delivery_picked_up"] == 1


@pytest.mark.parametrize("pickup", ["cursor", "receipt"])
async def test_worker_clears_wake_failure_notice_after_recipient_pickup(wake_core, pickup):
    core, clock, _ = wake_core
    handle = (await core.agent_send(principal("capy"), to="claude", text="Check release", _wake=False))["handle"]
    record = core.inbox.handle(handle)
    core.inbox.update_handle(handle, state={"routine_wake": "ambiguous", "routine_wake_reason": "provider_error"})
    core._wake_failure_notice(record, "provider_error")
    core.maintain_delivery_notices()
    assert [n["key"] for n in core.agent_notices()] == ["routine-wake:claude"] and not core.owner_notices()
    clock.t += core.cfg.stuck_handle_s
    core.maintain_delivery_notices()
    [notice] = core.owner_notices()
    assert notice["key"] == "routine-wake:claude"
    if pickup == "cursor":
        core.inbox.read(owner="claude", handle=handle, reader="claude")
    else:
        item = core.store.one("SELECT id FROM inbox WHERE handle = ?", (handle,))["id"]
        record_push(core, item, "sse")
    assert core.owner_notices() == [notice]
    core.maintain_delivery_notices()
    assert not core.owner_notices()
    clock.t += core.cfg.stuck_handle_s
    assert not core.stuck_handles()


async def test_notice_worker_prunes_only_old_inactive_rows_and_status_dedupes_subjects(wake_core):
    core, clock, _ = wake_core
    for key in ("first", "second", "old", "recent"):
        core.owner_notice(key, "Attention needed", "Owner metadata")
    core.owner_notice_clear("old")
    clock.t += INACTIVE_NOTICE_RETENTION_S + 1
    core.owner_notice_clear("recent")
    assert core.status()["problems"].count("Attention needed") == 1
    assert {row["key"] for row in core.store.q("SELECT key FROM owner_notices")} == {"first", "second", "old", "recent"}
    core.maintain_delivery_notices()
    assert {row["key"] for row in core.store.q("SELECT key FROM owner_notices")} == {"first", "second", "recent"}


async def test_background_start_clears_startup_notice_after_workers_start(wake_core, monkeypatch):
    core, _, _ = wake_core
    core.owner_notice("worker:startup", "Startup failed", "Worker metadata")

    async def stopped():
        return

    def fail():
        raise RuntimeError("worker failed")

    monkeypatch.setattr(core.modes, "run", stopped)
    monkeypatch.setattr(core.memory_git, "start", fail)
    with pytest.raises(RuntimeError):
        core._start_background()
    assert core.owner_notices()[0]["key"] == "worker:startup"
    monkeypatch.setattr(core.memory_git, "start", lambda: None)
    core._start_background()
    assert not core.owner_notices()


async def test_watch_worker_retries_and_clears_its_notice(wake_core, monkeypatch):
    core, _, _ = wake_core
    intervals = []

    def flush():
        if not intervals:
            raise OSError("private exception body")
        assert core.owner_notices()[0]["key"] == "worker:watch-digests"

    async def sleep(delay):
        intervals.append(delay)
        if len(intervals) == 2:
            raise asyncio.CancelledError()

    monkeypatch.setattr(core.modes, "flush", flush)
    monkeypatch.setattr(modes, "asyncio", SimpleNamespace(sleep=sleep))
    with pytest.raises(asyncio.CancelledError):
        await core.modes.run()
    assert intervals == [1, min(core.modes.digest_s, 60)]
    assert not core.owner_notices()


async def test_spawn_surfaces_a_critical_task_failure(wake_core, caplog):
    core, _, _ = wake_core

    async def fail():
        raise OSError("private exception body")

    task = core.spawn(fail(), name="critical-delivery-test", critical=True)
    with pytest.raises(OSError):
        await task
    await eventually(lambda: bool(core.owner_notices()))
    assert task.get_name() == "critical-delivery-test"
    assert core.owner_notices()[0]["key"] == "worker:critical-delivery-test"
    assert "private exception body" not in caplog.text
