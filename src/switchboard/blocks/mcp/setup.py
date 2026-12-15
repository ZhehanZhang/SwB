"""Live setup directions for MCP clients and enabled blocks."""

import json
import shlex
from importlib.resources import files
from typing import Any
from urllib.parse import urlsplit

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from ...auth import Principal
from ...chat_setup import main_setup_step, wechat_binding_step
from ...companion.caps._session_apps import APP_CAPS, APP_NAMES
from ...config import Config
from ...connect import public_https_prerequisite
from ...doc_links import doc_link, rewrite_doc_links
from ...modes import PROVIDERS
from ...refusals import OWNER_REQUIRED, PolicyRefusal
from .. import BlockError
from ..local import DRIVER_CREDENTIALS, NATIVE_DRIVERS, LocalBlock
from .coding import AGENT_TOOLS, agent_tool_steps, coding_steps, session_app_steps
from .kit import Kit

CODING_CLIENTS = ("coding-agent", *AGENT_TOOLS, *APP_CAPS)
CLIENTS = ("mcp-client", "chatgpt", "claude", "grok", "muse", *CODING_CLIENTS)
BLOCKS = {"claude-project": "claude-routine", "capy-captain": "capy", "slack": "slack", "github": "github",
          "grok-bot": "grok-routine", "discord": "discord", "telegram": "telegram", "dots": "dots", "webhook": "webhook",
          "wechat": "wechat", "imessage": "imessage", "lark": "lark", "matrix": "matrix",
          "amp-cloud": "amp-cloud", "antigravity-cloud": "antigravity-cloud"}
RUNTIME_ENABLE = {"discord": {}, "telegram": {}, "matrix": {}, "lark": {"domain": "lark"}, "dots": {"delivery": "mailbox"}, "github": {},
                  "claude-routine": {}, "grok-routine": {}, "capy": {}, "webhook": {}, "wechat": {}, "imessage": {},
                  "amp-cloud": {}, "antigravity-cloud": {}}
RUNTIME_LABELS = {"amp-cloud": "Amp cloud delivery", "antigravity-cloud": "Antigravity"}
ALIASES = {"grok-routine": "grok-bot", "antigravity": "antigravity-cloud"}
CHATGPT_PLUGINS_URL = "https://chatgpt.com/plugins"
HOSTED_CLIENT_INSTRUCTIONS = {
    "chatgpt": f"Open {CHATGPT_PLUGINS_URL} in a web browser. Select + > Add custom MCP server. "
               "Add {url} as a custom connector. Sign in with OAuth.",
    "claude": "Open Customize > Connectors > Add > Custom > Web. Add {url} as a custom connector. Sign in with OAuth.",
    "grok": "Open grok.com > Connectors > New Connector > Custom. Add {url} as a custom connector. Sign in with OAuth.",
    "muse": "In a Muse chat, ask Muse to add {url} as a custom connector with OAuth. Open the sign-in link Muse sends.",
}
GUIDE_TITLE_WORDS = {
    "bb": "bb", "boxes": "boxes.dev", "chatgpt": "ChatGPT", "cli": "CLI", "cmux": "cmux", "github": "GitHub", "imessage": "iMessage",
    "lark": "Feishu / Lark", "mcp": "MCP", "monocode": "MonoCode", "of": "of", "openchamber": "OpenChamber", "openclaw": "OpenClaw",
    "wechat": "WeChat ClawBot",
}
CHAT_BLOCKS = {"slack", "discord", "telegram", "lark", "matrix", "wechat", "imessage"}


async def local_driver_steps(kit: Kit, kind: str, principal: Principal, choose: dict[str, Any]) -> dict[str, Any]:
    core = kit.core
    local = core._on_demand.get("local") or core.blocks.get("local")
    assert isinstance(local, LocalBlock)
    title = NATIVE_DRIVERS[kind]
    if not local.driver_approved(kind):
        step = core.registrations.request(
            principal, block=local.name, kind="local-driver", target={"provider": kind}, label=title,
        )
        return {"done": [], "next": [step, {"by": "you", "do": "Call connect after approval.",
                                           "call": {"tool": "connect", "arguments": {"what": kind}}}]}
    cap = kind if kind in {"herdr", "happy"} else "ade"
    devices = [row["id"] for row in core.companions.list() if cap in row["capabilities"]]
    device = choose.get("companion")
    if device is not None and device not in devices:
        raise ToolError("Choose a paired companion with the app capability.")
    if device is None and len(devices) == 1:
        device = devices[0]
    done = [f"{title} is approved."]
    if choose.get("credential") is True:
        if kind not in DRIVER_CREDENTIALS or not device:
            raise ToolError("Choose a paired companion for the app credential.")
        label = DRIVER_CREDENTIALS[kind]
        step = local.token_step(principal, local.driver_secret(kind, device), f"Save the {label}.", label=label)
        return {"done": done, "next": [step]}
    if kind == "happy" and (session := choose.get("session")) is not None:
        if not isinstance(session, str):
            raise ToolError("Choose a Happy session from local targets.")
        try:
            target = local.bind_happy(session)
        except BlockError as exc:
            raise ToolError(str(exc)) from exc
        return {"done": [*done, f"Happy mailbox sends wake {target}."], "next": []}
    if "cwd" in choose or "provider" in choose:
        if cap != "ade" or not device or not all(isinstance(choose.get(k), str) for k in ("cwd", "provider")):
            raise ToolError("Choose a companion, an absolute folder path, and an agent provider.")
        session = await kit.run(core.companions.invoke(device, "ade", "create", {
            "harness": kind, "cwd": choose["cwd"], "provider": choose["provider"],
        }, timeout_s=150, principal=principal))
        done.append(f"Created session {session['session']}.")
    next_steps = []
    if not devices:
        command = f"swb companion connect {shlex.quote(core.base_url)} --cap {cap}"
        where = "in a cmux terminal" if kind == "cmux" else f"on the device that runs {title}"
        next_steps.extend([
            {"by": "you", "do": "Get a private companion pairing code.",
             "call": {"tool": "companion_code", "arguments": {}}},
            {"by": "person", "do": f"Run this command {where}. Enter the pairing code at the private prompt.", "snippet": command},
        ])
    if kind in DRIVER_CREDENTIALS and devices:
        next_steps.append({"by": "you", "optional": True, "do": f"If the app requires a credential, request a private link for {title}.",
                           "call": {"tool": "connect", "arguments": {
                               "what": kind, "choose": {"credential": True, "companion": device or "<companion id>"},
                           }}, **({"choices": devices} if not device else {})})
    next_steps.append({"by": "you", "optional": bool(devices), "do": "List local sessions. Send a test message to an idle session.",
                       "call": {"tool": "targets", "arguments": {"block": "local"}}})
    if kind == "happy" and devices and local.happy_binding() is None:
        next_steps.append({"by": "you", "do": "Choose the Happy session that receives mailbox messages.",
                           "call": {"tool": "connect", "arguments": {"what": kind, "choose": {"session": "<local target>"}}}})
    return {"done": done, "next": next_steps}


def register_guides(mcp: MCPServer, cfg: Config) -> dict[str, dict[str, str]]:
    def register_guide(name: str, uri: str, title: str, text: str) -> None:
        @mcp.prompt(name=name, title=title)
        @mcp.resource(uri, name=name, title=title, mime_type="text/markdown")
        def read_guide() -> str:
            return rewrite_doc_links(text, cfg.public_url)

    guides = {}
    for path in sorted(files("switchboard.prompts.setup").iterdir(), key=lambda path: path.name):
        if not path.is_file() or not path.name.endswith(".md"):
            continue
        kind = path.name.removesuffix(".md")
        name, uri = f"setup-{kind}", f"swb://setup/{kind}"
        label = APP_NAMES.get(kind) or RUNTIME_LABELS.get(kind) or " ".join(
            GUIDE_TITLE_WORDS.get(word, word.capitalize()) for word in kind.split("-")
        )
        register_guide(name, uri, f"Set up {label}", path.read_bytes().decode("utf-8"))
        guides[kind] = {"prompt": name, "resource": uri}
    return guides


def hosted_client_instruction(kind: str, connector: str | None) -> str:
    return HOSTED_CLIENT_INSTRUCTIONS[kind].format(url=connector or "<public_url>/mcp")


def client_steps(kit: Kit, kind: str, principal: Principal, project: str | None, choose: dict[str, Any]) -> dict[str, Any]:
    core = kit.core
    base = core.base_url
    resource = core.cfg.resource
    oauth = bool(resource and core.cfg.owner_sign_in)
    hosted = kind in HOSTED_CLIENT_INSTRUCTIONS
    if hosted and (not oauth or not resource or urlsplit(resource).scheme != "https"):
        return {"done": [], "next": [{"by": "person", "do": public_https_prerequisite(core.cfg.owner_sign_in)}]}
    url = resource if hosted else f"{base}/mcp"
    done = [f"MCP URL: {url}.", f"OAuth sign-in: {'available' if oauth else 'unavailable'}."]
    if hosted:
        signed_in = principal.kind == "oauth" and principal.source == kind
        if not signed_in and principal.is_unrestricted_owner:
            signed_in = core.store.one(
                "SELECT 1 FROM oauth_tokens WHERE source = ? AND resource IN (SELECT value FROM json_each(?)) AND expires_at > ? AND revoked_at IS NULL LIMIT 1",
                (kind, json.dumps(core.auth.token_resources), core.clock()),
            ) is not None
        if signed_in:
            hook = [{"by": "you", "do": "Set up the Muse hook to wake Muse when SwB messages arrive.",
                     "call": {"tool": "muse_hook_setup", "arguments": {}}, "optional": True}] if kind == "muse" else []
            return {"done": [*done, "The client is signed in."], "next": hook}
        return {"done": done, "next": [{"by": "person", "do": hosted_client_instruction(kind, resource)}]}
    picked = choose.get("project")
    if picked is not None and not isinstance(picked, str):
        raise ToolError("choose.project must be a project slug")
    if project and picked and core.project(project).slug != core.project(picked).slug:
        raise ToolError("project and choose.project must name the same SwB project")
    project = project or picked
    agent = choose.get("agent")
    if not principal.is_unrestricted_owner:
        if (agent is None or isinstance(agent, str) and agent.strip().lower() == principal.source) and (
            project is None or core.project(project).slug == principal.project
        ):
            return {"done": [*done, "The client is signed in."], "next": []}
        if principal.can_request_owner_grant:
            raise PolicyRefusal(OWNER_REQUIRED)
        return {"done": done, "next": [{"by": "person", "do": "Ask the owner to mint a pairing code from their own sign-in."}]}
    if agent is None:
        args = {"what": kind, "choose": {"agent": "<agent name>"}}
        if project:
            args["project"] = project
        return {"done": done, "next": [{"by": "you", "do": "Choose the other client's agent name and call connect again.",
                                        "call": {"tool": "connect", "arguments": args}}]}
    if not isinstance(agent, str):
        raise ToolError("choose.agent must be an agent name")
    if project:
        project = core.project(project).slug
    if any(key["agent"] == agent.strip().lower() and key["project"] == project for key in core.connections.list()):
        return {"done": [*done, "The agent already has a pairing key."], "next": []}
    pairing = kit.mint_pairing(principal, agent, project, None)
    if "secret" in pairing:
        return {"done": done, "next": [kit.pairing_step(principal, pairing)]}
    return {"done": done, "next": [{"by": "person",
            "do": f'POST {base}/connect with {{"code":"{pairing["code"]}"}} to get your bearer key, then send Authorization: Bearer <key> to {url}.'}]}


def pending_secrets(core: Any, principal: Principal) -> dict[str, list[str]]:
    names = core.agent_secrets.pending(principal)
    return {"secrets": names} if names else {}


def register(mcp: MCPServer, kit: Kit) -> None:
    core = kit.core
    owners = {kind: block for block in (core._on_demand | core.blocks).values() for kind in block.connect_kinds}
    supported = set(CLIENTS) | BLOCKS.keys() | owners.keys() | NATIVE_DRIVERS.keys() | {"cloudflare"}
    kinds = sorted((supported - {"amp-cloud", "copilot"}) | {"github-copilot"})
    guides = register_guides(mcp, core.cfg)
    guide_names = sorted(guide["prompt"] for guide in guides.values())

    @mcp.tool(
        title="Send yourself a SwB setup test",
        description=("Put one test message in your own SwB mailbox to check a new connection. "
                     "Read it with inbox or get_message, then answer it with reply and its handle."),
        annotations=kit.SEND,
    )
    async def setup_test(ctx: Context) -> dict[str, Any]:
        p = kit.who(ctx)
        out = await kit.run(core.agent_send(p, to=p.routing_identity, text="SwB setup test. Reply pong with reply and this handle.",
                                            allow_self=True, title="SwB setup test"))
        return {**out, **pending_secrets(core, p),
                "next": "Read the test with inbox or get_message. Answer with reply and its handle."}

    @mcp.tool(
        title="Connect to SwB",
        description=('For SwB setup, call connect first. '
                     f'Kinds include {", ".join(kinds)}. '
                     'Follow next until complete is true. Do "you" steps and share "person" steps with the owner. '
                     'Use choose for details and private links for credentials. Read the guide for more.'),
        annotations=kit.SEND,
    )
    async def connect(ctx: Context, what: str, project: str | None = None, choose: dict[str, Any] | None = None) -> dict[str, Any]:
        p = kit.who(ctx)
        out = await connect_for(p, what, project, choose)
        return {**out, **pending_secrets(core, p)}

    async def connect_for(p: Principal, what: str, project: str | None, choose: dict[str, Any] | None) -> dict[str, Any]:
        what = ALIASES.get(what := what.strip().lower(), what)
        amp_options = {"what": "amp", "choose": {"delivery": "cloud"}}
        if what == "amp" and (choose or {}).get("delivery") == "cloud":
            what = "amp-cloud"
        if what == "github-copilot" and (choose or {}).get("delivery") == "local":
            what = "copilot"
        public_what = {"amp-cloud": "amp", "copilot": "github-copilot"}.get(what, what)
        connect_args = amp_options if what == "amp-cloud" else {"what": what}
        result: dict[str, Any] = {"what": public_what, "complete": False}
        if public_what in guides:
            result["guide"] = guides[public_what]
        if what == "cloudflare":
            return {**result, "done": [], "next": [
                {"by": "person", "do": "Follow the Cloudflare setup guide.",
                 "link": doc_link("cloudflare", core.cfg.public_url)}]}
        if what not in supported:
            if what in guides:
                return {**result, "done": [], "next": []}
            return {**result, "what": "unknown", "done": [], "next": [], "kinds": kinds, "guides": guide_names}
        block = next((b for b in (core._on_demand | core.blocks).values() if what in b.connect_kinds), None)
        if (what not in CLIENTS or what in NATIVE_DRIVERS) and not p.is_unrestricted_owner:
            if what == "cursor" and p.kind == "oauth" and p.source == what and not choose and not project:
                return {**result, "done": ["The client is signed in."], "next": [], "complete": True, "state": "connected"}
            if p.can_request_owner_grant:
                raise PolicyRefusal(OWNER_REQUIRED)
            modes = ({"modes": core.modes.summary(block.name, p, slugs=await core.modes.status_slugs(p))}
                     if block is not None and block.manifest.id in PROVIDERS else {})
            return {**result, "done": [], "next": [
                {"by": "person", "do": (f"Ask the owner to run connect for {public_what}." if what in NATIVE_DRIVERS
                                         else f"Run connect for {public_what} from the owner's sign-in.")}], **modes}
        choose = (choose or {}) if p.is_unrestricted_owner or what in CODING_CLIENTS or what == "mcp-client" else {}
        if what == "slack" and block is None and p.is_unrestricted_owner and core.cfg.public_url:
            from ..slack import create_app_link

            user_only = choose.get("identity") == "user"
            step = core.registrations.request(p, block="core", kind="enable-slack", target={"identity": "user" if user_only else "bot"},
                                              label="Slack for your workspace",
                                              secret="Slack user token (xoxp-)" if user_only else "Slack bot token (xoxb-)",
                                              secret_kind="slack_enable_user" if user_only else "slack_enable")
            return {**result, "done": [], "next": [{**step, "create_app": create_app_link()},
                                                  {"by": "you", "do": "Call connect again after the token is saved.",
                                                   "call": {"tool": "connect", "arguments": {"what": "slack"}}}]}
        if what == "wechat" and block is None and (step := wechat_binding_step(choose, project)):
            return {**result, "done": [], "next": [step]}
        if what in BLOCKS and block is None and BLOCKS[what] in RUNTIME_ENABLE and p.is_unrestricted_owner:
            settings = dict(RUNTIME_ENABLE[BLOCKS[what]])
            if project and what in ("matrix", "wechat", "imessage", "lark"):
                settings["project"] = project.strip().lower().removeprefix("project:")
            if what == "lark" and choose.get("domain") in ("feishu", "lark"):
                settings["domain"] = choose["domain"]
            if what == "matrix":
                homeserver = choose.get("homeserver")
                if homeserver is None:
                    args = {"what": "matrix", "choose": {"homeserver": "<Matrix homeserver HTTPS URL>"}, **({"project": project} if project else {})}
                    return {**result, "done": [], "next": [{"by": "you", "do": "Ask for the Matrix homeserver HTTPS address and call connect again.",
                            "call": {"tool": "connect", "arguments": args}}]}
                from ..matrix import homeserver_url

                try:
                    settings["homeserver"] = homeserver_url(homeserver)
                except BlockError as exc:
                    raise ToolError(str(exc)) from exc
            label = RUNTIME_LABELS.get(what, what)
            step = core.registrations.request(p, block="core", kind="enable", label=f"Turn on {label} in SwB",
                                              target={"name": BLOCKS[what], "use": BLOCKS[what], "settings": settings})
            return {**result, "done": [], "next": [step, {"by": "you", "do": "Call connect again after the approval.",
                                                          "call": {"tool": "connect", "arguments": connect_args}}]}
        if what in BLOCKS and block is None:
            return {**result, "done": [], "next": [{"by": "you", "do": f"Give SwB its public HTTPS address, then call connect for {public_what} again.",
                                                  "call": {"tool": "connect", "arguments": connect_args}}]}
        outcome = "ok"
        try:
            if what in APP_CAPS:
                out = session_app_steps(kit, p, what, choose)
            elif what in NATIVE_DRIVERS:
                out = await local_driver_steps(kit, what, p, choose)
            elif what in CODING_CLIENTS:
                out = coding_steps(kit, what, p, project, choose)
                if what in AGENT_TOOLS:
                    steps = agent_tool_steps(what, core.base_url)
                    if not p.is_unrestricted_owner:
                        for step in steps:
                            step["by"] = "person"
                            step.pop("call", None)
                    out["next"].extend(steps)
                if what == "amp" and "delivery" not in choose and p.is_unrestricted_owner:
                    out["next"].append({
                        "by": "you", "do": "For a thread that SwB starts in Amp, choose cloud delivery.",
                        "call": {"tool": "connect", "arguments": amp_options}, "optional": True,
                    })
                if what == "conductor" and p.is_unrestricted_owner:
                    args = {"what": what, **({"project": project} if project else {})}
                    if block is None:
                        from ..conductor import CONFIG_EXAMPLE

                        steps = [core.registrations.request(p, block="core", kind="enable", label="Turn on Conductor Cloud in SwB",
                                                            target={"name": "conductor", "use": "conductor", "settings": dict(CONFIG_EXAMPLE)}),
                                 {"by": "you", "do": "Call connect again after the approval for the Conductor Cloud claim link.",
                                  "call": {"tool": "connect", "arguments": args}}]
                    else:
                        cloud = await kit.run(block.connect_steps(what, p, project, choose))
                        out["done"].extend(cloud["done"])
                        steps = [*cloud["next"], {"by": "you",
                                 "do": f'When the API key is saved, call targets(block="{block.name}") for Conductor Cloud. '
                                       "Send a test message and read the reply with result.",
                                 "call": {"tool": "targets", "arguments": {"block": block.name}}}]
                    out["next"].extend({**step, "optional": True} for step in steps)
            elif what in CLIENTS:
                out = client_steps(kit, what, p, project, choose)
            else:
                out = await kit.run(block.connect_steps(what, p, project, choose))
                if out is None:
                    step = block.next_step()
                    out = {"done": [], "next": [{"by": "person", "do": step}] if step else []}
                if what == "telegram" and all(step.get("optional") for step in out["next"]):
                    out["next"] = await main_setup_step(core, p, block) or out["next"]
        except Exception:
            outcome = "failed"
            raise
        finally:
            if p.is_unrestricted_owner:
                core.audit.record(origin=p.origin, source=p.source, client=p.client_id, destination=block.name if block else "core",
                                  action=f"connect_{what}", outcome=outcome)
        if block is not None and block.manifest.id in PROVIDERS:
            out.setdefault("modes", core.modes.summary(block.name, p))
        complete = all(step.get("optional") for step in out["next"])
        return {**result, **out, "complete": complete, **({"state": "connected"} if complete else {})}
