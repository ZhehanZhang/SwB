import logging
from urllib.parse import urlsplit

import pytest
from conftest import OWNER, PUBLIC, STATIC_KEY, base_config, call, default_env, payload
from test_claims import OWNER_KEY, form_csrf

from switchboard.blocks.webhook import _secret_names
from switchboard.claims import Field


def test_webhook_console_reports_hooks_and_credential_metadata(make):
    core, client = make()
    incoming = payload(call(client, STATIC_KEY, "webhook_create", {"name": "alerts", "verify": "path", "to": "agent:claude"}))
    outgoing = payload(call(client, STATIC_KEY, "webhook_create", {"name": "receiver", "direction": "out",
                                                                  "url": "https://example.com/fixture-receiver", "signing": "v1"}))
    inbound_secret, _, _ = _secret_names(incoming["id"])
    outbound_secret, previous, outbound_url = _secret_names(outgoing["id"])
    values = {
        inbound_secret: "fixture-inbound-path-secret",
        outbound_secret: "fixture-outbound-signing-secret",
        previous: "fixture-previous-signing-secret",
        outbound_url: "https://example.com/fixture-receiver",
    }
    for name, value in values.items():
        core.claims.save_secret(name, value)

    connection = client.get("/api/connections/webhook", headers=OWNER)
    assert connection.status_code == 200
    assert connection.json()["details"] == payload(call(client, STATIC_KEY, "webhook_list"))
    alerts, receiver = connection.json()["details"]["webhooks"]
    assert alerts["url"].endswith("/<secret>") and alerts["secret"] == "set"
    assert "url" not in receiver and receiver["address"] == "webhook:out:receiver" and receiver["secret"] == "set"

    tokens = client.get("/api/tokens", headers=OWNER)
    assert tokens.status_code == 200
    assert all(value not in connection.text and value not in tokens.text for value in values.values())
    assert {item["label"]: (item["name"], item["used_by"]) for item in tokens.json()["stored"] if item["kind"] == "webhook"} == {
        inbound_secret: ("Webhook secret", ["alerts"]),
        outbound_secret: ("Webhook signing secret", ["receiver"]),
        previous: ("Webhook signing secret", ["receiver"]),
        outbound_url: ("Webhook URL", ["receiver"]),
    }

    assert payload(call(client, STATIC_KEY, "webhook_revoke", {"name": "receiver"}))["revoked"] is True
    assert [row["name"] for row in client.get("/api/connections/webhook", headers=OWNER).json()["details"]["webhooks"]] == ["alerts"]
    assert [row["label"] for row in client.get("/api/tokens", headers=OWNER).json()["stored"] if row["kind"] == "webhook"] == [inbound_secret]


@pytest.mark.parametrize("direction", ["in", "out"])
def test_revoking_a_webhook_invalidates_open_claim_forms(make, direction):
    core, client = make()
    params = ({"verify": "bearer", "to": "agent:claude"} if direction == "in" else
              {"url": "https://example.com/receiver", "signing": "v1"})
    hook = payload(call(client, STATIC_KEY, "webhook_create", {"name": "alerts", "direction": direction, **params}))
    other = payload(call(client, STATIC_KEY, "webhook_create", {"name": "other", "direction": direction, **params}))
    def old_claim(row):
        secret, _, receiver = _secret_names(row["id"])
        if direction == "in":
            return core.claims.mint(secret, PUBLIC, kind="reveal")
        return core.claims.mint_group("Legacy webhook", [Field(receiver, "Webhook URL", "url"),
                                                         Field(secret, "Signing secret", "webhook_secret")], PUBLIC)

    path = urlsplit(old_claim(hook)).path
    other_path = urlsplit(old_claim(other)).path
    current, _, url = _secret_names(hook["id"])
    generated = core.secret(current)
    if direction == "out":
        page = client.get(path, headers=OWNER)
        assert page.status_code == 200
        form = {"csrf": form_csrf(page), current: "fixture-credential-value", url: "https://example.com/receiver"}

    assert payload(call(client, STATIC_KEY, "webhook_revoke", {"name": "alerts"}))["revoked"]
    if direction == "in":
        closed = client.get(path, headers=OWNER)
        assert closed.status_code == 410 and generated not in closed.text
    else:
        assert client.post(path, headers=OWNER, data=form).status_code == 410
    assert client.get(other_path, headers=OWNER).status_code == 200
    assert all(core.secret(name) is None for name in _secret_names(hook["id"]))


def test_reveal_link_shows_the_generated_secret_once_to_the_signed_in_owner(make, caplog):
    core, client = make()
    name = "WEBHOOK_LEGACY_FIXTURE_SECRET"
    secret = "x" * 64
    core.claims.save_secret(name, secret)
    path = urlsplit(core.claims.mint(name, PUBLIC, kind="reveal")).path

    signed_out = client.get(path)
    assert signed_out.status_code in (302, 303, 307) and secret not in signed_out.text
    assert client.post(path, data={}).status_code == 401
    assert core.audit.recent(action="secret_reveal") == []

    with caplog.at_level(logging.DEBUG):
        shown = client.get(path, headers=OWNER)
        again = client.get(path, headers=OWNER)
    assert shown.status_code == 200 and f"<pre><code>{secret}</code></pre>" in shown.text
    assert shown.headers["cache-control"] == "no-store" and "form-action 'self'" in shown.headers["content-security-policy"]
    assert again.status_code == 410 and secret not in again.text
    assert secret not in caplog.text
    [row] = core.audit.recent(action="secret_reveal")
    assert (row["outcome"], row["target"], row["source"]) == ("ok", name, "admin:owner@example.test")
    assert secret not in str(row)


def test_reveal_link_needs_the_owner_key_without_owner_sign_in(make):
    config = base_config(auth={})
    config.pop("public_url")
    core, client = make(config=config, env={**default_env(), "SWITCHBOARD_KEY_OWNER": OWNER_KEY})
    current = "WEBHOOK_FIXTURE_SECRET"
    core.claims.save_secret(current, "fixture-generated-webhook-secret-value")
    path = urlsplit(core.claims.mint(current, PUBLIC, kind="reveal", label="Webhook secret for alerts")).path

    page = client.get(path)
    assert page.status_code == 200 and "fixture-generated-webhook-secret-value" not in page.text
    assert 'name="owner_key"' in page.text and 'name="token"' not in page.text
    csrf = form_csrf(page)
    assert client.post(path, data={"owner_key": STATIC_KEY, "csrf": csrf}).status_code == 403
    assert client.post(path, data={"owner_key": OWNER_KEY}).status_code == 403
    assert core.audit.recent(action="secret_reveal") == []

    shown = client.post(path, data={"owner_key": OWNER_KEY, "csrf": csrf})
    assert shown.status_code == 200 and "fixture-generated-webhook-secret-value" in shown.text and OWNER_KEY not in shown.text
    spent = client.post(path, data={"owner_key": OWNER_KEY, "csrf": form_csrf(client.get(path))})
    assert spent.status_code == 410 and "fixture-generated-webhook-secret-value" not in spent.text
    [row] = core.audit.recent(action="secret_reveal")
    assert (row["target"], row["source"]) == (current, "key:owner")
