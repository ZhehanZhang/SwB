import asyncio
import json

import httpx
import pytest

from switchboard.slack import push
from switchboard.slack.config import SinkConfig
from switchboard.slack.events import build_event
from switchboard.slack.push import WebhookSink
from switchboard.slack.store import Store
from slackfix import clock, hooks, make_core, world  # noqa: F401  (fixtures)


def sink_cfg(**kw):
    base = dict(name="s", url="https://hooks.example/x", headers={"Authorization": "Bearer t"}, kinds=("watched", "mention", "dm"), channels=(), coalesce_seconds=0, max_batch=20)
    base.update(kw)
    return SinkConfig(**base)


def event(ts="1700000000.000100", kind="watched", channel="C1", name="general"):
    return build_event(
        workspace="a2a",
        team="T1",
        event={"type": "message", "channel": channel, "ts": ts, "user": "U1", "text": "x" * 50, "thread_ts": "1699999999.000001"},
        kind=kind,
        channel_name=name,
        user_name="alice",
        team_url="https://workspace-a.example.test/",
        max_text_chars=10,
    )


def test_event_format():
    ev = event()
    assert ev == {
        "id": "T1:C1:1700000000.000100",
        "kind": "watched",
        "workspace": "a2a",
        "team": "T1",
        "channel": "C1",
        "channel_name": "general",
        "user": "U1",
        "user_name": "alice",
        "is_bot": False,
        "addressed_to_us": False,
        "ts": "1700000000.000100",
        "thread_ts": "1699999999.000001",
        "text": "x" * 10,
        "truncated": True,
        "files": 0,
        "permalink": "https://workspace-a.example.test/archives/C1/p1700000000000100?thread_ts=1699999999.000001&cid=C1",
    }


async def test_webhook_posts_single_event_with_headers():
    seen = []
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: seen.append(r) or httpx.Response(204)))
    sink = WebhookSink("a2a", sink_cfg(), http)
    assert await sink.deliver({"type": "slackgate.event", **event()})
    assert seen[0].headers["authorization"] == "Bearer t"
    assert seen[0].url == "https://hooks.example/x"


async def test_webhook_retries_then_succeeds(monkeypatch):
    statuses = [500, 429, 200]
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(statuses.pop(0), headers={"retry-after": "0"})))
    sink = WebhookSink("a2a", sink_cfg(), http)

    async def no_sleep(_):
        return None

    monkeypatch.setattr(asyncio, "sleep", no_sleep)
    assert await sink.deliver({"x": 1})
    assert sink.delivered == 1 and statuses == []


async def test_webhook_gives_up_on_4xx():
    calls = []
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: calls.append(r) or httpx.Response(404)))
    sink = WebhookSink("a2a", sink_cfg(), http)
    assert not await sink.deliver({"x": 1})
    assert len(calls) == 1 and sink.failed == 1


async def test_coalescing_batches_events(tmp_path):
    bodies = []
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: bodies.append(r.content) or httpx.Response(200)))
    sink = WebhookSink("a2a", sink_cfg(coalesce_seconds=0.2, max_batch=3), http, store=Store(tmp_path / "slack.db"))
    sink.start()
    for i in range(4):
        sink.put(event(ts=f"1700000000.00000{i}"))
    await asyncio.sleep(0.5)
    await sink.stop()
    parsed = [json.loads(b) for b in bodies]
    assert [p["count"] for p in parsed] == [3, 1]
    assert all(p["type"] == "slackgate.batch" for p in parsed)


def test_sink_filters():
    sink = WebhookSink("a2a", sink_cfg(kinds=("mention",), channels=("#general",)), httpx.AsyncClient())
    assert sink.accepts(event(kind="mention"))
    assert not sink.accepts(event(kind="watched"))
    assert not sink.accepts(event(kind="mention", name="random"))


@pytest.mark.parametrize(("updates", "reason"), [
    ({"url": None}, "missing or invalid destination URL"),
    ({"url": "https:"}, "missing or invalid destination URL"),
    ({"signature": "stripe"}, "missing signing credential"),
])
async def test_sink_unusable_config_never_admits(tmp_path, updates, reason):
    store = Store(tmp_path / "slack.db")
    async with httpx.AsyncClient() as http:
        sink = WebhookSink("a2a", sink_cfg(**updates), http, store=store)
        assert not sink.put(event())
        assert not sink.enqueued(event()["id"])
        assert sink.status()["error"] == reason
        row = store.db.execute("SELECT state,reason,payload FROM sink_deliveries").fetchone()
        assert tuple(row) == ("failed", reason, None)
    store.db.close()


async def test_sink_diagnostics_hide_url_shaped_names(tmp_path, caplog):
    private = "https://receiver.example/fixture-private-token"
    notices = []
    store = Store(tmp_path / "slack.db")
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(403))) as http:
        sink = WebhookSink("a2a", sink_cfg(name=private, url=private), http, store=store,
                           owner_notice=lambda *args: notices.append(args) or True)
        assert sink.put(event())
        sink.start()
        try:
            async with asyncio.timeout(2):
                while not notices:
                    await asyncio.sleep(0.01)
        finally:
            await sink.stop()
            store.db.close()
    assert "fixture-private-token" not in repr(notices) + caplog.text


async def test_sink_overflow_does_not_admit_and_notifies_owner_once(tmp_path, monkeypatch):
    monkeypatch.setattr(push, "MAX_PENDING", 1)
    notices = {}
    ev1, ev2 = event(), event(ts="1700000000.000101")
    ev3 = event(ts="1700000000.000102")
    cfg = sink_cfg()
    path = tmp_path / "slack.db"
    store = Store(path)
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(204))) as http:
        callback = lambda key, *args: notices.setdefault(key, args) is args
        sink = WebhookSink("a2a", cfg, http, store=store, owner_notice=callback)
        assert sink.put(ev1) and sink.enqueued(ev1["id"])
        assert not sink.put(ev2) and not sink.enqueued(ev2["id"])
        assert not sink.put(ev3) and not sink.enqueued(ev3["id"])
        sink.start()
        async with asyncio.timeout(2):
            while sink.status()["delivered"] != 1:
                await asyncio.sleep(0.01)
        await sink.stop()
        store.db.close()
        store = Store(path)
        sink = WebhookSink("a2a", cfg, http, store=store, owner_notice=callback)
        sink.start()
        await asyncio.sleep(0.01)
        await sink.stop()
        rows = store.db.execute("SELECT event_id,notified FROM sink_deliveries WHERE state='failed'").fetchall()
        assert {tuple(row) for row in rows} == {(ev2["id"], 1), (ev3["id"], 1)}
    store.db.close()
    _, unsigned_text = notices.pop("slack:sink:a2a:s:setup:unsigned")
    assert unsigned_text == "Set up signing for sink a2a/s."
    [(key, (_, text))] = notices.items()
    assert key == "slack:sink:a2a:s:setup:queue-capacity-reached"
    assert "queue capacity reached" in text and "Failed events 2" in text and ev3["id"] in text


async def test_sink_recovers_same_batch_after_restart_and_persists_terminal_events(tmp_path):
    seen, notices = [], []
    posting = asyncio.Event()

    async def provider(request):
        seen.append((request.headers["Idempotency-Key"], request.content))
        if len(seen) == 1:
            posting.set()
            await asyncio.Future()
        return httpx.Response(403, text="private provider details")

    cfg = sink_cfg(coalesce_seconds=0.05, max_batch=2)
    path = tmp_path / "slack.db"
    store = Store(path)
    async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
        callback = lambda *args: notices.append(args) or True if not args[0].endswith(":unsigned") else True
        sink = WebhookSink("a2a", cfg, http, store=store, owner_notice=callback)
        first, second = event(), event(ts="1700000000.000101")
        assert sink.put(first) and sink.put(second)
        sink.start()
        await asyncio.wait_for(posting.wait(), timeout=2)
        await sink.stop()
        store.db.close()
        store = Store(path)
        sink = WebhookSink("a2a", cfg, http, store=store, owner_notice=callback)
        sink.start()
        async with asyncio.timeout(2):
            while not notices:
                await asyncio.sleep(0.01)
        await sink.stop()
    assert seen[0] == seen[1]
    assert set(row["reason"] for row in store.db.execute("SELECT reason FROM sink_deliveries")) == {"HTTP 403"}
    assert all(row["notified"] == 1 for row in store.db.execute("SELECT notified FROM sink_deliveries"))
    assert sink.enqueued(first["id"]) and sink.enqueued(second["id"])
    [(key, _, text)] = notices
    assert key == "slack:sink:a2a:s:delivery:rejected"
    assert "HTTP 403" in text and "private provider details" not in text
    assert "Failed events 2" in text and second["id"] in text
    store.db.close()


async def test_sink_success_clears_setup_notice_after_restart(tmp_path):
    notices = {}
    store = Store(tmp_path / "slack.db")
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(204))) as http:
        def notify(key, subject, text):
            return notices.setdefault(key, text) is text

        def clear(key):
            notices.pop(key, None)

        sink = WebhookSink("a2a", sink_cfg(url=None), http, store=store, owner_notice=notify, owner_notice_clear=clear)
        assert not sink.put(event())
        sink.start()
        async with asyncio.timeout(2):
            while not notices:
                await asyncio.sleep(0.01)
        await sink.stop()
        assert list(notices) == ["slack:sink:a2a:s:setup:missing-or-invalid-destination-URL"]
        store.db.close()
        store = Store(tmp_path / "slack.db")
        sink = WebhookSink("a2a", sink_cfg(), http, store=store, owner_notice=notify, owner_notice_clear=clear)
        assert sink.put(event(ts="1700000000.000101"))
        sink.start()
        async with asyncio.timeout(2):
            while sink.status()["delivered"] != 1:
                await asyncio.sleep(0.01)
        await sink.stop()
        assert notices == {"slack:sink:a2a:s:setup:unsigned": "Set up signing for sink a2a/s."}
    store.db.close()


async def test_sink_retention_keeps_pending_and_unreported_failures(tmp_path, clock):
    store = Store(tmp_path / "slack.db", clock=clock)
    posting = asyncio.Event()

    async def provider(request):
        posting.set()
        await asyncio.Future()

    async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
        sink = WebhookSink("a2a", sink_cfg(), http, store=store, retention_days=1)
        pending = event()["id"]
        assert sink.put(event())
        for event_id, state, notified in (("done", "delivered", 0), ("reported", "failed", 1), ("unreported", "failed", 0)):
            store.db.execute("INSERT INTO sink_deliveries(workspace,sink,event_id,state,notified,updated_at) VALUES (?,?,?,?,?,?)",
                             (*sink._key, event_id, state, notified, clock()))
        clock.t += 2 * 86400
        sink.start()
        await asyncio.wait_for(posting.wait(), timeout=2)
        await sink.stop()
    rows = store.db.execute("SELECT event_id,state FROM sink_deliveries").fetchall()
    assert {tuple(row) for row in rows} == {(pending, "pending"), ("unreported", "failed")}
    store.db.close()
