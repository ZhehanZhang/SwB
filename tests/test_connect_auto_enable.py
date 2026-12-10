"""Every block an agent connects through turns on from an approval link, with no config edit or restart (ZHZ-130)."""

from __future__ import annotations

import re
from urllib.parse import urlparse

import pytest

from conftest import OWNER, base_config
from switchboard.blocks.mcp.coding import NATIVE_ADE
from switchboard.blocks.mcp.setup import BLOCKS
from switchboard.companion.caps._session_apps import APP_CAPS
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


@pytest.mark.parametrize(("what", "capability"), tuple(APP_CAPS.items()))
def test_session_apps_bind_a_paired_companion_from_one_approval(make, what, capability):
    core, client = make(config=minimal())
    public_kind, options = ("github-copilot", {"choose": {"delivery": "local"}}) if what == "copilot" else (what, {})
    first = connect(client, public_kind, **options)
    assert any(f"--cap {capability}" in step.get("snippet", "") for step in first["next"])
    if what == "copilot":
        assert first["guide"]["prompt"] == "setup-github-copilot"
        assert connect(client, "copilot") == first
    code = core.companions.mint(core.base_url, origin="test", source="owner", client="test")["code"]
    companion = core.companions.pair({"code": code, "name": "Device", "platform": "linux", "capabilities": []},
                                     client="test")["companion_id"]
    core.companions.hello(companion, {"name": "Device", "platform": "linux", "capabilities": [
        {"id": capability, "version": "1", "title": capability, "actions": ["list", "prompt"]},
    ]}, client="test")
    assert not core.companions.actions(companion, capability)
    out = connect(client, public_kind, **options)
    [step] = [step for step in out["next"] if step.get("link")]
    assert not any(word in str(out).lower() for word in BANNED)
    assert not core.companions.session_routes()
    assert approve(client, step["link"]).status_code == 200
    assert core.companions.session_routes() == {what: companion}
    assert core.companions.actions(companion, capability) == ("list", "prompt")
    assert connect(client, public_kind, **options)["complete"]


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
