import json
from unittest.mock import AsyncMock

import pytest

from conftest import OWNER, STATIC_KEY, base_config, call, error_text, payload, rpc
from switchboard import cli
from switchboard.blocks.mcp.events import EVENT
from switchboard.refusals import MODE_REQUIRED, OWNER_REQUIRED


def pair(client, agent):
    code = payload(call(client, STATIC_KEY, "connect_code", {"agent": agent}))["code"]
    return client.post("/connect", json={"code": code}).json()["key"]


def test_trace_follows_route_and_orders_audit_events(make):
    core, client = make()
    paired = pair(client, "trace-recipient")
    route = core.routes.set(destination="agent", agent="capy", project=None, target={"agent": "trace-recipient"},
                            defaults=None, allow_override=False, note="", by="owner")
    sent = payload(call(client, STATIC_KEY, "send", {"task": "Fixture body"}))
    handle = sent["conversation"]
    core.routes.remove(destination="agent", agent="capy", project=None)
    for ref, target, action, outcome in (
        (None, handle, "reply", "refused"),
        (handle, None, "post", "error"),
        (handle + "0", None, "post", "ok"),
    ):
        core.audit.record(origin="fixture", source="fixture", client="fixture", destination="slack", action=action,
                          outcome=outcome, ref=ref, target=target, detail=MODE_REQUIRED, excerpt="Fixture body")
    first = client.get("/api/audit", headers=OWNER, params={"conversation": handle, "limit": 2}).json()
    second = client.get("/api/audit", headers=OWNER, params={"conversation": handle, "cursor": first["next_cursor"]}).json()
    assert [row["action"] for row in first["items"]] == ["post", "reply"]
    assert [row["action"] for row in second["items"]] == ["send"]
    assert client.get("/api/audit", headers=OWNER, params={"conversation": "other"}).status_code == 400

    trace = payload(call(client, STATIC_KEY, "message_trace", {"conversation": handle}))
    assert trace["route"] == {"id": route.id, "block": "agent", "level": "agent",
                             "to": "agent:trace-recipient", "checked": ["agent"]}
    assert [(event["action"], event["outcome"]) for event in trace["events"]] == [
        ("send", "ok"), ("reply", "refused"), ("post", "error"),
    ]
    assert trace["delivery"] == {"mailbox": "ok", "slack": "error"}
    assert trace["refusals"] == [MODE_REQUIRED] and not trace["more_events"]
    assert "Fixture body" not in json.dumps(trace)

    assert OWNER_REQUIRED in error_text(call(client, paired, "message_trace", {"conversation": handle}))
    assert "message_trace" not in {tool["name"] for tool in rpc(client, paired, "tools/list").json()["result"]["tools"]}
    traced_denial = payload(call(client, STATIC_KEY, "message_trace", {"conversation": handle}))
    assert traced_denial["refusals"] == [MODE_REQUIRED, OWNER_REQUIRED]


def test_trace_links_provider_audit_and_reads_legacy_rows(make):
    core, client = make()
    sent = payload(call(client, STATIC_KEY, "send", {"task": "Fixture provider message"}))
    handle = sent["conversation"]
    provider = core.inbox.handle(handle)
    entry = core.store.one("SELECT id, ref FROM audit WHERE action = 'delegate' AND conversation = ?", (handle,))
    assert entry["ref"] == provider["ref"] and entry["ref"] != handle
    trace = payload(call(client, STATIC_KEY, "message_trace", {"conversation": handle}))
    assert trace["route"]["block"] == "capy" and trace["delivery"] == {"capy": "ok"}
    core.store.x("UPDATE audit SET conversation = NULL WHERE id = ?", (entry["id"],))
    legacy_trace = payload(call(client, STATIC_KEY, "message_trace", {"conversation": handle}))
    assert legacy_trace == trace


def test_rename_keeps_credentials_mailbox_memory_and_routes(make):
    core, client = make(base_config(version=2, blocks={"mcp": {}, "webhook": {}, "claude-routine": {}}))
    old, new = "paired-old", "paired-new"
    old_scope, new_scope = f"agent:{old}", f"agent:{new}"
    key = pair(client, old)
    recipient = pair(client, "rename-peer")
    pending_code = payload(call(client, STATIC_KEY, "connect_code", {"agent": old}))["code"]
    existing = core.auth.verify_bearer(key)
    entry = payload(call(client, key, "memory_write", {"scope": old_scope, "namespace": "notes",
                                                       "title": "Fixture", "body": "Remember this"}))
    incoming = payload(call(client, recipient, "send", {"to": old_scope, "task": "Incoming"}))["conversation"]
    outgoing = payload(call(client, key, "send", {"to": "agent:rename-peer", "task": "Outgoing"}))["conversation"]
    assert payload(call(client, key, "inbox"))["items"]
    before_cursor = [dict(row) for row in core.store.q("SELECT * FROM inbox_cursors WHERE owner = ?", (old,))]
    route = core.routes.set(destination="agent", agent=old, project=None, target={"agent": old, "name": old_scope},
                            defaults=None, allow_override=False, note="", by="owner")
    core.visibility.set(f"target:{old}", "shared", "owner", core.clock())
    core.visibility.set(f"memory:{old_scope}", "private", "owner", core.clock())
    webhook = payload(call(client, STATIC_KEY, "webhook_create", {
        "name": "fixture", "direction": "out", "senders": [old_scope], "url": "https://receiver.example.test/hook",
    }))
    assert webhook["address"] == "webhook:out:fixture"
    core.store.x("INSERT INTO hook_wakes(agent, token_hash, created_at, created_by) VALUES (?, 'fixture', 1, 'owner')", (old,))
    core.store.x("INSERT INTO alias_use(alias, agent, count, last_at) VALUES ('agent_send', ?, 2, 1)", (old,))
    core.store.x("""INSERT INTO routines(name, routine_id, agent, kind, token, created_at, created_by)
                    VALUES ('fixture', 'trig_fixture', ?, 'general', 'fixture', 1, 'owner')""", (old,))

    assert OWNER_REQUIRED in error_text(call(client, key, "agent_rename", {"old": old, "new": new}))
    result = payload(call(client, STATIC_KEY, "agent_rename", {"old": old, "new": new}))
    assert result == {"old": old, "new": new, "keys": 1}
    assert old not in core.known_agents() and new in core.known_agents()
    renamed = core.auth.verify_bearer(key)
    assert renamed.source == new and renamed.client_id == existing.client_id
    assert renamed.memory_grants == (new_scope,)
    assert client.post("/connect", json={"code": pending_code}).json()["agent"] == new
    assert core.inbox.handle(incoming)["owner"] == new
    assert core.inbox.handle(incoming)["target"] == new_scope
    assert core.inbox.handle(outgoing)["ref"] == new
    assert core.inbox.handle(outgoing)["meta"]["from"]["agent"] == new
    assert [dict(row) for row in core.store.q("SELECT * FROM inbox_cursors WHERE owner = ?", (new,))] == [
        {**row, "owner": new} for row in before_cursor
    ]
    assert payload(call(client, recipient, "reply", {"conversation": outgoing, "text": "Reply"}))["to"] == new_scope
    assert payload(call(client, key, "memory_read", {"id": entry["id"]}))["scope"] == new_scope
    assert core.store.one("SELECT scope FROM memory_revisions WHERE memory_id = ?", (entry["id"],))["scope"] == new_scope
    [moved] = core.routes.list("agent")
    assert (moved.id, moved.agent, moved.target) == (route.id, new, {"agent": new, "name": new_scope})
    assert core.visibility.explicit(f"target:{new}") == "shared"
    assert core.visibility.explicit(f"target:{old}") is None
    assert core.visibility.explicit(f"memory:{new_scope}") == "private"
    for table in ("hook_wakes", "alias_use", "routines"):
        assert core.store.one(f"SELECT agent FROM {table}")["agent"] == new
    assert json.loads(core.store.one("SELECT settings FROM webhooks")["settings"])["senders"] == [new_scope]
    [audit] = core.audit.recent(action="agent_rename")
    assert (audit["ref"], audit["target"], audit["outcome"]) == (old, new, "ok")


def test_rename_refuses_names_in_use_and_preserves_key_limits(make):
    core, client = make()
    key = pair(client, "paired-old")
    pair(client, "paired-new")

    def request(old, new):
        return call(client, STATIC_KEY, "agent_rename", {"old": old, "new": new})

    assert "in use" in error_text(request("paired-old", "paired-new"))
    assert "Rename the SWB_KEY_CAPY environment variable" in error_text(request("capy", "replacement"))
    core.cfg.key_tools["paired-old"] = ("inbox",)
    assert "access rules that the server owner set" in error_text(request("paired-old", "replacement"))
    assert core.auth.verify_bearer(key).source == "paired-old"
    core.cfg.key_tools["replacement"] = ("inbox",)
    assert payload(request("paired-old", "replacement"))["new"] == "replacement"
    assert core.auth.verify_bearer(key).tools == ("inbox",)


def test_rename_rolls_back_if_an_update_fails(make):
    core, client = make()
    key = pair(client, "paired-old")
    core.memory.write(source="paired-old", scope="agent:paired-old", namespace="notes", title="Fixture", body="Fixture")
    core.store.x("""CREATE TRIGGER rename_fail BEFORE UPDATE ON memory_revisions
                    BEGIN SELECT RAISE(ABORT, 'fixture failure'); END""")
    result = call(client, STATIC_KEY, "agent_rename", {"old": "paired-old", "new": "replacement"})
    assert result["isError"]
    assert core.auth.verify_bearer(key).source == "paired-old"
    assert core.auth.verify_bearer(key).memory_grants == ("agent:paired-old",)
    assert not core.audit.recent(action="agent_rename")


def test_rename_preserves_event_subscription_id(make):
    core, client = make()
    key = pair(client, "paired-old")
    p = core.auth.verify_bearer(key)
    url = "https://receiver.example.test"
    arguments = '{"mailbox_id":"paired-old"}'
    events = core.blocks["mcp"].events
    sid = events._subscription_id(p, url, arguments, json.loads(arguments))
    core.store.x(
        """INSERT INTO mcp_event_subscriptions (id, source, kind, client_id, trust, mailbox, name, arguments, url, secret,
           refresh_before, created_at, updated_at, verified_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1, 1, 1)""",
        (sid, p.source, p.kind, p.client_id, p.trust, p.source, EVENT, arguments, url, b"fixture"),
    )
    payload(call(client, STATIC_KEY, "agent_rename", {"old": "paired-old", "new": "replacement"}))
    p = core.auth.verify_bearer(key)
    arguments = '{"mailbox_id":"replacement"}'
    assert events._subscription_id(p, url, arguments, json.loads(arguments)) == sid
    assert [tuple(row) for row in core.store.q("SELECT source, mailbox, arguments FROM mcp_event_subscriptions")] == [
        ("replacement", "replacement", arguments)
    ]


@pytest.mark.parametrize(("args", "tool", "arguments", "result", "text"), [
    (["trace", "h_fixture"], "message_trace", {"conversation": "h_fixture"},
     {"conversation": "h_fixture", "route": {"block": "mailbox"}, "delivery": {"mailbox": "ok"}},
     "Conversation h_fixture\nRoute mailbox\nDelivery\n  mailbox ok"),
    (["rename-agent", "alpha", "beta"], "agent_rename", {"old": "alpha", "new": "beta"},
     {"old": "alpha", "new": "beta", "keys": 1}, "Renamed alpha to beta."),
])
def test_owner_cli_calls_day2_tools(args, tool, arguments, result, text, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(cli.OWNER_KEY, STATIC_KEY)
    call_tool = AsyncMock(return_value=result)
    monkeypatch.setattr(cli, "_call", call_tool)
    cli.main([*args, "--dir", str(tmp_path), "--url", "https://swb.example.test"])
    call_tool.assert_awaited_once_with("https://swb.example.test/mcp", STATIC_KEY, tool, arguments)
    assert capsys.readouterr().out == text + "\n"
