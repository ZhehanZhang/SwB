import json
from dataclasses import replace
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
import pytest

from conftest import OWNER, PUBLIC, STATIC_KEY, Clock, base_config, new_core, principal
from switchboard.app import create_app
from switchboard.auth import Principal
from switchboard.blocks import Address
from switchboard.chat_routing import RoutingStore, migrate as migrate_chat
from switchboard.config import ConfigError
from switchboard.visibility import Who

CLAUDE = Address("claude-routine", "routine", "claude-zinfra")
GROK = Address("grok-routine", "routine", "grok")
TZ = ZoneInfo("America/New_York")
EPOCH = datetime(2026, 10, 24, 12, tzinfo=TZ).timestamp()
ENV = {"TEST_ROUTINE_TOKEN": "mock-routine-token",
       "SWB_KEY_CAPY": STATIC_KEY,
       "TEST_WEBHOOK_URL": "https://example.test/incoming", "TEST_WEBHOOK_KEY": "mock-webhook-key"}


def config(**overrides):
    return base_config(version=2, timezone=TZ.key, agents={CLAUDE.id: {"label": "Claude Zinfra"}}, blocks={
        "mcp": {},
        "claude-routine": {"routines": {
            CLAUDE.id: {"routine_id": "trig_MOCK", "token_env": "TEST_ROUTINE_TOKEN", "agent": CLAUDE.id},
            "claude-second": {"routine_id": "trig_SECOND", "token_env": "TEST_ROUTINE_TOKEN"},
        }},
        "grok-routine": {"routines": {GROK.id: {"url_env": "TEST_WEBHOOK_URL", "secret_env": "TEST_WEBHOOK_KEY"}}},
    }, **overrides)


@pytest.fixture
async def build(tmp_path, capy):
    cores = []
    posts = []

    async def open_core(clock, **overrides):
        core = new_core(tmp_path, capy, config=config(**overrides), env=ENV, clock=clock)
        cores.append(core)
        claude = core.blocks[CLAUDE.block]
        grok = core.blocks[GROK.block]

        def post(request):
            posts.append(json.loads(request.content))
            return httpx.Response(200, json={})

        async def grok_post(url, body, headers):
            posts.append(json.loads(body))
            return 200, None

        await claude.http.aclose()
        claude.http = httpx.AsyncClient(transport=httpx.MockTransport(post))
        grok._post = grok_post

        async def close():
            cores.remove(core)
            await core.aclose()

        core._test_close = close
        return core, posts

    yield open_core
    for core in reversed(cores):
        await core.aclose()


async def send(core, task, *, address=CLAUDE, actor=None):
    return await core.send(actor or principal("status-monitor"), to=str(address), task=task)


def deferred(core):
    return core.store.q("""SELECT action, excerpt, detail, ref, conversation FROM audit
        WHERE action IN ('fire_coalesced', 'fire_deferred') ORDER BY id""")


async def test_defaults_and_usage_profile(build):
    clock = Clock(EPOCH)
    core, posts = await build(clock)
    assert core.status()["fire_caps"][str(CLAUDE)] == {
        "burst": {"count": 300, "window_seconds": 600}, "daily": 5000, "burst_used": 0, "daily_used": 0, "pending": 0,
    }
    profile = [3, 3, 3, 3, 54, 3, 4, 4, 4, 10, 10, 11, 11, 11, 11, 11]
    assert sum(profile) == 156 and sum(profile[-7:]) == 75
    for day, count in enumerate(profile):
        for index in range(count):
            clock.t = EPOCH + day * 86400 + index * (65 if count == 54 else 900)
            out = await send(core, f"Run checks {day} {index}")
            assert out["fired"] and not out.get("wake_queued")
    assert len(posts) == 156 and not deferred(core)


@pytest.mark.parametrize("address", [CLAUDE, GROK])
async def test_burst_holds_wake_and_delivers_every_message(build, address):
    clock = Clock(EPOCH)
    core, posts = await build(clock, fire_caps={"burst": {"count": 2, "window_seconds": 600}})
    results = [await send(core, f"Work item {i}", address=address) for i in range(7)]
    assert [r["fired"] for r in results] == [True, True, False, False, False, False, False]
    assert all(r["wake_queued"] and r["outcome"] == "queued" for r in results[2:])
    assert [core._mailbox_message(result["handle"])["text"] for result in results] == [f"Work item {i}" for i in range(7)]
    assert len(posts) == 2
    assert core.fire_caps.status(address)["pending"] == 5
    assert [tuple(row) for row in deferred(core)] == [("fire_coalesced", "", str(n), None, None) for n in range(1, 6)]
    clock.t += 599
    await core.fire_caps.flush()
    assert len(posts) == 2
    clock.t += 1
    await core.fire_caps.flush()
    await core.fire_caps.flush()
    assert len(posts) == 3 and "5 items wait" in posts[-1]["text"]
    assert "Work item" not in posts[-1]["text"]
    assert core.fire_caps.status(address)["pending"] == 0


async def test_daily_deferral_and_restart_at_local_midnight(build):
    clock = Clock(datetime(2026, 11, 1, 12, tzinfo=TZ).timestamp())
    caps = {"burst": None, "daily": 1}
    core, posts = await build(clock, fire_caps=caps)
    assert (await send(core, "First item"))["fired"]
    held = [await send(core, f"Next item {n}") for n in range(3)]
    assert all(row["wake_queued"] for row in held)
    assert len(posts) == 1
    assert len([row for row in core.owner_notices() if row["key"].startswith("fire-cap:")]) == 1
    assert [tuple(row) for row in deferred(core)] == [("fire_deferred", "", str(n), None, None) for n in range(1, 4)]
    await core._test_close()
    core, _ = await build(clock, fire_caps=caps)
    assert core.fire_caps.status(CLAUDE)["pending"] == 3
    assert core._mailbox_message(held[0]["handle"])["text"] == "Next item 0"
    clock.t = datetime(2026, 11, 1, 23, 59, 59, tzinfo=TZ).timestamp()
    await core.fire_caps.flush()
    assert len(posts) == 1
    clock.t += 1
    await core.fire_caps.flush()
    await core.fire_caps.flush()
    assert len(posts) == 2 and "3 items wait" in posts[-1]["text"]
    assert core.fire_caps.status(CLAUDE)["daily_used"] == 1


async def test_batch_flush_ignores_unrelated_malformed_handle_state(build):
    clock = Clock(EPOCH)
    core, posts = await build(clock, fire_caps={"burst": {"count": 1}})
    assert (await send(core, "First item"))["fired"]
    queued = await send(core, "Queued item")
    assert queued["wake_queued"]
    unrelated = core.inbox.open_handle(owner="conductor", destination="conductor", ref="other",
                                       project=None, title="Other", meta={})
    core.store.x("UPDATE handles SET state=? WHERE handle=?", ("malformed", unrelated))
    clock.t += 600
    await core.fire_caps.flush()
    assert len(posts) == 2
    assert core.inbox.handle(queued["handle"])["state"]["routine_wake"] == "fired"
    assert core.store.one("SELECT state FROM handles WHERE handle=?", (unrelated,))["state"] == "malformed"


async def test_verified_owner_bypasses_and_counts(build):
    clock = Clock(EPOCH)
    core, posts = await build(clock, fire_caps={"burst": {"count": 1}, "daily": 1})
    assert (await send(core, "First item"))["fired"]
    assert (await send(core, "Delegated key", actor=principal("owner")))["wake_queued"]
    browser = Principal("admin:owner", "", "owner_session", origin="http")
    chat = Principal("slack", "slack-origin", "slack", origin="slack", trust="owner",
                     visibility_who=Who(id="UOWNER", owner=True))
    assert (await send(core, "Owner session", actor=browser))["fired"]
    assert (await send(core, "Owner Slack", actor=chat))["fired"]
    assert (await send(core, "Unverified Slack", actor=replace(chat, visibility_who=None)))["wake_queued"]
    assert len(posts) == 3 and core.fire_caps.status(CLAUDE)["daily_used"] == 3
    assert "Owner Slack" in posts[-1]["text"]


async def test_chat_keeps_queued_message_and_owner_wakes_immediately(build):
    clock = Clock(EPOCH)
    core, posts = await build(clock, fire_caps={"burst": {"count": 1}})
    migrate_chat(core.store)
    assert (await send(core, "First item"))["fired"]
    handle = core.inbox.open_handle(owner=CLAUDE.id, destination="slack", ref="chat", project=None, title="Chat", meta={})
    routing = RoutingStore(core.store)
    for index, trust in enumerate(("external", "owner"), 1):
        sender = {"kind": "person", "label": "Sender", "user": f"U{index}", "workspace": "home", "origin": "slack", "trust": trust}
        cursor = await core.inbox.add(handle, "message", {"event_id": str(index), "from": sender, "subject": "Chat",
                                                        "text": f"Chat item {index}", "addressed_to_us": True, "trust": trust})
        actor = Principal("slack", "slack-origin", "slack", origin="slack", trust=trust,
                          visibility_who=Who(id=sender["user"], workspace="home", owner=trust == "owner"))
        result = await routing.wake(core, actor, "slack", "home", handle, cursor)
        assert core.inbox.item(cursor)["text"] == f"Chat item {index}"
        if trust == "owner":
            assert result["fired"] and "Chat item 2" in posts[-1]["text"]
        else:
            assert result["wake_queued"] and len(posts) == 1
    assert not core.store.q("SELECT * FROM chat_wake_retries")
    assert not core.owner_notices()
    assert len(posts) == 2
    clock.t += 600
    await core.fire_caps.flush()
    assert len(posts) == 3 and "1 item waits" in posts[-1]["text"]


async def test_null_caps_and_per_routine_config(build):
    clock = Clock(EPOCH)
    core, posts = await build(clock, fire_caps={
        "burst": None, "daily": None, "routines": {str(CLAUDE): {"daily": 1}},
    })
    assert (await send(core, "First item"))["fired"]
    assert (await send(core, "Held item"))["wake_queued"]
    for index in range(205):
        assert (await send(core, f"Second routine {index}", address=GROK))["fired"]
    status = core.fire_caps.status(GROK)
    assert status["burst"] is None and status["daily"] is None
    assert status["daily_used"] == 205 and status["pending"] == 0 and len(posts) == 206


async def test_console_override_requires_owner_csrf_and_takes_effect(build):
    core, posts = await build(Clock(EPOCH))
    path = f"/api/agents/{CLAUDE.id}/fire-caps"
    update = {"burst_count": 1, "daily": None}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(core)), base_url=PUBLIC) as client:
        assert (await client.put(path, json=update, headers={"authorization": f"Bearer {STATIC_KEY}"})).status_code == 401
        assert (await client.put(path, json=update, headers=OWNER)).status_code == 403
        csrf = (await client.get("/auth/session", headers=OWNER)).json()["csrf"]
        headers = {**OWNER, "X-CSRF-Token": csrf}
        assert (await client.put(path, json={"burst_count": True, "daily": None}, headers=headers)).status_code == 400
        response = await client.put(path, json=update, headers=headers)
        assert response.status_code == 200
        assert response.json()["burst"] == {"count": 1, "window_seconds": 600}
        assert response.json()["daily"] is None
        assert (await client.get(f"/api/agents/{CLAUDE.id}", headers=OWNER)).json()["fire_caps"] == response.json()
        assert (await send(core, "Before cap"))["fired"]
        assert (await core.send(principal("status-monitor"), to=f"agent:{CLAUDE.id}", task="After cap"))["wake_queued"]
        assert (await send(core, "Independent routine", address=GROK))["fired"]
        assert len(posts) == 2
        assert (await client.put(path, json={"burst_count": None, "daily": None}, headers=headers)).status_code == 200
        await core.fire_caps.flush()
        assert len(posts) == 3
    assert core.fire_caps.status(Address(CLAUDE.block, "routine", "claude-second"))["daily"] == 5000


def test_invalid_config(make):
    with pytest.raises(ConfigError, match="fire_caps"):
        make(config(fire_caps={"burst": {"count": 0}}), env=ENV)
