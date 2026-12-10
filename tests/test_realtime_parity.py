"""Each first- and third-party app's Delivery value in site/lib/app-facts.ts maps to a real driver, preset, block or fallback.

Every row lists evidence: a dotted `module:attribute` that must import, or a repository path that must exist. When an
app's Delivery changes in app-facts.ts, change its row here to the driver that delivers it.
"""

from __future__ import annotations

import importlib
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FALLBACK = ("switchboard.blocks.mcp.events:EventsExtension", "switchboard.blocks.mcp.push:InboxPush")
PUSH = "switchboard.blocks.mcp.push:InboxPush"
EVENTS = "switchboard.blocks.mcp.events:EventsExtension"
HOOKS = "switchboard.companion.caps.hooks:HooksCapability"
ADE = "switchboard.companion.caps.ade:AdeCapability"
CLOUD = "switchboard.blocks.cloud_session:CloudSessionBlock"
OPENCODE = "switchboard.companion.caps.opencode:OpenCodeCapability"
ACP = "switchboard.companion.caps.acp:AcpCapability"
PI = "switchboard.companion.caps.pi:PiCapability"

DRIVERS: dict[str, tuple[str, tuple[str, ...]]] = {
    "claude-project": ("wake", ("switchboard.blocks.claude_routine:ClaudeRoutineBlock",)),
    "claude": ("inbox", FALLBACK),
    "claude-code": ("channel", ("channel/switchboard-channel.ts", "channel/hooks/hooks.json", HOOKS)),
    "chatgpt": ("mcpPush", (EVENTS,)),
    "dots": ("wake", ("switchboard.blocks.dots:DotsBlock",)),
    "codex": ("session", ("switchboard.companion.caps.codex:CodexCapability", "integrations/codex/hooks.json")),
    "grok": ("inbox", FALLBACK),
    "grok-bot": ("wake", ("switchboard.blocks.grok_routine:GrokRoutineBlock",)),
    "antigravity-cloud": ("cloudSession", ("switchboard.blocks.managed_agent:AntigravityBlock", "switchboard.blocks.antigravity.api:AntigravityAPI")),
    "antigravity-cli": ("session", (ACP, "switchboard.companion.caps.antigravity:headless",
                                   "switchboard.companion.caps.rex:RexCapability", "integrations/antigravity/hooks.json", HOOKS)),
    "kiro": ("session", (ACP,)),
    "cline": ("session", (ACP,)),
    "fx": ("session", (ACP, "switchboard.companion.caps.fx:headless")),
    "pi": ("session", (PI,)),
    "omp": ("session", (PI, "switchboard.companion.caps.pi:PROFILES")),
    "muse": ("wake", ("switchboard.hook_wake:HookWake",)),
    "muse-code": ("session", ("switchboard.companion.caps.muse:MuseCapability",)),
    "mcp-client": ("mcpPush", (PUSH, EVENTS)),
    "amp": ("sessionOrCloud", ("src/switchboard/companion/amp/swb.ts", HOOKS, "switchboard.blocks.managed_agent:AmpCloudBlock",
                              "switchboard.blocks.amp.api:AmpAPI")),
    "factory": ("cloudSession", (CLOUD, "switchboard.blocks.cloud_session.factory:start_turn")),
    "github-copilot": ("sessionOrCloud", (CLOUD, "switchboard.blocks.cloud_session.copilot:deliver", ACP,
                                         "switchboard.companion.caps.copilot:COMMAND")),
    "devin": ("cloudSession", (CLOUD,)),
    "cursor": ("cloudRun", (CLOUD,)),
    "capy-captain": ("task", ("switchboard.blocks.capy:CapyBlock",)),
    "openclaw": ("channel", ("integrations/openclaw/openclaw.plugin.json",)),
    "conductor": ("projectOrInbox", ("switchboard.blocks.conductor:ConductorBlock", *FALLBACK)),
    "orca": ("session", ("switchboard.companion.caps._orca:OrcaDriver", ADE)),
    "paseo": ("session", (ADE, "src/switchboard/companion/caps/ade_presets/paseo.json")),
    "herdr": ("session", ("switchboard.companion.caps.herdr:HerdrCapability",)),
    "rex": ("session", ("switchboard.companion.caps.rex:RexCapability",)),
    "paradev": ("cloudSession", (CLOUD, "switchboard.blocks.cloud_session.paradev:deliver",
                                ADE, "src/switchboard/companion/caps/ade_presets/paradev.json")),
    "happy": ("session", ("switchboard.companion.caps.happy:HappyCapability", *FALLBACK)),
    "orchestrator": ("session", (ADE, "src/switchboard/companion/caps/ade_presets/orchestrator.json")),
    "tembo": ("cloudSession", (CLOUD,)),
    "hoplite": ("cloudSession", (CLOUD,)),
    "agent-of-empires": ("session", (ADE, "src/switchboard/companion/caps/ade_presets/agent-of-empires.json")),
    "bb": ("cloudSession", (CLOUD, "switchboard.blocks.cloud_session.bb:deliver",
                           ADE, "src/switchboard/companion/caps/ade_presets/bb.json")),
    "boxes": ("cloudSession", (CLOUD,)),
    "claude-squad": ("session", (ADE, "src/switchboard/companion/caps/ade_presets/claude-squad.json")),
    "cmux": ("session", (ADE, "src/switchboard/companion/caps/ade_presets/cmux.json")),
    "emdash": ("session", (ADE, "src/switchboard/companion/caps/ade_presets/emdash.json")),
    "maestro": ("session", ("switchboard.companion.caps._maestro:MaestroDriver", ADE)),
    "vibe-kanban": ("session", ("switchboard.companion.caps._vibe_kanban:VibeKanbanDriver", ADE)),
    "monocode": ("inbox", FALLBACK),
    "multica": ("cloudSession", (CLOUD,)),
    "openchamber": ("session", (OPENCODE,)),
    "traycer": ("session", (ADE, "src/switchboard/companion/caps/ade_presets/traycer.json")),
}


def _source(name: str) -> str:
    return (ROOT / "site" / "lib" / name).read_text(encoding="utf-8")


def _facts() -> dict[str, str]:
    body = _source("app-facts.ts").split("export const appFacts = {", 1)[1].split("} as const", 1)[0]
    return {key.strip("'"): delivery for key, delivery in re.findall(r"^\s+('?[\w-]+'?): \['\w+', '(\w+)', '\w+'\]", body, re.M)}


def _apps() -> list[str]:
    source = _source("app-groups.ts")
    slugs = []
    for group in ("firstParty", "thirdParty"):
        body = source.split(f"  {group}: [", 1)[1].split("\n  ],", 1)[0]
        slugs += re.findall(r"\['[^']+', '([\w-]+)'", body)
    return slugs


def _exists(evidence: str) -> bool:
    if ":" not in evidence:
        return (ROOT / evidence).exists()
    module, attribute = evidence.split(":")
    return hasattr(importlib.import_module(module), attribute)


def test_every_app_has_a_driver_row():
    apps = _apps()
    assert len(apps) == len(set(apps)) > 30
    assert sorted(set(apps) - DRIVERS.keys()) == []
    assert sorted(DRIVERS.keys() - set(apps)) == []


@pytest.mark.parametrize("app", sorted(DRIVERS))
def test_delivery_matches_its_driver(app):
    delivery, evidence = DRIVERS[app]
    assert _facts()[app] == delivery
    assert evidence and all(_exists(item) for item in evidence), [item for item in evidence if not _exists(item)]
