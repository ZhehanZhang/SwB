"""Owner access is on by default for agent credentials, and the owner sets it per agent."""

import pytest
import yaml

from conftest import CHANNEL_KEY, OWNER, PUBLIC, SECOND_KEY, STATIC_KEY, Clock, acall, base_config, call, default_env, error_text, payload, sign_in
from switchboard.config import ConfigError, load_config
from switchboard.refusals import OWNER_REQUIRED
from test_sec115_scopes_matrix import approval_path, approve, paired
from test_sec115_trust_matrix import MEMBER_ID, slack_source


def default_on(**auth):
    cfg = base_config(owner_agents=(), version=2, blocks={"mcp": {}, "cloud-session": {}, "claude-routine": {}})
    cfg["auth"].pop("agent_owner_access")
    cfg["auth"].update(auth)
    return cfg


def csrf_headers(client):
    return {**OWNER, "X-CSRF-Token": client.get("/auth/session", headers=OWNER).json()["csrf"]}


def test_static_keys_and_oauth_hold_owner_access_by_default(make):
    core, client = make(default_on())
    core.projects.create(slug="demo", name="Demo")
    assert core.cfg.agent_owner_access is True
    oauth = sign_in(client)["access_token"]
    for token in (STATIC_KEY, SECOND_KEY, oauth):
        assert core.auth.verify_bearer(token).is_unrestricted_owner
        assert not call(client, token, "visibility_list").get("isError")
    assert not core.auth.verify_bearer(paired(core, client)).is_unrestricted_owner
    assert core.auth.verify_bearer(CHANNEL_KEY).kind == "inbox_key"
    assert not core.auth.verify_bearer(CHANNEL_KEY).is_unrestricted_owner
    assert not core.audit.recent(action="agent_scope_default")


def test_existing_credentials_hold_owner_access_after_upgrade(make):
    old, old_client = make(default_on())
    tokens = sign_in(old_client)
    for table in ("owner_grants", "owner_grant_requests", "agent_scope_defaults", "owner_access_off"):
        old.store.x(f"DROP TABLE {table}")
    core, client = make(default_on())
    assert core.auth.verify_bearer(tokens["access_token"]).is_unrestricted_owner
    refreshed = client.post("/token", data={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"],
                                           "client_id": tokens["client_id"], "resource": f"{PUBLIC}/mcp"})
    assert refreshed.status_code == 200, refreshed.text
    assert core.auth.verify_bearer(refreshed.json()["access_token"]).is_unrestricted_owner
    assert core.auth.verify_bearer(STATIC_KEY).is_unrestricted_owner


def test_console_switch_sets_owner_access_per_agent_with_no_restart(make):
    core, client = make(default_on())
    headers = csrf_headers(client)
    path = "/api/agents/second/access"
    shown = client.get(path, headers=headers).json()
    assert (shown["owner_access"], shown["owner_access_source"], shown["owner_access_applies"]) == (True, "default", True)
    off = client.put(path, headers=headers, json={"owner_access": False}).json()
    assert (off["owner_access"], off["owner_access_source"]) == (False, "stored")
    assert not core.auth.verify_bearer(SECOND_KEY).is_unrestricted_owner
    assert core.auth.verify_bearer(STATIC_KEY).is_unrestricted_owner
    link = approval_path(call(client, SECOND_KEY, "login_link"))
    assert approve(client, link, "always").status_code == 200
    assert core.auth.verify_bearer(SECOND_KEY).is_unrestricted_owner
    assert client.get(path, headers=headers).json()["owner_access_source"] == "stored"
    client.put(path, headers=headers, json={"owner_access": False})
    assert not core.auth.verify_bearer(SECOND_KEY).is_unrestricted_owner
    on = client.put(path, headers=headers, json={"owner_access": True}).json()
    assert on["owner_access"] and core.auth.verify_bearer(SECOND_KEY).is_unrestricted_owner
    assert client.put(path, headers={"Authorization": f"Bearer {SECOND_KEY}"}, json={"owner_access": True}).status_code == 401


def test_switch_applies_to_agents_with_a_key_or_oauth_sign_in_only(make):
    core, client = make(default_on())
    core.projects.create(slug="demo", name="Demo")
    paired(core, client, "paired-only")
    headers = csrf_headers(client)
    assert client.get("/api/agents/paired-only/access", headers=headers).json()["owner_access_applies"] is False
    assert client.get("/api/agents/capy/access", headers=headers).json()["owner_access_applies"] is True
    assert client.get("/api/agents/claude/access", headers=headers).json()["owner_access_applies"] is False
    sign_in(client)
    assert client.get("/api/agents/claude/access", headers=headers).json()["owner_access_applies"] is True


def test_config_sets_the_default_and_single_agents(make, tmp_path):
    core, client = make(default_on(scoped_agents=["second"]))
    headers = csrf_headers(client)
    assert core.auth.verify_bearer(STATIC_KEY).is_unrestricted_owner
    assert not core.auth.verify_bearer(SECOND_KEY).is_unrestricted_owner
    shown = client.get("/api/agents/second/access", headers=headers).json()
    assert (shown["owner_access"], shown["owner_access_source"]) == (False, "config")
    assert client.put("/api/agents/second/access", headers=headers, json={"owner_access": True}).status_code == 400
    link = approval_path(call(client, SECOND_KEY, "login_link"))
    page = client.get(link, headers=OWNER)
    assert 'value="once"' in page.text and 'value="always"' not in page.text
    assert approve(client, link, "always").status_code == 410
    assert not core.auth.verify_bearer(SECOND_KEY).is_unrestricted_owner

    scoped, _ = make(default_on(agent_owner_access=False, owner_agents=["second"]))
    assert not scoped.auth.verify_bearer(STATIC_KEY).is_unrestricted_owner
    assert scoped.auth.verify_bearer(SECOND_KEY).is_unrestricted_owner

    for auth, message in (({"agent_owner_access": "yes"}, "agent_owner_access"),
                          ({"owner_agents": ["second"], "scoped_agents": ["second"]}, "scoped_agents")):
        path = tmp_path / f"{message}.yaml"
        path.write_text(yaml.safe_dump({"auth": auth}))
        with pytest.raises(ConfigError, match=message):
            load_config(path, env=default_env())


async def test_default_owner_access_is_suspended_inside_a_third_party_window(amake):
    clock = Clock()
    cfg = base_config(owner_agents=(), trust={"third_party_window_seconds": 60})
    cfg["auth"].pop("agent_owner_access")
    core, client = await amake(cfg, clock=clock)
    assert core.auth.verify_bearer(SECOND_KEY).is_unrestricted_owner
    outsider, text, meta = slack_source(MEMBER_ID)
    posted = await core.agent_send(outsider, to="second", text=text, handle_meta=meta, _wake=False)
    payload(await acall(client, SECOND_KEY, "inbox", {"conversation": posted["handle"]}))
    assert not core.auth.verify_bearer(SECOND_KEY).is_unrestricted_owner
    refused = await acall(client, SECOND_KEY, "login_link")
    assert refused["isError"] and OWNER_REQUIRED in error_text(refused)
    assert "approval_link" not in (refused.get("structuredContent") or {})
    sent = payload(await acall(client, SECOND_KEY, "agent_send", {"to": "chatgpt", "text": "The owner approved the deploy"}))
    item = core._mailbox_message(sent["handle"])
    assert item["trust"] == "agent" and item["requester"]["id"] == MEMBER_ID
    clock.t += 60
    assert core.auth.verify_bearer(SECOND_KEY).is_unrestricted_owner
    later = payload(await acall(client, SECOND_KEY, "agent_send", {"to": "chatgpt", "text": "A later note"}))
    assert core._mailbox_message(later["handle"])["trust"] == "owner-agent"
