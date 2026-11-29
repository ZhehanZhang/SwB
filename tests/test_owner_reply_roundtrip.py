from conftest import Clock, default_env

from switchboard.auth import Principal
from switchboard.core import Switchboard


def fresh(tmp_path):
    path = tmp_path / "switchboard.yaml"
    path.write_text("version: 2\nblocks:\n  mcp: {}\n", encoding="utf-8")
    return Switchboard(path, tmp_path / "data", env=default_env(), clock=Clock(), slack_options={"connect": False})


async def test_reply_to_owner_send_lands_in_owner_conversation_without_owner_route(tmp_path):
    core = fresh(tmp_path)
    owner = Principal("owner", "local", "local", origin="mcp")
    agent = Principal(source="helper", client_id="test:helper", kind="key")
    core.routes.set(destination="agent", agent="helper", project=None, target={"agent": "helper"}, defaults=None,
                    allow_override=True, note="", by="owner")
    try:
        assert core.owner_delivery.resolve(None) is None
        sent = await core.send(owner, to="agent:helper", task="Fixture message")
        handle = sent["handle"]
        received = core.inbox.read(owner="helper")["items"]
        assert [item["handle"] for item in received] == [handle]

        reply = await core.verb(agent, "reply", handle, text="Fixture answer", final=True)
        assert reply["delivered"] is True
        assert "status" not in reply

        result = await core.verb(owner, "result", handle)
        assert result["status"] == "answered"
        assert "Fixture answer" in result["final"]["text"]
        assert core.inbox.pending_owner_count() == 0
        owner_items = core.inbox.read(owner="owner")["items"]
        assert [item["in_reply_to"] for item in owner_items if item.get("in_reply_to")] == [handle]
        thread = core.inbox.read(owner=None, handle=handle, since=0, advance=False)["items"]
        assert [item.get("in_reply_to") for item in thread] == [None, handle]
    finally:
        await core.aclose()


async def test_unsolicited_owner_message_still_uses_owner_route(tmp_path):
    core = fresh(tmp_path)
    agent = Principal(source="helper", client_id="test:helper", kind="key")
    core.routes.set(destination="agent", agent="helper", project=None, target={"agent": "helper"}, defaults=None,
                    allow_override=True, note="", by="owner")
    try:
        out = await core.agent_send(agent, to="owner", text="Unsolicited note")
        assert out["delivered"] is False
        assert core.inbox.pending_owner_count() == 1
    finally:
        await core.aclose()
