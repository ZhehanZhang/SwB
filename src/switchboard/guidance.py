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
SKILLS_CLI_AGENTS = frozenset({"claude-code", "codex", "antigravity-cli", "cursor", "goose", "opencode", "cline", "kiro-cli", "qwen-code", "amp"})
SKILLS_CLI_ALIASES = {"kiro": "kiro-cli", "gemini-cli": "antigravity-cli"}
CODING_AGENTS = SKILLS_CLI_AGENTS | set(SKILLS_CLI_ALIASES) | {"coding-agent", "dsh", "droid", "orca", "paseo", "conductor"}
SKILLS_REPO = "ZhehanZhang/SwB"
SKILLS_RELEASE_BRANCH = "main"
FIRST_SKILLS_RELEASE = (1, 1, 0)


@cache
def guide_bundle() -> dict[str, Any]:
    return json.loads(files("switchboard").joinpath("guides", "bundle.json").read_text(encoding="utf-8"))


def routine_stub(agent: str, project: str) -> str:
    return guide_bundle()["routine_stub"].strip().replace("<agent>", agent).replace("<project>", project)


ROUTINE_PROMPT_RULE = "Paste routine_prompt as the routine's prompt exactly as given. Write no custom prompt and add nothing to it."


def routine_setup(project: str | None, agent: str = "claude") -> dict[str, Any]:
    """The one routine prompt and setup steps every SwB surface returns for a project."""
    slug = project or "<project>"
    return {
        "routine_prompt": routine_stub(agent, slug),
        "rule": ROUTINE_PROMPT_RULE,
        "steps": [
            f"Create a Claude Code routine named swb {slug} in the Claude Project.",
            "Add the SwB connector to the routine.",
            "Paste routine_prompt as the routine's prompt. Change nothing.",
            "Add an API trigger with Trigger > + > API.",
            "Copy the Fire URL or the trig_ ID and give it to the SwB agent.",
            "Select Generate token and keep the token for the private claim link.",
            'The SwB agent calls connect(what="claude-project") with fire_url, claude_project and project in choose.',
            "Open the private claim link, paste the token and select Save token.",
        ],
    }


def guide_role(p: Principal, agents: Agents) -> GuideRole:
    """Honor SwB's registry, then recognize standard paired or configured agent names."""
    registered = agents.specs.get(p.source)
    if registered and registered.guide_role:
        return registered.guide_role
    if p.source in CAPTAIN_AGENTS:
        return "captain"
    if p.source in CODING_AGENTS or (p.kind == "connect" and p.local_tool):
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
    cli_agent = SKILLS_CLI_ALIASES.get(agent) or (agent if agent in SKILLS_CLI_AGENTS else None)
    preferred = (
        "claude_code" if agent == "claude-code" else
        "claude_ai" if agent in {"claude", "claude-project"} else
        "skills_cli" if cli_agent else "saved_prompt"
    )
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
    if trigger == "setup" or p.source in ("claude", "claude-project"):
        out["routine_setup"] = routine_setup(out["project"])
    if include_docs:
        pages = bundle["docs"] if bundle["docs_version"] == version else {}
        out["docs"] = {slug: rewrite_doc_links(text, public_url) for slug, text in pages.items()}
    return out
