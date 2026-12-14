from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from conftest import (
    CHANNEL_KEY,
    CLAUDE_CB,
    OWNER,
    PUBLIC,
    SECOND_KEY,
    STATIC_KEY,
    Clock,
    base_config,
    call,
    consent_csrf,
    default_env,
    error_text,
    payload,
    register,
    rpc,
    sign_in,
)
from switchboard.auth import Principal, sha
from switchboard.blocks.mcp.policy import MUTATION_ROLES, READ_ROLES, can_read_conversation, catalog_refusal
from switchboard.owner_grants import CALL_TTL, MAX_OPEN, REQUEST_TTL
from switchboard.refusals import OWNER_REQUIRED

OWNER_KEY = "o" * 32
MCP_SELF = ("send", "agent_send", "reply", "wait", "inbox", "cancel", "connect", "setup_test", "routine_pickup", "cloud_session_register")
MCP_OWNER = ("login_link", "connect_code", "companion_invoke", "visibility_set", "memory_export")


def config():
    cfg = base_config(version=2, blocks={"mcp": {}, "cloud-session": {}, "claude-routine": {}})
    cfg["auth"]["source_names"] = {"cursor.com": "cursor"}
    return cfg


def env():
    return {**default_env(), "SWITCHBOARD_KEY_OWNER": OWNER_KEY}


def paired(core, client, agent="paired", *, local_tool=False):
    code = core.connections.mint(agent=agent, project="demo", client=None, by="owner", local_tool=local_tool)["code"]
    response = client.post("/connect", json={"code": code})
    assert response.status_code == 200, response.text
    return response.json()["key"]


def approval_path(result):
    assert OWNER_REQUIRED in error_text(result)
    assert result["structuredContent"]["error"] == "owner_required"
    link = result["structuredContent"]["approval_link"]
    assert link.startswith(f"{PUBLIC}/grant/") and link in error_text(result)
    return urlsplit(link).path


def plain_refusal(result):
    assert OWNER_REQUIRED in error_text(result)
    assert "approval_link" not in (result.get("structuredContent") or {})


def approve(client, path, decision, *, headers=OWNER):
    page = client.get(path, headers=headers)
    assert page.status_code == 200, page.text
    assert page.headers["cache-control"] == "no-store"
    assert page.headers["referrer-policy"] == "no-referrer"
    return client.post(path, headers=headers, data={"decision": decision, "csrf": consent_csrf(page)})


@pytest.mark.parametrize(("kind", "identity", "mcp", "owner", "memory"), [
    ("key", "second", True, False, (True, True, False)),
    ("oauth", CLAUDE_CB, True, False, (True, True, False)),
    ("oauth", "https://chatgpt.com/connector_platform_oauth_redirect", True, False, (True, True, False)),
    ("oauth", "https://cursor.com/oauth/callback", True, False, (True, True, False)),
    ("oauth", "https://agent.meta.ai/api/hatch/oauth/callback", True, False, (True, True, False)),
    ("connect", "paired", True, False, (False, True, False)),
    ("connect", "local-tool", True, False, (False, True, False)),
    ("inbox_key", "claude-code", False, False, (False, False, False)),
    ("companion", "Device", False, False, (False, False, False)),
    ("owner_session", "owner", True, True, (True, True, True)),
    ("key", "owner", True, True, (True, True, True)),
    ("key", "capy", True, True, (True, True, True)),
    ("link", "second", True, True, (True, True, True)),
])
def test_credential_capabilities(make, kind, identity, mcp, owner, memory):
    core, client = make(config(), env=env())
    core.projects.create(slug="demo", name="Demo")
    core.projects.create(slug="private", name="Private", private=True)
    token = None
    if kind == "oauth":
        token = sign_in(client, identity)["access_token"]
    elif kind == "connect":
        token = paired(core, client, identity, local_tool=identity == "local-tool")
    elif kind == "inbox_key":
        token = CHANNEL_KEY
    elif kind == "companion":
        code = core.companions.mint(PUBLIC, origin="http", source="owner", client="test")["code"]
        device = core.companions.pair({"code": code, "name": identity, "platform": "linux", "capabilities": []}, client="test")
        token = device["device_key"]
    elif kind == "link":
        token = SECOND_KEY
        path = approval_path(call(client, token, "visibility_set"))
        assert approve(client, path, "always").status_code == 200
    elif kind == "key":
        token = {"second": SECOND_KEY, "owner": OWNER_KEY, "capy": STATIC_KEY}[identity]
    if kind == "owner_session":
        assert client.get("/auth/session", headers=OWNER).json()["csrf"]
        principal = Principal("admin:owner@example.test", "test", "owner_session", origin="http")
    elif kind == "companion":
        principal = core.companions.authenticate(token)
    else:
        principal = core.auth.verify_bearer(token)
    assert principal is not None
    assert principal.is_unrestricted_owner == principal.is_memory_owner == owner
    assert principal.local_tool == (identity == "local-tool")
    if kind != "oauth" and kind != "owner_session" and kind != "companion":
        assert principal.source == identity
    if kind == "oauth":
        assert principal.source == {"claude.ai": "claude", "chatgpt.com": "chatgpt", "cursor.com": "cursor",
                                    "agent.meta.ai": "muse"}[urlsplit(identity).hostname]

    for name in MCP_SELF:
        assert (catalog_refusal(principal, name, None, MUTATION_ROLES.get(name), READ_ROLES.get(name)) is None) == mcp
    for name in MCP_OWNER:
        reason = catalog_refusal(principal, name, None, MUTATION_ROLES.get(name), READ_ROLES.get(name))
        assert (reason is None) == owner
        if mcp and not owner:
            assert reason == OWNER_REQUIRED
    foreign = core.inbox.open_handle(owner="alpha", destination="mailbox", ref="beta", project=None, title="Other conversation", meta={})
    own = core.inbox.open_handle(owner=principal.source, destination="mailbox", ref="alpha", project=None, title="Own conversation", meta={})
    assert can_read_conversation(core, principal, core.inbox.handle(foreign)) == owner
    if mcp:
        assert can_read_conversation(core, principal, core.inbox.handle(own))
    assert tuple(core.allows_memory(principal, scope) for scope in ("general", "project:demo", "project:private")) == memory
    assert core.allows_memory(principal, "agent:unrelated") == owner
    if token is None:
        return
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/inbox/poll?timeout=0", headers=headers).status_code == (401 if kind == "companion" else 200)
    assert client.get("/inbox/poll?timeout=0&agent=unrelated", headers=headers).status_code == (401 if kind == "companion" else 403)
    if not mcp:
        assert rpc(client, token, "tools/list").status_code == (401 if kind == "companion" else 403)
        return
    result = call(client, token, "inbox", {"conversation": foreign, "peek": True})
    assert bool(result.get("isError")) != owner
    if not owner:
        setup = call(client, token, "setup_test")
        assert not setup.get("isError"), setup
        conversation = payload(setup)["conversation"]
        assert not call(client, token, "reply", {"conversation": conversation, "text": "pong"}).get("isError")
        own_setup = {"what": principal.source if kind == "oauth" else "mcp-client"}
        if principal.local_tool:
            own_setup = {"what": "agent-tool", "choose": {"agent": principal.source}}
        connected = call(client, token, "connect", own_setup)
        assert payload(connected)["complete"], connected
        for tool in ("login_link", "memory_export", "companion_invoke"):
            result = call(client, token, tool)
            if kind == "connect":
                assert OWNER_REQUIRED in error_text(result) and not result.get("structuredContent")
            else:
                approval_path(result)
    else:
        assert not call(client, token, "login_link").get("isError")


def test_scope_allows_own_cloud_registration_and_routine_pickup(make):
    core, client = make(config(), env=env())
    token = sign_in(client, "https://cursor.com/oauth/callback")["access_token"]
    result = call(client, token, "cloud_session_register", {"app": "cursor", "agent": "another-agent"})
    assert not result.get("isError"), result
    assert core.store.one("SELECT json_extract(target, '$.agent') AS agent FROM registrations")["agent"] == "cursor"
    picked_up = call(client, token, "routine_pickup")
    assert not picked_up.get("isError") and payload(picked_up)["conversation"] is None
    approval_path(call(client, token, "routine_register", {"fire_url": "trig_01TEST", "claude_project": "Example"}))
    approval_path(call(client, token, "connect", {"what": "mcp-client", "choose": {"agent": "another-agent"}}))


def test_claude_can_request_its_routine_claim_in_a_visible_project(make):
    core, client = make(config(), env=env())
    token = sign_in(client)["access_token"]
    core.projects.create(slug="demo", name="Demo")
    core.projects.create(slug="private", name="Private", private=True)
    routine = {"fire_url": "trig_01TEST", "claude_project": "Example"}
    assert not core.auth.verify_bearer(token).is_unrestricted_owner
    forbidden = call(client, token, "routine_register", {**routine, "project": "private"})
    assert forbidden.get("isError") and not forbidden.get("structuredContent")
    pending = call(client, token, "routine_register", {**routine, "project": "demo"})
    assert not pending.get("isError") and payload(pending)["pending"]
    claim = urlsplit(payload(pending)["link"]).path
    assert client.get(claim).status_code == 303
    assert client.get(claim, headers=OWNER).status_code == 200


def test_scoped_routes_stay_editable_for_their_agent(make):
    core, client = make(config(), env=env())
    core.projects.create(slug="demo", name="Demo")
    assert not core.auth.verify_bearer(SECOND_KEY).is_unrestricted_owner
    args = {"agent": "second", "project": "demo", "target": "agent:capy"}
    added = call(client, SECOND_KEY, "routes_set", args)
    assert not added.get("isError") and payload(added)["level"] == "agent+project"
    assert call(client, SECOND_KEY, "routes_set", {**args, "agent": "capy"}).get("isError")
    assert not call(client, SECOND_KEY, "routes_remove", {"agent": "second", "project": "demo", "destination": "agent"}).get("isError")


def test_owner_grant_stays_with_eligible_credentials(make):
    cfg = config()
    cfg["auth"]["inbox_keys"] = {"channel": "second"}
    core, client = make(cfg, env=env())
    core.projects.create(slug="demo", name="Demo")
    core.auth.owner_grants.set_durable("second", True, "admin:owner")
    code = core.companions.mint(PUBLIC, origin="http", source="owner", client="test")["code"]
    device = core.companions.pair({"code": code, "name": "second", "platform": "linux", "capabilities": []}, client="test")
    assert core.auth.verify_bearer(SECOND_KEY).is_unrestricted_owner
    paired_keys = [paired(core, client, "second", local_tool=value) for value in (False, True)]
    for principal in (core.auth.verify_bearer(CHANNEL_KEY), core.companions.authenticate(device["device_key"]),
                      *(core.auth.verify_bearer(key) for key in paired_keys)):
        assert principal.source == "second"
        assert not principal.is_unrestricted_owner and not principal.can_request_owner_grant
    for key in paired_keys:
        refusal = call(client, key, "login_link")
        assert OWNER_REQUIRED in error_text(refusal) and not refusal.get("structuredContent")


@pytest.mark.parametrize("config_grant", [False, True])
def test_oauth_fallback_reserves_owner_grant_names(make, config_grant):
    cfg = config()
    if config_grant:
        cfg["auth"]["owner_agents"].append("reserved-agent")
    core, client = make(cfg, env=env())
    if not config_grant:
        core.auth.owner_grants.set_durable("reserved-agent", True, "admin:owner")
    redirect = "https://connector.example.test/oauth/callback"
    reserved_client = register(client, redirect, client_name="Reserved agent")["client_id"]
    token = sign_in(client, redirect, client_id=reserved_client)["access_token"]
    principal = core.auth.verify_bearer(token)
    assert principal.source != "reserved-agent" and not principal.is_unrestricted_owner
    known_client = register(client, redirect, client_name="Recognized agent")["client_id"]
    token = sign_in(client, redirect, client_id=known_client)["access_token"]
    source = core.auth.verify_bearer(token).source
    assert source == "recognized-agent"
    core.auth.owner_grants.set_durable(source, True, "admin:owner")
    token = sign_in(client, redirect, client_id=known_client)["access_token"]
    assert core.auth.verify_bearer(token).source == source
    assert core.auth.verify_bearer(token).is_unrestricted_owner


def test_one_call_approval_is_owner_only_csrf_checked_and_single_use(make, caplog, monkeypatch):
    core, client = make(config(), env=env())
    path = approval_path(call(client, SECOND_KEY, "login_link"))
    token = path.rsplit("/", 1)[-1]
    assert client.get(path, headers={"Authorization": f"Bearer {SECOND_KEY}"}).status_code == 303
    assert client.post(path, data={"decision": "once"}).status_code == 401
    assert client.post(path, headers=OWNER, data={"decision": "once"}).status_code == 403
    assert client.post(path, headers={**OWNER, "Origin": "https://outside.example"}, data={"decision": "once"}).status_code == 403
    stored = core.store.one("SELECT * FROM owner_grant_requests")
    assert stored["token_hash"] == sha(token)
    assert "login_link" in client.get(path, headers=OWNER).text
    assert approve(client, path, "once").status_code == 200
    assert client.get(path, headers=OWNER).status_code == 410
    assert not core.auth.verify_bearer(SECOND_KEY).is_unrestricted_owner
    active = {"second"}
    monkeypatch.setattr(core, "provenance", SimpleNamespace(third_party_trigger=lambda who: {} if who in active else None), raising=False)
    plain_refusal(call(client, SECOND_KEY, "login_link"))
    active.clear()
    approval_path(call(client, SECOND_KEY, "memory_export"))
    assert not call(client, SECOND_KEY, "login_link").get("isError")
    denied = approval_path(call(client, SECOND_KEY, "login_link"))
    assert approve(client, denied, "deny").status_code == 200
    assert core.audit.recent(action="owner_grant_approved")[0]["detail"] == "login_link"
    assert core.audit.recent(action="owner_grant_denied")[0]["detail"] == "login_link"
    assert len(core.audit.recent(action="agent_scope_default")) == 1
    assert token not in caplog.text
    assert all(token not in str(dict(row)) for row in core.store.q("SELECT * FROM audit"))


def test_requests_and_one_call_grants_expire_and_requests_are_capped(make):
    clock = Clock()
    _, client = make(config(), env=env(), clock=clock)
    paths = [approval_path(call(client, SECOND_KEY, "login_link")) for _ in range(MAX_OPEN)]
    assert not call(client, SECOND_KEY, "login_link").get("structuredContent")
    clock.t += REQUEST_TTL
    for path in paths:
        assert client.get(path, headers=OWNER).status_code == 410
    path = approval_path(call(client, SECOND_KEY, "login_link"))
    assert approve(client, path, "once").status_code == 200
    clock.t += CALL_TTL
    approval_path(call(client, SECOND_KEY, "login_link"))


def test_api_grant_revoke_and_config_limits(make, monkeypatch):
    core, client = make(config(), env=env())
    path = "/api/agents/second/access"
    assert client.get(path, headers={"Authorization": f"Bearer {SECOND_KEY}"}).status_code == 401
    assert client.put(path, headers=OWNER, json={"owner_access": True}).status_code == 403
    headers = {**OWNER, "X-CSRF-Token": client.get("/auth/session", headers=OWNER).json()["csrf"]}
    assert client.put(path, headers=headers, json={"owner_access": "true"}).status_code == 400
    granted = client.put(path, headers=headers, json={"owner_access": True}).json()
    assert granted["owner_access"] and granted["owner_access_source"] == "stored"
    config_grant = client.get("/api/agents/capy/access", headers=headers).json()
    assert config_grant["owner_access"] and config_grant["owner_access_source"] == "config"
    assert client.put("/api/agents/capy/access", headers=headers, json={"owner_access": False}).status_code == 400
    active = {"second", "capy", "owner"}
    monkeypatch.setattr(core, "provenance", SimpleNamespace(third_party_trigger=lambda who: {} if who in active else None), raising=False)
    assert core.auth.verify_bearer(OWNER_KEY).is_unrestricted_owner
    for credential in (SECOND_KEY, STATIC_KEY):
        assert not core.auth.verify_bearer(credential).is_unrestricted_owner
        plain_refusal(call(client, credential, "login_link"))
    active.clear()
    assert core.auth.verify_bearer(SECOND_KEY).is_unrestricted_owner
    assert client.put(path, headers=headers, json={"scopes": ["general"]}).status_code == 200
    assert not core.auth.verify_bearer(SECOND_KEY).is_unrestricted_owner
    assert not call(client, SECOND_KEY, "login_link").get("structuredContent")
    removed = client.put(path, headers=headers, json={"owner_access": False, "scopes": None}).json()
    assert not removed["owner_access"] and removed["owner_access_source"] == "stored"
    assert not core.auth.verify_bearer(SECOND_KEY).is_unrestricted_owner
    assert not core.store.one("SELECT 1 FROM owner_grant_requests WHERE agent = 'second'")
    approval_path(call(client, SECOND_KEY, "login_link"))


def test_legacy_refresh_and_pairing_rows_keep_working(make):
    old, old_client = make(config(), env=env())
    assert old.projects.create(slug="demo", name="Demo")
    tokens = sign_in(old_client)
    token = paired(old, old_client)
    old.store.x("DROP TABLE owner_grants")
    old.store.x("DROP TABLE owner_grant_requests")
    old.store.x("DROP TABLE agent_scope_defaults")
    core, client = make(config(), env=env())
    assert not core.auth.verify_bearer(tokens["access_token"]).is_unrestricted_owner
    refreshed = client.post("/token", data={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"],
                                           "client_id": tokens["client_id"], "resource": f"{PUBLIC}/mcp"})
    assert refreshed.status_code == 200, refreshed.text
    assert not core.auth.verify_bearer(refreshed.json()["access_token"]).is_unrestricted_owner
    assert core.auth.verify_bearer(token).kind == "connect"
    assert not core.auth.verify_bearer(token).is_unrestricted_owner
    assert not call(client, token, "setup_test").get("isError")
    assert [row["source"] for row in core.audit.recent(action="agent_scope_default")] == ["claude"]
