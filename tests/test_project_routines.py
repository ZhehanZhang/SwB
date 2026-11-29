"""Project routines: a Claude Project's API-triggered task answers for one switchboard project, a general routine for the
rest, the mailbox when neither exists. Registered from the config, the root page or routine_add."""

import asyncio
import json

import httpx
import pytest
import yaml
from starlette.testclient import TestClient

from conftest import OWNER, PUBLIC, FakeCapy, STATIC_KEY, CIMDHost, Clock, access_verifier, base_config, call, default_env, error_text, payload, principal, sign_in, beacon
from switchboard.__main__ import cli_main
from switchboard.app import create_app
from switchboard.config import translate_v1
from switchboard.core import Switchboard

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


async def test_direct_send_reply_and_forward_wake_once_except_self_owner_and_session(amake):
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
    assert owner["delivered"] and "fired" not in owner
    assert not (await core.wake_mailbox(owner["handle"]))["fired"]
    self_send = await core.agent_send(claude, to="claude", text="Self", allow_self=True)
    self_reply = await core.verb(claude, "reply", self_send["handle"], text="Self answer")
    assert self_send["delivered"] and self_reply["delivered"] and "fired" not in self_reply
    session = await core.agent_send(capy, to="claude", text="Existing session", _session_target="local:session:abc")
    assert not session["mailbox"] and not (await core.wake_mailbox(session["handle"]))["fired"]
    assert len(anthropic.fired) == 3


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
