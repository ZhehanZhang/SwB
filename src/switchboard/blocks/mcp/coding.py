"""Remote MCP setup snippets for coding agents."""

import json
import shlex
from typing import Any, NamedTuple

from mcp.server.mcpserver.exceptions import ToolError

from ...auth import Principal
from ...companion.caps._session_apps import APP_CAPS, APP_NAMES
from ...companion.caps.muse import MUSE_AGENT, MUSE_EXEC_KEY
from ...connect import AGENT_RE, RESERVED, public_https_prerequisite
from ...refusals import OWNER_REQUIRED, PolicyRefusal
from .kit import Kit


class Guide(NamedTuple):
    where: str
    snippet: str
    oauth: str | None
    bearer: str
    command: str = ""


JSON_BEARER = ', "headers": {"Authorization": "Bearer <key>"}'
MCP_JSON = '{"mcpServers": {"swb": {%s@auth}}}'
GUIDES = {
    "claude-code": Guide("~/.claude.json", MCP_JSON % '"type": "http", "url": @url',
                         "Sign in to SwB from /mcp in Claude Code.", JSON_BEARER,
                         "claude mcp add --transport http --scope user swb @url"),
    "codex": Guide("~/.codex/config.toml", "[mcp_servers.swb]\nurl = @url@auth",
                   "Run codex mcp login swb to sign in.", '\nhttp_headers = { Authorization = "Bearer <key>" }'),
    "antigravity-cli": Guide("~/.gemini/config/mcp_config.json", MCP_JSON % '"serverUrl": @url',
                             "Sign in when Antigravity CLI opens the browser, or open /mcp.", JSON_BEARER),
    "goose": Guide("~/.config/goose/config.yaml", 'extensions:\n  swb:\n    type: streamable_http\n'
                   '    name: swb\n    enabled: true\n    uri: @url\n    headers: {@auth}\n'
                   '    env_keys: []\n    envs: {}\n    timeout: 300',
                   "Sign in when Goose opens the browser on first connect.", '"Authorization": "Bearer <key>"'),
    "opencode": Guide("opencode.json (OpenCode V2)", '{"mcp": {"servers": {"swb": {"type": "remote", "url": @url, "enabled": true@auth}}}}',
                      "Run opencode mcp auth swb to sign in.", ', "oauth": false' + JSON_BEARER),
    "cline": Guide("~/.cline/data/settings/cline_mcp_settings.json", MCP_JSON % '"type": "streamableHttp", "url": @url',
                   "Open cline mcp and select Authorize OAuth for the swb entry.", JSON_BEARER),
    "kiro": Guide("~/.kiro/settings/mcp.json", MCP_JSON % '"url": @url',
                  "Sign in when Kiro opens the browser on first connect.", JSON_BEARER),
    "qwen-code": Guide("~/.qwen/settings.json", MCP_JSON % '"httpUrl": @url',
                       "Sign in when Qwen Code prompts, or use /mcp to authenticate.", JSON_BEARER),
    "amp": Guide("~/.config/amp/settings.json", '{"amp.mcpServers": {"swb": {"url": @url@auth}}}',
                 "Sign in to SwB when Amp opens the browser.", JSON_BEARER, "amp mcp add swb @url"),
    "droid": Guide("~/.factory/mcp.json", MCP_JSON % '"type": "http", "url": @url',
                   "Run droid mcp auth to sign in to SwB.", JSON_BEARER, "droid mcp add swb @url --type http"),
    "other": Guide("", "Transport: Streamable HTTP\nURL: @url@auth", None, "\nAuthorization: Bearer <key>"),
}
GUIDE_ALIASES = {"gemini-cli": "antigravity-cli"}
NATIVE_ADE = {"orca": "Orca", "maestro": "Maestro", "vibe-kanban": "Vibe Kanban", MUSE_AGENT: "Muse Code"}
AGENT_TOOLS = ("agent-tool", "amp", "conductor", "openclaw", "paseo", *NATIVE_ADE)
LOCAL_TOOLS = frozenset({"agent-tool", "amp", "paseo", *NATIVE_ADE})


def session_app_steps(kit: Kit, principal: Principal, agent: str, choose: dict[str, Any]) -> dict[str, Any]:
    core = kit.core
    label, capability = APP_NAMES[agent], APP_CAPS[agent]
    if not principal.is_unrestricted_owner:
        if principal.can_request_owner_grant:
            raise PolicyRefusal(OWNER_REQUIRED)
        return {"done": [], "next": [{"by": "person", "do": f"Ask the owner to run connect for {label}."}]}
    if not core.cfg.public_url:
        return {"done": [], "next": [{"by": "person", "do": public_https_prerequisite(core.cfg.owner_sign_in)}]}
    devices = [row["id"] for row in core.companions.list()
               if capability in (*row["capabilities"], *row.get("pending_capabilities", []))]
    selected = choose.get("companion")
    previous = core.companions.session_routes().get(agent)
    if previous and previous in devices and (selected is None or selected == previous):
        return {"done": [f"{label} can receive messages at agent:{agent}."], "next": []}
    args: dict[str, Any] = {"what": agent}
    if agent == "copilot":
        args = {"what": "github-copilot", "choose": {"delivery": "local"}}
    retry = {"by": "you", "do": f"Call connect for {label} again.",
             "call": {"tool": "connect", "arguments": args}}
    if not devices:
        return {"done": [], "next": [
            {"by": "person", "do": f"Sign in to {label} on the device. Get a private companion pairing code from SwB settings."},
            {"by": "person", "do": "Run this command on that device. Enter the code at the private prompt.",
             "snippet": f"swb companion connect {shlex.quote(core.base_url)} --cap {capability}"},
            retry,
        ]}
    if selected is None and len(devices) == 1:
        selected = devices[0]
    if not isinstance(selected, str) or selected not in devices:
        return {"done": [], "next": [{
            "by": "you", "do": "Call companion_list and pick the device with the agent. Set choose.companion to its ID.",
            "call": {"tool": "companion_list", "arguments": {}},
        }]}
    approval = core.registrations.request(principal, block="core", kind="session-app", label=label,
                                          target={"agent": agent, "companion": selected})
    args.setdefault("choose", {})["companion"] = selected
    return {"done": [], "next": [approval, retry]}


def coding_snippet(agent: str, url: str, oauth: bool) -> dict[str, str]:
    guide = GUIDES[agent]
    use_oauth = oauth and guide.oauth is not None
    if use_oauth and guide.command:
        instruction = "Add SwB with this command."
        snippet = guide.command.replace("@url", shlex.quote(url))
    else:
        instruction = f"Merge this entry into {guide.where}." if guide.where else "Enter these settings in your remote MCP client (client-specific syntax unverified)."
        if not use_oauth:
            instruction = instruction.rstrip(".") + ", replacing <key> locally with the pairing key and keeping it out of shared files."
        auth = "" if use_oauth else guide.bearer
        snippet_url = json.dumps(url) if guide.where else url
        snippet = guide.snippet.replace("@auth", auth).replace("@url", snippet_url)
        if snippet.startswith("{"):
            snippet = json.dumps(json.loads(snippet), indent=2)
    return {"id": agent, "where": guide.where, "snippet": snippet, "instruction": instruction, "auth": "oauth" if use_oauth else "bearer"}


def coding_steps(kit: Kit, kind: str, principal: Principal, project: str | None, choose: dict[str, Any]) -> dict[str, Any]:
    core = kit.core
    url = f"{core.base_url}/mcp"
    oauth = bool(core.cfg.issuer and core.cfg.owner_sign_in)
    done = [f"MCP URL: {url}.", f"OAuth sign-in: {'available' if oauth else 'unavailable'}."]
    coding = kind == "coding-agent"
    local_tool = kind in LOCAL_TOOLS
    selected = choose.get("agent")
    agent = selected if coding or kind == "agent-tool" else kind
    if agent is None:
        choices = ", ".join(dict.fromkeys((*GUIDES, *APP_CAPS)))
        instruction = f"Choose a coding agent: {choices}." if coding else "Choose an agent name."
        step: dict[str, Any] = {"by": "person", "do": instruction}
        if principal.is_unrestricted_owner:
            args = {"what": kind, "choose": {"agent": "<coding agent>" if coding else "<agent name>"}}
            if project:
                args["project"] = project
            step.update(by="you", call={"tool": "connect", "arguments": args})
        return {"done": done, "next": [step]}
    agent = agent.strip().lower() if isinstance(agent, str) else ""
    if coding:
        agent = GUIDE_ALIASES.get(agent, agent)
        if agent in APP_CAPS and (choose.get("delivery") == "acp" or agent not in GUIDES):
            return session_app_steps(kit, principal, agent, choose)
        if agent not in GUIDES:
            raise ToolError(f"Choose one of these coding agents: {', '.join(GUIDES)}.")
        guide_id = agent
    else:
        if not AGENT_RE.fullmatch(agent) or agent in RESERVED:
            raise ToolError("Choose an available agent name of up to 40 lowercase letters, digits and dashes. Start with a letter or digit.")
        if kind != "agent-tool" and selected is not None and (not isinstance(selected, str) or selected.strip().lower() != kind):
            raise ToolError(f'Use connect(what="agent-tool") to pair under a custom name. This setup pairs as {kind}.')
        guide_id = "amp" if kind == "amp" else "other"
        done[-1] = f"Pair the client as {agent} with a bearer key."
    if kind == "openclaw":
        settings = {"transport": "streamable-http", "url": url, "headers": {"Authorization": "Bearer ${SWB_KEY}"}}
        config = {
            "auth": "bearer",
            "instruction": "Save the paired key as SWB_KEY in the OpenClaw gateway environment. Run this command to add SwB tools.",
            "snippet": f"openclaw mcp set swb {shlex.quote(json.dumps(settings))}",
        }
    else:
        config = coding_snippet(guide_id, url, oauth and coding)
    use_oauth = config["auth"] == "oauth"
    channel = []
    if coding and agent == "claude-code":
        pair = f"swb channel-pair --url {shlex.quote(core.base_url)}"
        if project:
            pair += f" --project {shlex.quote(project)}"
        channel = [
            {"by": "person", "do": "Add the SwB marketplace in Claude Code with /plugin marketplace add ZhehanZhang/SwB."},
            {"by": "person", "do": "Install the channel with /plugin install swb@swb."},
            {"by": "person", "do": f"Run `{pair}` and open the approval link."},
            {"by": "person", "do": "Start a Claude Code session with `claude --dangerously-load-development-channels plugin:swb@swb`."},
        ]
    instruction = config["instruction"]
    if not coding and guide_id == "other" and kind != "openclaw":
        instruction = "Add SwB in the client's MCP settings. Replace <key> in the client's private settings."
    setup = {"by": "person", "do": instruction, "snippet": config["snippet"]}
    steps: list[dict[str, Any]] = []
    if (not principal.is_unrestricted_owner and agent == principal.source
            and (not project or core.project(project).slug == principal.project)):
        return {"done": [*done, "The client is signed in."], "next": []}
    if kind in NATIVE_ADE:
        if not principal.is_unrestricted_owner:
            if principal.can_request_owner_grant:
                raise PolicyRefusal(OWNER_REQUIRED)
            return {"done": done, "next": [{"by": "person", "do": "Ask the owner to connect this app in SwB."}]}
        if project:
            project = core.project(project).slug
        if not core.cfg.public_url:
            return {"done": done, "next": [{"by": "person", "do": "Give SwB its public HTTPS address."}]}
        if key := next((k for k in core.connections.list(local_tool=True) if k["agent"] == agent and k["project"] == project), None):
            if name := core.agent_secrets.pending_pairing(key["id"]):
                return {"done": done, "next": [kit.pairing_step(principal, {"secret": name, "agent": agent})]}
            steps = [{**setup, "optional": True}]
            if kind == MUSE_AGENT and not core.claims.secret(MUSE_EXEC_KEY):
                steps.append({"by": "person", "do": "Save the Meta API key for headless Muse Code.",
                              "link": core.claims.mint(MUSE_EXEC_KEY, core.cfg.public_url, label="Muse Code API key"),
                              "optional": True})
            return {"done": [*done, "This agent already has a pairing key"], "next": steps}
        return {"done": done, "next": [core.registrations.local_ade_step(principal, agent, project, NATIVE_ADE[kind]), setup]}
    if not use_oauth:
        if not principal.is_unrestricted_owner:
            if principal.can_request_owner_grant:
                raise PolicyRefusal(OWNER_REQUIRED)
            steps.append({"by": "person", "do": "Ask the owner to run connect from their own sign-in to mint a pairing code."})
        else:
            if project:
                project = core.project(project).slug
            if key := next((k for k in core.connections.list(local_tool=local_tool)
                            if k["agent"] == agent and k["project"] == project), None):
                done.append("This agent already has a pairing key")
                if not coding:
                    return {"done": done, "next": [{**setup, "optional": True,
                            "do": "Keep the existing key. For another client, ask the owner to mint a separate key with connect_code."}]}
                return {"done": done, "next": [{"by": "person",
                        "do": f'To set up another machine or replace it, revoke it with connect_revoke(key_id="{key["id"]}"), then call connect again.'}, *channel]}
            pairing = kit.mint_pairing(principal, agent, project, None, local_tool=local_tool)
            if "secret" in pairing:
                return {"done": done, "next": [kit.pairing_step(principal, pairing)]}
            code = pairing["code"]
            steps.append({"by": "you", "do": f'POST {core.base_url}/connect with {{"code":"{code}"}} from the client to obtain its bearer key.'})
    steps.append(setup)
    steps.extend(channel)
    if kind == "openclaw":
        return {"done": done, "next": steps}
    if use_oauth:
        steps.append({"by": "person", "do": GUIDES[guide_id].oauth})
    wake = "Use the SwB wait or inbox tool to pick up messages."
    if agent == "claude-code":
        wake += " The Claude Code channel can also deliver messages to an open session."
    steps.append({"by": "person", "do": wake})
    return {"done": done, "next": steps}


def agent_tool_steps(kind: str, base: str) -> list[dict[str, Any]]:
    if kind == "openclaw":
        channel = {"channels": {"swb": {"enabled": True, "url": base,
                   "key": {"source": "env", "provider": "default", "id": "SWB_KEY"}}}}
        return [
            {"by": "person", "do": "Install the channel plugin.", "snippet": "swb hook openclaw --install-plugin", "optional": True},
            {"by": "person", "do": "Add these channel settings to OpenClaw. Restart the OpenClaw gateway.",
             "snippet": json.dumps(channel, indent=2), "optional": True},
            {"by": "person", "do": "For MCP Events delivery, use a compatible mcp-events plugin. Select one way to deliver messages to the mailbox.",
             "optional": True},
            {"by": "you", "do": "Send a test message to agent:openclaw. Ask OpenClaw to read it with inbox and answer with reply.",
             "optional": True},
        ]
    companion = f"swb companion connect {shlex.quote(base)}"
    code = {"by": "you", "do": "Get a private companion pairing code from the owner client when the device is ready.",
            "call": {"tool": "companion_code", "arguments": {}}, "optional": True}
    check = {"by": "you", "do": 'When the companion is ready, call targets(block="local"). Send a test message to the session.',
             "call": {"tool": "targets", "arguments": {"block": "local"}}, "optional": True}
    setup = {
        "orca": ("Run the companion on the device that runs Orca. Open an Orca chat or select a new workspace.",
                 f"{companion} --cap ade --cap hooks"),
        "maestro": ("Run the companion on the device that runs Maestro. Select an agent or an open tab.",
                    f"{companion} --cap ade"),
        "vibe-kanban": ("Run the companion on the device that runs Vibe Kanban. Select a workspace session or a repository.",
                        f"{companion} --cap ade"),
        MUSE_AGENT: ("Run the companion on the device that runs Muse Code. Select a Muse Code session in SwB.",
                     f"{companion} --cap muse"),
        "paseo": ("Run the companion on the device that runs the Paseo daemon. Open a Paseo session.",
                  f"{companion} --cap ade --cap hooks"),
        "amp": ("Make swb available to Amp. Start the companion. Open an Amp thread.",
                f"{companion} --cap hooks"),
        "conductor": ("For the Conductor Mac app, use connect for coding-agent with claude-code or codex. "
                      "Use that agent's MCP settings and status hooks in the workspace.",
                      f"{companion} --cap hooks"),
    }
    if kind == "agent-tool":
        return [
            {"by": "person", "do": "Use MCP for the agent's inbox, replies and shared memory.", "optional": True},
            {"by": "person", "do": "Subscribe to switchboard.message.created with a public HTTPS callback. "
             "Pass the webhook ID to event_get to read the message from SwB.",
             "optional": True},
            code,
            {"by": "person", "do": "For a local webhook, save a manifest in ~/.config/swb/webhook/ with the agent name.",
             "optional": True, "snippet": f"{companion} --cap webhook"},
            {"by": "person", "do": "Send status events to swb hook <name>. Read queued wakes with swb hook <name> --wakes <session>.",
             "optional": True,
             "snippet": f"{companion} --cap hooks"},
            {"by": "person", "do": "For CLI session delivery, save a driver JSON file in ~/.config/swb/ade/ "
             "or $XDG_CONFIG_HOME/swb/ade/ with the same agent name. Set directory permissions to 0700. "
             "Set file permissions to 0600. To pass the message as an argument, put {text} after --. "
             "To use standard input, set the stdin field to text.",
             "optional": True,
             "snippet": f"{companion} --cap ade"},
            {**check, "do": check["do"] + " Read the reply with result."},
        ]
    steps = []
    if kind == "orca":
        steps.extend([
            {"by": "person", "do": "For an Orca bot, add SwB as the bot's own MCP server from its bot chat. "
             "Pair a separate bot with agent-tool and its own name.", "optional": True},
            {"by": "you", "do": 'For an Orca bot with a webhook URL, use webhook_create(direction="out", name="orca-bot"). '
             "Ask the owner to save the bot URL through the private claim link. Use event_get to read deliveries from SwB.",
             "call": {"tool": "webhook_create", "arguments": {"name": "orca-bot", "direction": "out"}}, "optional": True},
        ])
    instruction, command = setup[kind]
    if kind == "amp":
        steps.append({"by": "person", "do": "Install the SwB plugin before you open an Amp thread.",
                      "snippet": "swb hook amp --install-plugin", "optional": True})
    if kind in {"orca", "paseo"}:
        steps.append({"by": "person", "do": f"Apply the MCP settings in the coding agent that runs in {kind.capitalize()}.", "optional": True})
        instruction += " Set up the wrapped agent's status hooks."
    steps.extend([code, {"by": "person", "do": instruction + " Enter the companion pairing code at its hidden prompt.",
                         "snippet": command, "optional": True}])
    if kind == "amp":
        steps.append({"by": "person", "do": "For an Amp orb, add the remote MCP definition and enter the bearer key privately.",
                      "snippet": f"amp mcp remote --personal add swb {shlex.quote(base + '/mcp')} --auth bearer", "optional": True})
    if kind in {"orca", "paseo"}:
        check["do"] = f'When the companion is ready, call targets(block="local"). Send a test message to a {kind.capitalize()} driver session.'
    elif kind == "conductor":
        check["do"] += " Ask the workspace agent to check its SwB inbox and reply with the message handle."
    check["do"] += " Read the reply with result."
    steps.append(check)
    return steps
