import json
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from conftest import CHANNEL_KEY, OWNER, PUBLIC, SECOND_KEY, STATIC_KEY, call, default_env, error_text, payload, rpc, sign_in
from switchboard.agent_secrets import SIGN_IN, WAIT
from switchboard.config import ConfigError
from switchboard.refusals import PolicyRefusal
from test_e2e_dots_transcript import approve

VALUE = "synthetic-secret-value"
NAME = "event:fixture"


def test_pin_reads_only_callers_secrets_and_audits_names(make, caplog):
    caplog.set_level("INFO")
    core, client = make()
    core.agent_secrets.pin("second", NAME, VALUE, "owner")
    core.agent_secrets.pin("capy", NAME, "separate-fixture", "owner")
    principal = core.auth.verify_bearer(SECOND_KEY)
    assert core.agent_secrets.pending(principal) == [NAME]
    stored = core.store.one("SELECT sealed, delivered_at FROM agent_secrets WHERE agent = 'second'")
    assert VALUE.encode() not in stored["sealed"] and stored["delivered_at"] is None
    assert payload(call(client, STATIC_KEY, "secrets_get")) == {"secrets": {NAME: "separate-fixture"}}
    assert payload(call(client, SECOND_KEY, "secrets_get", {"name": NAME})) == {"secrets": {NAME: VALUE}}
    assert core.agent_secrets.pending(principal) == []
    rows = core.audit.recent(action="secret_delivered")
    assert {(row["source"], row["target"]) for row in rows} == {("capy", NAME), ("second", NAME)}
    assert VALUE not in json.dumps(core.audit.recent(limit=100)) + caplog.text
    assert VALUE not in json.dumps(payload(call(client, SECOND_KEY, "switchboard_status")))
    core.agent_secrets.pin("second", "private-name", VALUE, "owner")
    missing = payload(call(client, STATIC_KEY, "secrets_get", {"name": "missing"}))
    assert payload(call(client, STATIC_KEY, "secrets_get", {"name": "private-name"})) == missing == {"secrets": {}}


def test_active_trigger_refuses_reads_and_hides_pending_names(make, monkeypatch):
    core, client = make()
    core.agent_secrets.pin("second", NAME, VALUE, "owner")
    active = {"second"}
    monkeypatch.setattr(core, "provenance", SimpleNamespace(
        third_party_trigger=lambda agent: {"at": core.clock()} if agent in active else None,
    ))
    for name in (NAME, "missing", None):
        response = call(client, SECOND_KEY, "secrets_get", {"name": name})
        assert error_text(response) == WAIT and not response.get("structuredContent")
    assert core.agent_secrets.pending(core.auth.verify_bearer(SECOND_KEY)) == []
    assert not core.audit.recent(action="secret_delivered")
    active.clear()
    assert payload(call(client, SECOND_KEY, "secrets_get")) == {"secrets": {NAME: VALUE}}


def test_pairing_reads_only_pins_for_its_exact_key_and_other_realms_are_refused(make):
    core, client = make()
    pairs = []
    for _ in range(2):
        code = core.connections.mint(agent="second", project=None, client=None, by="owner")["code"]
        pairs.append(core.connections.redeem(code))
    core.agent_secrets.pin("second", NAME, VALUE, "owner")
    core.agent_secrets.pin(f"connect:{pairs[0]['key_id']}", NAME, "exact-pairing-value", "owner")
    assert payload(call(client, pairs[0]["key"], "secrets_get")) == {"secrets": {NAME: "exact-pairing-value"}}
    assert payload(call(client, pairs[1]["key"], "secrets_get", {"name": NAME})) == {"secrets": {}}
    assert rpc(client, CHANNEL_KEY, "tools/call", {"name": "secrets_get", "arguments": {}}).status_code == 403
    code = core.companions.mint(PUBLIC, origin="http", source="owner", client="fixture")["code"]
    device = core.companions.pair({"code": code, "name": "second", "platform": "linux", "capabilities": []}, client="fixture")
    assert rpc(client, device["device_key"], "tools/call", {"name": "secrets_get", "arguments": {}}).status_code == 401
    for principal in (core.auth.verify_bearer(CHANNEL_KEY), core.companions.authenticate(device["device_key"])):
        with pytest.raises(PolicyRefusal, match=SIGN_IN):
            core.agent_secrets.get(principal)


def test_pin_survives_restart_and_oauth_refresh(make):
    core, client = make()
    tokens = sign_in(client)
    core.agent_secrets.pin("claude", NAME, VALUE, "owner")
    assert payload(call(client, tokens["access_token"], "secrets_get")) == {"secrets": {NAME: VALUE}}
    _, restarted = make()
    refresh = restarted.post("/token", data={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"],
                                              "client_id": tokens["client_id"], "resource": f"{PUBLIC}/mcp"})
    assert refresh.status_code == 200
    assert payload(call(restarted, refresh.json()["access_token"], "secrets_get")) == {"secrets": {NAME: VALUE}}


def test_signed_in_pairing_stays_off_owner_response_and_is_announced_to_agent(make):
    core, client = make()
    token = sign_in(client)["access_token"]
    assert "code" in payload(call(client, STATIC_KEY, "connect_code", {"agent": "claude"}))
    issued = payload(call(client, STATIC_KEY, "connect_code", {"agent": "claude", "deliver": True}))
    assert "code" not in issued and "key" not in issued and "link" not in issued
    assert issued["secret"] == f"pairing:{issued['key_id']}"
    assert payload(call(client, SECOND_KEY, "secrets_get")) == {"secrets": {}}
    connected = payload(call(client, token, "connect", {"what": "claude"}))
    assert connected["complete"] and connected["secrets"] == [issued["secret"]]
    checked = payload(call(client, token, "setup_test"))
    assert checked["secrets"] == [issued["secret"]]
    values = payload(call(client, token, "secrets_get", {"name": issued["secret"]}))["secrets"]
    key = values[issued["secret"]]
    assert core.auth.verify_bearer(key).source == "claude"
    assert key not in json.dumps(core.audit.recent(limit=100))
    assert payload(call(client, token, "connect", {"what": "claude"}))["secrets"] == []
    assert core.connections.revoke(key_id=issued["key_id"]) == 1
    assert payload(call(client, token, "secrets_get", {"name": issued["secret"]})) == {"secrets": {}}


def test_owner_console_pairing_sends_key_to_the_signed_in_agent(make):
    core, client = make()
    token = sign_in(client)["access_token"]
    csrf = client.get("/auth/session", headers=OWNER).json()["csrf"]
    response = client.post("/api/pairing/codes", headers={**OWNER, "X-CSRF-Token": csrf}, json={"agent": "claude", "deliver": True})
    assert response.status_code == 200, response.text
    issued = response.json()
    assert "code" not in issued and "key" not in issued
    key = payload(call(client, token, "secrets_get"))["secrets"][issued["secret"]]
    assert core.auth.verify_bearer(key).source == "claude"


def test_owner_approval_pins_native_key_for_signed_in_agent(make):
    token = "native-fixture-key-" + "x" * 24
    core, client = make(env={**default_env(), "SWITCHBOARD_KEY_ORCA": token})
    setup = payload(call(client, STATIC_KEY, "connect", {"what": "orca"}))
    approval = setup["next"][0]["link"]
    assert core.agent_secrets.pending(core.auth.verify_bearer(token)) == []
    approve(client, approval)
    resumed = payload(call(client, STATIC_KEY, "connect", {"what": "orca"}))
    step = resumed["next"][0]
    assert "link" not in step and "secret" in step
    checked = payload(call(client, token, "setup_test"))
    assert checked["secrets"] == [step["secret"]]
    key = payload(call(client, token, "secrets_get"))["secrets"][step["secret"]]
    assert core.auth.verify_bearer(key).local_tool
    assert core.auth.verify_bearer(key).source == "orca"
    assert urlsplit(approval).path.startswith("/claim/")


def test_recovery_requires_the_claim_key_for_pinned_secrets(make):
    core, _ = make()
    core.agent_secrets.pin("second", NAME, VALUE, "owner")
    key = core.data_dir / "claim-key"
    saved = key.with_suffix(".saved")
    key.rename(saved)
    try:
        with pytest.raises(ConfigError, match="Missing claim-key"):
            make()
    finally:
        saved.rename(key)
