from __future__ import annotations

import asyncio
import json
import re
from dataclasses import replace
from urllib.parse import urlsplit

import httpx
import pytest
import yaml

from conftest import CAPY_KEY, OWNER, PUBLIC, STATIC_KEY, base_config, call, default_env, error_text, payload, rpc, sign_in
from switchboard.auth import Principal
from switchboard.blocks.capy.api import CapyAPI
from switchboard.blocks.conductor import CONFIG_EXAMPLE
from switchboard.core import Switchboard
from switchboard.doc_links import docs_version



def approve(client, link, value="approve", status=200):
    path = urlsplit(link).path
    page = client.get(path, headers=OWNER)
    csrf = page.text.split('name="csrf" value="', 1)[1].split('"', 1)[0]
    form = {"csrf": csrf, "token": value, **({"owner_key": STATIC_KEY} if 'name="owner_key"' in page.text else {})}
    assert client.post(path, data=form, headers=OWNER).status_code == status

def connect(client, what, **kw):
    result = call(client, STATIC_KEY, "connect", {"what": what, **kw})
    assert not result.get("isError"), result
    return payload(result)


def test_connect_schema_and_unknown_kinds(make):
    _, client = make(config=base_config(version=2, blocks={"mcp": {}}))
    tools = rpc(client, STATIC_KEY, "tools/list").json()["result"]["tools"]
    tool = next(t for t in tools if t["name"] == "connect")
    assert tool["title"] == "Connect to SwB"
    assert "call connect first" in tool["description"]
    assert "until complete is true" in tool["description"]
    assert set(tool["inputSchema"]["properties"]) == {"what", "project", "choose"}
    out = connect(client, "unknown")
    assert out["what"] == "unknown"
    assert out["complete"] is False
    assert out["kinds"] == ["agent-of-empires", "agent-tool", "amp", "antigravity-cli", "antigravity-cloud",
                            "capy-captain", "chatgpt", "claude", "claude-project", "cline", "cloudflare", "cmux",
                            "coding-agent", "conductor", "cursor", "discord", "dots", "fx", "github", "github-copilot",
                            "grok", "grok-bot", "happy", "herdr", "imessage", "kiro", "lark", "maestro", "matrix",
                            "mcp-client", "muse", "muse-code", "omp", "openclaw", "orca", "paseo", "pi", "slack",
                            "telegram", "vibe-kanban", "webhook", "wechat"]


@pytest.mark.parametrize(("kind", "cap"), [
    ("herdr", "herdr"), ("cmux", "ade"), ("agent-of-empires", "ade"), ("paseo", "ade"), ("happy", "happy"),
])
def test_connect_local_api_approval_turns_on_driver(make, kind, cap):
    core, client = make(config=base_config(version=2, blocks={"mcp": {}}))
    first = connect(client, kind)
    assert first["guide"]["prompt"] == f"setup-{kind}"
    assert not first["complete"]
    approval = first["next"][0]["link"]
    assert urlsplit(approval).hostname == urlsplit(PUBLIC).hostname
    assert not core._on_demand["local"].driver_approved(kind)
    approve(client, approval)
    assert core.blocks["local"].driver_approved(kind)
    out = connect(client, kind)
    assert not out["complete"]
    assert any(step.get("snippet", "").endswith(f"--cap {cap}") for step in out["next"])
    assert all("link" not in step for step in out["next"])
    page = client.get("/api/agents/setup", headers=OWNER)
    assert page.json()["local_drivers"] == [kind]
    assert f'connect(what="{kind}")' in page.json()["prompts"][kind]


@pytest.mark.parametrize("kind", ["agent-of-empires", "paseo"])
def test_connect_local_api_credentials_are_claimed_per_device(make, monkeypatch, kind):
    core, client = make(config=base_config(version=2, blocks={"mcp": {}}))
    approve(client, connect(client, kind)["next"][0]["link"])
    wanted, other = "cmp_" + "1" * 24, "cmp_" + "2" * 24
    monkeypatch.setattr(core.companions, "list", lambda: [
        {"id": ident, "capabilities": ["ade"]} for ident in (wanted, other)
    ])
    out = connect(client, kind, choose={"credential": True, "companion": wanted})
    credential = "test-daemon-credential"
    approve(client, out["next"][0]["link"], credential)
    local = core.blocks["local"]
    wanted_device = Principal("companion", f"companion:{wanted}", "companion")
    other_device = Principal("companion", f"companion:{other}", "companion")
    assert asyncio.run(local._driver_settings(wanted_device, {}))[kind] == {"credential": credential}
    assert asyncio.run(local._driver_settings(other_device, {}))[kind] == {}
    assert credential not in client.get("/api/agents/setup", headers=OWNER).text


def test_conductor_connect_offers_config_and_private_cloud_claim(make):
    cfg = base_config(version=2, blocks={"mcp": {}, "conductor": {"enabled": False}})
    core, client = make(config=cfg)
    assert "conductor" not in core.blocks
    out = connect(client, "conductor")
    [approve] = [step for step in out["next"] if "link" in step]
    assert approve["by"] == "person" and "Conductor" in approve["do"]
    assert not any("yaml" in step["do"].lower() or "restart" in step["do"].lower() for step in out["next"])
    assert any(step.get("call", {}).get("arguments") == {"what": "conductor"} for step in out["next"])

    cfg["blocks"]["conductor"] = {"use": "conductor", "enabled": True, **CONFIG_EXAMPLE}
    core, client = make(config=cfg)
    assert not core.blocks["conductor"].online
    out = connect(client, "conductor")
    [claim] = [step for step in out["next"] if "link" in step]
    assert claim["by"] == "person" and claim["optional"]
    assert "Conductor API key" in claim["do"]
    [check] = [step for step in out["next"]
               if step.get("call") == {"tool": "targets", "arguments": {"block": "conductor"}}]
    assert out["next"].index(check) > out["next"].index(claim) and "result" in check["do"]
    path = urlsplit(claim["link"]).path
    assert client.get(path).status_code == 303
    page = client.get(path, headers=OWNER)
    csrf = re.search(r'name="csrf" value="([^"]+)"', page.text)[1]
    key = "fixture-conductor-key"
    response = client.post(path, data={"csrf": csrf, "token": key}, headers=OWNER)
    assert response.status_code == 200 and key not in response.text
    assert core.blocks["conductor"].online
    out = connect(client, "conductor")
    assert "Conductor API key is configured." in out["done"]
    assert any(step.get("call") == {"tool": "targets", "arguments": {"block": "conductor"}}
               and "result" in step["do"] for step in out["next"])
    assert not any("link" in step for step in out["next"])
    assert key not in json.dumps(out)


def test_connect_uses_chosen_dot_in_the_config_snippet(make):
    core, client = make(config=base_config(version=2, blocks={"mcp": {}}))
    approval, _ = connect(client, "dots", choose={"dot": "Research Dot"})["next"]
    approve(client, approval["link"])
    assert core.blocks["dots"].delivery == "mailbox"
    added = connect(client, "dots", choose={"dot": "Research Dot"})
    assert added["target"] == "dots:dot:research-dot"


def test_connect_lark_offers_the_requested_domain_and_owner_console(make):
    env = {"SWITCHBOARD_KEY_OWNER": STATIC_KEY}
    cfg = base_config(version=2, blocks={"mcp": {}})
    _, client = make(config=cfg, env=env)
    core, client = make(config=cfg, env=env)
    result = connect(client, "lark", choose={"domain": "feishu"})
    assert result["guide"] == {"prompt": "setup-lark", "resource": "swb://setup/lark"}
    approve(client, result["next"][0]["link"])
    assert core.blocks["lark"].config["domain"] == "feishu"
    assert connect(client, "lark")["next"][0]["link"] == PUBLIC + "/connections/lark"
@pytest.mark.parametrize("explicit_blocks", [False, True])
def test_connect_matrix_requests_a_homeserver_and_configures_the_block(make, explicit_blocks):
    cfg = {"version": 2, "public_url": PUBLIC}
    if explicit_blocks:
        cfg["blocks"] = {"mcp": {}, "matrix": {"enabled": False}}
    env = {"SWITCHBOARD_KEY_OWNER": STATIC_KEY}
    core, client = make(config=cfg, env=env)
    core.projects.create(slug="matrix-testing", name="Matrix testing")
    out = connect(client, "matrix", project="matrix-testing")
    assert out["complete"] is False
    [ask] = out["next"]
    assert ask["by"] == "you"
    assert ask["call"] == {"tool": "connect", "arguments": {
        "what": "matrix", "choose": {"homeserver": "<Matrix homeserver HTTPS URL>"}, "project": "matrix-testing",
    }}

    configure, _ = connect(client, "matrix", project="matrix-testing",
                                 choose={"homeserver": "https://matrix.example.test/"})["next"]
    client.portal.call(core.registrations.approved, "SWB_REGISTER_" + configure["pending"])
    assert core.blocks["matrix"].config["homeserver"] == "https://matrix.example.test"
    assert core.blocks["matrix"].config["project"] == "matrix-testing"
    active = connect(client, "matrix")
    assert active["complete"] is False and any(str(step.get("link", "")).startswith(f"{PUBLIC}/claim") for step in active["next"]), active



def test_connected_matrix_sets_main_with_chat_routing(make, monkeypatch):
    cfg = base_config(version=2, blocks={"mcp": {}, "matrix": {
        "homeserver": "https://matrix.example.test", "connect": False,
        "spaces": {"home": {"owner_ids": ["@owner:matrix.example.test"]}},
    }})
    core, client = make(cfg, env={"SWITCHBOARD_KEY_OWNER": STATIC_KEY, "SWB_KEY_CLAUDE": "fixture-matrix-agent-key",
                                 "MATRIX_BOT_TOKEN": "fixture-matrix-bot-token"})
    monkeypatch.setattr(core.blocks["matrix"], "connected", lambda: True)
    args = {"what": "matrix"}
    [step] = connect(client, **args)["next"]
    assert step["do"] == "Ask the owner which agent answers here. Set it with chat_main_set."
    assert step["call"]["tool"] == "chat_main_set"
    assert step["call"]["arguments"] == {"block": "matrix", "space": "home", "chat": "", "target": "<chosen target>"}
    assert any(choice["slug"] == "claude" for choice in step["choices"])
    payload(call(client, STATIC_KEY, "chat_main_set", {**step["call"]["arguments"], "target": "claude"}))
    assert connect(client, **args)["next"] == []


@pytest.mark.parametrize("homeserver", [42, "http://matrix.example.test", "https://user:pass@matrix.example.test",
                                        "https://matrix.example.test?extra=value"])
def test_connect_matrix_rejects_bad_homeserver(make, homeserver):
    _, client = make(config=base_config(version=2, blocks={"mcp": {}}))
    result = call(client, STATIC_KEY, "connect", {"what": "matrix", "choose": {"homeserver": homeserver}})
    assert "Matrix homeserver must be an HTTPS URL" in error_text(result)


def test_connect_checks_the_chosen_dot_in_an_enabled_mailbox_block(make):
    cfg = base_config(version=2, blocks={"mcp": {}, "dots": {"delivery": "mailbox", "dots": {
        "first-dot": {"mailbox": "chatgpt"}, "second-dot": {"mailbox": "research-helper"},
    }}})
    core, client = make(config=cfg)
    core.auth._issue("fixture-client", core.cfg.resource, "chatgpt")

    assert connect(client, "dots", choose={"dot": "First Dot"})["state"] == "connected"
    [step] = connect(client, "dots", choose={"dot": "Second Dot"})["next"]
    assert step["by"] == "person" and "dot mailbox" in step["do"]
    third = connect(client, "dots", choose={"dot": "Third Dot"})
    assert third["state"] == "connected" and third["target"] == "dots:dot:third-dot" and third["server"] == PUBLIC
    assert core.store.one("SELECT mailbox FROM dot_targets WHERE slug = 'third-dot'")["mailbox"] == "chatgpt"


@pytest.mark.parametrize(("kind", "menu"), [
    ("chatgpt", "https://chatgpt.com/plugins"), ("claude", "Customize > Connectors"), ("grok", "grok.com > Connectors"),
])
def test_connect_hosted_clients(make, kind, menu):
    _, client = make()
    out = connect(client, kind)
    assert out["done"] == [f"MCP URL: {PUBLIC}/mcp.", "OAuth sign-in: available."]
    [step] = out["next"]
    assert step["by"] == "person" and menu in step["do"]
    assert f"{PUBLIC}/mcp" in step["do"] and "OAuth" in step["do"]


@pytest.mark.parametrize("kind", ["claude", "chatgpt", "grok", "muse"])
def test_connect_hosted_clients_require_https_even_with_local_oauth(make, kind):
    core, client = make(config=base_config(public_url="http://localhost:8000", version=2, blocks={"mcp": {}, "grok-routine": {}}))
    assert core.cfg.owner_sign_in
    out = connect(client, kind)
    [step] = out["next"]
    assert step["by"] == "person"
    assert "use a named Cloudflare Tunnel with a fixed hostname" in step["do"]
    assert f"https://swb.one/docs/v{docs_version()}/cloudflare#named-tunnel" in step["do"]
    assert "owner sign-in" not in step["do"]
    assert step == connect(client, "grok-bot")["next"][0]
    assert "localhost" not in json.dumps(out)
    assert "http://localhost:8000/mcp" in connect(client, "mcp-client")["done"][0]


def test_connect_hosted_resume_after_oauth_sign_in(make):
    _, client = make()
    tokens = sign_in(client)
    out = connect(client, "claude")
    assert out["state"] == "connected" and out["next"] == []
    assert tokens["access_token"] not in json.dumps(out) and tokens["refresh_token"] not in json.dumps(out)


def test_connect_pairing_resume(make):
    core, client = make()
    [choose] = connect(client, "mcp-client")["next"]
    assert choose["by"] == "you" and choose["call"]["tool"] == "connect"
    choice = {"agent": "local-script"}
    out = connect(client, "mcp-client", choose=choice)
    [step] = out["next"]
    assert step["by"] == "person" and f"POST {PUBLIC}/connect" in step["do"]
    code = re.search(r'"code":"([A-Z0-9-]+)"', step["do"])[1]
    assert "Bearer <key>" in step["do"] and STATIC_KEY not in json.dumps(out)
    assert core.audit.recent(action="connect_mcp-client")
    assert not any(code in json.dumps(row) for row in core.audit.recent())
    key = client.post("/connect", json={"code": code}).json()["key"]
    assert key not in json.dumps(out)
    assert client.post("/connect", json={"code": code}).status_code == 400
    assert connect(client, "mcp-client", choose=choice)["state"] == "connected"


@pytest.mark.parametrize("restriction", [
    {"scopes": ()}, {"scopes": ("*",)}, {"tools": ("connect",)}, {"targets": ("*",)}, {"kind": "connect"}, {"trust": "known"},
])
def test_connect_read_only_for_every_limited_principal(make, monkeypatch, restriction):
    cfg = base_config(version=2, blocks={"mcp": {}, "capy": {}, "claude-routine": {}, "github": {}})
    core, client = make(config=cfg)
    principal = replace(Principal("owner", "key:owner", "key"), **restriction)
    monkeypatch.setattr(core.auth, "verify_bearer", lambda _token: principal)
    requests = {
        "mcp-client": {"agent": "local-script"},
        "capy-captain": {"captain": "Example Captain"},
        "claude-project": {"fire_url": "trig_123456789", "claude_project": "Example", "project": "example"},
        "github": {},
        "telegram": {},
    }
    for kind, choose in requests.items():
        out = connect(client, kind, choose=choose)
        assert out["next"] and all(step["by"] == "person" and "link" not in step and "call" not in step for step in out["next"])
        assert CAPY_KEY not in json.dumps(out)
    assert core.routes.list() == []
    assert not core.store.q("SELECT 1 FROM connect_codes")
    assert not core.store.q("SELECT 1 FROM routine_claims")
    assert not core.store.q("SELECT 1 FROM secrets")


def test_block_status_and_token_setup(make, monkeypatch):
    cfg = base_config(version=2, blocks={
        "mcp": {},
        "capy": {},
        "claude-routine": {},
        "slack": {"workspaces": {"example": {"team_id": "T0123ABCD", "identities": {"bot": {"token_env": "SLACK_EXAMPLE_BOT_TOKEN"}}}}},
        "github": {},
        "dots": {"workspace": "other"},
    })
    env = {"SWITCHBOARD_KEY_CAPY": STATIC_KEY}
    core, client = make(config=cfg, env=env)

    async def offline(kind, token):
        assert kind == "slack_bot" and token.startswith("xoxb-")
        return None

    monkeypatch.setattr(core.blocks["slack"], "claim_auth_check", offline)
    status = core.status()
    assert status["blocks"]["mcp"]["next_step"] is None
    for name, hint in {"capy": "key", "claude-routine": "routine", "slack": "SLACK_EXAMPLE_BOT_TOKEN",
                       "github": "webhook secret", "dots": "Slack workspace"}.items():
        step = status["blocks"][name]["next_step"]
        assert hint in step and step in status["next_steps"]
    for kind in ("slack", "github"):
        [step] = connect(client, kind)["next"]
        assert step["by"] == "person" and step["link"].startswith(f"{PUBLIC}/claim/")
        assert step["do"] == status["blocks"][kind]["next_step"]
        token = ("xoxb-" if kind == "slack" else "") + "test-token-kept-out-of-output"
        page = client.get(step["link"], headers=OWNER)
        csrf = re.search(r'name="csrf" value="([^"]+)"', page.text)[1]
        saved = client.post(step["link"], headers=OWNER, data={"csrf": csrf, "token": token})
        assert saved.status_code == 200 and token not in saved.text
        out = connect(client, kind)
        assert "Restart SwB" not in json.dumps(out["next"])
        assert "present" in out["done"][0] and token not in json.dumps(out)
    assert "Slack workspace" in connect(client, "dots")["next"][0]["do"]
    assert "dots" in connect(client, "unrecognized")["kinds"]


def test_slack_connect_names_every_credential_on_the_grouped_form(make):
    _, client = make(base_config(version=2, blocks={"mcp": {}, "slack": {"workspaces": {
        "example": {"team_id": "T0123ABCD", "intake": "socket", "app_token_env": "EXAMPLE_APP",
                    "identities": {"bot": {"token_env": "EXAMPLE_BOT"}, "user": {"token_env": "EXAMPLE_USER"}}},
    }}}))

    step, = connect(client, "slack")["next"]
    assert step["by"] == "person" and "Slack workspace example" in step["do"]
    page = client.get(step["link"], headers=OWNER)
    assert page.status_code == 200
    for label, name in (("Bot token", "EXAMPLE_BOT"), ("User token", "EXAMPLE_USER"), ("App-level token", "EXAMPLE_APP")):
        assert f"{label} ({name})" in step["do"]
        assert f">{label}</label>" in page.text and f'name="{name}"' in page.text


def test_legacy_slack_app_icon_does_not_add_a_manual_upload_step(make):
    _, client = make(config=base_config(version=2, blocks={"mcp": {}, "slack": {"app_icon": "swb.png"}}))
    status = payload(call(client, STATIC_KEY, "switchboard_status"))
    assert "manual_steps" not in status["destinations"]["slack"]


def test_status_missing_oauth_and_missing_github_routes(make):
    cfg = {"version": 2, "blocks": {"mcp": {}, "github": {}}}
    secret = "local-webhook-test-value"
    core, client = make(config=cfg, env={**default_env(), "GITHUB_WEBHOOK_SECRET": secret})
    status = payload(call(client, STATIC_KEY, "switchboard_status"))
    assert status["blocks"]["mcp"]["next_step"] is None
    assert status["blocks"]["mcp"]["manual_steps"] == ["Give SwB a public HTTPS address for hosted MCP clients."]
    assert status["blocks"]["github"]["next_step"].startswith("Send a test delivery")
    assert status["next_steps"] == core.status()["next_steps"] and secret not in json.dumps(status)
    out = connect(client, "claude")
    assert out["done"] == []
    [step] = out["next"]
    assert "use a named Cloudflare Tunnel with a fixed hostname" in step["do"]
    assert "Set up owner sign-in for OAuth." in step["do"]


async def test_saved_slack_and_github_tokens_loaded_on_restart(tmp_path):
    config = tmp_path / "switchboard.yaml"
    config.write_text(yaml.safe_dump({"version": 2, "blocks": {
        "slack": {"workspaces": {"example": {
            "team_id": "T0123ABCD", "app_token_env": "EXAMPLE_APP_TOKEN",
            "identities": {"bot": {"token_env": "EXAMPLE_BOT_TOKEN"}},
        }}},
        "github": {"routes": {"example/repo": ["listener"]}, "sinks": {"listener": {}}},
    }}))
    data = tmp_path / "data"
    core = Switchboard(config, data, env={})
    tokens = {"EXAMPLE_APP_TOKEN": "mock-app-token", "EXAMPLE_BOT_TOKEN": "mock-bot-token", "GITHUB_WEBHOOK_SECRET": "mock-hook-secret"}
    try:
        for name, token in tokens.items():
            url = core.claims.mint(name, PUBLIC)
            core.claims.consume(url.rsplit("/", 1)[-1], token)
        assert "Restart" not in core.status()["blocks"]["slack"]["next_step"]
        assert "Restart" not in (core.status()["blocks"]["github"]["next_step"] or "")
    finally:
        await core.aclose()

    core = Switchboard(config, data, env={})
    try:
        assert core.slack.env["EXAMPLE_APP_TOKEN"] == tokens["EXAMPLE_APP_TOKEN"]
        assert core.slack.env["EXAMPLE_BOT_TOKEN"] == tokens["EXAMPLE_BOT_TOKEN"]
        status = core.status()
        assert status["blocks"]["slack"]["next_step"].startswith("Check Socket Mode")
        assert status["blocks"]["github"]["secret_present"] is True
        assert status["blocks"]["github"]["next_step"] is None
        assert all(token not in json.dumps(status) for token in tokens.values())
    finally:
        await core.aclose()


async def test_capy_captain_discovery_reads_all_pages():
    cursors = []

    def response(request):
        cursor = request.url.params.get("cursor")
        cursors.append(cursor)
        if cursor is None:
            return httpx.Response(200, json={"items": [{"id": "jam_first"}], "cursor": "1:next"})
        assert cursor == "1:next"
        return httpx.Response(200, json={"items": [{"id": "jam_second"}], "cursor": None})

    api = CapyAPI("https://capy.example.test/v1", CAPY_KEY, transport=httpx.MockTransport(response))
    try:
        assert await api.list_captains() == [{"id": "jam_first"}, {"id": "jam_second"}]
        assert cursors == [None, "1:next"]
    finally:
        await api.aclose()
