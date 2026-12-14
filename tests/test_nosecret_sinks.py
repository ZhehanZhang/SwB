import base64
import hashlib
import json
from types import SimpleNamespace

import httpx
import pytest
import yaml
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from conftest import OWNER, STATIC_KEY, Clock, base_config, call, default_env, error_text, payload
from switchboard.claims import ClaimError, ClaimUnavailable, Field
from switchboard.config import ConfigError
from switchboard.core import Switchboard
from switchboard.refusals import OWNER_REQUIRED
from switchboard.webhook_keys import DEFAULT_OVERLAP_S, PRIVATE_NAME, WEBHOOK_KEYS_PATH, signature

NOW = 1_700_000_000
EVENT_ID = "evt_123"
BODY = '{"message":"café"}'.encode()
VECTOR = "v1a,3tGzEFg4rVvU57t793hMlrErIJqZjKJTvppkGa7YpL0+Y1jKHWGPwQ3kOiVlD7kb15I2wpnJBQJx3l2KOK5cAg=="


def verify(jwk, value, event_id, timestamp, body):
    public = Ed25519PublicKey.from_public_bytes(base64.b64decode(jwk["whpk"][5:]))
    token = next(s[4:] for s in value.split() if s.startswith("v1a,"))
    public.verify(base64.b64decode(token), f"{event_id}.{timestamp}.".encode() + body)


def test_ed25519_vector():
    private = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    assert signature(private, EVENT_ID, NOW, BODY) == VECTOR
    jwk = {"whpk": "whpk_" + base64.b64encode(private.public_key().public_bytes_raw()).decode()}
    verify(jwk, VECTOR, EVENT_ID, NOW, BODY)


def test_public_keys_rotate_and_remove_expired(make):
    clock = Clock(NOW)
    core, client = make(base_config(version=2, blocks={"mcp": {}}), default_env(), clock=clock)
    response = client.get(WEBHOOK_KEYS_PATH)
    assert response.status_code == 200 and response.headers["cache-control"] == "public, max-age=300"
    [before] = response.json()["keys"]
    raw = base64.b64decode(before["whpk"][5:])
    assert before == {"kty": "OKP", "crv": "Ed25519", "alg": "EdDSA", "use": "sig",
                      "kid": base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode()[:16],
                      "x": base64.urlsafe_b64encode(raw).decode().rstrip("="), "whpk": before["whpk"],
                      "status": "current", "not_after": None}
    code = payload(call(client, STATIC_KEY, "connect_code", {"agent": "paired"}))["code"]
    paired = client.post("/connect", json={"code": code}).json()["key"]
    assert OWNER_REQUIRED in error_text(call(client, paired, "webhook_keys", {"action": "rotate"}))
    old_signature = core.webhook_keys.sign(EVENT_ID, NOW, BODY)
    rotated = payload(call(client, STATIC_KEY, "webhook_keys", {"action": "rotate"}))
    new, old = rotated["keys"]
    assert new["kid"] == rotated["kid"] != old["kid"] == before["kid"]
    assert old == {**before, "status": "previous", "not_after": NOW + DEFAULT_OVERLAP_S}
    verify(old, old_signature, EVENT_ID, NOW, BODY)
    verify(new, core.webhook_keys.sign(EVENT_ID, NOW, BODY), EVENT_ID, NOW, BODY)
    clock.t += DEFAULT_OVERLAP_S
    assert client.get(WEBHOOK_KEYS_PATH).json() == {"keys": [new]}
    assert core.audit.recent(action="webhook_keys")[0]["target"] == new["kid"]


def slack_config(sink):
    return {"workspaces": {"example": {"team_id": "T123", "intake": "none",
                                       "identities": {"bot": {"token_env": "TEST_BOT_TOKEN"}},
                                       "sinks": [{"name": "receiver", **sink}]}}}


@pytest.mark.parametrize("mode", [None, "standard"])
async def test_slack_default_signing_with_reserved_config_and_delivery_record(tmp_path, mode):
    config = tmp_path / "swb.yaml"
    sink_cfg = {"url": "https://example.test/sink", "signature_envelope": "body"}
    if mode == "standard":
        sink_cfg.update(signature=mode, secret_env=PRIVATE_NAME)
    config.write_text(yaml.safe_dump(base_config(version=2, blocks={"slack": slack_config(sink_cfg)})))
    clock, seen, records = Clock(NOW), [], []
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda req: seen.append(req) or httpx.Response(204)))
    core = Switchboard(config, tmp_path / "data", env={PRIVATE_NAME: "env-cannot-replace-key"}, clock=clock,
                       slack_options={"http": http, "connect": False})
    core.deliveries = SimpleNamespace(record=lambda *args, **kwargs: records.append((args, kwargs)))
    try:
        kid = core.webhook_keys.current_kid()
        await core.start()
        sink, = core.slack.sinks["example"]
        assert sink.cfg.secret is None and core.secret(PRIVATE_NAME) is None
        assert sink.status()["key_id"] == kid and sink.status()["signature"] == "v1a" and not core.owner_notices()
        assert await sink.deliver({"message": "café"}, idempotency_key=EVENT_ID)
        [request], [jwk] = seen, core.webhook_keys.published()
        assert request.headers["webhook-key-id"] == kid
        assert request.headers["webhook-id"] == EVENT_ID
        verify(jwk, request.headers["webhook-signature"], EVENT_ID, NOW, request.content)
        envelope = json.loads(request.content)
        inner = envelope["payload"].encode()
        assert envelope["webhook_key_id"] == kid and json.loads(inner) == {"message": "café"}
        verify(jwk, envelope["webhook_signature"], EVENT_ID, NOW, inner)
        assert records == [((EVENT_ID, "sink", inner), {"agent": None, "at": NOW})]
    finally:
        await core.aclose()


def test_internal_key_cannot_be_claimed_or_replaced(make):
    core, client = make(base_config(version=2, blocks={"mcp": {}}), default_env())
    kid = core.webhook_keys.current_kid()
    sealed = core.store.one("SELECT sealed FROM secrets WHERE name = ?", (PRIVATE_NAME,))["sealed"]
    assert core.secret(PRIVATE_NAME) is None and core.claims.secret(PRIVATE_NAME) is None
    assert core.claims.credential_tag(PRIVATE_NAME) is None
    with pytest.raises(ClaimError):
        core.claims.save_secret(PRIVATE_NAME, "replacement")
    with pytest.raises(ClaimError):
        core.claims.mint(PRIVATE_NAME, core.base_url, kind="reveal")
    with pytest.raises(ClaimError):
        core.claims.mint_group("Provider", [Field(PRIVATE_NAME, "Provider key")], core.base_url)
    for kind in ("token", "reveal"):
        code = kind[0] * 43
        core.store.x("INSERT INTO claim_links(code_hash, name, expires_at, require_https, kind, label) VALUES (?, ?, ?, 0, ?, '')",
                     (hashlib.sha256(code.encode()).hexdigest(), PRIVATE_NAME, core.clock() + 60, kind))
        assert client.get(f"/claim/{code}", headers=OWNER).status_code == 410
        with pytest.raises(ClaimUnavailable):
            core.claims.consume(code, "replacement")
        assert core.claims.reveal(code) is None
    assert core.webhook_keys.current_kid() == kid
    assert core.store.one("SELECT sealed FROM secrets WHERE name = ?", (PRIVATE_NAME,))["sealed"] == sealed


async def test_restart_keeps_key_and_missing_seal_fails_closed(tmp_path):
    config, data = tmp_path / "swb.yaml", tmp_path / "data"
    config.write_text(yaml.safe_dump(base_config(version=2, blocks={"mcp": {}})))
    first = Switchboard(config, data, env={})
    kid = first.webhook_keys.current_kid()
    signed = first.webhook_keys.sign(EVENT_ID, NOW, BODY)
    await first.aclose()
    second = Switchboard(config, data, env={})
    assert second.webhook_keys.current_kid() == kid
    assert second.webhook_keys.sign(EVENT_ID, NOW, BODY) == signed
    await second.aclose()
    (data / "claim-key").unlink()
    with pytest.raises(ConfigError, match="Missing claim-key"):
        Switchboard(config, data, env={})
