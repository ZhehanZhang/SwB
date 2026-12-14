import json
import re
import shlex
import tomllib
from contextlib import closing

import pytest
import yaml
import httpx2

from conftest import CAPY_KEY, PUBLIC, STATIC_KEY, base_config, call, payload
from switchboard.auth import Principal
from switchboard.cli import _channel_pair
from switchboard.connect import LOCAL_TOOL_CLIENT, Connections
from switchboard.store import Store

AGENTS = ("claude-code", "codex", "antigravity-cli", "goose", "opencode", "cline", "kiro", "qwen-code", "amp", "droid", "other")


def connect(client, agent=None, token=STATIC_KEY):
    args = {"what": "coding-agent"}
    if agent:
        args["choose"] = {"agent": agent}
    result = call(client, token, "connect", args)
    assert not result.get("isError"), result
    return payload(result)


def entry(agent, snippet):
    if agent == "codex":
        return tomllib.loads(snippet)["mcp_servers"]["swb"]
    if agent == "goose":
        config = yaml.safe_load(snippet)["extensions"]["swb"]
        assert config["name"] == "swb"
        return config
    if agent == "opencode":
        return json.loads(snippet)["mcp"]["servers"]["swb"]
    if agent == "amp":
        return json.loads(snippet)["amp.mcpServers"]["swb"]
    return json.loads(snippet)["mcpServers"]["swb"]


def test_discovery_lists_every_agent(make):
    core, client = make()
    [step] = connect(client)["next"]
    assert all(agent in step["do"] for agent in AGENTS)
    assert step["call"]["arguments"]["what"] == "coding-agent"
    assert not core.store.q("SELECT 1 FROM connect_codes")


@pytest.mark.parametrize("agent", AGENTS)
def test_coding_agent_snippet_uses_remote_url_and_oauth_where_supported(make, agent):
    core, client = make()
    out = connect(client, agent)
    [setup] = [step for step in out["next"] if "snippet" in step]
    snippet = setup["snippet"]
    assert f"{PUBLIC}/mcp" in snippet and setup["by"] in {"you", "person"}
    assert "SwB wait or inbox" in out["next"][-1]["do"]
    assert all(key not in json.dumps(out) for key in (CAPY_KEY, STATIC_KEY))
    if agent == "other":
        assert "unverified" in setup["do"]
        assert "Authorization: Bearer <key>" in snippet
        assert core.store.one("SELECT agent FROM connect_codes")["agent"] == agent
    else:
        assert "Bearer" not in snippet and not core.store.q("SELECT 1 FROM connect_codes")
        if agent == "claude-code":
            assert setup["do"] == "Add SwB with this command."
            assert out["next"][-2]["do"] == "Sign in to SwB from /mcp in Claude Code."
            assert snippet == f"claude mcp add --transport http --scope user swb {PUBLIC}/mcp"
            assert "Claude Code channel" in out["next"][-1]["do"]
        elif agent == "droid":
            assert setup["do"] == "Add SwB with this command."
            assert snippet == f"droid mcp add swb {PUBLIC}/mcp --type http"
            assert out["next"][-2]["do"] == "Run droid mcp auth to sign in to SwB."
        elif agent == "amp":
            assert snippet == f"amp mcp add swb {PUBLIC}/mcp"
            assert out["next"][-2]["do"] == "Sign in to SwB when Amp opens the browser."
        else:
            config = entry(agent, snippet)
            assert (config.get("httpUrl") or config.get("serverUrl") or config.get("url") or config["uri"]) == f"{PUBLIC}/mcp"
            if agent in {"codex", "opencode", "cline"}:
                assert " swb" in out["next"][-2]["do"]
            if agent == "antigravity-cli":
                assert config == {"serverUrl": f"{PUBLIC}/mcp"}
                assert "~/.gemini/config/mcp_config.json" in setup["do"]
                assert out["next"][-2]["do"] == "Sign in when Antigravity CLI opens the browser, or open /mcp."


def test_gemini_cli_choice_returns_antigravity_cli_settings(make):
    _, client = make()
    assert connect(client, "gemini-cli") == connect(client, "antigravity-cli")


def test_claude_code_connect_enables_the_paired_channel(make):
    _, client = make()
    steps = [step["do"] for step in connect(client, "claude-code")["next"]]
    assert any("/plugin install swb@swb" in step for step in steps)
    assert any(f"swb channel-pair --url {PUBLIC}" in step and "approval link" in step for step in steps)
    assert any("--dangerously-load-development-channels plugin:swb@swb" in step for step in steps)


def test_claude_code_channel_pairing_saves_only_the_redeemed_key(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    poll = f"{PUBLIC}/connect/register/ABC1"
    approval = f"{PUBLIC}/claim/approval"
    requests = []

    def respond(request):
        requests.append((request.method, str(request.url)))
        if request.url.path == "/connect/register":
            assert json.loads(request.content) == {"agent": "claude-code", "client": "SwB Claude Code channel", "project": "demo"}
            return httpx2.Response(200, json={"poll_url": poll, "approve_link": approval, "poll_token": "poll-secret", "expires_in_s": 60})
        if str(request.url) == poll:
            assert request.headers["Authorization"] == "Bearer poll-secret"
            return httpx2.Response(200, json={"code": "one-use-secret"})
        assert json.loads(request.content) == {"code": "one-use-secret"}
        return httpx2.Response(200, json={"agent": "claude-code", "key": "redeemed-secret"})

    client = httpx2.Client(transport=httpx2.MockTransport(respond))
    monkeypatch.setattr("switchboard.cli.httpx2.Client", lambda **kwargs: client)
    _channel_pair(PUBLIC, "demo")
    assert requests == [("POST", f"{PUBLIC}/connect/register"), ("GET", poll), ("POST", f"{PUBLIC}/connect")]
    saved = tmp_path / ".claude/channels/switchboard/pairing.json"
    assert saved.stat().st_mode & 0o777 == 0o600
    assert json.loads(saved.read_text()) == {"url": PUBLIC, "key": "redeemed-secret"}
    output = capsys.readouterr().out
    assert approval in output and "secret" not in output


@pytest.mark.parametrize("agent", AGENTS)
def test_coding_agent_bearer_configuration_without_oauth(make, agent):
    core, client = make(base_config(auth={}, public_url=None))
    out = connect(client, agent)
    [snippet] = [s["snippet"] for s in out["next"] if "snippet" in s]
    assert "http://localhost:8000/mcp" in snippet and "Bearer <key>" in snippet
    if agent != "other":
        headers = entry(agent, snippet)
        assert (headers.get("http_headers") or headers["headers"]) == {"Authorization": "Bearer <key>"}
        if agent == "amp":
            assert "~/.config/amp/settings.json" in next(step["do"] for step in out["next"] if "snippet" in step)
    code = re.search(r'"code":"([A-Z0-9-]+)"', out["next"][0]["do"])[1]
    paired = client.post("/connect", json={"code": code}).json()
    assert paired["agent"] == agent and paired["key"] not in json.dumps(out)
    assert not core.connections.has_local_key(agent)
    again = connect(client, agent)
    assert "already has a pairing key" in " ".join(again["done"])
    assert paired["key"] not in json.dumps(again)


def test_coding_agent_with_existing_key_explains_replacement_without_a_snippet(make):
    core, client = make(base_config(auth={}))
    core.projects.create(slug="sample", name="Sample")
    other = core.connections.mint(agent="other", project="sample", client=None, by="owner")
    core.connections.redeem(other["code"])
    first = connect(client, "other")
    code = re.search(r'"code":"([A-Z0-9-]+)"', first["next"][0]["do"])[1]
    paired = client.post("/connect", json={"code": code}).json()
    out = connect(client, "other")
    assert "This agent already has a pairing key" in out["done"]
    assert out["next"] == [{"by": "person", "do": (
        f'To set up another machine or replace it, revoke it with connect_revoke(key_id="{paired["key_id"]}"), then call connect again.'
    )}]
    assert paired["key"] not in json.dumps(out)
    assert len(core.store.q("SELECT 1 FROM connect_codes")) == 2
    assert payload(call(client, STATIC_KEY, "connect_revoke", {"key_id": paired["key_id"]})) == {"revoked": 1}
    assert any("snippet" in step for step in connect(client, "other")["next"])


@pytest.mark.parametrize("agent", ["other", "claude-code"])
def test_limited_coding_agent_has_person_steps_only(make, monkeypatch, agent):
    core, client = make(base_config(auth={}))
    principal = Principal("limited", "key:limited", "key", scopes=("*",))
    monkeypatch.setattr(core.auth, "verify_bearer", lambda _token: principal)
    out = connect(client, agent)
    assert all(step["by"] == "person" and "call" not in step and "link" not in step for step in out["next"])
    assert any(f"{PUBLIC}/mcp" in step.get("snippet", "") for step in out["next"])
    assert not core.store.q("SELECT 1 FROM connect_codes")


@pytest.mark.parametrize(("kind", "agent", "choices", "caps"), [
    ("amp", "amp", {}, "--cap hooks"),
    ("conductor", "conductor", {}, "--cap hooks"),
    ("agent-tool", "my-tool", {"agent": " My-Tool "}, "--cap ade"),
    ("agent-tool", "cursor", {"agent": "cursor"}, "--cap ade"),
])
def test_agent_tools_pair_as_their_agent_and_explain_local_delivery(make, kind, agent, choices, caps):
    core, client = make(base_config(version=2, blocks={"mcp": {}}))
    out = payload(call(client, STATIC_KEY, "connect", {"what": kind, "choose": choices}))
    assert out["what"] == kind
    assert out["guide"] == {"prompt": f"setup-{kind}", "resource": f"swb://setup/{kind}"}
    assert out["complete"] is False
    code = re.search(r'"code":"([A-Z0-9-]+)"', out["next"][0]["do"])[1]
    paired = client.post("/connect", json={"code": code}).json()
    assert paired["agent"] == agent and paired["mcp_url"] == f"{PUBLIC}/mcp"
    assert core.connections.has_local_key(agent) is (kind != "conductor")
    assert paired["key"] not in json.dumps(out)
    steps = out["next"]
    assert any("Bearer <key>" in step.get("snippet", "") for step in steps)
    companion = next(i for i, step in enumerate(steps) if step.get("snippet") == f"swb companion connect {PUBLIC} {caps}")
    assert any(step.get("call") == {"tool": "companion_code", "arguments": {}} for step in steps[:companion])
    assert any(step.get("call") == {"tool": "targets", "arguments": {"block": "local"}}
               and "result" in step["do"] for step in steps[companion + 1:])
    if kind == "orca":
        assert any("companion in an Orca terminal" in step["do"] for step in steps)
        assert any("bot chat" in step["do"] for step in steps)
        assert any(step.get("call") == {"tool": "webhook_create", "arguments": {"name": "orca-bot", "direction": "out"}}
                   and step["optional"] and "private claim link" in step["do"] for step in steps)
    elif kind == "amp":
        assert any(step.get("snippet") == "swb hook amp --install-plugin" for step in steps)
        assert any("amp mcp remote --personal" in step.get("snippet", "") for step in steps)
    elif kind == "conductor":
        assert any("coding-agent with claude-code or codex" in step["do"] for step in steps)
    elif kind == "agent-tool":
        assert any("swb hook <name>" in step["do"] for step in steps)
        assert any("~/.config/swb/ade/" in step["do"] for step in steps)
        assert any("switchboard.message.created" in step["do"] and "event_get" in step["do"] for step in steps)
        assert any(step.get("snippet") == f"swb companion connect {PUBLIC} --cap webhook" for step in steps)
        assert any("0700" in step["do"] and "0600" in step["do"] for step in steps)
    again = payload(call(client, STATIC_KEY, "connect", {"what": kind, "choose": choices}))
    assert "This agent already has a pairing key" in again["done"]
    assert again["complete"] and all(step.get("optional") for step in again["next"])
    assert all("connect_revoke" not in step["do"] for step in again["next"])
    assert core.connections.agents() == [agent]
    assert paired["key"] not in json.dumps(again)
    assert core.store.one("SELECT COUNT(*) AS n FROM connect_codes")["n"] == 1


def test_local_connect_uses_its_own_pairing_key_when_a_remote_key_exists(make):
    core, client = make()
    generic = {"agent": "amp", "client": LOCAL_TOOL_CLIENT}
    assert call(client, STATIC_KEY, "connect_code", generic)["isError"]
    assert not core.store.q("SELECT 1 FROM connect_codes")
    remote = payload(call(client, STATIC_KEY, "connect_code", {**generic, "client": "remote"}))
    client.post("/connect", json={"code": remote["code"]}).raise_for_status()
    legacy = core.connections.mint(agent="amp", project=None, client=LOCAL_TOOL_CLIENT, by="owner")
    client.post("/connect", json={"code": legacy["code"]}).raise_for_status()
    assert not core.connections.has_local_key("amp")

    setup = payload(call(client, STATIC_KEY, "connect", {"what": "amp"}))
    code = re.search(r'"code":"([A-Z0-9-]+)"', setup["next"][0]["do"])[1]
    assert not core.connections.has_local_key("amp")
    client.post("/connect", json={"code": code}).raise_for_status()
    assert core.connections.has_local_key("amp")
    assert [key["client"] for key in core.connections.list(local_tool=True)] == [LOCAL_TOOL_CLIENT]


def test_local_pairing_upgrade_does_not_trust_old_client_labels():
    with closing(Store(":memory:")) as store:
        connections = Connections(store)
        args = {"project": None, "client": LOCAL_TOOL_CLIENT, "by": "owner"}
        existing = connections.redeem(connections.mint(agent="amp", **args)["code"])
        code = connections.mint(agent="orca", **args)["code"]
        store.x("ALTER TABLE agent_keys DROP COLUMN local_tool")
        store.x("ALTER TABLE connect_codes DROP COLUMN local_tool")

        upgraded = Connections(store)
        assert upgraded.verify(existing["key"])["agent"] == "amp"
        assert upgraded.redeem(code)["agent"] == "orca"
        assert upgraded.list(local_tool=True) == []
        assert not upgraded.has_local_key("amp") and not upgraded.has_local_key("orca")


def test_agent_tool_asks_for_an_agent_name_before_minting(make):
    core, client = make()
    out = payload(call(client, STATIC_KEY, "connect", {"what": "agent-tool", "project": "sample"}))
    assert out["next"][0]["call"] == {
        "tool": "connect", "arguments": {"what": "agent-tool", "project": "sample", "choose": {"agent": "<agent name>"}},
    }
    assert not core.store.q("SELECT 1 FROM connect_codes")


@pytest.mark.parametrize(("kind", "name"), [
    ("agent-tool", "local"), ("agent-tool", "invalid name"), ("agent-tool", 12), ("agent-tool", "x" * 41), ("orca", "custom"),
    ("openclaw", "custom"),
])
def test_agent_tool_rejects_invalid_or_mismatched_names(make, kind, name):
    core, client = make()
    out = call(client, STATIC_KEY, "connect", {"what": kind, "choose": {"agent": name}})
    assert out["isError"]
    assert not core.store.q("SELECT 1 FROM connect_codes")


@pytest.mark.parametrize("kind", ["agent-tool", "amp", "conductor", "openclaw", "orca", "paseo", "maestro", "vibe-kanban"])
def test_limited_agent_tool_cannot_mint_codes_or_claim_links(make, monkeypatch, kind):
    core, client = make(base_config(version=2, blocks={"mcp": {}, "conductor": {}}))
    principal = Principal("limited", "key:limited", "key", scopes=("*",))
    monkeypatch.setattr(core.auth, "verify_bearer", lambda _token: principal)
    args = {"what": kind, **({"choose": {"agent": "my-tool"}} if kind == "agent-tool" else {})}
    out = payload(call(client, STATIC_KEY, "connect", args))
    assert out["next"][0]["by"] == "person" and "Ask the owner" in out["next"][0]["do"]
    assert all("link" not in step and "call" not in step for step in out["next"])
    assert not core.store.q("SELECT 1 FROM connect_codes")


def test_openclaw_preset_provides_channel_and_mcp_settings(make):
    _, client = make(base_config(version=2, blocks={"mcp": {}}))
    out = payload(call(client, STATIC_KEY, "connect", {"what": "openclaw"}))
    code = re.search(r'"code":"([A-Z0-9-]+)"', out["next"][0]["do"])[1]
    paired = client.post("/connect", json={"code": code}).json()
    assert paired["agent"] == "openclaw" and paired["inbox_events_url"] == f"{PUBLIC}/inbox/events"
    assert paired["key"] not in json.dumps(out)
    mcp, install, channel = [step["snippet"] for step in out["next"] if "snippet" in step]
    *command, settings = shlex.split(mcp)
    assert command == ["openclaw", "mcp", "set", "swb"]
    assert json.loads(settings) == {
        "transport": "streamable-http", "url": paired["mcp_url"], "headers": {"Authorization": "Bearer ${SWB_KEY}"},
    }
    assert install == "swb hook openclaw --install-plugin"
    assert json.loads(channel) == {"channels": {"swb": {
        "enabled": True, "url": PUBLIC, "key": {"source": "env", "provider": "default", "id": "SWB_KEY"},
    }}}
    again = payload(call(client, STATIC_KEY, "connect", {"what": "openclaw", "choose": {"agent": "openclaw"}}))
    assert again["complete"]
    assert paired["key"] not in json.dumps(again)


@pytest.mark.parametrize(("kind", "agent"), [("agent-tool", "my-tool"), ("openclaw", "openclaw")])
def test_agent_tool_pairing_round_trip(make, kind, agent):
    core, client = make(base_config(version=2, blocks={"mcp": {}}))
    core.projects.create(slug="sample", name="Sample")
    out = payload(call(client, STATIC_KEY, "connect", {
        "what": kind, "project": "sample", "choose": {"agent": agent},
    }))
    code = re.search(r'"code":"([A-Z0-9-]+)"', out["next"][0]["do"])[1]
    paired = client.post("/connect", json={"code": code}).json()
    assert paired["project"] == "sample"
    assert set(core.connections.memory_scopes(paired["key_id"])) == {f"agent:{agent}", "project:sample"}
    sent = payload(call(client, STATIC_KEY, "send", {"to": f"agent:{agent}", "task": "SwB setup test."}))
    inbox = payload(call(client, paired["key"], "inbox", {"conversation": sent["conversation"]}))
    [item] = inbox["items"]
    reply = payload(call(client, paired["key"], "reply", {"conversation": item["handle"], "text": "Pong"}))
    assert reply["delivered"]
    result = payload(call(client, STATIC_KEY, "result", {"conversation": sent["conversation"]}))
    assert "Pong" in json.dumps(result)



def test_agent_tool_keys_get_the_coding_agent_guide_role(make):
    core, client = make()
    local = core.connections.mint(agent="my-tool", project=None, client=None, by="owner", local_tool=True)
    legacy = core.connections.mint(agent="other-tool", project=None, client=LOCAL_TOOL_CLIENT, by="owner")
    local_key = client.post("/connect", json={"code": local["code"]}).json()["key"]
    legacy_key = client.post("/connect", json={"code": legacy["code"]}).json()["key"]
    assert payload(call(client, local_key, "swb_guide", {}))["role"] == "coding-agent"
    assert payload(call(client, legacy_key, "swb_guide", {}))["role"] == "routine"
