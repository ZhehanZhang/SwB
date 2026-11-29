from __future__ import annotations

import asyncio
import base64
import hmac
import json
import logging
import socket
import time
from contextlib import aclosing, asynccontextmanager, suppress

import httpx
import pytest
import uvicorn
from aiohttp import ClientConnectorError, TCPConnector, web

from conftest import STATIC_KEY, acall, base_config, eventually, new_core, payload
from switchboard.app import create_app
from switchboard.auth import Principal
from switchboard.companion import WEBHOOK_ROUTES_EVENT, client
from switchboard.companion.caps import registry, webhook
from switchboard.companion.caps._webhook_manifest import manifest, resolve, webhooks
from switchboard.companion.caps.base import CapabilityError, CompanionContext, JobContext
from switchboard.companion.caps.webhook import WebhookCapability

ENV = "SWB_WEBHOOK_ASSISTANT"
KEY_ENV = "SWB_KEY_ASSISTANT"
KEY = b"fixture-only signing key"
STANDARD_SECRET = "whsec_" + base64.b64encode(KEY).decode()
WEBHOOK = {"name": "assistant", "url": "http://127.0.0.1:8644/webhooks/swb",
           "auth": "standard-webhooks", "secret_env": ENV, "key_env": KEY_ENV}
MESSAGE = {"agent": "assistant", "conversation": "h_1234", "handle": "h_1234", "message_id": "msg_1",
           "from": {"agent": "sender"}, "subject": "Review", "text": "SwB framed content 火\n"}


def encode(**fields):
    return json.dumps({**WEBHOOK, **fields}).encode()


def write_manifest(tmp_path, monkeypatch, **fields):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = tmp_path / "swb" / "webhook"
    path.mkdir(parents=True, exist_ok=True)
    file = path / "assistant.json"
    file.write_bytes(encode(**fields))
    return file


def verify(headers, body, key):
    webhook_id = headers["webhook-id"]
    timestamp = headers["webhook-timestamp"]
    assert abs(time.time() - int(timestamp)) < 300
    signed_content = b".".join((webhook_id.encode(), timestamp.encode(), body))
    expected = base64.b64encode(hmac.new(key, signed_content, "sha256").digest()).decode()
    assert any(hmac.compare_digest(entry, f"v1,{expected}") for entry in headers["webhook-signature"].split())
    return webhook_id


@asynccontextmanager
async def receiver(handler):
    app = web.Application()
    app.router.add_post("/{path:.*}", handler)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        await web.SockSite(runner, listener).start()
        try:
            yield f"http://127.0.0.1:{listener.getsockname()[1]}"
        finally:
            await runner.cleanup()


@pytest.fixture
def job():
    async def unexpected(*args):
        pytest.fail("The webhook must only post to its receiver")

    return JobContext("test-job", unexpected, unexpected)


@pytest.mark.parametrize(("fields", "reason"), [
    ({"extra": "x"}, "five webhook manifest fields"),
    ({"name": "Assistant"}, "valid SwB agent"),
    ({"name": "owner"}, "valid SwB agent"),
    ({"name": "local"}, "valid SwB agent"),
    ({"auth": None}, "bearer authentication"),
    ({"secret_env": "HOME"}, "SWB_WEBHOOK_ prefix"),
    ({"secret_env": "SWB_WEBHOOK_"}, "SWB_WEBHOOK_ prefix"),
    ({"key_env": "HOME"}, "SWB_KEY_ prefix"),
    ({"key_env": "SWB_KEY_"}, "SWB_KEY_ prefix"),
    ({"key_env": "SWB_KEY_assistant"}, "SWB_KEY_ prefix"),
    ({"key_env": "SWB_KEY_ASSISTANT-1"}, "SWB_KEY_ prefix"),
    ({"url": "https://user:pass@127.0.0.1/"}, "HTTP or HTTPS"),
    ({"url": "http://127.0.0.1/#fragment"}, "HTTP or HTTPS"),
    ({"url": "http://127.0.0.1:0/"}, "HTTP or HTTPS"),
    ({"url": "http://127.1/"}, "HTTP or HTTPS"),
    ({"url": "http://127.0.0.1:65536/"}, "HTTP or HTTPS"),
    ({"url": "file:///tmp/file"}, "HTTP or HTTPS"),
])
def test_manifest_rejects_invalid_fields(fields, reason):
    with pytest.raises(ValueError, match=reason):
        manifest(encode(**fields))


def test_manifest_requires_an_agent_key_variable():
    data = {field: value for field, value in WEBHOOK.items() if field != "key_env"}
    with pytest.raises(ValueError, match="five webhook manifest fields"):
        manifest(json.dumps(data).encode())


def test_manifest_loading_reports_bad_files_and_keeps_valid_ones(tmp_path, monkeypatch, caplog):
    file = write_manifest(tmp_path, monkeypatch)
    file.with_name("bad.json").write_bytes(b"{broken")
    file.with_name("duplicate.json").write_bytes(encode())
    file.with_name("oversized.json").write_bytes(encode() + b" " * 32768)
    file.with_name("repeated-field.json").write_bytes(encode()[:-1] + b', "name": "spare"}')
    got, errors = webhooks()
    assert list(got) == ["assistant"]
    assert got["assistant"].secret_env == ENV
    assert got["assistant"].key_env == KEY_ENV
    assert errors == {
        "bad.json": "Check the JSON in this webhook manifest.",
        "duplicate.json": "Use each webhook agent name once.",
        "oversized.json": "Use a webhook manifest up to 32 KiB.",
        "repeated-field.json": "Use each webhook manifest field once.",
    }
    caps, unavailable = registry(("webhook",), tmp_path)
    assert isinstance(caps["webhook"], WebhookCapability) and unavailable == {}
    assert "Webhook manifest bad.json." in caplog.text


@pytest.mark.parametrize("host", [
    "8.8.8.8", "[2001:4860:4860::8888]", "169.254.169.254", "[fe80::1]", "0.0.0.0",
    "100.63.255.255", "100.128.0.0", "[::ffff:8.8.8.8]", "[::ffff:169.254.169.254]", "192.0.2.1", "239.0.0.1",
    "100.100.100.200", "[::ffff:100.100.100.200]", "[fd00:ec2::254]", "[fd00:ec2:1::1]",
])
def test_manifest_rejects_nonprivate_addresses(host):
    with pytest.raises(ValueError, match="local webhook address"):
        manifest(encode(url=f"http://{host}/"))


@pytest.mark.parametrize("host", [
    "127.0.0.1", "10.0.0.1", "172.16.0.1", "192.168.0.1", "[::1]", "[fd00::1]",
    "100.64.0.0", "100.127.255.255", "[::ffff:100.64.0.1]",
])
def test_manifest_accepts_loopback_and_private_addresses(host):
    assert manifest(encode(url=f"http://{host}/")).name == "assistant"


def test_manifest_checks_every_dns_address(monkeypatch):
    original = socket.getaddrinfo

    def getaddrinfo(host, port, **kwargs):
        assert host == "receiver.test"
        return original("127.0.0.1", port, **kwargs) + original("8.8.8.8", port, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    route = manifest(encode(url="http://receiver.test/"))
    with pytest.raises(ValueError, match="local webhook address"):
        resolve(route)


@pytest.mark.parametrize("host", ["10.0.0.1", "100.64.0.1", "[fd00::1]"])
def test_bearer_requires_tls_outside_loopback(host):
    with pytest.raises(ValueError, match="Use HTTPS"):
        manifest(encode(auth="bearer", url=f"http://{host}/"))
    assert manifest(encode(auth="bearer", url=f"https://{host}/")).name == "assistant"


def test_bearer_http_requires_every_dns_address_to_be_loopback(monkeypatch):
    original = socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, **kw:
                        original("127.0.0.1", port, **kw) + original("100.64.0.1", port, **kw))
    route = manifest(encode(auth="bearer", url="http://receiver.test/"))
    with pytest.raises(ValueError, match="Use HTTPS"):
        resolve(route)


@pytest.mark.parametrize("secret", [
    KEY.decode(), base64.b64encode(KEY).decode(), "whsec_!",
    "whsec_" + base64.b64encode(b"x" * 23).decode(), "whsec_" + base64.b64encode(b"x" * 65).decode(),
])
async def test_standard_webhooks_requires_the_signing_secret_format(secret, tmp_path, monkeypatch, job):
    def unexpected(*args, **kwargs):
        pytest.fail("An invalid signing secret reached a connection")

    write_manifest(tmp_path, monkeypatch)
    monkeypatch.setenv(ENV, secret)
    monkeypatch.setattr(webhook, "ClientSession", unexpected)
    cap = WebhookCapability()
    assert cap.available() is None
    with pytest.raises(CapabilityError, match="Check the local webhook"):
        await cap.invoke("wake", MESSAGE, job)


async def test_signs_exact_body_and_pins_checked_dns(tmp_path, monkeypatch, job):
    original = socket.getaddrinfo
    lookups, received = [], []

    def getaddrinfo(host, port, *args, **kwargs):
        if host == "receiver.test":
            lookups.append(host)
            assert len(lookups) == 1, "The connection must use the checked DNS addresses"
            host = "127.0.0.1"
        return original(host, port, *args, **kwargs)

    async def handle(request):
        body = await request.read()
        assert verify(request.headers, body, KEY) == MESSAGE["message_id"]
        received.append((request.host, request.content_type, json.loads(body)))
        return web.Response(status=202)

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    async with receiver(handle) as local:
        url = local.replace("127.0.0.1", "receiver.test")
        write_manifest(tmp_path, monkeypatch, url=url + "/webhooks/swb")
        monkeypatch.setenv(ENV, STANDARD_SECRET)
        cap = WebhookCapability()
        assert cap.available() is None
        assert await cap.invoke("wake", MESSAGE, job) == {}
    assert len(lookups) == 1
    assert received == [(url.removeprefix("http://"), "application/json", {
        "type": "swb.message", **MESSAGE, "reply": 'Call the SwB reply tool with conversation="h_1234" and your answer.',
    })]


async def test_send_rechecks_dns_and_keeps_the_secret_private(tmp_path, monkeypatch, caplog, job):
    original = socket.getaddrinfo
    lookups = []

    def getaddrinfo(host, port, *args, **kwargs):
        if host == "receiver.test":
            lookups.append(host)
            host = "127.0.0.1" if len(lookups) == 1 else "8.8.8.8"
        return original(host, port, *args, **kwargs)

    async def handle(request):
        assert await request.read()
        return web.Response(status=503)

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(webhook, "RETRY_BACKOFF_S", (0, 0))
    monkeypatch.setenv(ENV, STANDARD_SECRET)
    caplog.set_level(logging.DEBUG)
    async with receiver(handle) as local:
        write_manifest(tmp_path, monkeypatch, url=local.replace("127.0.0.1", "receiver.test"))
        cap = WebhookCapability()
        assert cap.available() is None and lookups == []
        with pytest.raises(CapabilityError, match="Check the local webhook") as failure:
            await cap.invoke("wake", MESSAGE, job)
    assert len(lookups) == 2
    assert STANDARD_SECRET not in str(failure.value) + caplog.text


async def test_route_registration_retries_startup_failure(tmp_path, monkeypatch):
    calls = []

    async def emit(kind, payload):
        calls.append((kind, payload))
        if len(calls) < 3:
            raise CapabilityError("SwB could not accept the device event.")
        return {"ok": True}

    def unavailable(*args, **kwargs):
        pytest.fail("Route registration queried DNS")

    write_manifest(tmp_path, monkeypatch, url="http://receiver.test/webhooks/swb")
    monkeypatch.setattr(socket, "getaddrinfo", unavailable)
    monkeypatch.setattr(webhook, "RETRY_BACKOFF_S", (0, 0))
    cap = WebhookCapability()
    assert cap.available() is None
    monkeypatch.setenv(KEY_ENV, "fixture-paired-key")
    await cap.run(CompanionContext("companion", emit))
    assert calls == [(WEBHOOK_ROUTES_EVENT, {"routes": [{"agent": "assistant", "key": "fixture-paired-key"}]})] * 3


async def test_companion_reports_only_refused_agent_names_after_partial_registration(tmp_path, monkeypatch, caplog):
    async def emit(kind, payload):
        return {"ok": True, "accepted": ["spare"], "refused": ["assistant", "swb_fixture-key"]}

    write_manifest(tmp_path, monkeypatch)
    monkeypatch.setenv(KEY_ENV, "swb_fixture-key")
    caps, unavailable = registry(("webhook",), tmp_path)
    assert not unavailable
    await caps["webhook"].run(CompanionContext("companion", emit))
    assert "Use the active paired key for assistant." in caplog.text
    assert "swb_fixture-key" not in caplog.text


@pytest.mark.parametrize("configured", [False, True])
async def test_companion_registers_empty_routes_when_it_has_no_usable_manifest(tmp_path, monkeypatch, configured):
    calls = []

    async def emit(kind, payload):
        calls.append((kind, payload))
        return {"ok": True}

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv(KEY_ENV, raising=False)
    if configured:
        write_manifest(tmp_path, monkeypatch)
    caps, unavailable = registry(("webhook",), tmp_path)
    assert unavailable == {}
    await caps["webhook"].run(CompanionContext("companion", emit))
    assert calls == [(WEBHOOK_ROUTES_EVENT, {"routes": []})]


@pytest.mark.parametrize("first", [429, 503, "timeout"])
async def test_transient_webhook_wakes_retry_with_the_same_id(first, tmp_path, monkeypatch, job):
    received = []
    retry = asyncio.Event()

    async def handle(request):
        body = await request.read()
        received.append((verify(request.headers, body, KEY), body))
        if len(received) > 1:
            retry.set()
            return web.Response(status=204)
        if first == "timeout":
            await retry.wait()
            return web.Response(status=204)
        return web.Response(status=first)

    monkeypatch.setenv(ENV, STANDARD_SECRET)
    monkeypatch.setattr(webhook, "TIMEOUT_S", 0.25)
    monkeypatch.setattr(webhook, "RETRY_BACKOFF_S", (0, 0))
    async with receiver(handle) as local:
        write_manifest(tmp_path, monkeypatch, url=local)
        cap = WebhookCapability()
        assert cap.available() is None
        try:
            assert await cap.invoke("wake", MESSAGE, job) == {}
        finally:
            retry.set()
    assert len(received) == 2 and received[0] == received[1]


async def test_connection_refused_is_retried(tmp_path, monkeypatch, job):
    original = TCPConnector._create_connection
    attempts, received = [], []

    async def connect(connector, request, *args, **kwargs):
        attempts.append(None)
        if len(attempts) < 3:
            raise ClientConnectorError(request.connection_key, ConnectionRefusedError())
        return await original(connector, request, *args, **kwargs)

    async def handle(request):
        received.append(verify(request.headers, await request.read(), KEY))
        return web.Response(status=204)

    monkeypatch.setenv(ENV, STANDARD_SECRET)
    monkeypatch.setattr(webhook, "RETRY_BACKOFF_S", (0, 0))
    monkeypatch.setattr(TCPConnector, "_create_connection", connect)
    async with receiver(handle) as local:
        write_manifest(tmp_path, monkeypatch, url=local)
        cap = WebhookCapability()
        assert cap.available() is None
        assert await cap.invoke("wake", MESSAGE, job) == {}
    assert len(attempts) == 3
    assert received == [MESSAGE["message_id"]]


async def test_bearer_and_redirect_refusal(tmp_path, monkeypatch, caplog, job):
    secret = "fixture-only-bearer"
    seen = []

    async def handle(request):
        seen.append(request.path)
        assert hmac.compare_digest(request.headers["Authorization"], f"Bearer {secret}")
        assert "webhook-signature" not in request.headers
        if request.path == "/webhooks/swb" and len(seen) == 1:
            return web.Response(body=b"x" * 256_000)
        raise web.HTTPTemporaryRedirect(location="/redirected")

    monkeypatch.setenv(ENV, secret)
    caplog.set_level(logging.DEBUG)
    async with receiver(handle) as local:
        write_manifest(tmp_path, monkeypatch, auth="bearer", url=local + "/webhooks/swb")
        cap = WebhookCapability()
        assert cap.available() is None
        assert await cap.invoke("wake", MESSAGE, job) == {}
        with pytest.raises(CapabilityError, match="Check the local webhook") as failure:
            await cap.invoke("wake", MESSAGE, job)
    assert seen == ["/webhooks/swb"] * 2
    assert secret not in str(failure.value) + caplog.text


async def test_webhook_routes_require_the_exact_active_key_and_allow_device_moves(tmp_path, capy, caplog):
    core = new_core(tmp_path, capy)
    caplog.set_level(logging.INFO)

    def pair_device(name):
        code = core.companions.mint(core.cfg.public_url, origin="test", source="owner", client="test")["code"]
        return core.companions.pair({"code": code, "name": name, "platform": "test",
                                     "capabilities": [WebhookCapability().manifest()]}, client="test")

    def activate(agent):
        code = core.connections.mint(agent=agent, project=None, client=None, by="owner")["code"]
        return core.connections.redeem(code)

    async def claim(http, device, *routes):
        return await http.post("/companion/emit", headers={"Authorization": f"Bearer {device['device_key']}"}, json={
            "capability": "webhook", "kind": WEBHOOK_ROUTES_EVENT, "payload": {
                "routes": [{"agent": agent, "key": key} for agent, key in routes],
            },
        })

    def api():
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(core)), base_url=core.cfg.public_url)

    try:
        first, second = pair_device("First device"), pair_device("Second device")
        first_id, second_id = first["companion_id"], second["companion_id"]
        proof, spare, alternate = activate("assistant"), activate("spare"), activate("assistant")
        stale = activate("stale")
        assert core.connections.revoke(key_id=stale["key_id"]) == 1
        async with (api() as http,
                    aclosing(core.companions.events(first_id, 30)) as stream,
                    aclosing(core.companions.events(second_id, 30)) as other):
            await anext(stream)
            await anext(other)
            assert (await claim(http, first, ("assistant", ""))).status_code == 403
            assert (await claim(http, first, ("assistant", STATIC_KEY))).status_code == 403
            assert (await claim(http, first, ("assistant", spare["key"]))).status_code == 403
            assert (await claim(http, first, ("assistant", proof["key"]))).status_code == 200
            denied = await claim(http, second, ("assistant", spare["key"]))
            assert denied.status_code == 403
            assert denied.json() == {"error": "Use the active paired keys for the webhook routes.", "refused": ["assistant"]}
            mixed = await claim(http, second, ("stale", stale["key"]), ("spare", spare["key"]), ("assistant", spare["key"]))
            assert mixed.status_code == 200
            assert mixed.json() == {"ok": True, "accepted": ["spare"], "refused": ["stale", "assistant"]}
            listing = core.companions.list(details=True)
            assert {row["id"]: row["webhook_routes"] for row in listing} == {first_id: ["assistant"], second_id: ["spare"]}
            assert core.companions._streams[second_id].webhook_agents == {"spare"}
            old_queue = core.companions._streams[first_id].events
            sender = Principal("capy", "test:capy", "key", trust="owner")
            await core.send(sender, to="agent:assistant", task="Stay in the mailbox until the new device reads it.")
            await eventually(lambda: not old_queue.empty())

            assert (await claim(http, second, ("assistant", proof["key"]))).status_code == 200
            old_queue.put_nowait(("ping", "{}", None))
            assert (await asyncio.wait_for(anext(stream), 1))[0] == "ping"
            assert core.companions._webhook_route("assistant") == (second_id, proof["key_id"])
            [moved] = core.audit.recent(action="companion_webhook_route", outcome="replaced")
            rejected = core.audit.recent(action="companion_webhook_route", outcome="refused")
            assert (moved["target"], json.loads(moved["ref"])) == (second_id, ["assistant"])
            assert first_id in moved["detail"]
            assert [json.loads(row["ref"]) for row in rejected if row["target"] == second_id] == [
                ["assistant"], ["stale"], ["assistant"],
            ]
            assert [json.loads(row["ref"]) for row in rejected if row["target"] == first_id] == [["assistant"]] * 3
            assert all(first_id not in row["detail"] and "First device" not in row["detail"] for row in rejected)

            assert (await claim(http, first)).status_code == 200
            assert core.companions._webhook_route("assistant") == (second_id, proof["key_id"])
            assert core.connections.revoke(key_id=proof["key_id"]) == 1
            assert core.companions._webhook_route("assistant") is None
            assert (await claim(http, first, ("assistant", proof["key"]))).status_code == 403
            assert (await claim(http, first, ("assistant", alternate["key"]))).status_code == 200
            assert (await claim(http, first)).status_code == 200
            assert core.companions._webhook_route("assistant") is None
            assert (await claim(http, first, ("assistant", alternate["key"]))).status_code == 200
            assert all(key["key"] not in caplog.text + json.dumps(core.audit.recent()) for key in (proof, spare, alternate, stale))
    finally:
        await core.aclose()

    core = new_core(tmp_path, capy)
    try:
        async with api() as http, aclosing(core.companions.events(second["companion_id"], 30)) as stream:
            await anext(stream)
            assert core.companions._webhook_route("assistant") == (first_id, alternate["key_id"])
            sender = Principal("capy", "test:capy", "key", trust="owner")
            out = await core.send(sender, to="agent:assistant", task="Keep this wake for startup.")
            [drop] = core.audit.recent(action="companion_webhook_wake", outcome="dropped", limit=1)
            assert (drop["source"], drop["target"], drop["detail"]) == ("assistant", first["companion_id"], "Companion offline.")
            assert out["handle"] in {item["handle"] for item in core.inbox.read(owner="assistant", advance=False)["items"]}

            assert core.companions.revoke(first_id, origin="test", source="owner", client="test")
            assert (await claim(http, second, ("assistant", alternate["key"]))).status_code == 200
            pending = core.companions._streams[second["companion_id"]].events
            for _ in range(pending.maxsize):
                pending.put_nowait(("ping", "{}", None))
            await core.send(sender, to="agent:assistant", task="Leave this wake in the mailbox.")
            [busy] = core.audit.recent(action="companion_webhook_wake", outcome="dropped", limit=1)
            assert (busy["source"], busy["target"], busy["detail"]) == ("assistant", second["companion_id"], "Companion busy.")
    finally:
        await core.aclose()


async def test_webhook_reply_and_failed_delivery_through_companion(tmp_path, capy, monkeypatch, caplog):
    monkeypatch.setenv(ENV, STANDARD_SECRET)
    monkeypatch.setattr(webhook, "RETRY_BACKOFF_S", (0, 0))
    caplog.set_level(logging.INFO)
    received = []

    async def handle(request):
        raw = await request.read()
        data = json.loads(raw)
        assert verify(request.headers, raw, KEY) == data["message_id"]
        received.append(data)
        if data["subject"] == "Keep in inbox":
            return web.Response(status=502, text=STANDARD_SECRET)
        reply = payload(await acall(http, keys["assistant"], "reply", {
            "conversation": data["handle"], "text": "Review complete.", "final": True,
        }))
        assert reply["delivered"]
        return web.Response(status=204)

    async with receiver(handle) as local:
        write_manifest(tmp_path, monkeypatch, url=local + "/webhooks/swb")
        caps, unavailable = registry(("webhook",), tmp_path)
        assert not unavailable
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            url = f"http://127.0.0.1:{listener.getsockname()[1]}"
            core = new_core(tmp_path, capy, config=base_config(version=2, blocks={"mcp": {}}, public_url=url))
            core.cfg.key_scopes["assistant"] = ("general",)
            core.projects.create(slug="private", name="Private", private=True)
            keys = {}
            for agent in ("assistant", "spare"):
                code = core.connections.mint(agent=agent, project=None, client=None, by="owner")["code"]
                keys[agent] = core.connections.redeem(code)["key"]
            monkeypatch.setenv(KEY_ENV, keys["assistant"])
            server = uvicorn.Server(uvicorn.Config(create_app(core), log_config=None, access_log=False, ws="none"))
            serving = asyncio.create_task(server.serve(sockets=[listener]))
            try:
                await eventually(lambda: server.started)
                async with httpx.AsyncClient(base_url=url, trust_env=False) as http:
                    pairing_code = payload(await acall(http, STATIC_KEY, "companion_code"))["code"]
                    state = await client.pair(url, pairing_code, caps, ("webhook",), tmp_path)
                    state_path = tmp_path / "companion" / "companion.json"
                    state.save(state_path)
                    companion = asyncio.create_task(client.run(state, state_path, caps))
                    try:
                        def registered():
                            stream = core.companions._streams.get(state.companion_id)
                            return stream is not None and stream.webhook_agents == {"assistant"}

                        await eventually(registered)
                        [device] = payload(await acall(http, STATIC_KEY, "companion_list"))["companions"]
                        assert device["webhook_routes"] == ["assistant"]
                        other = payload(await acall(http, STATIC_KEY, "send", {"to": "agent:spare", "task": "Other route."}))
                        cursor = core.inbox.head()
                        hidden = payload(await acall(http, STATIC_KEY, "send", {
                            "to": "agent:assistant", "project": "private", "task": "Private project text.",
                        }))
                        sender = Principal("spare", "test:spare", "key", trust="external")
                        out = await core.send(sender, to="agent:assistant", task="Please review 火.")
                        assert other["delivered"] and hidden["delivered"] and out["delivered"]
                        await eventually(lambda: core.inbox.handle(out["handle"])["status"] == "answered")
                        async with http.stream("GET", "/inbox/events", headers={
                            "Authorization": f"Bearer {keys['assistant']}", "Last-Event-ID": str(cursor),
                        }) as response:
                            assert response.status_code == 200
                            lines = response.aiter_lines()
                            async for line in lines:
                                if line == "event: item":
                                    item = json.loads((await anext(lines))[6:])
                                    break
                            else:
                                pytest.fail("The mailbox stream did not deliver the visible item")
                        assert item["handle"] == out["handle"]
                        assert received == [{
                            "type": "swb.message", "agent": "assistant", "conversation": out["handle"], "handle": out["handle"],
                            "message_id": item["message_id"], "from": item["from"], "subject": item["subject"], "text": item["text"],
                            "reply": f'Call the SwB reply tool with conversation="{out["handle"]}" and your answer.',
                        }]
                        assert "Please review 火." in item["text"]
                        assert "[swb from " in item["text"]
                        result = payload(await acall(http, keys["spare"], "result", {"conversation": out["handle"]}))
                        assert "Review complete." in result["final"]["text"]

                        follow_up = await core.agent_send(sender, to="assistant", text="Please review this update.", in_reply_to=out["handle"])
                        await eventually(lambda: core.inbox.handle(follow_up["handle"])["status"] == "answered")
                        assert (received[-1]["conversation"], received[-1]["handle"]) == (out["handle"], follow_up["handle"])

                        failed = payload(await acall(http, STATIC_KEY, "send", {
                            "to": "agent:assistant", "task": "Read in the mailbox.", "title": "Keep in inbox",
                        }))
                        await eventually(lambda: core.audit.recent(action="companion_webhook_wake", outcome="dropped"))
                        assert len(received) == 5 and {item["handle"] for item in received[-3:]} == {failed["handle"]}
                        assert len({item["message_id"] for item in received[-3:]}) == 1
                        inbox = payload(await acall(http, keys["assistant"], "inbox", {"peek": True}))
                        assert failed["handle"] in {item["handle"] for item in inbox["items"]}
                        assert core.inbox.handle(failed["handle"])["status"] == "delivered"
                        assert STANDARD_SECRET not in json.dumps(core.audit.recent()) + caplog.text + state_path.read_text()
                        assert all(key not in json.dumps(received) + json.dumps(core.audit.recent()) + caplog.text + state_path.read_text()
                                   for key in keys.values())
                    finally:
                        companion.cancel()
                        with suppress(asyncio.CancelledError):
                            await companion
            finally:
                server.should_exit = True
                await asyncio.wait_for(serving, 5)
