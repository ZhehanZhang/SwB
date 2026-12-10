import json
from base64 import urlsafe_b64encode
from hashlib import sha256
from urllib.parse import urlparse

import httpx
import jwt
import pytest

from conftest import OWNER, STATIC_KEY, base_config, call, default_env, payload, principal
from test_local_block import REPORT, device, emit
from switchboard.blocks.cloud_session import PRESETS

KEY = "fixture-cloud-credential"
BB = "https://bb.example.com"
PARADEV_RELAY = "https://workspace-1-8000.sandbox.supersetusercontent.com"
REGISTRATION = {
    "factory": {"account": "environment-1"},
    "github-copilot": {"account": "octo/example"},
    "paradev": {"account": "org-1", "workspace": "workspace-1", "provider": "claude"},
    "bb": {"url": BB, "workspace": "project-1", "provider": "codex"},
}


class Provider:
    def __init__(self, app):
        self.app = app
        self.requests = []
        self.prompts = []
        self.fault = None
        self.relay_url = PARADEV_RELAY
        self.proofs = set()
        self.public_key = None

    def _prove(self, request, *, token=False, renew=False):
        proof = request.headers["dpop"]
        jwk = jwt.get_unverified_header(proof)["jwk"]
        key = jwt.PyJWK.from_dict(jwk).key
        if self.public_key is None:
            self.public_key = jwk
        assert jwk == self.public_key
        claims = jwt.decode(proof, key=key, algorithms=["ES256"])
        assert claims["htu"] == str(request.url) and claims["htm"] == request.method
        assert claims["jti"] not in self.proofs
        self.proofs.add(claims["jti"])
        if token:
            assert request.headers["authorization"] == "DPoP bb-token"
        if token and not renew:
            digest = urlsafe_b64encode(sha256(b"bb-token").digest()).rstrip(b"=").decode()
            assert claims["ath"] == digest
        else:
            assert "ath" not in claims

    def __call__(self, request):
        self.requests.append((request.method, str(request.url)))
        if self.fault == "offline":
            raise httpx.ConnectError("offline", request=request)
        if self.fault == "ambiguous":
            raise httpx.ReadTimeout("ambiguous", request=request)
        if self.fault == "rejected":
            return httpx.Response(403)
        body = json.loads(request.content) if request.content else {}
        url = request.url
        if self.app == "bb":
            assert url.host == "bb.example.com"
            assert KEY not in request.headers.get("Authorization", "")
            if url.path == "/api/v1/access/pairings/redeem":
                self._prove(request)
                assert body == {"kind": "device", "code": KEY, "label": "SwB bb"}
                return httpx.Response(200, json={"kind": "device", "accessToken": "bb-token", "accessTokenExpiresAt": 0})
            if url.path == "/api/v1/access/token":
                self._prove(request, token=True, renew=True)
                return httpx.Response(200, json={"accessToken": "bb-token", "accessTokenExpiresAt": 4_000_000_000_000})
            self._prove(request, token=True)
            if request.method == "GET":
                assert url.path == "/api/v1/threads/thread-1"
                return httpx.Response(200, json={"id": "thread-1", "projectId": "project-1"})
            assert request.headers["idempotency-key"]
            self.prompts.append(body["input"][0]["text"])
            if url.path == "/api/v1/threads":
                assert body["projectId"] == "project-1" and body["providerId"] == "codex"
                assert body["environment"] == {"type": "project-default"}
                return httpx.Response(201, json={"id": "thread-1"})
            assert url.path == "/api/v1/threads/thread-1/send" and body["mode"] == "queue-if-active"
            return httpx.Response(200, json={"ok": True, "delivery": "queued"})

        if self.app == "paradev":
            if url.host == "api.superset.sh":
                assert url.path == "/api/trpc/cloudWorkspace.access"
                assert body["json"] == {"id": "workspace-1", "wake": True}
                assert request.headers["x-api-key"] == f"sk_live_{KEY}"
                assert request.headers["x-superset-organization-id"] == "org-1"
                assert "Authorization" not in request.headers
                result = {"url": self.relay_url, "token": "workspace-ticket"}
            else:
                assert str(url).startswith(self.relay_url + "/trpc/")
                assert request.headers["authorization"] == "Bearer workspace-ticket"
                assert "x-api-key" not in request.headers and "x-superset-organization-id" not in request.headers
                data = body["json"]
                assert data["workspaceId"] == "workspace-1"
                if url.path.endswith("/agents.run"):
                    assert data["agent"] == "claude"
                    self.prompts.append(data["prompt"])
                    result = {"kind": "terminal", "sessionId": "terminal-1"}
                else:
                    assert url.path.endswith("/terminal.send") and data["terminalId"] == "terminal-1" and data["submit"]
                    self.prompts.append(data["text"])
                    result = {"submitted": True, "terminalId": "terminal-1"}
            return httpx.Response(200, json={"result": {"data": {"json": result}}})

        assert request.headers["authorization"] == f"Bearer {KEY}"
        self.prompts.append(body["prompt"])
        if self.app == "factory":
            assert str(url) == "https://api.factory.ai/api/v0/droid/execute"
            expected = {"kind": "environment", "environmentId": "environment-1"} if len(self.prompts) == 1 else {
                "kind": "session", "sessionId": "session-1"}
            assert body["target"] == expected
            return httpx.Response(202, json={"sessionId": "session-1", "computerId": "computer-1", "messageId": "message-1"})
        assert str(url) == "https://api.github.com/agents/repos/octo/example/tasks"
        assert request.headers["X-GitHub-Api-Version"] == "2022-11-28"
        assert body["create_pull_request"] is False
        return httpx.Response(201, json={"id": f"task-{len(self.prompts)}"})


def setup(make, app, *, existing_token=None):
    extra = {PRESETS[app]["secret"]: existing_token} if existing_token else {}
    core, client = make(base_config(version=2, blocks={"mcp": {}}), {**default_env(), **extra})
    provider = Provider(app)
    core.destination("cloud-session").transport = httpx.MockTransport(provider)
    code = core.connections.mint(agent=app, project=None, client=None, by="owner")["code"]
    return core, client, provider, core.connections.redeem(code)["key"]


def register(client, app, agent_key):
    out = payload(call(client, agent_key, "cloud_session_register", {"app": app, **REGISTRATION[app]}))
    step, = out["next"]
    return step


def approve(client, step, token):
    path = urlparse(step["link"]).path
    page = client.get(path, headers=OWNER)
    assert page.status_code == 200
    csrf = page.text.split('name="csrf" value="', 1)[1].split('"', 1)[0]
    return client.post(path, data={"csrf": csrf, "token": token}, headers=OWNER)


@pytest.mark.parametrize("app", REGISTRATION)
def test_connect_approve_wake_follow_up_and_reply(make, app):
    core, client, provider, agent_key = setup(make, app)
    step = register(client, app, agent_key)
    assert app not in core.destination("cloud-session").sessions()
    assert not provider.requests
    assert approve(client, step, f"sk_live_{KEY}" if app == "paradev" else KEY).status_code == 200
    assert core.registrations.status(step["pending"]) == "approved"

    sessions = {"factory": ["session-1"] * 2, "github-copilot": ["task-1", "task-2"],
                "paradev": ["terminal-1"] * 2, "bb": ["thread-1"] * 2}
    for index, session in enumerate(sessions[app], start=1):
        sent = payload(call(client, STATIC_KEY, "send", {"to": f"agent:{app}", "task": f"Message {index}"}))
        conversation = sent["conversation"]
        assert sent["fired"] is True and sent["session"] == session
        text = provider.prompts[-1]
        assert f"Message {index}" in text and f'reply(conversation="{conversation}"' in text
        assert "memory_search" in text and "memory_write" in text and "also save to or read SwB project memory" in text
        answer = payload(call(client, agent_key, "reply", {"conversation": conversation, "text": f"Answer {index}", "final": True}))
        assert answer["delivered"] is True
        assert any(item.get("in_reply_to") == conversation and item["text"] == f"Answer {index}"
                   for item in payload(call(client, STATIC_KEY, "inbox", {"since_cursor": 0}))["items"])
    assert len(provider.prompts) == 2
    assert core.destination("cloud-session").sessions()[app]["session"] == ("" if app == "github-copilot" else sessions[app][-1])


def test_new_copilot_repository_always_needs_approval(make):
    core, client, provider, agent_key = setup(make, "github-copilot", existing_token=KEY)
    step = register(client, "github-copilot", agent_key)
    assert "octo/example" in step["do"]
    assert "github-copilot" not in core.destination("cloud-session").sessions()
    assert approve(client, step, "approve").status_code == 200
    assert "github-copilot" in core.destination("cloud-session").sessions()
    assert not provider.requests


def test_bb_failed_pairing_does_not_activate_the_agent(make):
    core, client, provider, agent_key = setup(make, "bb")
    step = register(client, "bb", agent_key)
    provider.fault = "rejected"
    assert approve(client, step, KEY).status_code == 400
    assert "bb" not in core.destination("cloud-session").sessions()
    assert core.registrations.status(step["pending"]) == "expired"


def test_paradev_does_not_send_the_ticket_to_another_host(make):
    _, client, provider, agent_key = setup(make, "paradev")
    provider.relay_url = "https://workspace.sandbox.supersetusercontent.com.example.com"
    assert approve(client, register(client, "paradev", agent_key), f"sk_live_{KEY}").status_code == 200
    sent = payload(call(client, STATIC_KEY, "send", {"to": "agent:paradev", "task": "Start work."}))
    assert sent["fired"] is False
    assert provider.requests == [("POST", "https://api.superset.sh/api/trpc/cloudWorkspace.access")]


@pytest.mark.parametrize(("fault", "fallback"), [("offline", True), ("ambiguous", False), ("rejected", False)])
async def test_only_unreachable_api_uses_paired_companion(amake, monkeypatch, fault, fallback):
    core, _ = await amake(config=base_config(version=2, blocks={"mcp": {}}))
    core.connections.redeem(core.connections.mint(agent="paradev", project=None, client=None, by="owner", local_tool=True)["code"])
    block = core.destination("cloud-session")
    block.save("paradev", "paradev", "terminal-1", "org-1", None, None, None, "workspace-1", None)
    core.claims.save_secret(PRESETS["paradev"]["secret"], f"sk_live_{KEY}")
    provider = Provider("paradev")
    block.transport = httpx.MockTransport(provider)
    calls = []

    async def invoke(companion, capability, action, args, **kwargs):
        calls.append((capability, action, args))
        await emit(core, linked, "ade.reply", {**args, "text": "Companion answer."})

    monkeypatch.setattr(core.companions, "invoke", invoke)
    async with device(core, "ade") as linked:
        await emit(core, linked, "ade.session", {**REPORT, "harness": "paradev", "session": "terminal-1"})
        sender = principal()
        sent = await core.send(sender, to="agent:paradev", task="First message")
        assert sent["fired"] is True and not calls
        provider.fault = fault
        sent = await core.send(sender, to="agent:paradev", task="Second message")
        assert sent["fired"] is fallback
        if fallback:
            capability, action, args = calls[0]
            assert (capability, action, args["session"]) == ("ade", "prompt", "terminal-1")
            assert args["conversation"] == sent["conversation"]
            assert "memory_search" in args["text"]
            replies = core.mailbox_replies(sent["conversation"], sender.source)
            assert len(replies) == 1 and "Companion answer." in replies[0]["text"]
        else:
            assert not calls
