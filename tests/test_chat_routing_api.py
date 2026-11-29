from conftest import OWNER, PUBLIC, STATIC_KEY, base_config, call, error_text, payload, rpc
from switchboard.chat import RETENTION_S
from switchboard.chat_routing import RoutingStore

API = "/api/chat-routing"
ROOM = "100000000000000010"
DM = "100000000000000011"
HIDDEN = "100000000000000012"


def chat_config():
    return base_config(version=2, blocks={
        "mcp": {},
        "discord": {"connect": False, "spaces": {
            "home": {"guild_id": "100000000000000001", "project": "example", "channels": {ROOM: "watch"}},
        }},
        "wechat": {"connect": False, "project": "example"},
    })


def project_route(core):
    core.projects.create(slug="example", name="Example")
    core.routes.set(destination="agent", agent=None, project="example", target={"agent": "claude"},
                    defaults=None, allow_override=False, note="", by="owner")


def test_owner_console_chat_routing_contract_and_csrf(make):
    core, client = make(chat_config())
    project_route(core)
    discovery = RoutingStore(core.store)
    discovery.observe_chat("discord", "home", ROOM, "Operations", False)
    discovery.observe_chat("discord", "home", DM, "Direct message", True)
    discovery.observe_chat("wechat", "owner", "owner@example", "Direct message", True)
    main = {"target": "claude", "name": core.agents.label("claude"), "level": "project"}
    update = {"block": "discord", "space": "home", "chat": "", "target": "agent:second"}
    for verb in ("GET", "PUT"):
        refused = client.request(verb, API, headers={"Authorization": f"Bearer {STATIC_KEY}"}, json=update)
        assert refused.status_code == 401
        assert refused.headers["cache-control"] == "no-store"
    refused = client.put(API, headers={**OWNER, "Origin": PUBLIC}, json=update)
    assert refused.status_code == 403 and refused.json() == {"error": "csrf"}

    current = client.get(API, headers=OWNER)
    assert current.status_code == 200 and current.headers["cache-control"] == "no-store"
    assert set(current.json()) == {"blocks", "targets"}
    discord, wechat = current.json()["blocks"]
    assert set(discord) == {"block", "title", "caps", "spaces"}
    assert discord["caps"]["direct_only"] is False
    assert discord["spaces"] == [{"space": "home", "main": main, "chats": [
        {"chat": ROOM, "name": "Operations", "dm": False, "use": "watcher", "main": main},
        {"chat": DM, "name": "Direct message", "dm": True, "use": "assistant", "main": main},
    ]}]
    assert wechat["caps"]["direct_only"] is True and wechat["caps"]["groups"] is False
    assert wechat["spaces"][0]["chats"][0]["use"] == "assistant"
    assert {"slug": "second", "name": core.agents.label("second"), "kind": "agent"} in current.json()["targets"]

    csrf = client.get("/auth/session", headers=OWNER).json()["csrf"]
    headers = {**OWNER, "Origin": PUBLIC, "X-CSRF-Token": csrf}
    for invalid in ({"block": "mcp"}, {"space": "unknown"}, {"target": "agent:unlisted"}, {"target": None}, {"chat": 41}, {"chat": "two words"}):
        refused = client.put(API, headers=headers, json={**update, **invalid})
        assert refused.status_code == 400
    changed = client.put(API, headers=headers, json=update)
    assert changed.status_code == 200, changed.text
    changed_block = changed.json()
    assert set(changed_block) == set(discord)
    [space] = changed_block["spaces"]
    assert space["main"] == {"target": "second", "name": core.agents.label("second"), "level": "space"}
    assert space["chats"][0]["main"] == space["main"]

    selected = client.put(API, headers=headers, json={**update, "chat": ROOM, "target": "claude"}).json()
    assert selected["spaces"][0]["chats"][0]["main"] == {**main, "level": "chat"}
    cleared = client.put(API, headers=headers, json={**update, "chat": ROOM, "target": ""}).json()
    assert cleared == changed_block
    assert client.put(API, headers=headers, json={**update, "target": ""}).json() == discord
    assert [(row["outcome"], row["detail"]) for row in core.audit.recent(action="chat_main_set")] == [
        ("ok", "clear"), ("ok", "clear"), ("ok", "agent:claude"), ("ok", "agent:second"),
    ]
    direct = {"block": "wechat", "space": "owner", "chat": "owner@example", "target": "second"}
    changed = client.put(API, headers=headers, json=direct)
    assert changed.status_code == 200, changed.text
    [space] = changed.json()["spaces"]
    assert space["main"]["level"] == "space"
    assert space["chats"][0]["main"] == space["main"]
    assert discovery.main("wechat", "owner", "") == "agent:second"
    assert discovery.main("wechat", "owner", direct["chat"]) is None
    assert client.put(API, headers=headers, json={**direct, "target": ""}).json() == wechat


def test_mcp_chat_main_is_role_filtered_and_only_owner_can_set(make):
    core, client = make(chat_config())
    project_route(core)
    discovery = RoutingStore(core.store)
    discovery.observe_chat("discord", "home", ROOM, "Operations", False)
    discovery.observe_chat("discord", "home", HIDDEN, "Private room", False)
    core.visibility.set(f"channel:home/{ROOM}", "shared", "owner", core.clock())
    core.visibility.set("target:claude", "shared", "owner", core.clock())
    key = payload(call(client, STATIC_KEY, "connect_code", {"agent": "helper", "project": "example"}))["code"]
    paired = client.post("/connect", json={"code": key}).json()["key"]
    catalog = {tool["name"] for tool in rpc(client, paired, "tools/list").json()["result"]["tools"]}
    assert "chat_main" in catalog and "chat_main_set" not in catalog

    read = {"block": "discord", "space": "home"}
    known = payload(call(client, paired, "chat_main", read))
    assert known["targets"] == []
    [block] = known["blocks"]
    [space] = block["spaces"]
    assert space["main"] is None
    [chat] = space["chats"]
    assert chat["chat"] == ROOM and chat["main"]["target"] == "claude"
    assert payload(call(client, paired, "chat_main", {**read, "chat": HIDDEN}))["blocks"] == []

    write = {**read, "chat": ROOM, "target": "agent:second"}
    denied = error_text(call(client, paired, "chat_main_set", write))
    assert "owner" in denied.lower()
    assert discovery.main("discord", "home", ROOM) is None
    assert payload(call(client, STATIC_KEY, "chat_main_set", write))["spaces"][0]["chats"][0]["main"]["level"] == "chat"
    assert payload(call(client, paired, "chat_main", read))["blocks"] == []
    assert discovery.main("discord", "home", ROOM) == "agent:second"


def test_slack_only_console_can_read_and_write_mains_before_any_messages(make):
    _, client = make(base_config(version=2, blocks={
        "mcp": {},
        "slack": {"workspaces": {"team": {
            "team_id": "T0DEMO0001", "intake": "poll",
            "identities": {"bot": {"token_env": "SLACK_TEAM_BOT_TOKEN", "write": "free"}},
        }}},
    }))
    response = client.get(API, headers=OWNER)
    assert response.status_code == 200
    [block] = response.json()["blocks"]
    assert block["block"] == "slack" and block["spaces"] == [{"space": "team", "main": None, "chats": []}]
    csrf = client.get("/auth/session", headers=OWNER).json()["csrf"]
    updated = client.put(API, headers={**OWNER, "Origin": PUBLIC, "X-CSRF-Token": csrf},
                         json={"block": "slack", "space": "team", "chat": "", "target": "claude"})
    assert updated.status_code == 200
    assert updated.json()["spaces"][0]["main"]["target"] == "claude"


def test_chat_discovery_preserves_legacy_activity_and_names_for_saved_mains(make):
    core, client = make(chat_config())
    now = core.clock()
    discovery = RoutingStore(core.store)
    discovery.observe_chat("discord", "home", DM, "Saved direct message", True)
    discovery.observe_chat("discord", "home", HIDDEN, "Expired direct message", True)
    core.store.x("UPDATE chat_channels SET at = ?", (now - RETENTION_S - 1,))
    discovery.set_main("discord", "home", DM, "agent:claude", "owner")
    old = "100000000000000013"
    core.store.x("INSERT INTO chat_events(block, space, channel, message, at) VALUES (?,?,?,?,?)",
                 ("discord", "home", old, "legacy-event", now))
    result = client.get(API, headers=OWNER)
    chats = result.json()["blocks"][0]["spaces"][0]["chats"]
    assert [row["chat"] for row in chats] == [ROOM, DM, old]
    assert chats[1]["name"] == "Saved direct message" and chats[1]["dm"]
    assert chats[1]["main"]["level"] == "chat"
