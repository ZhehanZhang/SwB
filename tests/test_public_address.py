from contextlib import contextmanager
from urllib.parse import urlsplit

import pytest
from starlette.testclient import TestClient

from conftest import PUBLIC, Clock, base_config, call, default_env, new_core, payload, rpc, sign_in
from switchboard.app import create_app
from switchboard.auth import sha
from switchboard.blocks.webhook import _secret_names
from switchboard.cli import _display
from switchboard.core import PUBLIC_URL_HISTORY_MARGIN_S

NEW = "https://new.example.test"
ALIAS = "https://alias.example.test"
OTHER = "https://unrelated.example.test"
OWNER_KEY = "fixture-address-status-owner-key"


@pytest.fixture
def server(tmp_path, capy, cimd):
    clock = Clock()

    @contextmanager
    def start(url, **config):
        core = new_core(tmp_path, capy, cimd, base_config(public_url=url, **config),
                        {**default_env(), "SWB_KEY_OWNER": OWNER_KEY}, clock)
        with TestClient(create_app(core), base_url=url, follow_redirects=False) as client:
            yield core, client

    return start, clock


def test_startup_persists_distinct_primary_addresses_and_reports_each_change_once(server, caplog):
    start, clock = server
    first = clock.t
    with start(PUBLIC, public_url_aliases=[ALIAS]) as (core, client):
        assert core.store.public_url_history() == {PUBLIC: {"first_seen_at": first, "last_seen_at": first}}
        assert "address_change" not in payload(call(client, OWNER_KEY, "switchboard_status"))
    clock.t += 15
    with start(NEW) as (core, _):
        assert [row["target"] for row in core.audit.recent(action="public_url_changed")] == [NEW]
    clock.t += 15
    with start(NEW) as (core, client):
        change = payload(call(client, OWNER_KEY, "switchboard_status"))["address_change"]
        assert change["previous_url"] == PUBLIC and change["current_url"] == NEW
        assert NEW in core.store.public_url_history()
        assert core.store.public_url_history()[NEW] == {"first_seen_at": first + 15, "last_seen_at": clock.t}
    clock.t += 15
    with start(PUBLIC) as (core, _):
        assert core.store.public_url_history() == {
            NEW: {"first_seen_at": first + 15, "last_seen_at": first + 30},
            PUBLIC: {"first_seen_at": first, "last_seen_at": clock.t},
        }
        assert [(row["ref"], row["target"]) for row in core.audit.recent(action="public_url_changed")] == [(NEW, PUBLIC), (PUBLIC, NEW)]
    warnings = [record.message for record in caplog.records if record.message.startswith("SwB changed its address")]
    assert len(warnings) == 2
    assert f"from {PUBLIC} to {NEW}" in warnings[0]
    assert f"from {NEW} to {PUBLIC}" in warnings[1]


@pytest.mark.parametrize("resource", [None, PUBLIC, PUBLIC + "/mcp", NEW + "/mcp"])
def test_oauth_bearer_and_refresh_across_address_change(server, resource):
    start, _ = server
    with start(PUBLIC) as (_, client):
        token = sign_in(client)
    with start(NEW, public_url_aliases=[ALIAS]) as (core, client):
        prm = client.get("/.well-known/oauth-protected-resource").json()
        asm = client.get("/.well-known/oauth-authorization-server").json()
        assert prm["resource"] == NEW + "/mcp" and prm["authorization_servers"] == [NEW]
        assert asm["issuer"] == NEW
        principal = core.auth.verify_bearer(token["access_token"])
        assert principal is not None
        assert core.auth.grant_active(source=principal.source, kind=principal.kind, client_id=principal.client_id,
                                      credential=principal.credential)
        assert rpc(client, token["access_token"], "tools/list").status_code == 200
        form = {"grant_type": "refresh_token", "refresh_token": token["refresh_token"], "client_id": token["client_id"]}
        for other in (ALIAS + "/mcp", OTHER + "/mcp"):
            assert client.post("/token", data={**form, "resource": other}).json()["error"] == "invalid_target"
        if resource is not None:
            form["resource"] = resource
        result = client.post("/token", data=form)
        assert result.status_code == 200
        new = result.json()
        rows = core.store.q("SELECT resource FROM oauth_tokens WHERE token_hash IN (?,?)",
                            (sha(new["access_token"]), sha(new["refresh_token"])))
        assert [row["resource"] for row in rows] == [NEW + "/mcp", NEW + "/mcp"]
        assert rpc(client, new["access_token"], "tools/list").status_code == 200


@pytest.mark.parametrize("resource", [ALIAS, OTHER])
def test_unrecorded_resource_is_refused_even_for_a_local_token(server, resource):
    start, _ = server
    with start(PUBLIC, public_url_aliases=[ALIAS]) as (core, client):
        token = sign_in(client)
        core.store.x("UPDATE oauth_tokens SET resource = ? WHERE client_id = ?", (resource + "/mcp", token["client_id"]))
        if resource == ALIAS:
            assert rpc(client, token["access_token"], "tools/list").status_code == 200
    with start(NEW) as (core, client):
        assert resource not in core.store.public_url_history()
        assert rpc(client, token["access_token"], "tools/list").status_code == 401
        result = client.post("/token", data={"grant_type": "refresh_token", "refresh_token": token["refresh_token"],
                                             "client_id": token["client_id"]})
        assert result.status_code == 400 and result.json()["error"] == "invalid_grant"


@pytest.mark.parametrize("keep_alias", [False, True])
def test_upgrade_does_not_treat_legacy_token_resources_as_primary_addresses(server, keep_alias):
    start, _ = server
    with start(PUBLIC, public_url_aliases=[ALIAS]) as (core, client):
        token = sign_in(client)
        core.store.x("DELETE FROM settings WHERE key = 'public_url_history'")
        core.store.x("DROP TABLE oauth_client_usage")
    with start(NEW, public_url_aliases=[PUBLIC] if keep_alias else []) as (core, client):
        assert list(core.store.public_url_history()) == [NEW]
        access = rpc(client, token["access_token"], "tools/list")
        refresh = client.post("/token", data={"grant_type": "refresh_token", "refresh_token": token["refresh_token"],
                                              "client_id": token["client_id"]})
        assert access.status_code == (200 if keep_alias else 401)
        assert refresh.status_code == (200 if keep_alias else 400)


def test_history_prunes_inactive_addresses_without_losing_the_last_move(server):
    start, clock = server
    with start(OTHER):
        pass
    clock.t += 60
    with start(PUBLIC) as (core, client):
        retention = core.cfg.refresh_token_ttl + PUBLIC_URL_HISTORY_MARGIN_S
        clock.t += retention + 1
        token = sign_in(client)
        code = payload(call(client, OWNER_KEY, "companion_code"))["code"]
        assert client.post("/companion/pair", json={"code": code, "name": "Laptop", "platform": "linux",
                                                   "capabilities": []}).status_code == 200
    with start(NEW) as (core, client):
        assert list(core.store.public_url_history()) == [PUBLIC, NEW]
        assert rpc(client, token["access_token"], "tools/list").status_code == 200
    clock.t += retention + 1
    with start(NEW) as (core, client):
        assert list(core.store.public_url_history()) == [NEW]
        assert PUBLIC + "/mcp" not in core.auth.token_resources
        status = payload(call(client, OWNER_KEY, "switchboard_status"))
        assert status["address_change"]["previous_url"] == PUBLIC
        assert status["address_change"]["companions"] == {"count": 1, "names": ["Laptop"]}


def test_address_status_lists_affected_connections_for_the_owner(server):
    start, clock = server
    config = {"version": 2, "blocks": {"mcp": {}, "webhook": {}, "claude-routine": {},
                                      "grok-routine": {"routines": {"configured": {}}}}}
    hello = {"name": "Laptop", "platform": "linux", "capabilities": []}
    with start(PUBLIC, **config) as (core, client):
        token = sign_in(client)
        core.store.x("DELETE FROM oauth_client_usage")
        hook = payload(call(client, OWNER_KEY, "webhook_create", {"name": "alerts", "verify": "bearer", "to": "agent:claude"}))
        payload(call(client, OWNER_KEY, "webhook_create", {"name": "outgoing", "direction": "out", "url": "https://receiver.example.test/events"}))
        secret = hook["signing_secret"]
        assert secret and core.secret(_secret_names(hook["id"])[0]) == secret
        assert all("link" not in step for step in hook["next"])
        code = payload(call(client, OWNER_KEY, "companion_code"))["code"]
        device = client.post("/companion/pair", json={"code": code, **hello}).json()
        core.blocks["claude-routine"].add(fire="trig_fixture", token="sk-ant-fixture-routine-token", project=None,
                                         name="claude-inbox", agent="claude", actor="fixture")
        core.blocks["grok-routine"].save_routine("grok-inbox", None, "key", None)
        core.store.x("UPDATE routines SET public_url = NULL")
        pair = core.connections.mint(agent="reader", project=None, client=None, by="owner")
        paired_key = core.connections.redeem(pair["code"])["key"]

    clock.t += 60
    with start(NEW, **config) as (_, client):
        old_request = TestClient(client.app, base_url=PUBLIC, follow_redirects=False)
        assert rpc(old_request, token["access_token"], "tools/list").status_code == 200
        status = payload(call(client, OWNER_KEY, "switchboard_status"))
        assert status["address_change"] == {
            "previous_url": PUBLIC, "current_url": NEW,
            "oauth_clients": {"count": 1, "names": ["Claude"]},
            "webhooks": {"count": 1, "names": ["alerts"]},
            "routines": {"count": 3, "names": ["claude-inbox", "configured", "grok-inbox"]},
            "companions": {"count": 1, "names": ["Laptop"]},
        }
        first = status["next_steps"][0]
        assert first.startswith(f"SwB changed its address from {PUBLIC} to {NEW}.")
        assert "Check 3 routines (claude-inbox, configured, grok-inbox)." in first
        assert _display("switchboard_status", status).splitlines()[1] == first
        for value in (secret, device["device_key"], paired_key, token["access_token"], token["refresh_token"]):
            assert value not in str(status)
        restricted = payload(call(client, paired_key, "switchboard_status"))
        assert "address_change" not in restricted
        assert first not in restricted["next_steps"]
        assert "address_change" not in client.get("/healthz").json()
        assert rpc(client, token["access_token"], "tools/list").status_code == 200
        assert client.post(urlsplit(hook["url"]).path, json={"type": "test"},
                           headers={"Authorization": f"Bearer {secret}"}).status_code == 200
        assert client.post("/companion/hello", json=hello, headers={"Authorization": f"Bearer {device['device_key']}"}).status_code == 200
        updated = payload(call(client, OWNER_KEY, "switchboard_status"))["address_change"]
        for key in ("oauth_clients", "webhooks", "companions"):
            assert updated[key] == {"count": 0, "names": []}


def test_status_reads_legacy_rows_from_disabled_blocks(server):
    start, clock = server
    config = {"version": 2, "blocks": {"mcp": {}, "webhook": {"enabled": False}}}
    with start(PUBLIC, **config) as (core, _):
        core.store.x("CREATE TABLE webhooks (name TEXT, direction TEXT, created_at REAL, revoked_at REAL)")
        core.store.x("INSERT INTO webhooks (name, direction, created_at) VALUES ('legacy-webhook', 'in', ?)", (clock.t,))
    clock.t += 60
    with start(NEW, **config) as (_, client):
        status = payload(call(client, OWNER_KEY, "switchboard_status"))
        assert status["address_change"]["webhooks"] == {"count": 1, "names": ["legacy-webhook"]}
