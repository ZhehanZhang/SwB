"""Claude routines: a send to a routine starts a Claude Code session, and its reply comes back tied to the conversation."""

import json
from urllib.parse import urlsplit

import httpx
import pytest
from starlette.testclient import TestClient

from conftest import OWNER, PUBLIC, STATIC_KEY, CIMDHost, Clock, access_verifier, call, default_env, payload, sign_in
from switchboard.app import create_app
from switchboard.config import translate_v1
from switchboard.core import Switchboard
from conftest import base_config

ROUTINE = "trig_01ROUTINE"


class Anthropic:
    def __init__(self, status=200, error="nope"):
        self.status = status
        self.error = error
        self.requests = []

    def handler(self, request):
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status, json={"error": self.error})
        return httpx.Response(200, json={"type": "routine_fire", "claude_code_session_id": "session_01X",
                                         "claude_code_session_url": "https://claude.ai/code/session_01X"})


def build(tmp_path, capy, anthropic, env_extra=None, name="r"):
    cfg = translate_v1(base_config())
    cfg["blocks"]["claude-routine"] = {"use": "claude-routine", "routines": {"claude": {"routine_id": ROUTINE, "token_env": "ROUTINE_TOKEN"}}}
    env = {**default_env(), **(env_extra if env_extra is not None else {"ROUTINE_TOKEN": "sk-ant-oat01-test"})}
    path = tmp_path / f"{name}.yaml"
    import yaml

    path.write_text(yaml.safe_dump(cfg))
    core = Switchboard(path, tmp_path / f"data-{name}", env=env, clock=Clock(),
                       oauth_http=httpx.AsyncClient(transport=httpx.MockTransport(CIMDHost().handler)), access_verifier=access_verifier,
                       destination_options={"capy": {"transport": httpx.MockTransport(capy.handler)},
                                            "claude-routine": {"transport": httpx.MockTransport(anthropic.handler)}})
    client = TestClient(create_app(core), base_url=PUBLIC, follow_redirects=False)
    client.__enter__()
    return core, client


def test_send_to_claude_fires_the_routine_and_the_reply_correlates(tmp_path, capy):
    anthropic = Anthropic()
    core, c = build(tmp_path, capy, anthropic)
    try:
        out = payload(call(c, STATIC_KEY, "send", {"task": "please summarise the deploy log", "to": "claude"}))
        assert out["fired"] and out["session_url"] == "https://claude.ai/code/session_01X" and out["block"] == "claude-routine"
        (req,) = anthropic.requests
        assert str(req.url) == f"https://api.anthropic.com/v1/claude_code/routines/{ROUTINE}/fire"
        assert req.headers["authorization"] == "Bearer sk-ant-oat01-test" and req.headers["anthropic-version"]
        text = json.loads(req.content)["text"]
        handle = out["conversation"]
        assert text.splitlines()[0] == "Capy asks: please summarise the deploy log" and f'reply(conversation="{handle}"' in text
        assert core.inbox.handle(handle)["state"]["routine"]["session_id"] == "session_01X"
        tok = sign_in(c)["access_token"]
        (item,) = payload(call(c, tok, "wait", {"timeout_s": 0}))["items"]
        assert item["handle"] == handle and item["text"] == "please summarise the deploy log"
        back = payload(call(c, tok, "reply", {"conversation": handle, "text": "deploy looks clean"}))
        assert back["in_reply_to"] == handle and back["to"] == "agent:capy"
        (got,) = payload(call(c, STATIC_KEY, "inbox", {"since_cursor": 0}))["items"]
        assert got["text"] == "deploy looks clean" and got["in_reply_to"] == handle and got["from"]["agent"] == "claude"
        routines = [t for t in payload(call(c, STATIC_KEY, "targets"))["targets"] if t["block"] == "claude-routine"]
        assert [(t["kind"], t["id"], t["address"]) for t in routines] == [("routine", "claude", "claude-routine:routine:claude")]
        explicit = payload(call(c, STATIC_KEY, "send", {"task": "Check a follow-up.", "to": "agent:claude"}))
        assert explicit["mailbox"] and explicit["fired"] and len(anthropic.requests) == 2
    finally:
        c.__exit__(None, None, None)


def test_claude_trigger_subject_precedes_body_and_reply_hint(tmp_path, capy):
    anthropic = Anthropic()
    core, client = build(tmp_path, capy, anthropic)
    try:
        out = payload(call(client, STATIC_KEY, "send", {"to": "claude", "title": "Canary review", "task": "Check status."}))
        (req,) = anthropic.requests
        text = json.loads(req.content)["text"]
        assert text.split("\n\n", 2)[:2] == ["Canary review", "Check status."]
        assert text.endswith("your own instructions still apply.")
        assert f'reply(conversation="{out["handle"]}"' in text
        assert core.inbox.handle(out["handle"])["title"] == "Canary review"
    finally:
        client.__exit__(None, None, None)


def test_without_a_token_or_on_failure_the_message_stays_in_the_mailbox(tmp_path, capy):
    for anthropic, env, name in ((Anthropic(), {}, "a"), (Anthropic(status=401), None, "b")):
        core, c = build(tmp_path, capy, anthropic, env, name)
        try:
            out = payload(call(c, STATIC_KEY, "send", {"task": "hello", "to": "claude"}))
            assert out["delivered"] and not out["fired"] and "mailbox" in out["note"]
            tok = sign_in(c)["access_token"]
            assert [i["text"] for i in payload(call(c, tok, "wait", {"timeout_s": 0}))["items"]] == ["hello"]
            assert not core.store.q("SELECT 1 FROM credential_rejections")
            if env == {}:
                assert any("ROUTINE_TOKEN" in p for p in core.blocks["claude-routine"].problems()) and not anthropic.requests
        finally:
            c.__exit__(None, None, None)


def test_the_owners_connected_agents_can_wake_a_routine(tmp_path, capy):
    anthropic = Anthropic()
    core, c = build(tmp_path, capy, anthropic)
    try:
        code = payload(call(c, STATIC_KEY, "connect_code", {"agent": "codex"}))["code"]
        key = c.post("/connect", json={"code": code}).json()["key"]
        assert payload(call(c, key, "send", {"task": "check the build", "to": "claude"}))["fired"]
        assert len(anthropic.requests) == 1
    finally:
        c.__exit__(None, None, None)


def replacement_notice(core):
    notice, = [item for item in core.inbox.read(owner="capy", since=0, advance=False)["items"] if item.get("for_owner")]
    return notice["text"], notice["text"].splitlines()[-1]


def test_stored_claude_rejection_notifies_once_and_rotates_through_the_owner_claim(tmp_path, capy):
    anthropic = Anthropic(401)
    core, client = build(tmp_path, capy, anthropic)
    token = "sk-ant-test-stored-credential"
    replacement = "sk-ant-test-rotated-credential"
    try:
        block = core.blocks["claude-routine"]
        block.add(fire="trig_STORED", token=token, project=None, name="stored", agent="claude", actor="test",
                  title="Stored routine", primary=True)
        args = {"to": "claude-routine:routine:stored", "task": "Check the routine."}
        for _ in range(2):
            out = payload(call(client, STATIC_KEY, "send", args))
            assert out["delivered"] and not out["fired"] and "/routines/claim/" not in out["note"]
        notice, link = replacement_notice(core)
        assert link.startswith(f"{PUBLIC}/routines/claim/")
        assert token not in notice
        assert len(core.store.q("SELECT 1 FROM routine_claims")) == 1
        assert len(core.store.q("SELECT 1 FROM audit WHERE action = 'credential_rejected'")) == 1
        status = core.status()
        assert any("stored" in step and "credential" in step for step in status["next_steps"])
        assert token not in json.dumps(status) and link not in json.dumps(status)

        anthropic.status = 200
        assert payload(call(client, STATIC_KEY, "send", args))["fired"]
        assert not any("credential" in step or "enter a Claude routine token" in step for step in core.status()["next_steps"])
        anthropic.status = 401
        assert not payload(call(client, STATIC_KEY, "send", args))["fired"]
        assert replacement_notice(core)[1] == link

        path = urlsplit(link).path
        assert client.get(path).status_code == 303
        page = client.get(path, headers=OWNER)
        assert page.status_code == 200 and token not in page.text
        csrf = page.text.split('name="csrf" value="', 1)[1].split('"', 1)[0]
        assert client.post(path, headers=OWNER, data={"csrf": csrf, "token": "invalid"}).status_code == 400
        assert block.token(block.routines()["stored"]) == token
        assert client.post(path, headers=OWNER, data={"csrf": csrf, "token": replacement}).status_code == 200
        assert client.get(path, headers=OWNER).status_code == 410
        routine = block.routines()["stored"]
        assert (routine["title"], routine["project"], routine["primary"]) == ("Stored routine", None, True)
        assert block.token(routine) == replacement
        assert not any("stored" in step and "credential" in step for step in core.status()["next_steps"])
        anthropic.status = 200
        assert payload(call(client, STATIC_KEY, "send", args))["fired"]
        assert anthropic.requests[-1].headers["authorization"] == f"Bearer {replacement}"
    finally:
        client.__exit__(None, None, None)


def test_claude_replacement_claim_cannot_overwrite_a_new_version(tmp_path, capy):
    core, client = build(tmp_path, capy, Anthropic(401))
    try:
        block = core.blocks["claude-routine"]
        details = {"fire": "trig_STORED", "project": None, "name": "stored", "agent": "claude", "actor": "test"}
        token = "sk-ant-test-stored-credential"
        block.add(token=token, **details)
        assert not payload(call(client, STATIC_KEY, "send", {"to": "stored", "task": "Check the routine."}))["fired"]
        _, link = replacement_notice(core)
        path = urlsplit(link).path
        page = client.get(path, headers=OWNER)
        csrf = page.text.split('name="csrf" value="', 1)[1].split('"', 1)[0]
        replacement = "sk-ant-test-newer-credential"
        block.add(token=replacement, replace=True, **{**details, "fire": "trig_NEWER"})
        assert client.post(path, headers=OWNER, data={"csrf": csrf, "token": token}).status_code == 410
        routine = block.routines()["stored"]
        assert routine["routine_id"] == "trig_NEWER" and block.token(routine) == replacement
        assert not any("stored" in step and "credential" in step for step in core.status()["next_steps"])
    finally:
        client.__exit__(None, None, None)


@pytest.mark.parametrize(("status", "error", "rejected", "attempts"), [
    (401, "invalid token", True, 1),
    (403, "permission denied", False, 1),
    (403, "this project is paused", False, 2),
    (404, "missing routine", False, 1),
    (429, "rate limited", False, 1),
    (500, "upstream error", False, 1),
])
def test_claude_configured_claim_only_reports_definitive_auth_rejection(tmp_path, capy, status, error, rejected, attempts):
    anthropic = Anthropic(status, error)
    core, client = build(tmp_path, capy, anthropic, env_extra={})
    try:
        core.claims.save_secret("ROUTINE_TOKEN", "sk-ant-test-claim-backed")
        out = payload(call(client, STATIC_KEY, "send", {"to": "claude", "task": "Check the routine."}))
        assert out["delivered"] and not out["fired"]
        assert len(anthropic.requests) == attempts
        assert bool(core.store.q("SELECT 1 FROM credential_rejections")) is rejected
        if rejected:
            _, link = replacement_notice(core)
            assert link.startswith(f"{PUBLIC}/claim/")
            assert core.claims.inspect(link.rsplit("/", 1)[-1]) == "ROUTINE_TOKEN"
    finally:
        client.__exit__(None, None, None)
