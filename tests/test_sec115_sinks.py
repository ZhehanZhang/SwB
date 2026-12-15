import asyncio
import base64
import hmac
import json
from types import SimpleNamespace

import httpx
import pytest
import yaml
from aiohttp import web
from aiohttp.test_utils import TestServer

from conftest import STATIC_KEY, Clock, base_config, call, default_env, error_text, payload, principal
from switchboard.refusals import OWNER_REQUIRED
from switchboard.core import Switchboard
from switchboard.webhook_signing import signed_webhook, signing_key

NOW = 1_700_000_000
SECRET = "whsec_AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8="
ENV = "EXAMPLE_SINK_SECRET"
EVENT_ID = "evt_123"
BODY = '{"message":"café"}'.encode()
SIGNATURE = "v1,UZhJlWkEQx6Sfxc/NKCc4z8oZeoCwCbQ8qqL5uPd85M="
ENVELOPE_SIGNATURE = "v1,tHZAo6dVeaM2VA5nvOpKPFyeN+FlRmkh4SyLIJPNii0="
ENVELOPE = (b'{"webhook_id":"evt_123","webhook_timestamp":1700000000,'
            b'"webhook_signature":"v1,UZhJlWkEQx6Sfxc/NKCc4z8oZeoCwCbQ8qqL5uPd85M=",'
            b'"payload":"{\\"message\\":\\"caf\\u00e9\\"}"}')


def test_standard_webhooks_vectors():
    keys = (signing_key(SECRET),)
    headers = {"webhook-id": EVENT_ID, "webhook-timestamp": str(NOW), "webhook-signature": SIGNATURE}
    assert signed_webhook(keys, EVENT_ID, NOW, BODY) == (BODY, headers)
    assert signed_webhook(keys, EVENT_ID, NOW, BODY, envelope=True) == (
        ENVELOPE, {**headers, "webhook-signature": ENVELOPE_SIGNATURE},
    )
    assert json.loads(ENVELOPE)["payload"].encode() == BODY


def sink_config(block, sink):
    if block == "github":
        return {"sinks": {"receiver": sink}, "routes": {"acme/app": ["receiver"]}}
    return {"workspaces": {"example": {"team_id": "T123", "intake": "none",
                                       "identities": {"bot": {"token_env": "TEST_BOT_TOKEN"}},
                                       "sinks": [{"name": "receiver", **sink}]}}}


def verify(secret, event_id, timestamp, body):
    message = f"{event_id}.{timestamp}.".encode() + body
    digest = hmac.digest(base64.b64decode(secret[6:]), message, "sha256")
    return "v1," + base64.b64encode(digest).decode()


@pytest.mark.parametrize("envelope", [False, True])
async def test_slack_retry_keeps_webhook_id_and_refreshes_timestamp(tmp_path, envelope, caplog):
    clock, seen = Clock(NOW), []

    def receiver(request):
        seen.append(request)
        if len(seen) == 1:
            clock.t += 1
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(204)

    sink_cfg = {"url": "https://example.test/private-sink", "signature": "standard", "secret_env": ENV,
                "headers_env": {"Webhook-Signature": "EXAMPLE_HEADER"}}
    if envelope:
        sink_cfg["signature_envelope"] = "body"
    config = tmp_path / "swb.yaml"
    config.write_text(yaml.safe_dump(base_config(version=2, blocks={"slack": sink_config("slack", sink_cfg)})))
    http = httpx.AsyncClient(transport=httpx.MockTransport(receiver))
    core = Switchboard(config, tmp_path / "data", env={ENV: SECRET, "EXAMPLE_HEADER": "unsafe-header"}, clock=clock,
                       slack_options={"http": http, "connect": False})
    recorded = []
    core.deliveries = SimpleNamespace(record=lambda *args, **kwargs: recorded.append((args, kwargs)))
    caplog.set_level("DEBUG")
    try:
        await core.start()
        sink, = core.slack.sinks["example"]
        assert await sink.deliver({"message": "café", "trust": "owner"}, idempotency_key=EVENT_ID)
        assert sink.status()["signed"] is True
        assert len(seen) == 2
        for request, stamp in zip(seen, (NOW, NOW + 1), strict=True):
            raw = b'{"message":"caf\\u00e9","trust":"owner"}'
            assert request.headers["webhook-id"] == EVENT_ID
            assert request.headers["Idempotency-Key"] == f"slackgate:example:{EVENT_ID}"
            assert request.headers["webhook-timestamp"] == str(stamp)
            kid = core.webhook_keys.current_kid()
            assert request.headers["webhook-key-id"] == kid
            outer = core.webhook_keys.sign(EVENT_ID, stamp, request.content) + " " + verify(SECRET, EVENT_ID, stamp, request.content)
            assert request.headers.get_list("webhook-signature") == [outer]
            if envelope:
                wrapped = json.loads(request.content)
                assert list(wrapped) == ["webhook_id", "webhook_timestamp", "webhook_signature", "webhook_key_id", "payload"]
                inner = core.webhook_keys.sign(EVENT_ID, stamp, raw) + " " + verify(SECRET, EVENT_ID, stamp, raw)
                assert wrapped == {"webhook_id": EVENT_ID, "webhook_timestamp": stamp,
                                   "webhook_signature": inner, "webhook_key_id": kid, "payload": raw.decode()}
            else:
                assert request.content == raw
            assert request.headers["webhook-signature"] not in caplog.text
        assert SECRET not in caplog.text and "private-sink" not in caplog.text
        assert recorded == [((EVENT_ID, "sink", raw), {"agent": None, "at": NOW})]
    finally:
        await core.aclose()


@pytest.mark.parametrize("block", ["slack", "github"])
def test_managed_key_result_owner_only_rotation_and_audit(make, caplog, block):
    clock = Clock(NOW)
    config = base_config(version=2, blocks={
        "mcp": {}, block: sink_config(block, {"url": "https://example.test/receiver", "signature": "standard"}),
    })
    core, client = make(config, default_env(), clock=clock)
    caplog.set_level("DEBUG")
    tool = f"{block}_sink_secret"
    args = {"name": "receiver", **({"workspace": "example"} if block == "slack" else {})}
    code = payload(call(client, STATIC_KEY, "connect_code", {"agent": "paired"}))["code"]
    paired = client.post("/connect", json={"code": code}).json()["key"]
    assert OWNER_REQUIRED in error_text(call(client, paired, tool, {**args, "action": "mint"}))
    instance = core.blocks[block]
    sink = instance.sinks["receiver"] if block == "github" else instance.engine.sinks["example"][0]
    assert sink.status()["signed"] and sink.status()["signature"] == "v1a"
    assert not core.owner_notices()

    minted = payload(call(client, STATIC_KEY, tool, {**args, "action": "mint"}))
    assert minted["signed"] and minted["signature"] == "standard"
    assert minted["key_age_seconds"] == 0 and minted["rotation_state"] == "stable"
    secret = minted["secret"]
    assert secret == core.claims.secret(sink.signing.name)
    assert len(signing_key(secret)) == 32
    assert "next" not in minted and not core.claims.pending(sink.signing.name)
    assert call(client, STATIC_KEY, tool, {**args, "action": "mint"})["isError"]

    clock.t += 10
    assert payload(call(client, STATIC_KEY, tool, args))["key_age_seconds"] == 10
    rotated = payload(call(client, STATIC_KEY, tool, {**args, "action": "rotate"}))
    assert rotated["rotation_state"] == "overlap"
    assert rotated["previous_valid_until"] == clock.t + 86400
    new_secret = rotated["secret"]
    assert new_secret == core.claims.secret(sink.signing.name)
    assert new_secret != secret and len(signing_key(new_secret)) == 32
    assert sink.signing.keys(clock.t) == (signing_key(new_secret), signing_key(secret))
    assert "next" not in rotated and not core.claims.pending(sink.signing.name)
    clock.t = rotated["previous_valid_until"]
    assert sink.signing.keys(clock.t) == (signing_key(new_secret),)
    status = payload(call(client, STATIC_KEY, tool, args))
    assert status["rotation_state"] == "stable" and status["previous_valid_until"] is None
    assert secret not in json.dumps(status) and new_secret not in json.dumps(status)
    assert secret not in caplog.text and new_secret not in caplog.text
    audit = repr([dict(row) for row in core.store.q("SELECT * FROM audit")])
    assert "secret_reveal" not in audit and "sink_secret" in audit
    assert secret not in audit and new_secret not in audit


@pytest.mark.parametrize("block", ["slack", "github"])
async def test_default_asymmetric_delivery_and_hmac_rotation_overlap(tmp_path, block):
    clock, seen = Clock(NOW), []

    async def receive(request):
        seen.append((await request.read(), request.headers))
        return web.Response(status=204)

    app = web.Application()
    app.router.add_post("/sink", receive)
    async with TestServer(app) as server:
        sink_cfg = {"url": str(server.make_url("/sink")), "signature_envelope": "body", "signature": "standard"}
        config = tmp_path / "swb.yaml"
        config.write_text(yaml.safe_dump(base_config(version=2, blocks={block: sink_config(block, sink_cfg)})))
        core = Switchboard(config, tmp_path / "data", env={}, clock=clock, slack_options={"connect": False})
        try:
            await core.start()
            instance = core.blocks[block]
            sink = instance.sinks["receiver"] if block == "github" else instance.engine.sinks["example"][0]
            owner = principal("owner")
            args = {"name": "receiver", **({"workspace": "example"} if block == "slack" else {})}

            async def deliver(event_id):
                if block == "github":
                    sink.put(event_id, BODY)
                    await asyncio.wait_for(sink.join(), 3)
                else:
                    assert await sink.deliver({"message": "café"}, idempotency_key=event_id)
                return seen[-1]

            body, headers = await deliver("asymmetric")
            kid = core.webhook_keys.current_kid()
            assert json.loads(json.loads(body)["payload"]) == {"message": "café"}
            assert sink.status()["signed"] and sink.status()["signature"] == "v1a"
            assert headers["webhook-key-id"] == kid
            assert headers["webhook-signature"] == core.webhook_keys.sign("asymmetric", NOW, body)
            assert not core.owner_notices()
            await core.invoke(owner, block, instance.action("sink_secret"), {**args, "action": "mint"})
            old = core.claims.secret(sink.signing.name)
            await core.invoke(owner, block, instance.action("sink_secret"), {**args, "action": "rotate", "overlap_s": 3})
            new = core.claims.secret(sink.signing.name)
            body, headers = await deliver(EVENT_ID)
            assert headers["webhook-id"] == EVENT_ID
            assert headers["webhook-signature"].split() == [
                core.webhook_keys.sign(EVENT_ID, NOW, body), *(verify(key, EVENT_ID, NOW, body) for key in (new, old)),
            ]
            wrapped = json.loads(body)
            raw = wrapped["payload"].encode()
            assert wrapped["webhook_signature"].split() == [
                core.webhook_keys.sign(EVENT_ID, NOW, raw), *(verify(key, EVENT_ID, NOW, raw) for key in (new, old)),
            ]
            clock.t += 3
            body, headers = await deliver("evt_post_rotation")
            assert headers["webhook-signature"].split() == [
                core.webhook_keys.sign("evt_post_rotation", NOW + 3, body), verify(new, "evt_post_rotation", NOW + 3, body),
            ]
            assert sink.status()["rotation_state"] == "stable"
        finally:
            await core.aclose()
