import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import SECOND_KEY, STATIC_KEY, base_config, call, payload, rpc
from switchboard.cli import OWNER_KEY
from switchboard.doc_links import docs_version, rewrite_doc_links

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path("docs/prompts")
BUNDLED = Path("src/switchboard/prompts/setup")
SYNC = Path("scripts/sync_prompts.py")


def test_setup_prompts_and_resources_match_docs(make):
    _, client = make(config=base_config(version=2, blocks={"mcp": {}}, public_url=None))
    prompts = {
        row["name"]: row for row in rpc(client, STATIC_KEY, "prompts/list").json()["result"]["prompts"]
        if row["name"].startswith("setup-")
    }
    resources = {
        row["uri"]: row for row in rpc(client, STATIC_KEY, "resources/list").json()["result"]["resources"]
        if row["uri"].startswith("swb://setup/")
    }
    sources = sorted((ROOT / SOURCE).glob("*.md"))
    assert sources
    assert set(prompts) == {f"setup-{path.stem}" for path in sources}
    assert set(resources) == {f"swb://setup/{path.stem}" for path in sources}
    assert prompts["setup-grok-bot"]["title"] == "Set up Grok Bot"
    assert prompts["setup-matrix"]["title"] == "Set up Matrix"
    assert prompts["setup-openclaw"]["title"] == "Set up OpenClaw"
    for path in sources:
        text = rewrite_doc_links(path.read_bytes().decode("utf-8"))
        name, uri = f"setup-{path.stem}", f"swb://setup/{path.stem}"
        result = rpc(client, STATIC_KEY, "prompts/get", {"name": name}).json()["result"]
        assert result["messages"] == [{"role": "user", "content": {"type": "text", "text": text}}]
        assert not prompts[name].get("arguments")
        assert resources[uri]["mimeType"] == "text/markdown"
        result = rpc(client, STATIC_KEY, "resources/read", {"uri": uri}).json()["result"]
        assert result["contents"] == [{"uri": uri, "mimeType": "text/markdown", "text": text}]


def test_setup_prompt_and_resource_links_carry_the_public_url(make):
    _, client = make(config=base_config(version=2, blocks={"mcp": {}}))
    name, uri = "setup-deploy", "swb://setup/deploy"
    text = (ROOT / SOURCE / "deploy.md").read_bytes().decode("utf-8")
    assert "https://swb.one/docs/deploy#docker-compose" in text
    version = docs_version()
    text = rewrite_doc_links(text, "https://switchboard.example.test")
    assert f"https://swb.one/docs/v{version}/deploy#swb=https%3A%2F%2Fswitchboard.example.test for reference." in text
    assert f"https://swb.one/docs/v{version}/deploy#docker-compose." in text
    prompt = rpc(client, STATIC_KEY, "prompts/get", {"name": name}).json()["result"]
    assert prompt["messages"] == [{"role": "user", "content": {"type": "text", "text": text}}]
    resource = rpc(client, STATIC_KEY, "resources/read", {"uri": uri}).json()["result"]
    assert resource["contents"] == [{"uri": uri, "mimeType": "text/markdown", "text": text}]


@pytest.mark.parametrize(("what", "kind"), [
    ("grok-bot", "grok-bot"), ("grok-routine", "grok-bot"), ("deploy", "deploy"), ("matrix", "matrix"), ("webhook", "webhook"),
    ("openclaw", "openclaw"), ("cursor", "cursor"),
])
def test_connect_returns_setup_guide(make, what, kind):
    _, client = make(config=base_config(version=2, blocks={"mcp": {}}))
    out = payload(call(client, STATIC_KEY, "connect", {"what": what}))
    assert out["what"] == kind
    assert out["guide"] == {"prompt": f"setup-{kind}", "resource": f"swb://setup/{kind}"}
    assert out["complete"] is False
    if kind == "webhook":
        assert out["next"] == [{"by": "you", "do": "Call webhook_create with the webhook settings."}]


def test_connect_unknown_lists_setup_guides(make):
    _, client = make(config=base_config(version=2, blocks={"mcp": {}}))
    out = payload(call(client, STATIC_KEY, "connect", {"what": "unknown"}))
    assert out["what"] == "unknown"
    assert out["guides"] == sorted(f"setup-{path.stem}" for path in (ROOT / SOURCE).glob("*.md"))


def test_connect_wechat_keeps_an_existing_binding_and_suggests_a_main_after_connection(make, monkeypatch):
    core, client = make(config=base_config(version=2, blocks={"mcp": {}, "wechat": {"connect": False, "project": "example"}}))
    args = {"what": "wechat"}
    first = payload(call(client, STATIC_KEY, "connect", args))
    assert first["complete"] is False
    assert "another app already uses this ClawBot" in first["next"][0]["do"]
    assert "link" not in first["next"][0]
    kept = payload(call(client, STATIC_KEY, "connect", {**args, "choose": {"existing_binding": True}}))
    assert kept["complete"] is False
    assert "Keep ClawBot connected to that agent" in kept["next"][0]["do"]
    assert "link" not in kept["next"][0]
    separate = payload(call(client, STATIC_KEY, "connect", {**args, "choose": {"existing_binding": False}}))
    assert separate["next"][0]["link"].endswith("/connections/wechat")

    core.projects.create(slug="example", name="Example")
    core.routes.set(destination="agent", agent=None, project="example", target={"agent": "claude"},
                    defaults=None, allow_override=False, note="", by="owner")
    monkeypatch.setattr(core.blocks["wechat"], "connected", lambda: True)
    connected = payload(call(client, STATIC_KEY, "connect", args))
    assert connected["state"] == "connected" and connected["complete"] is True
    [step] = connected["next"]
    assert step["by"] == "you"
    assert step["do"] == "Ask the owner which agent answers here. Set it with chat_main_set."
    assert step["main"]["level"] == "project"
    assert step["call"]["arguments"]["space"] == "owner"
    assert any(choice["slug"] == "claude" for choice in step["choices"])
    payload(call(client, STATIC_KEY, "chat_main_set", {**step["call"]["arguments"], "target": "claude"}))
    assert payload(call(client, STATIC_KEY, "connect", args))["next"] == []


def test_connect_wechat_asks_about_the_binding_before_enabling_the_block(make):
    _, client = make(config=base_config(version=2, blocks={"mcp": {}}))
    first = payload(call(client, STATIC_KEY, "connect", {"what": "wechat"}))
    assert "another app already uses this ClawBot" in first["next"][0]["do"]
    separate = payload(call(client, STATIC_KEY, "connect", {"what": "wechat", "choose": {"existing_binding": False}}))
    assert separate["next"][0]["link"]


@pytest.mark.parametrize("what", ("discord", "slack", "telegram", "wechat"))
def test_new_chat_connect_uses_the_selected_project(make, what):
    core, client = make(config=base_config(version=2, blocks={"mcp": {}}))
    core.projects.create(slug="example", name="Example")
    args = {"what": what, "project": "project:example"}
    choose = {}
    if what == "wechat":
        first = payload(call(client, STATIC_KEY, "connect", args))
        assert first["next"][0]["call"]["arguments"]["project"] == "project:example"
        choose["existing_binding"] = False
    setup = payload(call(client, STATIC_KEY, "connect", {**args, "choose": choose}))
    assert setup["next"][0]["link"] and setup["next"][1]["call"]["arguments"]["what"] == what


def test_connect_telegram_suggests_a_main_before_avatar_setup(make, monkeypatch):
    cfg = base_config(version=2, blocks={"mcp": {}, "telegram": {
        "connect": False, "spaces": {"home": {"chats": [-1001111111111], "owner_ids": [222222]}},
    }})
    core, client = make(cfg, env={OWNER_KEY: STATIC_KEY, "SWB_KEY_CLAUDE": SECOND_KEY,
                                 "TELEGRAM_BOT_TOKEN": "fixture-bot-token"})
    monkeypatch.setattr(core.blocks["telegram"], "connected", lambda: True)
    args = {"what": "telegram"}
    connected = payload(call(client, STATIC_KEY, "connect", args))
    assert connected["state"] == "connected"
    [step] = connected["next"]
    assert "which agent answers here" in step["do"]
    payload(call(client, STATIC_KEY, "chat_main_set", {**step["call"]["arguments"], "target": "claude"}))
    [step] = payload(call(client, STATIC_KEY, "connect", args))["next"]
    assert "avatar" in step["do"] and step["optional"]


def test_setup_guidance_asks_which_agent_answers(make):
    _, client = make(config=base_config(version=2, blocks={"mcp": {}}))
    guide = payload(call(client, STATIC_KEY, "swb_guide", {"trigger": "setup"}))["text"]
    assert "ask who answers here" in guide and "`chat_main`" in guide
    for block in ("slack", "discord", "telegram", "matrix", "wechat"):
        out = rpc(client, STATIC_KEY, "prompts/get", {"name": f"setup-{block}"}).json()["result"]
        text = out["messages"][0]["content"]["text"]
        assert "which agent answers here" in text.lower() and "`chat_main_set`" in text


def test_sync_setup_prompts_check_and_repair(tmp_path):
    def run(root, *args):
        return subprocess.run([sys.executable, str(root / SYNC), *args], cwd=root, capture_output=True)

    result = run(ROOT, "--check")
    assert result.returncode == 0, result.stderr
    (tmp_path / SYNC).parent.mkdir()
    shutil.copyfile(ROOT / SYNC, tmp_path / SYNC)
    shutil.copytree(ROOT / SOURCE, tmp_path / SOURCE)
    shutil.copytree(ROOT / BUNDLED, tmp_path / BUNDLED)

    modified = tmp_path / BUNDLED / "grok-bot.md"
    modified.write_bytes(b"changed\r\n")
    result = run(tmp_path, "--check")
    assert result.returncode == 1 and b"stale" in result.stderr
    assert modified.read_bytes() == b"changed\r\n"

    stale = tmp_path / BUNDLED / "retired.md"
    stale.touch()
    missing = tmp_path / BUNDLED / "grok.md"
    missing.unlink()
    result = run(tmp_path)
    assert result.returncode == 0, result.stderr
    assert not stale.exists()
    assert missing.is_file()
    result = run(tmp_path, "--check")
    assert result.returncode == 0, result.stderr
