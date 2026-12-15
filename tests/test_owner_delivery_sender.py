from unittest.mock import Mock

import pytest
from conftest import STATIC_KEY, principal
from test_owner_delivery import instance as instance
from test_owner_delivery import items, oauth, route

from switchboard.delivery_health import record_push, stuck_handles
from switchboard.inbox import PENDING_OWNER_ROUTE


@pytest.mark.parametrize("other_active", [True, False])
async def test_listen_note_skips_its_active_author(instance, other_active):
    open_instance, _ = instance
    core = open_instance()
    if other_active:
        core.owner_delivery.record_activity(core.auth.verify_bearer(STATIC_KEY))
        core.clock.t += 1
    token, _ = oauth(core)
    author = core.auth.verify_bearer(token)
    core.owner_delivery.record_activity(author)
    assert core.owner_delivery.resolve(None) == ("chatgpt", "active")

    original = core.inbox.open_handle(owner=author.source, destination="mailbox", ref="slack", project=None,
                                     title="Feedback", meta={"listen": True, "boundary": "docs", "slack_sender": "Guest",
                                                             "slack_thread": {"channel_name": "dev"}}, status="delivered")
    result = await core.verb(author, "reply", original, text="Check this feedback", to_owner=True)
    assert not items(core, author.source)
    if other_active:
        assert result["delivered"]
        [note] = items(core, "capy")
        assert (note["in_reply_to"], note["resolved_by"]) == (original, "active")
    else:
        assert result["status"] == PENDING_OWNER_ROUTE and not result["delivered"]
        assert core.inbox.pending_owner_count() == 1
        route(core, author.source, agent="owner")
        core.inbox.flush_owner_delivery()
        assert core.inbox.pending_owner_count() == 1
        other = await core.agent_send(principal(), to="owner", text="Other author", _wake=False)
        assert other["to"] == author.source
        route(core, "grok", agent="owner")
        core.owner_delivery.record_activity(core.auth.verify_bearer(STATIC_KEY))
        core.inbox.flush_owner_delivery()
        [note] = items(core, "capy")
        assert note["in_reply_to"] == original
        assert core.inbox.pending_owner_count() == 0


async def test_sender_is_skipped_in_project_and_global_routes(instance):
    open_instance, _ = instance
    core = open_instance(settings={
        "modes": {"projects": {"demo": {"mode": "watch", "target": "agent:claude"}}},
        "blocks": {"telegram": {"spaces": {"home": {"default_target": "agent:gemini"}}}},
    })
    core.projects.create(slug="demo", name="Demo")
    route(core, "claude", project="demo")
    route(core, "grok", agent="owner")
    assert core.owner_delivery.resolve("demo", "telegram", "home", exclude="claude") == ("gemini", "project")
    assert core.owner_delivery.resolve("demo", exclude="claude") == ("grok", "global")
    assert core.owner_delivery.resolve(None, exclude="grok") is None
    preview = await core.send(principal(), to="owner", project="demo", task="Preview this note", dry_run=True)
    assert preview["to"] == "agent:grok"


async def test_pending_flush_resolves_separately_for_each_author(instance):
    open_instance, _ = instance
    core = open_instance()
    first = await core.agent_send(principal("capy"), to="owner", text="First note", _wake=False)
    second = await core.agent_send(principal("claude"), to="owner", text="Second note", _wake=False)
    assert core.inbox.pending_owner_count() == 2

    core.owner_delivery.record_activity(core.auth.verify_bearer(STATIC_KEY))
    route(core, "grok", agent="owner")
    core.inbox.flush_owner_delivery()
    assert core.inbox.handle(first["handle"])["owner"] == "grok"
    assert core.inbox.handle(second["handle"])["owner"] == "capy"


async def legacy_note(core, *, ref="claude", meta_agent=None, for_owner=True):
    meta = {"for_owner": for_owner, "resolved_by": "active"}
    if meta_agent:
        meta["from"] = {"agent": meta_agent}
    handle = core.inbox.open_handle(owner="claude", destination="mailbox", ref=ref, project=None,
                                   title="Listen note", meta=meta, status="delivered", target="agent:claude")
    cursor = await core.inbox.add(handle, "message", {**meta, "text": "Check this feedback"})
    return handle, cursor


async def test_stuck_handles_excludes_self_addressed_owner_items_only(instance):
    open_instance, _ = instance
    core = open_instance()
    by_ref, _ = await legacy_note(core)
    by_meta, _ = await legacy_note(core, ref="relay", meta_agent="claude")
    ordinary, _ = await legacy_note(core, for_owner=False)
    core.clock.t += core.cfg.stuck_handle_s
    assert [row["handle"] for row in stuck_handles(core)] == [ordinary]
    assert not stuck_handles(core, handle=by_ref)
    assert not stuck_handles(core, handle=by_meta)


@pytest.mark.parametrize("route_at_startup", [True, False])
async def test_startup_repairs_unpicked_owner_items_once(instance, monkeypatch, route_at_startup):
    open_instance, close = instance
    core = open_instance()
    cursor_pickup, _ = await legacy_note(core)
    core.inbox.read(owner="claude", handle=cursor_pickup)
    push_pickup, cursor = await legacy_note(core)
    record_push(core, cursor, "poll")
    repaired, old_cursor = await legacy_note(core, ref="relay", meta_agent="claude")
    route(core, "grok" if route_at_startup else "claude", agent="owner")
    await close(core)

    core = open_instance()
    wake = Mock()
    monkeypatch.setattr(core.owner_delivery, "schedule", wake)
    await core.start()
    assert core.inbox.item(old_cursor) is None
    assert {item["handle"] for item in items(core, "claude")} == {cursor_pickup, push_pickup}
    assert core.inbox.handle(repaired)["meta"]["redelivered_from"] == "claude"
    if not route_at_startup:
        wake.assert_not_called()
        assert core.inbox.handle(repaired)["status"] == PENDING_OWNER_ROUTE
        assert core.inbox.pending_owner_count() == 1
        route(core, "grok", agent="owner")
        core.inbox.flush_owner_delivery()
    wake.assert_called_once_with(repaired)
    assert core.inbox.pending_owner_count() == 0
    [note] = items(core, "grok")
    assert (note["handle"], note["text"], note["resolved_by"]) == (repaired, "Check this feedback", "global")
    await close(core)

    core = open_instance()
    monkeypatch.setattr(core.owner_delivery, "schedule", wake)
    await core.start()
    assert items(core, "grok") == [note]
    wake.assert_called_once_with(repaired)
