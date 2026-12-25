import base64
import hashlib
import json

import httpx
import pytest

from conftest import CHANNEL_KEY, SECOND_KEY, STATIC_KEY, Clock, acall, arpc, base_config, call, error_text, payload, sign_in
from switchboard.config import ConfigError
from switchboard.delivery_log import DELIVERY_NOT_FOUND
from switchboard.refusals import PolicyRefusal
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


def test_sink_reads_stay_open_in_a_third_party_window(make):
    clock = Clock()
    core, client = make(base_config(), clock=clock)
    raw = b'{"text":"Build finished"}'
    core.deliveries.record("evt-sink", "sink", raw, agent=None, at=clock())
    core.deliveries.record("evt-other", "event", raw, agent="second", at=clock())
    assert payload(call(client, STATIC_KEY, "event_get", {"webhook_id": "evt-other"}))["payload"] == json.loads(raw)
    core.provenance.delivered("capy", [{"trust": "external", "from": {"kind": "slack", "user": "U_BOT", "label": "Build bot"}}])
    window = core.provenance.third_party_trigger("capy")
    assert window and not core.auth.verify_bearer(STATIC_KEY).is_unrestricted_owner

    assert payload(call(client, STATIC_KEY, "event_get", {"webhook_id": "evt-sink"}))["payload"] == json.loads(raw)
    assert error_text(call(client, STATIC_KEY, "event_get", {"webhook_id": "evt-other"})) == DELIVERY_NOT_FOUND
    assert error_text(call(client, SECOND_KEY, "event_get", {"webhook_id": "evt-sink"})) == DELIVERY_NOT_FOUND
    assert core.provenance.third_party_trigger("capy") == window
    assert not core.auth.verify_bearer(STATIC_KEY).is_unrestricted_owner


def test_a_slack_wake_stays_readable_after_another_thread_gets_a_third_party_message(make):
    """The 2026-12-25 incident: a bot-authored message reached one Capy thread and closed event_get for every Capy thread."""
    clock = Clock()
    core, client = make(base_config(), clock=clock)
    event = {"type": "slackgate.event", "text": "Deploy finished", "trust": "external",
             "from": {"kind": "slack", "user": "U_BOT", "label": "main-agent"}}
    slack_id = "T0FIXTURE:C0FIXTURE:1798195394.880479"
    core.deliveries.record(slack_id, "sink", json.dumps(event).encode(), agent=None, at=clock())
    chain = [{"id": "U_BOT", "label": "main-agent", "origin": "Slack poki/#dev", "trust": "external"},
             {"id": "claude", "label": "Claude", "origin": "mcp", "trust": "agent"}]
    core.provenance.delivered("capy", [{"chain": chain}])
    core.deliveries.record("b48554a8-0052-11f2-850c-7a0c24bd0df5", "sink", b'{"action":"completed"}', agent=None, at=clock())
    for webhook_id in (slack_id, "b48554a8-0052-11f2-850c-7a0c24bd0df5"):
        assert "payload" in payload(call(client, STATIC_KEY, "event_get", {"webhook_id": webhook_id}))
    assert payload(call(client, STATIC_KEY, "event_get", {"webhook_id": slack_id}))["payload"] == event
    assert payload(call(client, STATIC_KEY, "event_verify", {"webhook_id": slack_id, "body": json.dumps(event)}))["authentic"]
    clock.t += 7 * 86400 - 1
    assert payload(call(client, STATIC_KEY, "event_get", {"webhook_id": slack_id}))["payload"] == event


def test_a_sink_receiver_reads_its_own_deliveries(make):
    clock = Clock()
    core, client = make(base_config(), clock=clock)
    raw = b'{"text":"Build finished"}'
    core.deliveries.record("evt-shared", "sink", raw, agent="capy", at=clock())
    assert error_text(call(client, SECOND_KEY, "event_get", {"webhook_id": "evt-shared"})) == DELIVERY_NOT_FOUND
    core.deliveries.record("evt-shared", "sink", b"changed", agent="second", at=clock())
    assert error_text(call(client, SECOND_KEY, "event_get", {"webhook_id": "evt-shared"})) == DELIVERY_NOT_FOUND
    core.deliveries.record("evt-shared", "sink", raw, agent="second", at=clock())
    core.provenance.delivered("second", [{"trust": "external", "from": {"kind": "slack", "user": "U_BOT"}}])
    assert not core.auth.verify_bearer(SECOND_KEY).is_unrestricted_owner
    assert payload(call(client, SECOND_KEY, "event_get", {"webhook_id": "evt-shared"}))["payload"] == json.loads(raw)
    clock.t += 7 * 86400
    core.deliveries.record("evt-next", "sink", raw, agent=None, at=clock())
    assert core.store.q("SELECT * FROM sink_delivery_receivers") == []


async def test_slack_sink_records_its_configured_receiver(amake):
    core, mcp = await amake(base_config())
    cfg = SinkConfig("fixture", "https://example.test/wake", {}, (), (), 0, 1, secret="whsec_" + base64.b64encode(b"s" * 32).decode(),
                     signature="standard", receiver="second")
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200))) as http:
        assert await WebhookSink("home", cfg, http, retries=1, core=core).deliver({"text": "Hello"}, idempotency_key="evt-receiver")
    assert payload(await acall(mcp, SECOND_KEY, "event_get", {"webhook_id": "evt-receiver"}))["payload"] == {"text": "Hello"}


def test_console_sets_payload_retention(make):
    clock = Clock()
    core, client = make(base_config(), clock=clock)
    assert core.deliveries.retention() == (604800, 604800)
    owner = core.auth.verify_bearer(STATIC_KEY)
    core.deliveries.record("evt-kept", "sink", b"{}", agent=None, at=clock())
    core.deliveries.set_retention(owner, 30 * 86400)
    clock.t += 20 * 86400
    assert payload(call(client, STATIC_KEY, "event_get", {"webhook_id": "evt-kept"}))["payload"] == {}
    for value in (3599, 366 * 86400, True):
        with pytest.raises(ValueError):
            core.deliveries.set_retention(owner, value)
    with pytest.raises(PolicyRefusal):
        core.deliveries.set_retention(core.auth.verify_bearer(SECOND_KEY), 86400)
    assert client.get("/api/settings/deliveries").status_code in (401, 403)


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
