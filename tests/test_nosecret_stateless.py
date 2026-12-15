import base64
import hashlib
import json

import httpx
import pytest

from conftest import CHANNEL_KEY, SECOND_KEY, STATIC_KEY, Clock, acall, arpc, base_config, call, error_text, payload, sign_in
from switchboard.config import ConfigError
from switchboard.delivery_log import DELIVERY_NOT_FOUND
from switchboard.slack.config import SinkConfig
from switchboard.slack.push import WebhookSink


def sha(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


@pytest.mark.parametrize("envelope", [None, "body"])
async def test_stateless_receiver_reads_a_sink_wake_through_mcp(amake, envelope):
    clock = Clock()
    core, mcp = await amake(base_config(delivery_log={"body_seconds": 400, "hash_seconds": 900}), clock=clock)
    captured = []

    async def receive(request):
        captured.append((request.headers["webhook-id"], request.content))
        return httpx.Response(200)

    data = {"type": "slackgate.event", "text": "Check the café", "trust": "owner"}
    cfg = SinkConfig("fixture", "https://example.test/wake", {}, (), (), 0, 1,
                     secret="whsec_" + base64.b64encode(b"s" * 32).decode(), signature="standard", signature_envelope=envelope)
    async with httpx.AsyncClient(transport=httpx.MockTransport(receive)) as http:
        assert await WebhookSink("home", cfg, http, retries=1).deliver(data, idempotency_key="evt-fixture")
    [(header_id, wire)] = captured
    delivery = json.loads(wire) if envelope else {"webhook_id": header_id, "payload": wire.decode()}
    assert delivery["webhook_id"] == header_id
    webhook_id = delivery["webhook_id"]
    body = delivery["payload"]
    core.deliveries.record(header_id, "sink", body.encode(), agent=None, at=clock())

    async def tool(name, token=STATIC_KEY, **args):
        return await acall(mcp, token, name, {"webhook_id": webhook_id, **args})

    authentic = payload(await tool("event_verify", body=body))
    assert authentic == {"authentic": True, "fresh": True, "kind": "sink", "sent_at": clock()}
    assert payload(await tool("event_verify", body_sha256=sha(body.encode()).upper(), body=None)) == authentic
    trusted = payload(await tool("event_get"))
    assert trusted == {"webhook_id": webhook_id, "kind": "sink", "sent_at": clock(), "payload": data}
    assert trusted["payload"]["text"].split() == ["Check", "the", "café"]

    wrong = payload(await tool("event_verify", body=body + " "))
    unknown = payload(await acall(mcp, STATIC_KEY, "event_verify", {"webhook_id": "unknown", "body": body}))
    assert wrong == unknown == {"authentic": False}
    assert error_text(await tool("event_get", token=SECOND_KEY)) == DELIVERY_NOT_FOUND
    assert error_text(await acall(mcp, SECOND_KEY, "event_get", {"webhook_id": "unknown"})) == DELIVERY_NOT_FOUND
    clock.t += 301
    assert payload(await tool("event_verify", body=body)) == {**authentic, "fresh": False}
    clock.t += 99
    assert payload(await tool("event_get")) == {
        "webhook_id": webhook_id, "kind": "sink", "sent_at": authentic["sent_at"], "expired": True, "body_sha256": sha(body.encode()),
    }
    assert not core.provenance.third_party_trigger("capy")


def test_own_delivery_and_third_party_provenance(make):
    clock = Clock()
    core, client = make(base_config(), clock=clock)
    signed_in = core.auth.verify_bearer(STATIC_KEY)
    assert signed_in.is_unrestricted_owner
    raw = b'{"data":{"trust":"known","from":{"kind":"slack","user":"U_OTHER","label":"Other author"}}}'
    core.deliveries.record("evt-private", "event", raw, agent="second", at=clock())
    core.deliveries.record("evt-owner", "webhook", raw, agent="capy", at=clock())
    assert payload(call(client, SECOND_KEY, "event_get", {"webhook_id": "evt-private"}))["payload"] == json.loads(raw)
    assert payload(call(client, SECOND_KEY, "event_verify", {"webhook_id": "evt-owner", "body": raw.decode()}))["authentic"]
    assert error_text(call(client, SECOND_KEY, "event_get", {"webhook_id": "evt-owner"})) == DELIVERY_NOT_FOUND
    core.deliveries.record("evt-sink", "sink", raw, agent=None, at=clock())
    assert payload(call(client, STATIC_KEY, "event_get", {"webhook_id": "evt-sink"}))["payload"] == json.loads(raw)
    assert error_text(call(client, SECOND_KEY, "event_get", {"webhook_id": "evt-sink"})) == DELIVERY_NOT_FOUND
    assert not core.provenance.third_party_trigger("capy")
    assert payload(call(client, STATIC_KEY, "event_get", {"webhook_id": "evt-owner"}))["payload"] == json.loads(raw)
    assert core.provenance.third_party_trigger("capy")["requester"] == {
        "id": "U_OTHER", "label": "Other author", "origin": "Slack", "trust": "known",
    }
    assert not core.auth.verify_bearer(STATIC_KEY).is_unrestricted_owner
    clock.t += core.cfg.third_party_window_seconds
    assert core.auth.verify_bearer(STATIC_KEY).is_unrestricted_owner


def test_first_delivery_wins_and_pruning_separates_body_and_hash(make):
    clock = Clock()
    core, client = make(base_config(delivery_log={"body_seconds": 1, "hash_seconds": 3}), clock=clock)
    core.deliveries.record("evt-one", "sink", b"private payload", agent=None, at=clock())
    clock.t += 0.5
    core.deliveries.record("evt-one", "webhook", b"private payload", agent="second", at=clock())
    assert not core.audit.recent(action="delivery_id_reused")
    core.deliveries.record("evt-one", "sink", b"tampered payload", agent=None, at=clock())
    [entry] = core.audit.recent(action="delivery_id_reused")
    assert "payload" not in str(entry)
    out = payload(call(client, STATIC_KEY, "event_get", {"webhook_id": "evt-one"}))
    assert out == {"webhook_id": "evt-one", "kind": "sink", "sent_at": clock() - 0.5, "payload": "private payload"}
    clock.t += 0.5
    core.deliveries.record("evt-two", "event", b"{}", agent="second", at=clock())
    assert core.store.one("SELECT body FROM signed_webhook_deliveries WHERE webhook_id = 'evt-one'")["body"] is None
    assert payload(call(client, STATIC_KEY, "event_verify", {"webhook_id": "evt-one", "body": "private payload"}))["authentic"]
    clock.t += 2
    core.deliveries.record("evt-three", "event", b"{}", agent="second", at=clock())
    assert core.store.one("SELECT 1 FROM signed_webhook_deliveries WHERE webhook_id = 'evt-one'") is None
    assert payload(call(client, STATIC_KEY, "event_verify", {"webhook_id": "evt-one", "body": "private payload"})) == {"authentic": False}


def test_oauth_and_paired_bearers_can_call_the_tools(make):
    core, client = make(base_config())
    token = sign_in(client)["access_token"]
    source = core.auth.verify_bearer(token).source
    core.deliveries.record("evt-oauth", "event", b"{}", agent=source, at=core.clock())
    assert payload(call(client, token, "event_get", {"webhook_id": "evt-oauth"}))["payload"] == {}
    core.projects.create(slug="fixture", name="Fixture")
    pairing = core.connections.mint(agent="paired", project="fixture", client=None, by="owner")
    key = core.connections.redeem(pairing["code"])["key"]
    core.deliveries.record("evt-paired", "event", b"{}", agent="paired", at=core.clock())
    assert payload(call(client, key, "event_get", {"webhook_id": "evt-paired"}))["payload"] == {}


async def test_inbox_key_cannot_call_delivery_tools(amake):
    cfg = base_config()
    cfg["auth"]["inbox_keys"] = {"channel": "capy"}
    core, client = await amake(cfg)
    core.deliveries.record("evt-inbox", "event", b"{}", agent="capy", at=core.clock())
    for name in ("event_verify", "event_get"):
        response = await arpc(client, CHANNEL_KEY, "tools/call", {"name": name, "arguments": {"webhook_id": "evt-inbox", "body": "{}"}})
        assert response.status_code == 403 and response.json()["error"] == "insufficient_scope"


def test_verification_requires_one_input_and_limits_each_caller(make):
    core, client = make(base_config())
    core.deliveries.limiter.limits["verify"] = (3, 60)
    args = {"webhook_id": "unknown"}
    assert "Provide either" in error_text(call(client, STATIC_KEY, "event_verify", args))
    assert "Provide either" in error_text(call(client, STATIC_KEY, "event_verify", {**args, "body": "a", "body_sha256": "0" * 64}))
    assert payload(call(client, STATIC_KEY, "event_verify", {**args, "body": "a"})) == {"authentic": False}
    assert "Wait before" in error_text(call(client, STATIC_KEY, "event_verify", {**args, "body": "a"}))
    assert payload(call(client, SECOND_KEY, "event_verify", {**args, "body": "a"})) == {"authentic": False}


def test_delivery_log_config_requires_hash_retention_at_least_as_long_as_body(make):
    with pytest.raises(ConfigError, match="delivery_log"):
        make(base_config(delivery_log={"hash_seconds": 100, "body_seconds": 200}))
