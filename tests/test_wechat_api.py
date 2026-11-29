import asyncio
import base64
import json
import logging
import traceback

import httpcore
import httpx
import pytest

from switchboard import __version__
from switchboard.blocks.wechat.api import Session, WeChatAPI, WeChatError, WeChatTimeout, valid_base_url

SESSION = Session("synthetic-bot-token", "bot@example", "owner@example", "https://region.weixin.qq.com/")
QR = "synthetic-qr+/?&"
PIN = "012345"


@pytest.fixture
async def make_api():
    apis = []

    def create(handler=None):
        api = WeChatAPI(httpx.MockTransport(handler) if handler is not None else None)
        apis.append(api)
        return api

    yield create
    for api in apis:
        await api.aclose()


def check_app_headers(request):
    assert request.headers["iLink-App-Id"] == "bot"
    assert request.headers["iLink-App-ClientVersion"] == str(0x02040A)
    assert "SKRouteTag" not in request.headers


def check_post_headers(request):
    check_app_headers(request)
    assert request.headers["Content-Type"] == "application/json"
    assert request.headers["AuthorizationType"] == "ilink_bot_token"
    uin = base64.b64decode(request.headers["X-WECHAT-UIN"], validate=True).decode("ascii")
    assert uin.isdecimal() and 0 <= int(uin) < 2**32


async def test_qr_flow(make_api):
    started = {"qrcode": QR, "qrcode_img_content": "https://example.test/qr-image"}
    redirect = {"status": "scaned_but_redirect", "redirect_host": "region.weixin.qq.com"}
    confirmed = {
        "status": "confirmed",
        "bot_token": SESSION.token,
        "ilink_bot_id": SESSION.bot_id,
        "ilink_user_id": SESSION.owner_id,
        "baseurl": SESSION.base_url,
    }
    responses = iter((started, redirect, {"status": "need_verifycode"}, confirmed))

    def handle(request):
        response = next(responses)
        check_app_headers(request)
        assert "Authorization" not in request.headers
        if response is started:
            check_post_headers(request)
            assert request.method == "POST"
            assert request.url.host == "ilinkai.weixin.qq.com"
            assert request.url.path == "/ilink/bot/get_bot_qrcode"
            assert dict(request.url.params) == {"bot_type": "3"}
            assert json.loads(request.content) == {"local_token_list": []}
        else:
            assert request.method == "GET"
            assert request.url.path == "/ilink/bot/get_qrcode_status"
            assert request.url.host == ("ilinkai.weixin.qq.com" if response is redirect else "region.weixin.qq.com")
            assert request.content == b""
            assert "AuthorizationType" not in request.headers
            assert "X-WECHAT-UIN" not in request.headers
            assert request.extensions["timeout"]["read"] == 35
            params = {"qrcode": QR}
            if response is confirmed:
                params["verify_code"] = PIN
            assert dict(request.url.params) == params
        return httpx.Response(200, json=response)

    api = make_api(handle)
    assert await api.qr_start() == started
    assert await api.qr_status(QR) == redirect
    assert await api.qr_status(QR, redirect["redirect_host"]) == {"status": "need_verifycode"}
    assert await api.qr_status(QR, redirect["redirect_host"], PIN) == confirmed


async def test_authenticated_calls(make_api):
    messages = []
    paths = []
    updates = {
        "ret": 0, "msgs": [{"message_id": 18446744073709551615}], "get_updates_buf": "next", "longpolling_timeout_ms": 42000,
    }

    def handle(request):
        assert request.method == "POST"
        assert request.url.scheme == "https"
        assert request.url.host == "region.weixin.qq.com"
        assert not request.url.query
        check_post_headers(request)
        assert request.headers["Authorization"] == f"Bearer {SESSION.token}"
        path = request.url.path.removeprefix("/ilink/bot/")
        paths.append(path)
        body = json.loads(request.content)
        assert body.pop("base_info") == {"channel_version": "2.4.10", "bot_agent": f"SwB/{__version__}"}

        if path == "getupdates":
            assert request.extensions["timeout"]["read"] == 42
            assert body == {"get_updates_buf": "cursor"}
            return httpx.Response(200, json=updates)
        if path == "sendmessage":
            assert set(body) == {"msg"}
            messages.append(body["msg"])
            return httpx.Response(200, json={"ret": 0, "message_id": 99})
        assert body == {}
        return httpx.Response(200, json={"ret": 0})

    api = make_api(handle)
    assert await api.updates(SESSION, "cursor", 42000) == updates
    client_id = await api.send(SESSION, "reply-context", "你好")
    second_id = await api.send(SESSION, "reply-context", "你好")
    assert client_id and second_id and client_id != second_id
    for message, wire_id in zip(messages, (client_id, second_id), strict=True):
        assert message == {
            "from_user_id": "",
            "to_user_id": SESSION.owner_id,
            "client_id": wire_id,
            "message_type": 2,
            "message_state": 2,
            "context_token": "reply-context",
            "item_list": [{"type": 1, "text_item": {"text": "你好"}}],
        }
    assert await api.notify(SESSION, start=True) is None
    assert await api.notify(SESSION, start=False) is None
    assert paths == ["getupdates", "sendmessage", "sendmessage", "msg/notifystart", "msg/notifystop"]
    assert SESSION.token not in repr(SESSION)


@pytest.mark.parametrize("url", (
    "https://weixin.qq.com",
    "https://ilinkai.weixin.qq.com",
    "HTTPS://REGION-1.ilinkai.weixin.qq.com/",
))
def test_valid_base_urls(url):
    assert valid_base_url(url)


@pytest.mark.parametrize("url", (
    "http://ilinkai.weixin.qq.com", "//ilinkai.weixin.qq.com", "ilinkai.weixin.qq.com",
    "https://notweixin.qq.com", "https://weixin.qq.com.example.test", "https://weixin.qq.com.",
    "https://a..weixin.qq.com", "https://-a.weixin.qq.com", "https://a_.weixin.qq.com",
    "https://user:synthetic-secret@ilinkai.weixin.qq.com", "https://weixin.qq.com@example.test",
    "https://weixin.qq.com:443", "https://weixin.qq.com:", "https://weixin.qq.com:8000",
    "https://weixin.qq.com/ilink", "https://weixin.qq.com//", "https://weixin.qq.com/%2f",
    "https://weixin.qq.com?", "https://weixin.qq.com#",
    "https://weixin.qq.com\\@example.test", "https://weixin.qq.com\n", " https://weixin.qq.com",
    "https://weixın.qq.com", "https://127.0.0.1", "",
))
async def test_invalid_base_urls_fail_before_transport(make_api, url):
    assert not valid_base_url(url)
    api = make_api(lambda request: pytest.fail("invalid base URL reached transport"))
    with pytest.raises(WeChatError, match="^Invalid WeChat base URL$"):
        await api.updates(Session(SESSION.token, SESSION.bot_id, SESSION.owner_id, url), "", 35000)


@pytest.mark.parametrize("host", (
    "https://weixin.qq.com", "weixin.qq.com/", "weixin.qq.com:443", "weixin.qq.com%2F",
    "weixin.qq.com@example.test", "user@weixin.qq.com", "weixin.qq.com.example.test", "notweixin.qq.com", "",
))
async def test_redirect_host_must_be_a_bare_trusted_host(make_api, host):
    api = make_api(lambda request: pytest.fail("invalid redirect host reached transport"))
    with pytest.raises(WeChatError, match="^Invalid WeChat redirect host$"):
        await api.qr_status(QR, host, PIN)


@pytest.mark.parametrize(("status", "payload", "code"), (
    (302, b"synthetic response secret", None),
    (429, b"synthetic response secret", None),
    (503, b"synthetic response secret", None),
    (200, b"synthetic response secret", None),
    (200, b'["synthetic response secret"]', None),
    (200, b'{"ret": true, "errmsg": "synthetic response secret"}', None),
    (200, b'{"ret": -1, "errcode": -14, "errmsg": "synthetic response secret"}', -14),
    (200, b'{"ret": -14, "errcode": 999, "errmsg": "synthetic response secret"}', -14),
    (200, b'{"ret": -1, "errcode": 999, "errmsg": "synthetic response secret"}', 999),
    (200, b'{"ret": 102, "errmsg": "synthetic response secret"}', 102),
))
async def test_errors_are_safe_and_send_is_never_retried(make_api, status, payload, code):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(status, content=payload, headers={
            "Location": "https://ilinkai.weixin.qq.com/ilink/bot/sendmessage",
            "Retry-After": "0",
        })

    api = make_api(handle)
    with pytest.raises(WeChatError) as caught:
        await api.send(SESSION, "synthetic context secret", "synthetic message secret")
    assert caught.value.status_code == status
    assert caught.value.code == code
    assert len(calls) == 1
    assert caught.value.__context__ is None
    assert "synthetic" not in str(caught.value)
    assert str(calls[0].url) not in str(caught.value)


@pytest.mark.parametrize(("error", "expected"), [
    (httpx.ReadTimeout, WeChatTimeout),
    (httpx.ConnectError, WeChatError),
])
async def test_transport_errors_do_not_chain_or_log_secret_urls(make_api, caplog, error, expected):
    def handle(request):
        raise error(f"sensitive {request.url}", request=request)

    caplog.set_level(logging.DEBUG)
    api = make_api(handle)
    with pytest.raises(expected) as caught:
        await api.qr_status(QR, pin=PIN)
    assert type(caught.value) is expected
    assert caught.value.code is None and caught.value.status_code is None
    assert caught.value.__context__ is None
    observed = "".join(traceback.format_exception(caught.value)) + caplog.text
    for value in ("synthetic-qr", PIN, "https://", "get_qrcode_status?"):
        assert value not in observed


async def test_updates_timeout_is_a_total_deadline(make_api):
    async def handle(request):
        await asyncio.Event().wait()

    api = make_api(handle)
    with pytest.raises(WeChatTimeout):
        await api.updates(SESSION, "", 5)


async def test_httpx_wire_logs_are_suppressed_only_during_request(make_api, monkeypatch, caplog):
    reading = asyncio.Event()
    reply = asyncio.Event()
    written = bytearray()
    payload = b'{"status":"need_verifycode","echo":"mock-response-secret"}'

    class FakeStream:
        async def start_tls(self, *args, **kwargs):
            return self

        async def write(self, buffer, timeout=None):
            written.extend(buffer)

        async def read(self, max_bytes, timeout=None):
            reading.set()
            await reply.wait()
            return (
                b"HTTP/1.1 200 mock-reason-secret\r\n"
                b"X-Echo: mock-header-secret\r\n"
                + f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii")
                + payload
            )

        async def aclose(self):
            pass

        def get_extra_info(self, name):
            return None

    async def connect_tcp(self, host, port, **kwargs):
        assert (host, port) == ("ilinkai.weixin.qq.com", 443)
        return FakeStream()

    monkeypatch.setenv("HTTPS_PROXY", "http://localhost:1")
    monkeypatch.setenv("SSL_CERT_FILE", "/nonexistent-ilink-test-cert.pem")
    monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", connect_tcp)
    caplog.set_level(logging.DEBUG)
    api = make_api()
    async with asyncio.TaskGroup() as tasks:
        poll = tasks.create_task(api.qr_status(QR, pin=PIN))
        try:
            await asyncio.wait_for(reading.wait(), timeout=1)
            logging.getLogger("httpcore.http11").debug("concurrent unrelated trace")
        finally:
            reply.set()
    assert poll.result()["status"] == "need_verifycode"
    assert b"qrcode=synthetic-qr%2B%2F%3F%26&verify_code=012345" in written
    assert "concurrent unrelated trace" in caplog.messages
    for value in ("synthetic-qr", PIN, "get_qrcode_status", "mock-response-secret", "mock-reason-secret", "mock-header-secret"):
        assert value not in caplog.text


async def test_closes_the_injected_transport():
    class ClosingTransport(httpx.AsyncBaseTransport):
        closed = False

        async def aclose(self):
            self.closed = True

    transport = ClosingTransport()
    await WeChatAPI(transport).aclose()
    assert transport.closed
