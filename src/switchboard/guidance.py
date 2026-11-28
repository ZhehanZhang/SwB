"""Load the generated guides and select guidance for an authenticated caller."""

from __future__ import annotations

import json
import re
from functools import cache
from importlib.resources import files
from typing import TYPE_CHECKING, Any, Literal

from .doc_links import docs_version, rewrite_doc_links, server_version
from .projects import ProjectError

if TYPE_CHECKING:
    from .agents import Agents
    from .auth import Principal
    from .projects import Projects

GuideRole = Literal["routine", "coding-agent", "captain"]
GuideTrigger = Literal["wake", "message", "handoff", "setup"]
CAPTAIN_AGENTS = frozenset({"capy", "capy-captain", "coordinator"})
SKILLS_CLI_AGENTS = frozenset({"claude-code", "codex", "gemini-cli", "cursor", "goose", "opencode", "cline", "kiro-cli", "qwen-code"})
CODING_AGENTS = SKILLS_CLI_AGENTS | {"coding-agent", "kiro", "dsh"}
SKILLS_REPO = "ZhehanZhang/SwB"
SKILLS_RELEASE_BRANCH = "release/1.0"
FIRST_SKILLS_RELEASE = (1, 0, 1)


@cache
def guide_bundle() -> dict[str, Any]:
    return json.loads(files("switchboard").joinpath("guides", "bundle.json").read_text(encoding="utf-8"))


def routine_stub(agent: str, project: str) -> str:
    return guide_bundle()["routine_stub"].strip().replace("<agent>", agent).replace("<project>", project)


def guide_role(p: Principal, agents: Agents) -> GuideRole:
    """Honor SwB's registry, then recognize standard paired or configured agent names."""
    registered = agents.specs.get(p.source)
    if registered and registered.guide_role:
        return registered.guide_role
    if p.source in CAPTAIN_AGENTS:
        return "captain"
    if p.source in CODING_AGENTS:
        return "coding-agent"
    return "routine"


def guide_project(p: Principal, projects: Projects) -> str | None:
    if p.kind == "connect" and p.project:
        slug = p.project.strip().lower().removeprefix("project:")
    else:
        scopes = p.scopes or ()
        slugs = {scope.removeprefix("project:") for scope in scopes if scope.startswith("project:")}
        if "*" in scopes or len(slugs) != 1:
            return None
        (slug,) = slugs
    if not p.allows_routing_scope(f"project:{slug}"):
        return None
    try:
        project = projects.get(slug)
    except ProjectError:
        return None
    return project.slug if not project.private or p.allows_private_memory(project.scope) else None


def skill_install(role: GuideRole, agent: str) -> dict[str, Any]:
    version = server_version()
    released = bool(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) and
                    tuple(map(int, version.split("."))) >= FIRST_SKILLS_RELEASE)
    ref = f"v{version}" if released else SKILLS_RELEASE_BRANCH
    source = f"{SKILLS_REPO}@{ref}" if released else f"'{SKILLS_REPO}#{ref}'"
    name = f"swb-{role}"
    cli_agent = "kiro-cli" if agent == "kiro" else agent if agent in SKILLS_CLI_AGENTS else None
    preferred = (
        "claude_code" if agent == "claude-code" else
        "claude_ai" if agent in {"claude", "claude-project"} else
        "skills_cli" if cli_agent else "saved_prompt"
    )
    github = f"https://github.com/{SKILLS_REPO}"
    return {
        "name": name,
        "server_version": version,
        "ref": ref,
        "recommended": preferred,
        "claude_code": {
            "install": [f"/plugin marketplace add {SKILLS_REPO}#{ref}", "/plugin install swb@swb"],
            "update": "Set `extraKnownMarketplaces.swb.source` in Claude Code settings to the source below. "
                      "Run the marketplace add command again. Run `claude plugin update swb@swb`. Restart Claude Code.",
            "source": {"source": "github", "repo": SKILLS_REPO, "ref": ref},
        },
        "skills_cli": f"npx skills add {source} --skill {name}" + (f" -a {cli_agent}" if cli_agent else ""),
        "claude_ai": {
            "instructions": "Open Plugins. In the older layout, open Customize > Plugins. Select Add > Add marketplace. "
                            f"Enter `{SKILLS_REPO}`. Select SwB and choose Add.",
            "fallback": {
                "instructions": "Use a ZIP file for a specific version or a workspace that uses skill uploads. "
                                "Open Customize > Skills. Select + > Create skill > Upload a skill. "
                                "Upload the ZIP file. Turn on the skill.",
                **({"download_url": f"{github}/releases/download/{ref}/{name}.zip"} if released else {
                    "source_url": f"{github}/tree/{ref}/skills/{name}",
                    "prepare": "Get the skill folder from the release branch. Compress the folder as a ZIP file.",
                }),
            },
        },
        "saved_prompt": "Save the SwB prompt in your app. Call `swb_guide` when your agent runs.",
    }


def guide_for(p: Principal, agents: Agents, projects: Projects, public_url: str | None,
              trigger: GuideTrigger, include_docs: bool) -> dict[str, Any]:
    bundle = guide_bundle()
    role = guide_role(p, agents)
    guide = bundle["guides"][role]
    version = docs_version()
    baseline = bundle["guides"]["baseline"]["text"].rstrip()
    role_text = guide["sections"].get(trigger, guide["text"])
    out = {"role": role, "trigger": trigger, "version": guide["version"], "project": guide_project(p, projects),
           "docs_version": version, "text": rewrite_doc_links(f"{baseline}\n\n{role_text}", public_url),
           "skill_install": skill_install(role, p.source)}
    if include_docs:
        pages = bundle["docs"] if bundle["docs_version"] == version else {}
        out["docs"] = {slug: rewrite_doc_links(text, public_url) for slug, text in pages.items()}
    return out
