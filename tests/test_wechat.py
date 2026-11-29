import asyncio
import json
from collections import defaultdict
from contextlib import contextmanager
from io import BytesIO

import httpx
import pytest
import yaml
from PIL import Image
from starlette.testclient import TestClient

from conftest import OWNER, PUBLIC, SECOND_KEY, STATIC_KEY, access_verifier, base_config, call, error_text, payload
from switchboard.app import create_app
from switchboard.blocks import BlockError
from switchboard.blocks import wechat
from switchboard.core import Switchboard

STATUS = "/api/connections/wechat"
ACCOUNT = "owner-example@im.wechat"
STRANGER = "other-example@im.wechat"
BOT = "bot-example@im.bot"
ORIGIN = "https://ilinkai.weixin.qq.com"
TOKEN = "fake-bot-token-for-testing"
QR_CONTENT = "https://example.test/sample-qr-payload"
PIN = "09437"


async def until(check):
    async with asyncio.timeout(3):
        while not (result := check()):
            await asyncio.sleep(0.002)
        return result


class FakeClawBot:
    def __init__(self):
        self.qr = asyncio.Queue()
        self.updates = asyncio.Queue()
        self.calls = defaultdict(list)
        self.refresh = None

    async def request(self, request):
        method = request.url.path.removeprefix("/ilink/bot/")
        self.calls[method].append((request.url, json.loads(request.content) if request.content else None,
                                   request.headers.get("authorization")))
        if method == "get_bot_qrcode":
            serial = len(self.calls[method])
            data = {"qrcode": f"fake-lookup-{serial}", "qrcode_img_content": f"{QR_CONTENT}/{serial}"}
            if serial > 1 and self.refresh is not None:
                data = await self.refresh.get()
        elif method == "get_qrcode_status":
            data = await self.qr.get()
        elif method == "getupdates":
            data = await self.updates.get()
        else:
            assert method in ("msg/notifystart", "msg/notifystop", "sendmessage")
            data = {"ret": 0}
        if isinstance(data, httpx.Response):
            return data
        if isinstance(data, Exception):
            raise data
        return httpx.Response(200, json=data)

    def confirmed(self, *, owner=ACCOUNT, include_owner=True, token=TOKEN):
        return {"status": "confirmed", "ilink_bot_id": BOT, "bot_token": token, "baseurl": ORIGIN,
                **({"ilink_user_id": owner} if include_owner else {})}

    def deliver(self, client, queue, data):
        async def put():
            queue.put_nowait(data)

        client.portal.call(put)


def message(mid, *, owner=ACCOUNT, **kwargs):
    return {"from_user_id": owner, "to_user_id": BOT, "message_type": 1, "message_id": mid,
            "item_list": [{"type": 1, "text_item": {"text": f"hello {mid}"}}], "context_token": f"fake-context-{mid}",
            **kwargs}


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setattr(wechat, "POLL_INTERVAL_S", 0.002)
    path = tmp_path / "switchboard.yaml"

    @contextmanager
    def start(claw=None, *, routine=None, **config):
        claw = FakeClawBot() if claw is None else claw
        blocks = {
            "mcp": {},
            "wechat": {"use": "wechat", "agents": {"claude": ["owner"]}, **config},
        }
        env = {"SWB_KEY_CLAUDE": STATIC_KEY, "SWB_KEY_SECOND": SECOND_KEY}
        options = {"wechat": {"transport": httpx.MockTransport(claw.request)}}
        if routine is not None:
            from test_project_routines import BOTH, TOKEN

            blocks["claude-routine"] = {"routines": {"claude": BOTH["claude"]}}
            env["GENERAL_TOKEN"] = TOKEN
            options["claude-routine"] = {"transport": httpx.MockTransport(routine.handler)}
        path.write_text(yaml.safe_dump(base_config(version=2, blocks=blocks)))
        core = Switchboard(path, tmp_path / "data", env=env,
                           access_verifier=access_verifier,
                           block_options=options)
        with TestClient(create_app(core), base_url=PUBLIC, follow_redirects=False) as client:
            yield core, client, core.blocks["wechat"], claw

    return start


def writes(client):
    csrf = client.get("/auth/session", headers=OWNER).json()["csrf"]
    return {**OWNER, "origin": PUBLIC, "x-csrf-token": csrf}


def state(client, block, expected):
    client.portal.call(until, lambda: block.setup()["login"]["state"] == expected)
    return client.get(STATUS, headers=OWNER).json()["details"]


def test_wechat_polling_waits_for_update_promotion(run):
    with run() as (core, client, block, claw):
        async def check():
            core.updates.candidate = core.updates.installed
            bound = wechat.Session(TOKEN, BOT, ACCOUNT, ORIGIN)
            block._bound, block._state = bound, "confirmed"
            block._spawn_poll(bound)
            await asyncio.sleep(0)
            assert not claw.calls
            core.updates.path.mkdir(mode=0o700)
            core.updates.result.write_text(json.dumps({"version": core.updates.installed, "outcome": "applied"}))
            await until(lambda: claw.calls["getupdates"])
            assert len(claw.calls["msg/notifystart"]) == 1

        client.portal.call(check)


def test_qr_status_refresh_pin_confirmation_and_owner_auth(run, caplog):
    with run() as (core, client, block, claw):
        assert state(client, block, "idle")["login"]["can_start"]
        assert client.get(STATUS).status_code == 401
        assert client.post(f"{STATUS}/login", headers={**OWNER, "origin": PUBLIC}, json={}).status_code == 403
        headers = writes(client)
        assert client.post(f"{STATUS}/login", headers=headers, json={}).status_code == 200
        assert client.post(f"{STATUS}/login", headers=headers, json={}).status_code == 409
        client.portal.call(until, lambda: claw.calls["get_qrcode_status"])
        waiting = state(client, block, "waiting")["login"]
        assert waiting == {"state": "waiting", "generation": 1, "has_qr": True, "can_start": False}
        qr_url = f"{STATUS}/qr?generation=1"
        assert client.get(qr_url).status_code == 401
        assert client.get(qr_url, headers={"Authorization": f"Bearer {STATIC_KEY}"}).status_code == 401
        image = client.get(qr_url, headers=OWNER)
        assert image.headers["content-type"] == "image/png"
        assert image.headers["cache-control"] == "no-store"
        assert Image.open(BytesIO(image.content)).format == "PNG"
        claw.refresh = asyncio.Queue()
        claw.deliver(client, claw.qr, {"status": "expired"})
        client.portal.call(until, lambda: len(claw.calls["get_bot_qrcode"]) == 2)
        assert state(client, block, "waiting")["login"] == {
            "state": "waiting", "generation": 1, "has_qr": False, "can_start": False,
        }
        assert client.get(qr_url, headers=OWNER).status_code == 404
        claw.deliver(client, claw.refresh, {"qrcode": "fake-lookup-2", "qrcode_img_content": f"{QR_CONTENT}/2"})
        client.portal.call(until, lambda: len(claw.calls["get_qrcode_status"]) == 2)
        assert state(client, block, "waiting")["login"]["generation"] == 2
        assert client.get(qr_url, headers=OWNER).status_code == 404
        assert client.get(f"{STATUS}/qr?generation=2", headers=OWNER).content != image.content
        claw.deliver(client, claw.qr, {"status": "scaned_but_redirect", "redirect_host": "region.weixin.qq.com"})
        assert state(client, block, "scanned")["owner_id"] is None
        client.portal.call(until, lambda: len(claw.calls["get_qrcode_status"]) == 3)
        assert claw.calls["get_qrcode_status"][-1][0].host == "region.weixin.qq.com"
        claw.deliver(client, claw.qr, {"status": "need_verifycode"})
        assert not state(client, block, "pin_required")["login"]["has_qr"]
        pin_url = f"{STATUS}/login/pin"
        assert client.post(pin_url, headers={**OWNER, "origin": PUBLIC}, json={"pin": PIN, "generation": 2}).status_code == 403
        assert client.post(pin_url, headers=headers, json={"pin": "x", "generation": 2}).status_code == 409
        assert client.post(pin_url, headers=headers, json={"pin": PIN, "generation": 1}).status_code == 409
        assert client.post(pin_url, headers=headers, json={"pin": PIN, "generation": 2}).json() == {"ok": True}
        client.portal.call(until, lambda: len(claw.calls["get_qrcode_status"]) == 4)
        assert claw.calls["get_qrcode_status"][-1][0].params["verify_code"] == PIN
        confirmed = claw.confirmed()
        del confirmed["baseurl"]
        claw.deliver(client, claw.qr, confirmed)
        assert state(client, block, "confirmed")["owner_id"] == ACCOUNT
        assert client.get(f"{STATUS}/qr?generation=2", headers=OWNER).status_code == 404
        protected = core.store.one("SELECT sealed FROM block_secrets WHERE block = 'wechat' AND name = 'session'")
        assert protected["sealed"] and TOKEN not in protected["sealed"]
        tokens = client.get("/api/tokens", headers=OWNER)
        assert tokens.status_code == 200 and "wechat" not in tokens.text.lower()
        for secret in (PIN, TOKEN, QR_CONTENT, "fake-lookup-1"):
            assert secret not in caplog.text
            assert secret not in client.get(STATUS, headers=OWNER).text


def test_only_owner_text_routes_and_only_its_context_can_reply(run):
    with run() as (core, client, block, claw):
        assert client.post(f"{STATUS}/login", headers=writes(client), json={}).status_code == 200
        claw.deliver(client, claw.qr, claw.confirmed())
        state(client, block, "confirmed")
        claw.deliver(client, claw.updates, {"msgs": [
            message(1, owner=STRANGER), message(2, group_id="a-group"), message(3, message_type=2),
            message(4, item_list=[{"type": 2, "image_item": {}}]), message(5, to_user_id="different-bot"),
            message(6), message(7), message(7),
        ], "get_updates_buf": "cursor-one"})
        client.portal.call(until, lambda: len(claw.calls["getupdates"]) == 2)
        assert claw.calls["getupdates"][-1][1]["get_updates_buf"] == "cursor-one"
        rows = core.store.q("SELECT handle, data FROM inbox WHERE kind = 'wechat_event' ORDER BY id")
        assert len(rows) == 2
        a, b = (json.loads(row["data"]) for row in rows)
        assert a["trust"] == b["trust"] == "owner"
        assert a["raw_text"] == "hello 6" and b["raw_text"] == "hello 7"
        assert "fake-context" not in json.dumps([a, b])
        ref = rows[0]["handle"]
        assert "your own inbox" in error_text(call(client, SECOND_KEY, "wechat_reply", {"ref": ref, "text": "wrong agent"}))
        result = payload(call(client, STATIC_KEY, "wechat_reply", {"ref": ref, "text": "reply to 6"}))
        assert result["message"].startswith("swb-")
        outbound = claw.calls["sendmessage"][0][1]["msg"]
        assert outbound["to_user_id"] == ACCOUNT
        assert outbound["context_token"] == "fake-context-6"
        assert outbound["item_list"] == [{"type": 1, "text_item": {"text": "reply to 6"}}]
        assert payload(call(client, STATIC_KEY, "reply", {"conversation": rows[1]["handle"], "text": "reply to 7"}))["message"].startswith("swb-")
        assert claw.calls["sendmessage"][-1][1]["msg"]["context_token"] == "fake-context-7"
        with pytest.raises(BlockError, match="connected owner"):
            client.portal.call(block.post, "owner", STRANGER, "refused")
        with pytest.raises(BlockError, match="recent message"):
            client.portal.call(block.post, "owner", ACCOUNT, "unsolicited")
        assert len(claw.calls["sendmessage"]) == 2


def test_stale_session_reconnect_keeps_owner_and_survives_restart(run):
    with run() as (_, client, block, claw):
        headers = writes(client)
        assert client.post(f"{STATUS}/login", headers=headers, json={}).status_code == 200
        claw.deliver(client, claw.qr, claw.confirmed())
        state(client, block, "confirmed")
        claw.deliver(client, claw.updates, {"msgs": [], "get_updates_buf": "persisted-cursor"})
        client.portal.call(until, lambda: len(claw.calls["getupdates"]) == 2)
        claw.deliver(client, claw.updates, {"errcode": -14})
        assert state(client, block, "reconnect")["login"]["can_start"]

    with run() as (_, client, block, claw):
        assert state(client, block, "reconnect")["owner_id"] == ACCOUNT
        assert len(claw.calls["getupdates"]) == 0
        headers = writes(client)
        for response in (claw.confirmed(include_owner=False), claw.confirmed(owner=STRANGER)):
            assert client.post(f"{STATUS}/login", headers=headers, json={}).status_code == 200
            claw.deliver(client, claw.qr, response)
            assert state(client, block, "error")["owner_id"] == ACCOUNT
            assert not claw.calls["getupdates"]
        assert client.post(f"{STATUS}/login", headers=headers, json={}).status_code == 200
        claw.deliver(client, claw.qr, claw.confirmed(token=TOKEN + "-renewed"))
        state(client, block, "confirmed")
        client.portal.call(until, lambda: claw.calls["getupdates"])
        assert claw.calls["getupdates"][0][1]["get_updates_buf"] == "persisted-cursor"

    with run() as (_, client, block, claw):
        state(client, block, "confirmed")
        client.portal.call(until, lambda: claw.calls["getupdates"])
        assert claw.calls["getupdates"][0][2] == f"Bearer {TOKEN}-renewed"


def test_expiry_refreshes_while_waiting_for_pin(run, monkeypatch):
    monkeypatch.setattr(wechat, "PIN_POLL_INTERVAL_S", 0.02)
    with run() as (_, client, block, claw):
        headers = writes(client)
        assert client.post(f"{STATUS}/login", headers=headers, json={}).status_code == 200
        claw.deliver(client, claw.qr, {"status": "need_verifycode"})
        state(client, block, "pin_required")
        claw.refresh = asyncio.Queue()
        claw.deliver(client, claw.qr, {"status": "expired"})
        client.portal.call(until, lambda: len(claw.calls["get_bot_qrcode"]) == 2)
        assert client.post(f"{STATUS}/login/pin", headers=headers, json={"pin": PIN, "generation": 1}).status_code == 409
        claw.deliver(client, claw.refresh, {"qrcode": "fake-lookup-2", "qrcode_img_content": f"{QR_CONTENT}/2"})
        client.portal.call(until, lambda: len(claw.calls["get_qrcode_status"]) == 3)
        assert state(client, block, "waiting")["login"]["generation"] == 2
        assert all("verify_code" not in url.params for url, _, _ in claw.calls["get_qrcode_status"])


def test_qr_refresh_failure_allows_explicit_reconnect(run):
    with run() as (_, client, block, claw):
        headers = writes(client)
        assert client.post(f"{STATUS}/login", headers=headers, json={}).status_code == 200
        client.portal.call(until, lambda: claw.calls["get_qrcode_status"])
        claw.refresh = asyncio.Queue()
        claw.deliver(client, claw.refresh, httpx.Response(503))
        claw.deliver(client, claw.qr, {"status": "expired"})
        assert state(client, block, "refresh_failed")["login"] == {
            "state": "refresh_failed", "generation": 1, "has_qr": False, "can_start": True,
        }
        assert len(claw.calls["get_bot_qrcode"]) == 2
        assert client.post(f"{STATUS}/login", headers=headers, json={}).status_code == 200
        claw.deliver(client, claw.refresh, {"qrcode": "fake-lookup-3", "qrcode_img_content": f"{QR_CONTENT}/3"})
        client.portal.call(until, lambda: len(claw.calls["get_qrcode_status"]) == 2)
        assert state(client, block, "waiting")["login"]["generation"] == 2


def test_qr_poll_recovers_from_gateway_error_and_keeps_pin_until_scan(run):
    with run() as (_, client, block, claw):
        headers = writes(client)
        assert client.post(f"{STATUS}/login", headers=headers, json={}).status_code == 200
        claw.deliver(client, claw.qr, httpx.Response(524))
        client.portal.call(until, lambda: len(claw.calls["get_qrcode_status"]) == 2)
        assert state(client, block, "waiting")["login"]["generation"] == 1
        claw.deliver(client, claw.qr, {"status": "need_verifycode"})
        state(client, block, "pin_required")
        assert client.post(f"{STATUS}/login/pin", headers=headers, json={"pin": PIN, "generation": 1}).status_code == 200
        for expected, event in enumerate(({"status": "wait"}, httpx.Response(524), {"status": "scaned"}), start=3):
            client.portal.call(until, lambda: len(claw.calls["get_qrcode_status"]) == expected)
            assert claw.calls["get_qrcode_status"][-1][0].params["verify_code"] == PIN
            claw.deliver(client, claw.qr, event)
        client.portal.call(until, lambda: len(claw.calls["get_qrcode_status"]) == 6)
        assert "verify_code" not in claw.calls["get_qrcode_status"][-1][0].params
        claw.deliver(client, claw.qr, claw.confirmed())
        state(client, block, "confirmed")


def test_idle_longpoll_timeout_keeps_cursor_without_backoff(run):
    with run() as (_, client, block, claw):
        assert client.post(f"{STATUS}/login", headers=writes(client), json={}).status_code == 200
        claw.deliver(client, claw.qr, claw.confirmed())
        state(client, block, "confirmed")
        claw.deliver(client, claw.updates, {"msgs": [], "get_updates_buf": "current-cursor"})
        for _ in range(3):
            claw.deliver(client, claw.updates, httpx.ReadTimeout("long poll ended idle"))
        client.portal.call(until, lambda: len(claw.calls["getupdates"]) == 5)
        assert all(call[1]["get_updates_buf"] == "current-cursor" for call in claw.calls["getupdates"][1:])


def test_unreadable_existing_binding_cannot_be_replaced_by_qr(run):
    with run() as (core, client, block, claw):
        assert client.post(f"{STATUS}/login", headers=writes(client), json={}).status_code == 200
        claw.deliver(client, claw.qr, claw.confirmed())
        state(client, block, "confirmed")
        core.store.x("UPDATE block_secrets SET sealed = 'invalid' WHERE block = 'wechat' AND name = 'session'")

    with run() as (_, client, block, claw):
        assert not state(client, block, "error")["login"]["can_start"]
        assert client.post(f"{STATUS}/login", headers=writes(client), json={}).status_code == 409
        assert not claw.calls
