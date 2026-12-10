"""Every block an agent connects through turns on from an approval link, with no config edit or restart (ZHZ-130)."""

from __future__ import annotations

import pytest

from conftest import base_config
from switchboard.blocks.mcp.setup import BLOCKS
from switchboard.companion.caps._session_apps import APP_CAPS
from test_connect import connect
from test_e2e_dots_transcript import approve

BANNED = ("yaml", "restart", ".env", "turned off", "disabled", "enabled: true")
CHOOSE = {"wechat": {"existing_binding": False}, "matrix": {"homeserver": "https://matrix.example.org"}}


def minimal():
    config = base_config(version=2)
    config.pop("blocks", None)
    return config


@pytest.mark.parametrize("what", sorted([*BLOCKS, "conductor"]))
def test_every_block_turns_on_from_one_approval(make, what):
    core, client = make(config=minimal())
    name = BLOCKS.get(what, what)
    for block in [b for b in list(core.blocks) if b == name]:
        core.blocks.pop(block)
    out = connect(client, what, choose=CHOOSE.get(what, {}))
    text = str(out).lower()
    assert not any(word in text for word in BANNED), out
    [step] = [s for s in out["next"] if s.get("link")][:1]
    assert step["by"] == "person"
    if what == "slack":
        return
    approve(client, step["link"])
    assert name in core.blocks


@pytest.mark.parametrize(("what", "capability"), tuple(APP_CAPS.items()))
def test_session_apps_bind_a_paired_companion_from_one_approval(make, what, capability):
    core, client = make(config=minimal())
    first = connect(client, what)
    assert any(f"--cap {capability}" in step.get("snippet", "") for step in first["next"])
    code = core.companions.mint(core.base_url, origin="test", source="owner", client="test")["code"]
    companion = core.companions.pair({"code": code, "name": "Device", "platform": "linux", "capabilities": []},
                                     client="test")["companion_id"]
    core.companions.hello(companion, {"name": "Device", "platform": "linux", "capabilities": [
        {"id": capability, "version": "1", "title": capability, "actions": ["list", "prompt"]},
    ]}, client="test")
    assert not core.companions.actions(companion, capability)
    out = connect(client, what)
    [step] = [step for step in out["next"] if step.get("link")]
    assert not any(word in str(out).lower() for word in BANNED)
    assert not core.companions.session_routes()
    assert approve(client, step["link"]).status_code == 200
    assert core.companions.session_routes() == {what: companion}
    assert core.companions.actions(companion, capability) == ("list", "prompt")
    assert connect(client, what)["complete"]
