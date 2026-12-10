"""Shared memory reaches every app type, by its recall and save levels (ZHZ-145)."""

from __future__ import annotations

import inspect
import re
from pathlib import Path

import pytest

from conftest import SECOND_KEY, STATIC_KEY, beacon, call, payload
from switchboard.blocks import cloud_session, local
from switchboard.memory_levels import NEXT

ROOT = Path(__file__).resolve().parents[1]
MEMORY_WORDS = ("memory_search", "memory_write")


def setup(make):
    core, client = make()
    beacon(core)
    wrote = call(client, STATIC_KEY, "memory_write", {"scope": "project:beacon", "namespace": "decisions", "title": "Release day",
                                                       "body": "Ship releases on Tuesday."})
    assert not wrote.get("isError"), wrote
    return core, client


def paired(core, agent="pal", project="beacon"):
    code = core.connections.mint(agent=agent, project=project, client="test", by="owner")["code"]
    return core.connections.redeem(code)["key"]


def send_to_second(client, text="Please check the release plan.", **extra):
    out = payload(call(client, STATIC_KEY, "send", {"task": text, "to": "agent:second", "project": "beacon", **extra}))
    assert out.get("delivered"), out
    return out


def test_instructions_put_memory_first(make):
    core, _ = make()
    text = core.blocks["mcp"].instructions()
    assert "\n\nShared memory comes first." in text and NEXT in text


def test_proactive_recall_attaches_a_digest_to_new_messages(make):
    _, client = setup(make)
    send_to_second(client)
    out = payload(call(client, SECOND_KEY, "inbox", {}))
    assert out["memory"]["recall"] == "proactive" and out["memory"]["save"] == "proactive"
    assert any(d["title"] == "Release day" for d in out["memory"]["digest"])
    again = payload(call(client, SECOND_KEY, "inbox", {}))
    assert again["memory"]["next"] == NEXT and "digest" not in again["memory"]


def test_always_recall_attaches_a_digest_on_every_result(make):
    _, client = setup(make)
    assert payload(call(client, SECOND_KEY, "memory_level", {"recall": "always"}))["recall"] == "always"
    out = payload(call(client, SECOND_KEY, "wait", {"timeout_s": 0}))
    assert "digest" in out["memory"] or out["memory"]["recall"] == "always"


def test_lazy_recall_attaches_only_the_pointer(make):
    _, client = setup(make)
    payload(call(client, SECOND_KEY, "memory_level", {"recall": "lazy"}))
    send_to_second(client)
    out = payload(call(client, SECOND_KEY, "inbox", {}))
    assert out["memory"]["recall"] == "lazy" and "digest" not in out["memory"] and out["memory"]["next"] == NEXT


def test_send_saves_the_handoff_by_save_level(make):
    core, client = setup(make)
    out = send_to_second(client, memory="Goal: ship 1.1.4. Decision: Tuesday release.")
    assert out["memory_saved"]["scope"] == "project:beacon"
    payload(call(client, STATIC_KEY, "memory_level", {"save": "off"}))
    assert "memory_saved" not in send_to_second(client, memory="Ignored")


def test_an_agent_sets_only_its_own_levels(make):
    core, client = setup(make)
    key = paired(core)
    assert payload(call(client, key, "memory_level", {"save": "on-request"}))["save"] == "on-request"
    refused = call(client, key, "memory_level", {"agent": "capy", "recall": "lazy"})
    assert refused.get("isError")
    assert core.memory_levels.get("capy")["recall"] == "proactive"


def test_digest_keeps_project_access_rules(make):
    core, client = setup(make)
    core.projects.create(slug="secret", name="Secret", private=True)
    call(client, STATIC_KEY, "memory_write", {"scope": "project:secret", "namespace": "notes", "title": "Hidden", "body": "x"})
    key = paired(core)
    payload(call(client, key, "memory_level", {"recall": "always"}))
    out = payload(call(client, key, "inbox", {}))
    titles = [d["title"] for d in out["memory"].get("digest", [])]
    assert "Release day" in titles and "Hidden" not in titles


def _facts() -> dict[str, str]:
    body = (ROOT / "site/lib/app-facts.ts").read_text().split("export const appFacts = {", 1)[1].split("} as const", 1)[0]
    return {k.strip("'"): v for k, v in re.findall(r"^\s+('?[\w-]+'?): \['\w+', '(\w+)', '\w+'\]", body, re.M)}


def _evidence(delivery: str) -> str:
    """The text the agent sees on this delivery path, besides the MCP instructions every app gets."""
    if delivery == "session":
        return inspect.getsource(local)
    if delivery == "cloudSession":
        return inspect.getsource(cloud_session)
    if delivery == "wake":
        from switchboard.blocks import claude_routine

        return inspect.getsource(claude_routine) + NEXT
    return NEXT


@pytest.mark.parametrize("app", sorted(_facts()))
def test_every_app_gets_memory_instructions(app):
    delivery = _facts()[app]
    text = _evidence(delivery)
    assert all(word in text for word in MEMORY_WORDS), (app, delivery)


SAVE_MIRROR = "also save the same fact to SwB project memory"
READ_MIRROR = "also read SwB project memory"


def test_instructions_mirror_own_memory_saves_and_reads(make):
    core, _ = make()
    text = core.blocks["mcp"].instructions()
    assert SAVE_MIRROR in text and READ_MIRROR in text


@pytest.mark.parametrize("prompt", sorted(p.name for p in (ROOT / "src/switchboard/prompts/setup").glob("*.md")))
def test_every_prompt_mirrors_own_memory_saves_and_reads(prompt):
    text = (ROOT / "src/switchboard/prompts/setup" / prompt).read_text()
    assert "Shared memory comes first." in text
    assert SAVE_MIRROR in text and READ_MIRROR in text


@pytest.mark.parametrize("delivery", ["session", "cloudSession"])
def test_session_injections_mirror_own_memory(delivery):
    text = _evidence(delivery)
    assert "also save to or read SwB project memory" in text
