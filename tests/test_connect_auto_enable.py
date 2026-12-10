"""Every block an agent connects through turns on from an approval link, with no config edit or restart (ZHZ-130)."""

from __future__ import annotations

import re
from urllib.parse import urlparse

import pytest

from conftest import OWNER, base_config
from switchboard.blocks.mcp.coding import NATIVE_ADE
from switchboard.blocks.mcp.setup import BLOCKS
from switchboard.connect import KEY_PREFIX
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


@pytest.mark.parametrize("what", sorted(NATIVE_ADE))
def test_native_ade_approval_and_credential_claim(make, what):
    core, client = make(config=minimal())
    core.projects.create(slug="sample", name="Sample")
    first = connect(client, what, project="sample")
    assert first["guide"]["prompt"] == f"setup-{what}"
    assert not any(word in str(first).lower() for word in BANNED)
    [approval] = [step for step in first["next"] if step.get("link")]
    assert not core.connections.has_local_key(what)
    assert approve(client, approval["link"]).status_code == 200

    pending = connect(client, what, project="sample")
    [claim] = [step for step in pending["next"] if step.get("link")]
    path = urlparse(claim["link"]).path
    assert path != urlparse(approval["link"]).path
    assert client.get(path).status_code in (302, 303, 307, 401)
    page = client.get(path, headers=OWNER)
    assert page.status_code == 200
    key = re.search(rf"\b({KEY_PREFIX}[A-Za-z0-9_-]+)</code>", page.text)[1]
    active = core.connections.verify(key)
    assert active["agent"] == what and active["project"] == "sample" and active["local_tool"] == 1
    assert client.get(path, headers=OWNER).status_code == 410
    final = connect(client, what, project="sample")
    assert final["complete"] and key not in str(final)
    capability = "--cap muse" if what == "muse-code" else "--cap ade"
    assert any(capability in step.get("snippet", "") for step in final["next"])
