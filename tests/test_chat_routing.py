from dataclasses import FrozenInstanceError
from types import SimpleNamespace

import pytest

from switchboard.blocks import Address
from switchboard.chat_routing import (Agents, Ambiguous, ChannelCaps, Hit, Literal, Miss, OneOff, RoutingStore,
                                      Selection, Use, Who, continue_conversation, migrate, parse_command, resolve_name,
                                      resolve_target, use_for)
from switchboard.routes import Routes
from switchboard.store import Store


@pytest.mark.parametrize(("text", "native", "handle", "expected"), [
    ("@build-agent preserve  this\n", None, None, OneOff("build-agent", "preserve  this\n")),
    ("@unknown", "telegram", None, OneOff("unknown", "")),
    ("/use Build Agent", "discord", None, Use("Build Agent")),
    ("/use default", None, None, Use("default")),
    ("/use@SWB Alpha", "telegram", "swb", Use("Alpha")),
    ("/use@other Alpha", "telegram", "swb", None),
    ("/who@swb", "telegram", "swb", Who()),
    ("/agents", "telegram", "swb", Agents()),
    ("//use  keeps \n", None, None, Literal("/use  keeps \n")),
    ("/openclaw status", "telegram", "swb", None),
    ("/use_more", None, None, None),
    ("use Alpha", "slack", None, Use("Alpha")),
    ("use default", "slack", None, Use("default")),
    ("who", "slack", None, Who()),
    ("agents", "slack", None, Agents()),
    ("send /status  \n", "slack", None, Literal("/status  \n")),
    ("unknown value", "slack", None, None),
    ("some /who", None, None, None),
])
def test_parser(text, native, handle, expected):
    assert parse_command(text, native=native, bot_handle=handle) == expected


@pytest.mark.parametrize(("query", "expected"), [
    ("C.I. build", Hit("ci-build")),
    ("checks", Hit("checks")),
    ("qual", Hit("quality-assurance")),
    ("documntation", Hit("documentation")),
    ("ci", Ambiguous(("Build Runner", "CI Deploy"))),
    ("b", Miss()),
    ("zzz", Miss()),
])
def test_name_resolution(query, expected):
    candidates = {
        "ci-build": {"name": "Build Runner", "address": "agent:build"},
        "checks": {"name": "Build Runner", "address": "agent:build"},
        "ci-deploy": {"name": "CI Deploy", "address": "agent:deploy"},
        "quality-assurance": {"name": "Quality Assurance"},
        "documentation": {"name": "Documentation"},
    }
    assert resolve_name(query, candidates) == expected


def test_capabilities_and_uses():
    group = ChannelCaps(True, True, True, True, "discord", True, True, False, False, True, True, False, 2000)
    direct = ChannelCaps(True, False, False, False, None, False, False, False, False, False, False, True, 4096)
    assert not group.direct_only and direct.direct_only
    group_block = SimpleNamespace(caps=group)
    direct_block = SimpleNamespace(caps=direct)
    assert [use_for(group_block, "home", "42", False, mode=mode) for mode in ("off", "watch", "triage", "assist", "work")] == [
        "off", "watcher", "watcher", "coordinator", "coordinator",
    ]
    assert use_for(group_block, "home", "42", True) == use_for(direct_block, "home", "42", False) == "assistant"
    with pytest.raises(FrozenInstanceError):
        direct.threads = True


def test_resolution_order_and_fallbacks(tmp_path):
    store = Store(tmp_path / "routing.db")
    migrate(store)
    migrate(store)
    routing = RoutingStore(store)
    routes = Routes(store)
    agents = ["alpha", "beta"]
    candidates = {agent: {"address": f"agent:{agent}", "kind": "agent"} for agent in agents}
    core = SimpleNamespace(store=store, routes=routes, blocks={}, route_destinations=lambda: ("agent",),
                           known_agents=lambda: agents, address_for_route=lambda route: Address("agent", "agent", route.target["agent"]))

    def route(project, agent):
        routes.set(destination="agent", agent=None, project=project, target={"agent": agent},
                   defaults=None, allow_override=False, note="", by="owner")

    def resolve(**kw):
        return resolve_target(core, block="chat", space="home", chat="42", project="project", candidates=candidates, **kw)

    route(None, "beta")
    route("project", "alpha")
    routing.set_main("chat", "home", "", "space-choice", "owner")
    routing.set_main("chat", "home", "42", "chat-choice", "owner")
    assert resolve(explicit="explicit", reply="reply", sticky="sticky") == Selection("explicit", "explicit")
    assert resolve(reply="reply", sticky="sticky") == Selection("reply", "reply")
    assert resolve(sticky="sticky") == Selection("sticky", "thread")
    assert resolve() == Selection("chat-choice", "chat")
    routing.set_main("chat", "home", "42", "", "owner")
    assert resolve(default_target="config") == Selection("space-choice", "space")
    routing.set_main("chat", "home", "", "", "owner")
    assert resolve(default_target="config") == Selection("config", "space")
    assert resolve() == Selection("agent:alpha", "project")
    routes.remove(destination="agent", agent=None, project="project")
    assert resolve() == Selection("agent:beta", "instance")
    routes.remove(destination="agent", agent=None, project=None)
    assert resolve() == Selection(None, None)
    agents.pop()
    assert resolve() == Selection("agent:alpha", "instance")
    agents.clear()
    candidates.pop("beta")
    assert resolve() == Selection("alpha", "instance")


def test_legacy_open_wake_claim_can_be_replaced_after_migration(tmp_path):
    store = Store(tmp_path / "routing.db", clock=lambda: 1.0)
    store.x("CREATE TABLE chat_wakes (handle TEXT PRIMARY KEY, cursor INTEGER NOT NULL, open INTEGER NOT NULL)")
    store.x("INSERT INTO chat_wakes VALUES ('h_one', 1, 1)")
    migrate(store)
    routing = RoutingStore(store)
    assert not routing.claim_wake("h_one", 1)
    assert routing.claim_wake("h_one", 2)
    assert dict(store.one("SELECT cursor, open, claimed_at FROM chat_wakes")) == {"cursor": 2, "open": 1, "claimed_at": 1.0}
    store.close()


async def test_only_live_replyable_conversations_continue():
    calls = []
    row = {"destination": "capy", "status": "working"}

    async def verb(principal, verb_name, handle, *, text):
        calls.append((principal, verb_name, handle, text))
        return {"delivered": True}

    core = SimpleNamespace(inbox=SimpleNamespace(handle=lambda _: row), verb=verb,
                           blocks={"capy": SimpleNamespace(verb=lambda name: name == "reply")})
    assert await continue_conversation(core, "owner", "h_one", "follow-up")
    assert calls == [("owner", "reply", "h_one", "follow-up")]
    row["status"] = "final"
    assert not await continue_conversation(core, "owner", "h_one", "new send")
    row["status"] = "working"
    row["meta"] = {"mode": "message", "client_key": "bound-to-an-earlier-capy-post"}
    assert not await continue_conversation(core, "owner", "h_one", "new Captain post")
    row["meta"] = {}
    core.blocks.clear()
    assert not await continue_conversation(core, "owner", "h_one", "new send")
    assert len(calls) == 1
