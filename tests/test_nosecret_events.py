from __future__ import annotations

import base64
import hmac
import json
from types import SimpleNamespace

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from conftest import eventually
from switchboard.blocks.mcp.events import EVENT
from switchboard.blocks.webhook import _secret_names
from switchboard.sealed import check_sealed_keys, sealed_problems
from test_mcp_events import KEY, PUBLIC_IP, URL, pending, send, subscribe
from test_webhooks import RECEIVER, action, webhook as webhook


def check_v1a(core, request):
    first, *others = request.headers["webhook-signature"].split()
    version, signature = first.split(",", 1)
    assert version == "v1a"
    jwk = next(k for k in core.webhook_keys.published() if k["kid"] == request.headers["webhook-key-id"])
    body = f'{request.headers["webhook-id"]}.{request.headers["webhook-timestamp"]}.'.encode() + request.content
    key = Ed25519PublicKey.from_public_bytes(base64.b64decode(jwk["whpk"][5:]))
    key.verify(base64.b64decode(signature), body)
    return others


def event_params(**options):
    return {"name": EVENT, "arguments": {"mailbox_id": "second"}, "delivery": {
        "mode": "webhook", "url": URL, **options,
    }}


async def test_event_default_signs_and_records_the_raw_delivery_without_a_shared_key(amake):
    core, client = await amake()
    requests, records = [], []
    core.deliveries = SimpleNamespace(record=lambda *args, **kw: records.append((args, kw)))
    events = core.blocks["mcp"].events

    async def resolve(host, port):
        return [PUBLIC_IP]

    def receive(request):
        assert check_v1a(core, request) == []
        obj = json.loads(request.content)
        if obj.get("type") == "verification":
            return httpx.Response(200, json={"challenge": obj["challenge"]})
        requests.append(request)
        assert records and records[0][0][0] == request.headers["webhook-id"]
        return httpx.Response(204)

    events.resolver = resolve
    events.transport = httpx.MockTransport(receive)
    result = (await subscribe(client, event_params()))["result"]
    assert "secret" not in result
    assert not (core.data_dir / "mcp-events.key").exists()
    check_sealed_keys(core.store.db, core.data_dir)
    assert not sealed_problems(core.store, core.data_dir)
    renewed = (await subscribe(client, event_params()))["result"]
    assert renewed["id"] == result["id"] and "secret" not in renewed
    await send(core)
    await eventually(lambda: len(requests) == 1 and not pending(core))
    [request] = requests
    assert records == [((request.headers["webhook-id"], "event", request.content),
                        {"agent": "second", "at": int(request.headers["webhook-timestamp"])})]


async def test_explicit_event_hmac_returns_key_once_and_signs_delivery(amake):
    core, client = await amake()
    events = core.blocks["mcp"].events
    requests = []

    async def resolve(host, port):
        return [PUBLIC_IP]

    def receive(request):
        obj = json.loads(request.content)
        if obj.get("type") == "verification":
            assert check_v1a(core, request) == []
            return httpx.Response(200, json={"challenge": obj["challenge"]})
        requests.append(request)
        return httpx.Response(204)

    events.resolver = resolve
    events.transport = httpx.MockTransport(receive)
    config = event_params(signing="v1")
    result = (await subscribe(client, config))["result"]
    secret = result["secret"]
    assert secret.startswith("whsec_")
    key = base64.b64decode(secret[6:])
    assert len(key) == 32
    assert "secret" not in (await subscribe(client, config))["result"]
    await send(core)
    await eventually(lambda: len(requests) == 1 and not pending(core))
    [request] = requests
    message = f'{request.headers["webhook-id"]}.{request.headers["webhook-timestamp"]}.'.encode() + request.content
    assert request.headers["webhook-signature"] == "v1," + base64.b64encode(hmac.digest(key, message, "sha256")).decode()
    assert "webhook-key-id" not in request.headers
    assert secret not in str(core.audit.recent())


async def test_outbound_default_and_legacy_signing_record_once_per_delivery(webhook):
    records, requests = [], []

    def receive(request):
        requests.append(request)
        return httpx.Response(503 if len(requests) == 1 else 204)

    async with webhook(http_handler=receive) as (core, _):
        core.deliveries = SimpleNamespace(record=lambda *args, **kw: records.append((args, kw)))
        default = await action(core, "create", name="new", direction="out", url=RECEIVER)
        assert default["signing"] == "v1a" and "next" not in default and "signing_secret" not in default
        assert core.secret(_secret_names(default["id"])[0]) is None
        assert (await action(core, "test", name="new"))["delivered"]
        first, retry = requests
        assert first.headers["webhook-id"] == retry.headers["webhook-id"]
        assert check_v1a(core, first) == check_v1a(core, retry) == []
        assert records == [((first.headers["webhook-id"], "webhook", first.content),
                            {"agent": "owner", "at": int(first.headers["webhook-timestamp"])})]

        legacy = await action(core, "create", name="legacy", direction="out", url=RECEIVER, signing="v1")
        secret = legacy["signing_secret"]
        assert "next" not in legacy and secret not in str(await action(core, "list"))
        current, _, _ = _secret_names(legacy["id"])
        core.claims.save_secret(current, "whsec_" + base64.b64encode(KEY).decode())
        core.store.x("UPDATE webhooks SET verify = 'standard' WHERE id = ?", (legacy["id"],))
        assert (await action(core, "test", name="legacy"))["delivered"]
        last = requests[-1]
        signed = f'{last.headers["webhook-id"]}.{last.headers["webhook-timestamp"]}.'.encode() + last.content
        assert check_v1a(core, last) == ["v1," + base64.b64encode(hmac.digest(KEY, signed, "sha256")).decode()]
