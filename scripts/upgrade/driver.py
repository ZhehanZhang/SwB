import argparse
import base64
import hashlib
import json
import re
import secrets
import tempfile
import time
import tomllib
from contextlib import ExitStack
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx

from contracts import Failure, links_in, require, schema_breaks, verify_docs


ROOT = Path(__file__).resolve().parents[2]
MODES = ("uvx", "pipx", "docker", "paas", "tunnel")
CLIENTS = {
    "Claude": "https://claude.ai/api/mcp/auth_callback",
    "ChatGPT": "https://chatgpt.com/connector_platform_oauth_redirect",
    "Grok": "https://grok.com/connectors-oauth-exchange-code/",
    "Muse": "https://agent.meta.ai/api/hatch/oauth/callback",
}
COOKIE = "__Host-swb_session"
PROJECT = "upgrade-continuity"
MEMORIES = {
    f"project:{PROJECT}": "Remember the project fixture after upgrade and rollback.",
    "general": "Remember the owner fixture after upgrade and rollback.",
}
KNOWN = {}


class Report:
    def __init__(self, mode, version, output):
        self.mode = mode
        self.version = version
        self.output = output
        self.started = time.monotonic()
        self.checks = []

    def check(self, stage, name, fn):
        started = time.monotonic()
        expected = KNOWN.get(name)
        result = None
        detail = ""
        try:
            result = fn()
            status = "unexpected-pass" if expected else "pass"
        except Exception as exc:
            detail = str(exc) if isinstance(exc, Failure) else type(exc).__name__
            status = "expected-failure" if expected and expected[0] == detail else "fail"
        row = {"stage": stage, "check": name, "status": status, "seconds": round(time.monotonic() - started, 3)}
        if detail:
            row["detail"] = detail
        if expected:
            row["reason"] = expected[1]
        self.checks.append(row)
        return result

    def stage(self, *parts):
        stage = "/".join(parts)
        return lambda name, fn: self.check(stage, name, fn)

    def finish(self):
        seconds = round(time.monotonic() - self.started, 2)
        passed = all(row["status"] in {"pass", "expected-failure"} for row in self.checks)
        result = "PASS" if passed else "FAIL"
        rollback_checks = [row for row in self.checks if row["stage"].endswith("/rollback")]
        variants = {"fly", "render", "railway"} if self.mode == "paas" else {self.mode}
        candidate_ready = {row["stage"].split("/")[0] for row in self.checks
                           if row["stage"].endswith("/upgrade") and row["check"] == "Health" and row["status"] == "pass"}
        rollback_ready = {row["stage"].split("/")[0] for row in rollback_checks
                          if row["check"] == "Health" and row["status"] == "pass"}
        rollback = "not-proven"
        if rollback_checks:
            if any(row["status"] != "pass" for row in rollback_checks):
                rollback = "failed"
            elif variants <= candidate_ready and variants <= rollback_ready:
                rollback = "verified"
        table = [
            f"# SwB upgrade {self.mode} from {self.version}",
            "",
            f"{result} in {seconds:.2f}s",
            "",
            "| Stage | Check | Result | Seconds | Details |",
            "| --- | --- | --- | ---: | --- |",
        ]
        if self.mode != "tunnel":
            table[4:4] = [f"Rollback: {rollback}", ""]
        for row in self.checks:
            detail = " ".join(row.get(k, "") for k in ("detail", "reason")).strip()
            table.append("| " + " | ".join(str(value).replace("|", "\\|").replace("\n", " ") for value in (
                row["stage"], row["check"], row["status"], row["seconds"], detail
            )) + " |")
        summary = {"mode": self.mode, "from": self.version, "passed": passed, "seconds": seconds, "checks": self.checks}
        if self.mode != "tunnel":
            summary["rollback"] = rollback
        write_json(self.output / "summary.json", summary)
        (self.output / "summary.md").write_text("\n".join(table) + "\n")
        print(f"{self.mode}: {result} in {seconds:.2f}s; see {self.output / 'summary.md'}", flush=True)
        return 0 if passed else 1


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


class Api:
    def __init__(self, base, origin, owner, cookie=None, *, client=None):
        self.base = base
        self.origin = origin
        self.owner = owner
        self.cookie = cookie
        self.http = client if client is not None else httpx.Client(
            base_url=base, timeout=20, follow_redirects=False, trust_env=False,
            headers={"User-Agent": "SwB-upgrade-check/1"},
        )

    def __enter__(self):
        self.http.__enter__()
        return self

    def __exit__(self, *args):
        return self.http.__exit__(*args)

    def request(self, method, path, *, expected=200, headers=None, use_cookie=True, **kwargs):
        url = urlsplit(path)
        if url.netloc:
            require(f"{url.scheme}://{url.netloc}" in {self.base, self.origin}, "Saved URL changed server")
        require(url.path.startswith("/") and not url.path.startswith("//"), "Expected a local HTTP path")
        headers = httpx.Headers(headers)
        if use_cookie:
            if self.cookie and "Cookie" not in headers:
                headers["Cookie"] = f"{COOKIE}={self.cookie}"
            headers.setdefault("Origin", self.origin)
        response = self.http.request(method, url._replace(scheme="", netloc="", fragment="").geturl(),
                                     headers=headers, **kwargs)
        self.http.cookies.clear()
        allowed = (expected,) if isinstance(expected, int) else expected
        route = (
            url.path if url.path in {"/healthz", "/auth/setup", "/auth/session", "/register", "/authorize", "/token",
                                    "/connect", "/mcp", "/api/prompts", "/api/agents/setup"} else "saved endpoint"
        )
        require(response.status_code in allowed, f"{method} {route}: HTTP {response.status_code}, expected {expected}")
        return response

    @property
    def owner_mcp(self):
        return self.mcp(self.owner)

    def mcp(self, token):
        return MCP(self, token)

    def set_agent_owner_access(self, agent, allowed):
        csrf = self.request("GET", "/auth/session").json().get("csrf")
        require(bool(csrf), "The owner session did not supply CSRF for the OAuth catalog check")
        saved = self.request("PUT", f"/api/agents/{agent}/access", headers={"X-CSRF-Token": csrf},
                             json={"owner_access": allowed}).json()
        require(saved.get("owner_access") is allowed, "The OAuth catalog owner grant did not change")


class MCP:
    def __init__(self, api, token):
        self.api = api
        self.headers = {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"}

    def rpc(self, method, params=None):
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
        response = self.api.request("POST", "/mcp", use_cookie=False, headers=self.headers, json=body)
        if response.headers["content-type"].startswith("text/event-stream"):
            messages = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
            result = next((item for item in messages if item.get("id") == 1), {})
        else:
            result = response.json()
        require("result" in result, f"MCP {method} returned no result")
        return result["result"]

    def call(self, tool, arguments=None):
        result = self.rpc("tools/call", {"name": tool, "arguments": arguments or {}})
        require(not result.get("isError"), f"MCP tool {tool} failed")
        data = result.get("structuredContent")
        if data is not None:
            return data["result"] if isinstance(data, dict) and set(data) == {"result"} else data
        text = result["content"][0]["text"]
        try:
            return json.loads(text)
        except ValueError:
            return text

    def listing(self, method, field):
        result = []
        params = {}
        cursors = set()
        while True:
            page = self.rpc(method, params)
            result.extend(page[field])
            cursor = page.get("nextCursor")
            if not cursor:
                return result
            require(cursor not in cursors, f"MCP {method} repeated a cursor")
            cursors.add(cursor)
            params["cursor"] = cursor


class Inputs(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.fields = {}
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "input" and attrs.get("name") and "value" in attrs:
            self.fields[attrs["name"]] = attrs["value"]


def initialize_owner(api, code):
    before = api.request("GET", "/auth/session").json()
    require(not before["signed_in"] and before["methods"].get("setup"), "Fresh install did not offer owner setup")
    response = api.request("POST", "/auth/setup", expected=204, json={"code": code})
    api.cookie = response.cookies.get(COOKIE)
    require(bool(api.cookie), "Owner setup did not issue a session cookie")
    return api.cookie


def verify_owner(api, code):
    session = api.request("GET", "/auth/session").json()
    require(session["signed_in"] and session["via"] == "setup", "Original owner session is unavailable")
    methods = api.request("GET", "/auth/session", use_cookie=False).json()["methods"]
    require(not methods.get("setup"), "Upgrade reopened owner setup")
    api.request("POST", "/auth/setup", expected=404, json={"code": code})
    require(bool(api.owner_mcp.listing("tools/list", "tools")), "Original owner key has no MCP tools")


def consent(api, client_id, redirect):
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    state = secrets.token_urlsafe(16)
    params = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect, "code_challenge": challenge,
              "code_challenge_method": "S256", "state": state, "resource": api.origin + "/mcp", "scope": "switchboard"}
    page = api.request("GET", "/authorize", params=params)
    fields = Inputs(page.text).fields
    require("req" in fields and "csrf" in fields, "OAuth client did not receive the consent form")
    return fields, verifier, state


def issue_oauth(api, name, redirect):
    registration = api.request("POST", "/register", expected=201, use_cookie=False, json={
        "client_name": name, "redirect_uris": [redirect], "token_endpoint_auth_method": "none"
    }).json()
    require(registration.get("redirect_uris") == [redirect], "OAuth registration changed its callback")
    client_id = registration["client_id"]
    fields, verifier, state = consent(api, client_id, redirect)
    approved = api.request("POST", "/authorize", expected=302, data={**fields, "decision": "approve"})
    location = urlsplit(approved.headers["location"])
    require(location._replace(query="", fragment="").geturl() == redirect, "OAuth approval redirected to a different callback")
    result = parse_qs(location.query)
    require(result.get("state") == [state] and result.get("iss") == [api.origin], "OAuth callback changed issuer or state")
    token = api.request("POST", "/token", use_cookie=False, data={"grant_type": "authorization_code", "code": result["code"][0],
                        "client_id": client_id, "redirect_uri": redirect, "code_verifier": verifier,
                        "resource": api.origin + "/mcp"}).json()
    require(bool(api.mcp(token["access_token"]).listing("tools/list", "tools")), "Baseline OAuth access has no MCP tools")
    return {"id": client_id, "access": token["access_token"], "refresh": token["refresh_token"]}


def refresh(api, old):
    new = api.request("POST", "/token", use_cookie=False, data={"grant_type": "refresh_token", "client_id": old["id"],
                           "refresh_token": old["refresh"], "resource": api.origin + "/mcp"}).json()
    require(new["refresh_token"] != old["refresh"], "Refresh credential did not rotate")
    require(bool(api.mcp(new["access_token"]).listing("tools/list", "tools")), "Refreshed credential has no MCP tools")


def verify_scoped_oauth(api, token):
    tools = {tool["name"] for tool in api.mcp(token).listing("tools/list", "tools")}
    require(bool(tools), "Original OAuth token has no MCP tools")
    require({"inbox", "reply", "memory_read"} <= tools and "connect_code" not in tools,
            "The original scoped OAuth token did not keep its own tools and owner boundary")


def pair(api, agent):
    pairing = api.owner_mcp.call("connect_code", {"agent": agent, "project": PROJECT, "client": "Upgrade fixture"})
    key = api.request("POST", "/connect", use_cookie=False, json={"code": pairing["code"]}).json()
    require(key["agent"] == agent and key.get("project") == PROJECT, "Paired key has the wrong identity or grant")
    return key


def seed_memory(api):
    owner = api.owner_mcp
    project = owner.call("project_create", {"slug": PROJECT, "name": "Upgrade fixture"})
    memories = {}
    for scope, body in MEMORIES.items():
        memories[scope] = owner.call("memory_write", {"scope": scope, "title": "Upgrade fixture", "namespace": "ci",
                                     "key": "continuity", "body": body, "confirm_general": scope == "general"})["id"]
    return project["slug"], memories


def verify_memories(mcp, memories, scopes=MEMORIES):
    for scope in scopes:
        memory = mcp.call("memory_read", {"id": memories[scope]})
        require(memory["scope"] == scope and MEMORIES[scope] in memory["body"], f"Saved {scope} memory changed")


def health(api, version, *, seeded_restart=True):
    result = api.request("GET", "/healthz", use_cookie=False).json()
    status = result.get("status")
    require(status == "ok" or (not seeded_restart and status == "degraded"),
            "Health endpoint did not report the expected status")
    installed = result.get("version")
    require(isinstance(installed, str) and installed.split("+", 1)[0] == version, "Running release version does not match")
    return result


def snapshot(api, tokens):
    owner = api.owner_mcp
    init = owner.rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                    "clientInfo": {"name": "upgrade-fixture", "version": "1"}})
    prompts = owner.listing("prompts/list", "prompts")
    resources = owner.listing("resources/list", "resources")
    texts = [init.get("instructions", "")]
    texts.append(owner.call("connect", {"what": "cloudflare"}))
    guides = {}
    for name in api.request("GET", "/api/prompts").json()["prompts"]:
        prompt = owner.rpc("prompts/get", {"name": f"setup-{name}"})["messages"][0]["content"]["text"]
        resource = owner.rpc("resources/read", {"uri": f"swb://setup/{name}"})["contents"][0]["text"]
        raw = api.request("GET", f"/api/prompts/{name}").text
        require(bool(raw.strip()) and prompt == resource, f"Setup prompt and resource disagree for {name}")
        guides[name] = {"http": raw, "mcp": prompt}
        texts.extend((raw, prompt))
    require(bool(guides), "No setup prompt content was served")
    texts.append(api.request("GET", "/api/agents/setup").json())
    return {
        "instructions": init.get("instructions", ""),
        "tools": {name: {row["name"]: row.get("inputSchema", {}) for row in api.mcp(token).listing("tools/list", "tools")}
                  for name, token in tokens.items()},
        "prompts": prompts, "resources": resources, "setup_prompts": guides,
        "docs": sorted({url for text in texts for url in links_in(text)}),
    }


def snapshot_with_owner_grants(api, tokens, oauth):
    with ExitStack() as grants:
        for agent in oauth:
            name = agent.lower()
            grants.callback(api.set_agent_owner_access, name, False)
            api.set_agent_owner_access(name, True)
        return snapshot(api, tokens)


def compare_contracts(old, new, check):
    for client, tools in old["tools"].items():
        def compare_tools():
            issues = []
            after = new["tools"][client]
            for tool, schema in tools.items():
                if tool not in after:
                    issues.append(f"{tool} removed")
                else:
                    issues.extend(f"{tool} {issue}" for issue in schema_breaks(schema, after[tool]))
            require(not issues, "; ".join(issues))

        check(f"{client} MCP tool names and input schemas", compare_tools)
    for field, key in (("prompts", "name"), ("resources", "uri")):
        removed = {item[key] for item in old[field]} - {item[key] for item in new[field]}
        check(f"MCP {field} retained", lambda: require(not removed, f"Removed {field}: {', '.join(sorted(removed))}"))
    check("Served setup prompts retained",
          lambda: require(old["setup_prompts"].keys() <= new["setup_prompts"].keys(), "A setup prompt is missing"))


def version_at_head():
    return tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]


def run_variant(install, variant, report, work):
    import credentials
    import integrations

    baseline = report.stage(variant, "baseline")
    upgrade = report.stage(variant, "upgrade")
    rollback = report.stage(variant, "rollback")
    code = install.setup_code
    state = {}
    work.mkdir()

    def seed():
        with install.server(variant, "baseline") as base:
            owner = install.owner_key(variant, "baseline")
            origin = install.public_origin(variant)
            with Api(base, origin, owner) as api:
                baseline("Owner initialization", lambda: initialize_owner(api, code))
                if not api.cookie:
                    return
                state.update(owner=owner, origin=origin, cookie=api.cookie)
                state["data"] = baseline("Create project and memories", lambda: seed_memory(api))
                require(state["data"] is not None, "Cannot seed state without the baseline project and memories")
                state["oauth"] = {name: item for name, redirect in CLIENTS.items()
                                  if (item := baseline(f"{name} OAuth register and PKCE", lambda: issue_oauth(api, name, redirect)))}
                state["paired"] = {agent: item for agent in ("capy", "claude-code")
                                    if (item := baseline(f"Pair {agent} key", lambda: pair(api, agent)))}
                state["integrations"] = baseline("Seed companion, routines, webhook and MCP events",
                                                  lambda: integrations.seed(api, install.old_python, work, report.version, state["oauth"]))
                state["secrets"] = baseline("Store block credentials through claim links", lambda: credentials.seed(api))
                state["health"] = baseline("Record health before applying stored credentials",
                                           lambda: health(api, report.version, seeded_restart=False))
                tokens = {"owner": owner, **{name: row["access"] for name, row in state["oauth"].items()},
                          **{agent: row["key"] for agent, row in state["paired"].items()}}
                state["tokens"] = tokens
                state["contract"] = baseline("Record MCP, setup prompts and documentation", lambda: snapshot(api, tokens))
                if state["contract"]:
                    routine_prompts = (state["integrations"] or {}).get("prompts", {})
                    write_json(report.output / f"{variant}-baseline.json",
                               {**state["contract"], "health": state["health"], "routine_prompts": routine_prompts})

    baseline("Start and stop published release", seed)
    if "tokens" not in state:
        return
    project, memories = state["data"]
    origin, owner, cookie = (state[name] for name in ("origin", "owner", "cookie"))

    def test_upgrade():
        with install.server(variant, "upgrade") as base, Api(base, origin, owner, cookie) as api:
            after_health = upgrade("Health", lambda: health(api, version_at_head()))
            upgrade("Original owner session and key", lambda: verify_owner(api, code))
            upgrade("Memories intact", lambda: verify_memories(api.owner_mcp, memories))
            upgrade("Project intact", lambda: require(
                any(row["slug"] == project and row["name"] == "Upgrade fixture"
                    for row in api.owner_mcp.call("project_list")["projects"]), "Saved project is missing or changed"))
            if state["contract"]:
                after = upgrade("Record MCP, setup prompts and documentation",
                                lambda: snapshot_with_owner_grants(api, state["tokens"], state["oauth"]))
                if after:
                    write_json(report.output / f"{variant}-upgrade.json", {**after, "health": after_health})
                    compare_contracts(state["contract"], after, upgrade)
                    verify_docs(set(state["contract"]["docs"]) | set(after["docs"]), report.stage(variant, "docs"), ROOT)
            for name, old in state["oauth"].items():
                upgrade(f"{name} original OAuth access token", lambda: verify_scoped_oauth(api, old["access"]))
                upgrade(f"{name} OAuth registration", lambda: consent(api, old["id"], CLIENTS[name]))
                upgrade(f"{name} original OAuth refresh token", lambda: refresh(api, old))
            for agent, key in state["paired"].items():
                upgrade(f"Original {agent} key and project grant", lambda: verify_memories(
                    api.mcp(key["key"]), memories, [f"project:{PROJECT}"]))
                upgrade(f"Original {agent} key is listed", lambda: require(
                    any(row["id"] == key["key_id"] and row["agent"] == agent
                        for row in api.owner_mcp.call("connect_list")["keys"]), "Saved agent key registration is missing"))
            if state["integrations"] is not None:
                integrations.verify(api, install.old_python, work, state["integrations"], upgrade)
            if state["secrets"] is not None:
                credentials.verify(api, state["secrets"], upgrade)

    upgrade("Start and stop checked-out release", test_upgrade)

    def test_rollback():
        with install.server(variant, "rollback") as base, Api(base, origin, owner, cookie) as api:
            rollback("Health", lambda: health(api, report.version))
            for name, old in state["oauth"].items():
                rollback(f"{name} original token can list MCP tools", lambda: require(
                    bool(api.mcp(old["access"]).listing("tools/list", "tools")), "Old token has no MCP tools"))
                rollback(f"{name} original token can read memories", lambda: verify_memories(api.mcp(old["access"]), memories))
            rollback("Original key can read memories", lambda: verify_memories(api.owner_mcp, memories))

    rollback("Start published release on upgraded data", test_rollback)


def main():
    parser = argparse.ArgumentParser(description="Check SwB release upgrade and rollback compatibility.")
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("--from-version", default="1.0.0")
    parser.add_argument("--artifacts", type=Path, required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", args.from_version):
        parser.error("Expected a three-part published version")
    output = args.artifacts.resolve() / args.mode
    output.mkdir(parents=True, exist_ok=True)
    report = Report(args.mode, args.from_version, output)

    def run():
        from modes import Install

        with tempfile.TemporaryDirectory(prefix=f"swb-upgrade-{args.mode}-") as directory:
            work = Path(directory)
            check = report.stage(args.mode)
            with Install(args.mode, args.from_version, work, check) as install:
                if args.mode == "tunnel":
                    install.tunnel()
                    return
                if not check("Prepare published and candidate installs", lambda: (install.prepare(), True)[1]):
                    return
                for variant in install.variants:
                    report.stage(variant)("Complete scenario", lambda: run_variant(install, variant, report, work / f"{variant}-fixtures"))

    report.stage(args.mode)("Run mode", run)
    return report.finish()


if __name__ == "__main__":
    raise SystemExit(main())
