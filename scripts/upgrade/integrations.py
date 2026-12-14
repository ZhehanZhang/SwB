"""Continuity checks for baseline integrations with offline provider fixtures."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import subprocess
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import httpx

from contracts import Failure, require


EVENT = "switchboard.message.created"
EVENT_HOST = "events.upgrade.example.test"
EVENT_IP = "93.184.216.34"
GROK_HEADER = "X-Upgrade-Routine-Key"
ROUTINE_PROMPT = "Reply pong for the integration continuity check."
CLAUDE_PROJECT = "Upgrade fixture"
DROP_NAME = "continuity.txt"
DROP_CONTENT = b"Upgrade fixture from the old companion.\n"
COMPANION_CHILD = """
import os
import sys
from pathlib import Path
from switchboard import cli
from switchboard.companion import client

cli._hidden_input = lambda _: sys.stdin.readline()
events = client._events

async def observe(response):
    pings = 0
    async for event, data in events(response):
        if event == "ping":
            pings += 1
            if pings == 2:
                (Path(os.environ["SWB_COMPANION_HOME"]) / "heartbeat").touch(mode=0o600)
        yield event, data

client._events = observe
cli.main(sys.argv[1:])
"""


def _safe(detail, fn):
    try:
        return fn()
    except Failure:
        raise
    except Exception:
        raise Failure(detail) from None


def _until(fn, detail, seconds=8):
    end = time.monotonic() + seconds
    while True:
        if result := fn():
            return result
        if time.monotonic() >= end:
            raise Failure(detail)
        time.sleep(0.2)


def _call(mcp, tool, arguments=None):
    def request():
        result = mcp.call(tool, arguments)
        require(isinstance(result, dict) and not result.get("isError"), f"{tool} failed.")
        if isinstance(result.get("structuredContent"), dict):
            return result["structuredContent"]
        return result

    return _safe(f"{tool} failed.", request)


def _rpc(mcp, method, params=None):
    result = _safe(f"{method} failed.", lambda: mcp.rpc(method, params))
    require(isinstance(result, dict) and "error" not in result, f"{method} failed.")
    return result


def _http(api, method, path, detail, **kwargs):
    return _safe(detail, lambda: api.request(method, path, **kwargs))


def _path(url, prefix):
    parsed = _safe("The integration URL is invalid.", lambda: urlsplit(url))
    require(not parsed.fragment and parsed.path.startswith(prefix) and not parsed.query,
          "The integration URL has an unexpected shape.")
    return parsed.path


def _claim(api, url, value):
    path = _path(url, "/")
    require(path.startswith(("/claim/", "/routines/claim/")), "The credential link has an unexpected path.")
    data = {"token": value}
    headers = {}
    if isinstance(api.owner, str) and api.owner:
        headers["Authorization"] = f"Bearer {api.owner}"
    else:
        page = _http(api, "GET", path, "Could not open the private credential form.")
        csrf = re.search(r'name="csrf" value="([0-9a-f]+)"', page.text)
        require(csrf is not None, "The private credential form has no CSRF field.")
        data["csrf"] = csrf.group(1)
    _http(api, "POST", path, "Could not save the private credential.", data=data, headers=headers)


def _fixture(work):
    try:
        return json.loads((work / "integration-fixture.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise Failure("The server did not install the offline integration fixtures at startup.") from None


def _record(work, **entry):
    with (work / "integration-receipts.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, separators=(",", ":")) + "\n")


def _receipts(work, kind, **match):
    with (work / "integration-receipts.jsonl").open(encoding="utf-8") as stream:
        return [row for line in stream if (row := json.loads(line))["receipt"] == kind
                and all(row.get(key) == value for key, value in match.items())]


def _claude_url(fixture):
    return f"https://api.anthropic.com/v1/claude_code/routines/trig_{fixture['tag']}/fire"


def _grok_url(fixture):
    return f"https://grok.upgrade.example.test/routines/{fixture['tag']}"


def _event_url(fixture):
    return f"https://{EVENT_HOST}/events/{fixture['tag']}"


def prepare_fakes(work: Path, *, shared: bool = False):
    """Create fixtures under a private work root, with optional container UID access."""
    fixture_path = work / "integration-fixture.json"
    if not fixture_path.exists():
        fixture = {
            "tag": secrets.token_hex(6),
            "claude_token": "sk-ant-oat01-" + secrets.token_urlsafe(24),
            "grok_key": secrets.token_urlsafe(24),
            "webhook_key": secrets.token_urlsafe(24),
            "event_key": base64.b64encode(secrets.token_bytes(32)).decode(),
        }
        fd = os.open(fixture_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(fixture, stream)
    receipts = work / "integration-receipts.jsonl"
    receipts.touch(mode=0o600, exist_ok=True)
    if shared:
        fixture_path.chmod(0o644)
        receipts.chmod(0o666)


def configure_server(work: Path, phase: str):
    """Add fixture transports to the packaged server's normal ASGI startup."""
    from switchboard import app as server

    create_app = server.create_app

    def configured(core, **kwargs):
        app = create_app(core, **kwargs)
        router = app.starlette.router
        original = router.lifespan_context

        @asynccontextmanager
        async def lifespan(starlette):
            await install_fakes(core, work, phase=phase)
            async with original(starlette):
                yield

        router.lifespan_context = lifespan
        return app

    server.create_app = configured


async def install_fakes(core, work: Path, *, phase: str | None = None):
    """Install fail-closed provider transports before serving either version."""
    if phase is None:
        phase = "upgrade" if (work / "integration-fixture.json").is_file() else "baseline"
        if phase == "baseline":
            prepare_fakes(work)
    require(phase in {"baseline", "upgrade", "rollback"}, "Unknown integration fixture phase.")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    fixture = _fixture(work)
    accept_events = phase != "baseline"
    event_key = base64.b64decode(fixture["event_key"])
    event_path = urlsplit(_event_url(fixture)).path

    def routine_prompt(data):
        text = data.get("text")
        if not isinstance(text, str) or ROUTINE_PROMPT not in text.splitlines():
            return None
        match = re.search(r'reply\(conversation="(h_[A-Za-z0-9_-]+)"', text)
        return match.group(1) if match else None

    pending_claude = None

    def claude(request):
        nonlocal pending_claude
        if (request.method != "POST" or str(request.url) != _claude_url(fixture)
                or request.headers.get("authorization") != f"Bearer {fixture['claude_token']}"):
            return httpx.Response(401)
        data = json.loads(request.content)
        if conversation := routine_prompt(data):
            pending_claude = conversation
            return httpx.Response(403, text="this project is paused")
        if data != {} or pending_claude is None:
            return httpx.Response(400)
        _record(work, receipt="claude", conversation=pending_claude)
        pending_claude = None
        return httpx.Response(200, json={"claude_code_session_id": "session_upgrade_fixture"})

    async def grok(url, body, headers):
        if url != _grok_url(fixture) or headers.get(GROK_HEADER) != fixture["grok_key"]:
            return 401
        data = json.loads(body)
        conversation = routine_prompt(data)
        if not conversation or data.get("conversation") != conversation or data.get("trust") != "owner":
            return 400
        _record(work, receipt="grok", conversation=conversation)
        return 200

    async def resolve(host, port):
        return [EVENT_IP] if host == EVENT_HOST and port == 443 else []

    def events(request):
        if (request.method != "POST" or request.headers.get("host") != EVENT_HOST
                or request.url.host != EVENT_IP or request.url.path != event_path
                or request.url.query or request.extensions.get("sni_hostname") != EVENT_HOST):
            return httpx.Response(404)
        event_id = request.headers.get("webhook-id", "")
        timestamp = request.headers.get("webhook-timestamp", "")
        sid = request.headers.get("x-mcp-subscription-id", "")
        signed = f"{event_id}.{timestamp}.".encode() + request.content
        signature = "v1," + base64.b64encode(hmac.digest(event_key, signed, "sha256")).decode()
        signatures = request.headers.get("webhook-signature", "").split()
        if not (sid.startswith("sub_") and timestamp.isdigit()
                and any(hmac.compare_digest(value, signature) for value in signatures)):
            return httpx.Response(401)
        body = json.loads(request.content)
        if body.get("type") == "verification" and isinstance(body.get("challenge"), str):
            _record(work, receipt="challenge", sid=sid)
            return httpx.Response(200, json={"challenge": body["challenge"]})
        data = body.get("data", {})
        if (body.get("eventId") != event_id or body.get("name") != EVENT
                or set(data) != {"mailbox_id", "message_id", "conversation", "kind"}):
            return httpx.Response(400)
        _record(work, receipt="event", sid=sid, event_id=event_id, accepted=accept_events,
                body_hash=hashlib.sha256(request.content).hexdigest(), **data)
        return httpx.Response(204 if accept_events else 503)

    claude_block = core.blocks["claude-routine"]
    await claude_block.http.aclose()
    claude_block.http = httpx.AsyncClient(transport=httpx.MockTransport(claude), trust_env=False)

    def capy(request):
        if request.method == "GET" and request.url.path in {"/captains", "/projects"}:
            return httpx.Response(200, json={"items": []})
        return httpx.Response(404)

    for client in core.blocks["capy"].keys.values():
        await client.http.aclose()
        client.http = client._client = httpx.AsyncClient(
            base_url="http://127.0.0.1:1", headers=client.http.headers,
            transport=httpx.MockTransport(capy), trust_env=False,
        )

    slack = core.blocks["slack"].engine
    slack_factory = slack.client_factory

    def fixture_slack(token):
        client = slack_factory(token)

        async def request(*, http_verb, api_url, req_args):
            method = urlsplit(api_url).path.rsplit("/", 1)[-1]
            payload = {
                "auth.test": {"team_id": "T12345678", "user_id": "U12345678", "bot_id": "B12345678"},
                "users.info": {"user": {"name": "upgrade-fixture"}},
                "users.conversations": {"channels": []},
                "conversations.list": {"channels": []},
            }.get(method)
            accepted = payload is not None and token.startswith("xoxb-")
            return {"status_code": 200 if accepted else 401, "headers": {},
                    "data": {"ok": accepted, **(payload if accepted else {"error": "fixture_refused"})}}

        client._request = request
        return client

    slack.client_factory = fixture_slack

    class GrokClient:
        @asynccontextmanager
        async def post(self, url, *, headers, data, allow_redirects):
            status = 400 if allow_redirects else await grok(str(url), data, headers)
            yield SimpleNamespace(status=status, headers={})

        async def close(self):
            pass

    core.blocks["grok-routine"].http = GrokClient()
    extension = core.blocks["mcp"].events
    extension.resolver = resolve
    extension.transport = httpx.MockTransport(events)


def _run_companion(old_python, work, *args, read_code=False):
    return subprocess.Popen(
        [os.path.abspath(old_python), "-I", "-c", COMPANION_CHILD, "companion", *args],
        cwd=work, env={"PATH": os.defpath, "HOME": str(work), "SWB_COMPANION_HOME": str(work / "integration-companion")},
        stdin=subprocess.PIPE if read_code else subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def _companion_row(api, companion_id):
    rows = _call(api.owner_mcp, "companion_list").get("companions", [])
    return next((row for row in rows if row.get("id") == companion_id), {})


def _exercise_companion(api, old_python, work, companion_id, version, *, heartbeat=False):
    home = work / "integration-companion"
    runtime = home / "companion.runtime"
    ping = home / "heartbeat"
    runtime.unlink(missing_ok=True)
    ping.unlink(missing_ok=True)
    proc = _run_companion(old_python, work, "run")
    try:
        def connected():
            require(proc.poll() is None, "The installed companion stopped before connecting.")
            try:
                connection = json.loads(runtime.read_text(encoding="utf-8"))
            except FileNotFoundError:
                return None
            if connection != {"id": companion_id, "connection": "Connected"}:
                return None
            row = _companion_row(api, companion_id)
            return row if row.get("online") and row.get("version") == version else None

        row = _until(connected, "The original companion did not reconnect and negotiate its version.")
        require(not row.get("capabilities_changed") and any(
            cap.get("id") == "drop" and cap.get("version") == "1"
            and any(action.get("name") == "get" for action in cap.get("actions", []))
            for cap in row.get("capabilities", [])
        ), "The original companion did not advertise its granted Drop capability.")
        out = _call(api.owner_mcp, "companion_invoke", {
            "companion": companion_id, "capability": "drop", "action": "get",
            "args": {"name": DROP_NAME}, "timeout_s": 4,
        })
        content = base64.b64encode(DROP_CONTENT).decode()
        require(out.get("result", {}).get("content_b64") == content and out.get("trust") == "external",
              "The original companion did not return the expected Drop file.")
        if heartbeat:
            seen = datetime.fromisoformat(connected()["last_seen"])

            def advanced():
                if not ping.is_file():
                    return False
                row = connected()
                return row and (datetime.fromisoformat(row["last_seen"]) - seen).total_seconds() >= 10

            _until(advanced, "The connected companion did not record a later heartbeat.", seconds=20)
    finally:
        _stop(proc)


def _stop(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def _pair_companion(api, old_python, work):
    code = _call(api.owner_mcp, "companion_code")["code"]
    drop = work / "integration-drop"
    drop.mkdir(mode=0o700)
    (drop / DROP_NAME).write_bytes(DROP_CONTENT)
    proc = _run_companion(old_python, work, "connect", str(api.base), "--cap", "drop",
                          "--drop-dir", str(drop), "--name", "Upgrade fixture", "--no-run",
                          "--no-memory-sync", read_code=True)
    try:
        proc.communicate(input=(code + "\n").encode(), timeout=20)
        require(proc.returncode == 0, "The installed baseline companion could not pair.")
    finally:
        _stop(proc)
    paired = json.loads((work / "integration-companion" / "companion.json").read_text(encoding="utf-8"))
    return paired["companion_id"]


def _routine_prompt(api, kind, project):
    choices = {"claude_project": CLAUDE_PROJECT} if kind == "claude-project" else {}
    settings = _call(api.owner_mcp, "connect", {"what": kind, "project": project, "choose": choices})
    prompts = [step["do"].split("\n\n> ", 1)[1] for step in settings["next"] if "\n\n> " in step.get("do", "")]
    require(len(prompts) == 1, "Baseline did not emit the routine's paste-in prompt.")
    return prompts[0]


def _fire(api, work, provider, name, prompt, token):
    result = _call(api.owner_mcp, "send", {
        "to": f"{provider}-routine:routine:{name}", "task": ROUTINE_PROMPT, "title": "Upgrade fixture",
    })
    conversation = result.get("conversation")
    require(result.get("fired") is True and result.get("routine") == name and conversation
          and _receipts(work, provider, conversation=conversation),
          f"The {provider} fixture did not receive its original URL, prompt and authentication.")
    if provider == "claude":
        require(result.get("session_id") == "session_upgrade_fixture" and result.get("woken_without_text"),
                "The Claude fixture did not enter the legacy routine pickup flow.")
        pickup = re.search(r'routine_pickup\(claude_project=("[^"]+")\)', prompt)
        require(pickup is not None, "The saved Claude prompt has no project pickup call.")
        collected = _call(api.mcp(token), "routine_pickup", {"claude_project": json.loads(pickup[1])})
        require(collected.get("conversation") == conversation and collected.get("trust") == "owner"
                and ROUTINE_PROMPT in collected.get("text", ""), "The saved Claude prompt could not collect its message.")
    else:
        require("reply(conversation=<payload conversation>, text=<your answer>, final=true)" in prompt,
                "The saved Grok prompt has no reply call for the webhook payload.")
    reply = _call(api.mcp(token), "reply", {"conversation": conversation, "text": "pong", "final": True})
    require(reply.get("in_reply_to") == conversation, f"The saved {provider} prompt could not answer its conversation.")


def _hook_post(api, url, key, payload, *, valid=True):
    body = json.dumps(payload, separators=(",", ":")).encode()
    signature = hmac.digest(key.encode(), body, "sha256").hex() if valid else "0" * 64
    _path(url, "/hooks/")
    response = _http(api, "POST", url, "The fixture webhook returned an unexpected status.",
                     expected=200 if valid else 401, use_cookie=False, content=body,
                     headers={"Content-Type": "application/json", "X-Signature-256": f"sha256={signature}"})
    return response.json()


def _hook_payload(tag, phase):
    return {"type": "upgrade.fixture", "data": {"label": f"fixture-{phase}-{tag}"}}


def _read_hook(mcp, marker):
    def received():
        items = _call(mcp, "inbox", {"since_cursor": 0, "peek": True}).get("items", [])
        return next((item for item in items if marker in item.get("text", "")), None)

    item = _until(received, "The signed webhook did not appear in the original mailbox.")
    require(item.get("trust") == "external", "The webhook mailbox item lost its external trust marker.")


def _event_send(api, mailbox, prompt):
    out = _call(api.owner_mcp, "send", {"to": f"agent:{mailbox}", "task": prompt, "title": "Upgrade fixture"})
    require(isinstance(out.get("conversation"), str), "The event source message did not return a conversation.")
    return out["conversation"]


def _event_receipt(work, sid, conversation, *, accepted, seconds=8):
    return _until(lambda: next(iter(_receipts(work, "event", sid=sid, conversation=conversation, accepted=accepted)), None),
                  "The original MCP event subscription did not deliver the expected callback.", seconds=seconds)


def _event_message(api, state, receipt, prompt):
    message = _call(api.mcp(state["mailbox_key"]), "get_message", {"message_id": receipt["message_id"]})
    require(receipt["mailbox_id"] == message.get("owner") == state["mailbox"]
            and receipt["kind"] == message.get("kind") == "message"
            and message.get("handle") == receipt["conversation"] and message.get("message_id") == receipt["message_id"]
            and message.get("text") == prompt,
          "The original mailbox key could not read the delivered event message.")


def seed(api, old_python: Path, work: Path, version, oauth) -> dict:
    return _safe("Could not seed the baseline integration fixtures.", lambda: _seed(api, old_python, work.resolve(), version, oauth))


def _seed(api, old_python, work, version, oauth):
    fixture = _fixture(work)
    tag = fixture["tag"]
    owner = api.owner_mcp
    project = f"upgrade-routines-{tag}"
    claude, grok, hook, mailbox = (f"upgrade-{name}-{tag}" for name in ("claude", "grok", "hook", "events"))

    companion = _pair_companion(api, old_python, work)
    _exercise_companion(api, old_python, work, companion, version)

    _call(owner, "project_create", {"slug": project, "name": "Upgrade routines fixture"})
    agents = {provider: oauth[provider.title()]["access"] for provider in ("claude", "grok")}
    prompts = {"claude": _routine_prompt(api, "claude-project", project), "grok": _routine_prompt(api, "grok-bot", project)}
    registration = _call(owner, "routine_register", {
        "fire_url": _claude_url(fixture), "claude_project": CLAUDE_PROJECT,
        "project": project, "name": claude,
    })
    require(registration.get("pending") is True and registration.get("name") == claude,
          "The baseline did not register the Claude routine.")
    _claim(api, registration["link"], fixture["claude_token"])
    _fire(api, work, "claude", claude, prompts["claude"], agents["claude"])

    choice = {"name": grok, "project": project, "auth": "key", "header": GROK_HEADER}
    steps = _call(owner, "connect", {"what": "grok-bot", "choose": choice})["next"]
    require(len(steps) == 2, "The baseline did not offer both Grok credential links.")
    _claim(api, steps[0]["link"], _grok_url(fixture))
    _claim(api, steps[1]["link"], fixture["grok_key"])
    _fire(api, work, "grok", grok, prompts["grok"], agents["grok"])

    pairing = _call(owner, "connect_code", {"agent": mailbox})
    key = _http(api, "POST", "/connect", "Could not redeem the baseline mailbox pairing.",
                use_cookie=False, json={"code": pairing["code"]}).json()["key"]
    subscriber = api.mcp(key)
    signed_hook = _call(owner, "webhook_create", {
        "name": hook, "verify": "hmac-sha256", "to": f"agent:{mailbox}", "header": "X-Signature-256",
        "prefix": "sha256=", "encoding": "hex", "fields": ["data.label"],
    })
    _claim(api, signed_hook["next"][0]["link"], fixture["webhook_key"])
    for step in signed_hook["next"]:
        if action := step.get("call"):
            require(action.get("tool") == "visibility_set", "The webhook returned an unexpected setup action.")
            _call(owner, "visibility_set", action["arguments"])
    payload = _hook_payload(tag, "before")
    delivery = _hook_post(api, signed_hook["url"], fixture["webhook_key"], payload)
    require(delivery == {"ok": True}, "The baseline did not accept the signed webhook.")
    _read_hook(subscriber, payload["data"]["label"])

    init = _rpc(subscriber, "initialize", {
        "protocolVersion": "2025-03-26", "capabilities": {},
        "clientInfo": {"name": "upgrade-events-fixture", "version": "1"},
    })
    require("events" in init.get("capabilities", {}), "The baseline did not negotiate MCP Events.")
    catalog = _rpc(subscriber, "events/list")
    require(any(row.get("name") == EVENT and "webhook" in row.get("delivery", [])
              for row in catalog.get("events", [])), "The baseline did not advertise MCP webhook events.")
    sub = _rpc(subscriber, "events/subscribe", {
        "name": EVENT, "arguments": {"mailbox_id": mailbox}, "cursor": None,
        "delivery": {"mode": "webhook", "url": _event_url(fixture), "secret": f"whsec_{fixture['event_key']}"},
    })
    sid = sub.get("id")
    require(isinstance(sid, str) and _receipts(work, "challenge", sid=sid),
          "The baseline did not verify the MCP callback and create a subscription.")
    prompt = "Mailbox fixture queued before the upgrade."
    conversation = _event_send(api, mailbox, prompt)
    pending = _event_receipt(work, sid, conversation, accepted=False)
    return {"companion": companion, "version": version, "claude": claude, "grok": grok, "agents": agents, "prompts": prompts,
            "hook_id": signed_hook["id"], "hook_url": signed_hook["url"], "mailbox": mailbox, "mailbox_key": key,
            "sid": sid, "pending": pending, "prompt": prompt}


def verify(api, old_python: Path, work: Path, state: dict, check):
    work = work.resolve()

    def run(name, fn):
        return check(name, lambda: _safe("The integration verification did not complete.", fn))

    def retry():
        pending = state["pending"]
        after = _event_receipt(work, state["sid"], pending["conversation"], accepted=True, seconds=75)
        require(after["event_id"] == pending["event_id"] and after["body_hash"] == pending["body_hash"],
              "The pending event was recreated instead of retried with its original ID and body.")
        _event_message(api, state, after, state["prompt"])

    def fresh_event():
        prompt = "Mailbox fixture sent after the upgrade."
        conversation = _event_send(api, state["mailbox"], prompt)
        receipt = _event_receipt(work, state["sid"], conversation, accepted=True)
        _event_message(api, state, receipt, prompt)
        require(len(_receipts(work, "challenge", sid=state["sid"])) == 1,
              "The original MCP subscription was verified again after restart.")

    def claude():
        rows = _call(api.owner_mcp, "routine_list").get("routines", [])
        require(any(row.get("name") == state["claude"] and row.get("status") == "tested" for row in rows),
              "The original tested Claude routine was not present after restart.")
        _fire(api, work, "claude", state["claude"], state["prompts"]["claude"], state["agents"]["claude"])

    def grok():
        status = _call(api.owner_mcp, "connect", {"what": "grok-bot", "choose": {"name": state["grok"]}})
        require(status.get("state") == "connected" and not status.get("next"),
              "The original tested Grok routine requested setup after restart.")
        _fire(api, work, "grok", state["grok"], state["prompts"]["grok"], state["agents"]["grok"])

    def webhook():
        fixture = _fixture(work)
        hooks = _call(api.owner_mcp, "webhook_list").get("webhooks", [])
        require(any(row.get("id") == state["hook_id"] and row.get("url") == state["hook_url"]
                  and row.get("secret") == "set" and row.get("events") == 1 for row in hooks),
              "The original webhook URL, saved secret status or baseline event count changed.")
        url, key = state["hook_url"], fixture["webhook_key"]
        prior = _hook_post(api, url, key, _hook_payload(fixture["tag"], "before"))
        require(prior.get("duplicate") is True, "The webhook forgot the baseline replay record.")
        current = _hook_payload(fixture["tag"], "after")
        _hook_post(api, url, key, current, valid=False)
        require(_hook_post(api, url, key, current) == {"ok": True}, "The original webhook did not accept a new signed event.")
        _read_hook(api.mcp(state["mailbox_key"]), current["data"]["label"])
        hooks = _call(api.owner_mcp, "webhook_list").get("webhooks", [])
        require(any(row.get("id") == state["hook_id"] and row.get("events") == 2 for row in hooks),
                "The webhook did not preserve the original accepted event count.")

    run("MCP retries the baseline event with its original ID and body", retry)
    run("Original MCP subscription delivers a new signed event", fresh_event)
    run("Old companion reconnects, handles a Drop job and receives a heartbeat",
        lambda: _exercise_companion(api, old_python, work, state["companion"], state["version"], heartbeat=True))
    run("Original Claude routine fires with its stored token", claude)
    run("Original Grok routine fires with its stored URL and key", grok)
    run("Original signed webhook accepts new events and detects a replay", webhook)
