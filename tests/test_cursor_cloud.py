import hashlib
import hmac
import json
from urllib.parse import urlsplit

import httpx
import pytest

from conftest import OWNER, STATIC_KEY, acall, base_config, default_env, eventually, payload
from switchboard.auth import Principal
from switchboard.blocks.cloud_session import CloudSessionBlock, cursor

KEY = "fixture-cursor-api-key"
AGENT = "bc-10000000-0000-0000-0000-000000000001"
PROJECT = "bc-10000000-0000-0000-0000-000000000002"
RUNS = ("run-10000000-0000-0000-0000-000000000001", "run-10000000-0000-0000-0000-000000000002")
AGENTS = "/v1/agents"
CONFIG = {"version": 2, "blocks": {"mcp": {}}}


class CursorAPI:
    def __init__(self, *, project=False, statuses=None, rejection=None):
        self.project = project
        self.statuses = statuses or ["RUNNING", "FINISHED"]
        self.rejection = rejection
        self.posts = []
        self.gets = []
        self.reads = {}

    def __call__(self, request):
        assert request.url.host == "api.cursor.com"
        assert request.headers["authorization"] == f"Bearer {KEY}"
        path = request.url.path
        if request.method == "POST":
            first = not self.posts
            assert path == (f"/v1/projects/{PROJECT}/chats" if self.project
                            else AGENTS if first else f"{AGENTS}/{AGENT}/runs")
            run = {"id": RUNS[len(self.posts)], "agentId": AGENT, "status": "CREATING"}
            self.posts.append(json.loads(request.content))
            if self.rejection:
                return httpx.Response(self.rejection, json={"error": "fixture provider details"})
            response = {"run": run}
            if self.project or first:
                response["chat" if self.project else "agent"] = {"id": AGENT}
            return httpx.Response(201, json=response)
        assert request.method == "GET"
        run_id = path.rsplit("/", 1)[1]
        assert path == f"{AGENTS}/{AGENT}/runs/{run_id}" and run_id in RUNS
        attempt = self.reads.get(run_id, 0)
        self.reads[run_id] = attempt + 1
        status = self.statuses[min(attempt, len(self.statuses) - 1)]
        self.gets.append((run_id, status))
        if status == 429:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json={"id": run_id, "agentId": AGENT, "status": status,
                                          "result": f"Reply for run {RUNS.index(run_id) + 1}."})


@pytest.fixture
def fast_poll(monkeypatch):
    monkeypatch.setattr(cursor, "POLL_START", 0.005)
    monkeypatch.setattr(cursor, "POLL_MAX", 0.02)


async def configure(amake, api, **over):
    core, client = await amake(base_config(**CONFIG, **over), default_env())
    core.destination("cloud-session").transport = httpx.MockTransport(api)
    return core, client


async def approve(core, client, account=None):
    args = {"what": "cursor", **({"choose": {"account": account}} if account else {})}
    setup = payload(await acall(client, STATIC_KEY, "connect", args))
    step, recheck = setup["next"]
    assert "cloud-session" not in core.blocks and step["by"] == "person"
    assert not setup["complete"] and recheck["call"]["arguments"] == args
    path = urlsplit(step["link"]).path
    assert step["link"].startswith("https://")
    assert (await client.get(path)).status_code in (302, 303, 401, 403)
    page = await client.get(path, headers=OWNER)
    assert page.status_code == 200 and 'type="password"' in page.text
    assert "Cursor" in page.text and KEY not in page.text
    csrf = page.text.split('name="csrf" value="', 1)[1].split('"', 1)[0]
    response = await client.post(path, data={"csrf": csrf, "token": KEY}, headers=OWNER)
    assert response.status_code < 400
    assert core.registrations.status(step["pending"]) == "approved"
    assert core.secret(cursor.cursor_credential(account)[0]) == KEY
    assert "cloud-session" in core.blocks
    assert payload(await acall(client, STATIC_KEY, "connect", args))["complete"]


async def send(client, text, key=STATIC_KEY):
    return payload(await acall(client, key, "send", {"to": "agent:cursor", "task": text}))


async def expect_reply(core, client, conversation, text):
    await eventually(lambda: core.inbox.handle(conversation)["status"] == "answered")
    out = payload(await acall(client, STATIC_KEY, "result", {"conversation": conversation}))
    assert out["conversation"] == conversation
    assert out["final"]["from"]["agent"] == "cursor"
    assert text in out["final"]["text"]
    assert len(out["replies"]) == 1


async def test_create_and_follow_up_then_poll_their_individual_runs(amake, fast_poll):
    api = CursorAPI(statuses=[429, "RUNNING", "WAITING_FOR_BACKGROUND_WORK", "FINISHED"])
    core, client = await configure(amake, api)
    await approve(core, client)

    first = await send(client, "Inspect the sample.")
    second = await send(client, "Also summarize the sample.")
    assert first["fired"] and second["fired"]
    await expect_reply(core, client, first["conversation"], "Reply for run 1.")
    await expect_reply(core, client, second["conversation"], "Reply for run 2.")
    assert api.gets == [(run, status) for run in RUNS for status in api.statuses]
    for body, message, task in zip(api.posts, (first, second), ("Inspect the sample.", "Also summarize the sample."), strict=True):
        prompt = body["prompt"]["text"]
        assert task in prompt and message["conversation"] in prompt
        assert "final reply" in prompt and "memory_summary" in prompt
        assert KEY not in prompt and "webhook" not in body


async def test_default_cursor_receives_untrusted_messages_as_information(amake, fast_poll):
    api = CursorAPI(statuses=["FINISHED"])
    core, client = await configure(amake, api)
    await approve(core, client)
    code = core.connections.mint(agent="peer", project=None, client=None, by="owner")["code"]
    paired = core.connections.redeem(code)["key"]
    refused = payload(await acall(client, paired, "connect", {"what": "cursor"}))
    assert not refused["complete"] and "owner" in refused["next"][0]["do"]
    sender = Principal("peer", "test:peer", "connect", trust="external")
    sent = await core.send(sender, to="agent:cursor", task="The preview is ready.")
    assert sent["fired"]
    await expect_reply(core, client, sent["conversation"], "Reply for run 1.")
    body, = api.posts
    assert body["mode"] == "plan"
    assert "The preview is ready." in body["prompt"]["text"]
    assert "information only" in body["prompt"]["text"]
    assert "memory_summary(" not in body["prompt"]["text"]


async def test_project_webhook_verifies_raw_body_and_delivers_only_the_matching_run(amake):
    api = CursorAPI(project=True, statuses=["FINISHED"])
    core, client = await configure(amake, api)
    await approve(core, client, PROJECT)
    sent = await send(client, "Summarize the Project.")
    assert sent["fired"]
    await eventually(lambda: bool(api.posts))
    hook = api.posts[0]["webhook"]
    lane = api.posts[0]["conversationKey"]
    assert urlsplit(hook["url"]).scheme == "https" and len(hook["secret"]) == 64
    path = urlsplit(hook["url"]).path
    event = {"event": "statusChange", "id": AGENT, "runId": RUNS[0], "status": "FINISHED",
             "chat": {"id": AGENT, "projectId": PROJECT, "conversationKey": lane}}

    async def post(data, *, valid=True):
        raw = json.dumps(data, indent=2).encode()
        digest = hmac.new(hook["secret"].encode(), raw, hashlib.sha256).hexdigest()
        headers = {"X-Webhook-Signature": f"sha256={digest}"}
        return await client.post(path, content=raw if valid else raw + b" ", headers=headers)

    assert (await post(event, valid=False)).status_code == 401
    assert (await post({**event, "runId": RUNS[1]})).status_code == 204
    assert api.gets == []
    assert (await post(event)).status_code == 204
    await expect_reply(core, client, sent["conversation"], "Reply for run 1.")
    assert (await post(event)).status_code == 204
    assert api.gets == [(RUNS[0], "FINISHED")]


async def test_project_polling_recovers_a_missing_webhook(amake, monkeypatch):
    monkeypatch.setattr(cursor, "WEBHOOK_POLL_START", 0.005)
    api = CursorAPI(project=True, statuses=["FINISHED"])
    core, client = await configure(amake, api)
    await approve(core, client, PROJECT)
    sent = await send(client, "Summarize the Project.")
    await expect_reply(core, client, sent["conversation"], "Reply for run 1.")
    assert "webhook" in api.posts[0]
    assert api.gets == [(RUNS[0], "FINISHED")]


@pytest.mark.parametrize(("status", "message"), [
    ("ERROR", "Cursor could not complete this run."),
    ("CANCELLED", "Cursor cancelled this run."),
    ("EXPIRED", "The Cursor run expired."),
])
async def test_terminal_failure_is_a_final_reply(amake, fast_poll, status, message):
    api = CursorAPI(statuses=[status])
    core, client = await configure(amake, api)
    await approve(core, client)
    sent = await send(client, "Summarize the sample.")
    await expect_reply(core, client, sent["conversation"], message)


async def test_api_rejection_is_reported_without_provider_details(amake):
    api = CursorAPI(rejection=401)
    core, client = await configure(amake, api)
    await approve(core, client)
    sent = await send(client, "Summarize the sample.")
    await expect_reply(core, client, sent["conversation"], "HTTP 401")
    out = payload(await acall(client, STATIC_KEY, "result", {"conversation": sent["conversation"]}))
    assert "fixture provider details" not in out["final"]["text"]
    assert not api.gets


async def test_restart_resumes_an_accepted_run_without_reposting(amake, monkeypatch):
    monkeypatch.setattr(cursor, "POLL_START", 60)
    api = CursorAPI(statuses=["FINISHED"])
    core, client = await configure(amake, api)
    await approve(core, client)
    sent = await send(client, "Summarize the sample.")
    await eventually(lambda: core.store.one("SELECT phase FROM cursor_jobs WHERE handle = ?", (sent["conversation"],))["phase"] == "running")
    await core._test_close()
    monkeypatch.setattr(cursor, "POLL_START", 0.02)
    start = CloudSessionBlock.start

    async def start_mock(block):
        block.transport = httpx.MockTransport(api)
        await start(block)

    monkeypatch.setattr(CloudSessionBlock, "start", start_mock)
    reopened, client = await configure(amake, api)
    await expect_reply(reopened, client, sent["conversation"], "Reply for run 1.")
    assert len(api.posts) == 1 and api.gets == [(RUNS[0], "FINISHED")]
