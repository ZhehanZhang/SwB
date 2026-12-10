import json

import pytest

from conftest import STATIC_KEY, call, payload
from switchboard.blocks import BlockError
from test_connect import connect
from test_connect_auto_enable import minimal
from test_connect_blocks import claim
from test_e2e_dots_transcript import approve

TOKEN = "test-managed-agent-token"


@pytest.mark.parametrize(
    "what, key_label",
    [("amp-cloud", "Amp API key"), ("antigravity-cloud", "Gemini API key")],
)
def test_managed_agent_approval_claim_and_conversation(make, monkeypatch, what, key_label):
    core, client = make(config=minimal())
    if what == "amp-cloud":
        options = {"what": "amp", "choose": {"delivery": "cloud"}}
        default = connect(client, "amp")
        assert any(step.get("optional") and step.get("call", {}).get("arguments") == options for step in default["next"])
        assert what not in core.blocks
    else:
        options = {"what": what}
    first = connect(client, **options)
    if what == "amp-cloud":
        assert first["what"] == "amp" and first["guide"]["prompt"] == "setup-amp"
        assert first["next"][-1]["call"]["arguments"] == options
    assert not first["complete"]
    assert what not in core.blocks
    assert approve(client, first["next"][0]["link"]).status_code == 200
    block = core.blocks[what]
    assert not block.online
    second = connect(client, **options)
    step = second["next"][0]
    assert key_label in step["do"]
    claim(client, step["link"], TOKEN)
    assert connect(client, **options)["complete"]
    assert core.blocks[what] is block and block.online

    seen = []

    class Driver:
        async def turn(self, text, state, save):
            assert TOKEN not in text
            seen.append((text, state))
            turn = len(seen)
            if text.startswith("Fail"):
                raise BlockError("Provider is unavailable.")
            await save({"session": state.get("session", f"remote-{turn}")})
            return f"Answer {turn}"

    def driver(key):
        assert key == TOKEN
        return Driver()

    monkeypatch.setattr(block, "driver", driver)
    address = f"{what}:session:cloud"
    [target] = payload(call(client, STATIC_KEY, "targets", {"block": what}))["targets"]
    assert target["address"] == address

    def use(tool, **arguments):
        result = call(client, STATIC_KEY, tool, arguments)
        assert not result.get("isError"), result
        return payload(result)

    def wait(ref):
        [item] = use("wait", conversation=ref, timeout_s=2)["items"]
        return item

    sent = use("send", task="Start", to=address)
    ref = sent["conversation"]
    first_reply = wait(ref)
    assert first_reply["kind"] == "final" and first_reply["text"] == "Answer 1"
    assert first_reply["from"]["label"] == block.title
    assert f"reply in conversation {ref}" in seen[0][0]
    assert "SwB memory" in seen[0][0]
    assert seen[0][1] == {}

    assert use("reply", conversation=ref, text="Continue")["conversation"] == ref
    assert wait(ref)["text"] == "Answer 2"
    assert seen[1][1] == {"session": "remote-1"}
    assert use("result", conversation=ref)["final"]["text"] == "Answer 2"

    use("routes_set", target=address)
    second_ref = use("send", task="Another session")["conversation"]
    assert second_ref != ref
    assert wait(second_ref)["text"] == "Answer 3"
    assert seen[2][1] == {}

    use("reply", conversation=ref, text="Fail")
    error = wait(ref)
    assert error["kind"] == "error" and error["text"] == "Provider is unavailable."
    final = use("result", conversation=ref)
    assert final["status"] == "failed"
    assert final["error"]["text"] == error["text"]
    assert TOKEN not in json.dumps(core.inbox.handle(ref))
    assert core.inbox.handle(ref)["state"]["provider"] == {"session": "remote-1"}
