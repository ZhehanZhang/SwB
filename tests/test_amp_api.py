import json
from unittest.mock import AsyncMock

import httpx
import pytest

from switchboard.blocks.amp import api
from switchboard.blocks.amp.api import AmpAPI, AmpError

BASE = "https://ampcode.com/api/v2/threads"
THREAD_ID = "T-f5bbfd6f-e042-4d29-a9bb-bcdeb8bf9cfb"
THREAD_URL = f"{BASE}/{THREAD_ID}"
THREAD = {"id": THREAD_ID, "url": f"https://ampcode.com/threads/{THREAD_ID}"}
TOKEN = "fake-amp-pat-for-tests"


def message(message_id, role, *content, **fields):
    return {"messageID": message_id, "messageVersion": 1, "createdAt": "2026-12-02T00:00:00.000Z",
            "role": role, "content": list(content), **fields}


def text(value):
    return {"type": "text", "text": value}


def metadata(state, updated_at="2026-12-02T00:00:00.000Z"):
    return {"id": THREAD_ID, "creatorUserID": "user-1",
            "agentState": {"state": state, "updatedAt": updated_at}}


@pytest.fixture(autouse=True)
def fast_polling(monkeypatch):
    monkeypatch.setattr(api, "POLL_INTERVAL", 0)


@pytest.mark.parametrize("project", [None, "my-workspace/my-project"])
async def test_create_saves_thread_before_polling_and_returns_reply(project):
    state = {"preserved": "yes"}
    save = AsyncMock()
    requests = []
    statuses = iter([{"id": THREAD_ID, "creatorUserID": "user-1"}, metadata("working"), metadata("idle")])

    def provider(request):
        requests.append((request.method, str(request.url)))
        assert request.headers["authorization"] == f"Bearer {TOKEN}"
        assert request.headers["accept"] == "application/json"
        if request.method == "POST":
            body = {"message": "Review this change."}
            if project is not None:
                body["project"] = project
            assert request.url == BASE
            assert json.loads(request.content) == body
            save.assert_not_awaited()
            return httpx.Response(201, json={"thread": {**THREAD, "agentMode": "medium"}})
        save.assert_awaited_once_with({"preserved": "yes", "thread_id": THREAD_ID})
        if request.url.path.endswith("/metadata"):
            return httpx.Response(200, json=next(statuses))
        return httpx.Response(200, json={"messages": [
            message("prompt-1", "user", text("Review this change.")),
            message("answer-1", "assistant", text("The change looks good."), stopReason="end_turn"),
        ]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
        client = AmpAPI(http, TOKEN, project=project)
        assert await client.turn("Review this change.", state, save) == "The change looks good."
    assert state == {"preserved": "yes", "thread_id": THREAD_ID}
    assert requests == [
        ("POST", BASE),
        ("GET", f"{THREAD_URL}/metadata"),
        ("GET", f"{THREAD_URL}/metadata"),
        ("GET", f"{THREAD_URL}/metadata"),
        ("GET", f"{THREAD_URL}/messages?limit=100"),
    ]


async def test_continue_correlates_reply_across_pages_without_replaying_old_reply():
    old_messages = [message("old-prompt", "user", text("Prior task.")),
                    message("old-reply", "assistant", text("Prior answer."))]
    new_prompt = message("new-prompt", "user", text("Add tests."), createdAt="2026-12-02T00:00:01.000Z")
    requests = []
    replies = iter([
        metadata("idle"), {"messages": old_messages},
        metadata("idle"), {"messages": old_messages + [new_prompt, message("partial", "assistant", text("Partial"))]},
        metadata("working"), metadata("idle", "2026-12-02T00:00:03.000Z"),
        {"nextCursor": "page-2", "messages": old_messages + [new_prompt]},
        {"messages": [
            message("progress", "assistant", text("I will run the tests."), {"type": "tool_use", "name": "shell"},
                    stopReason="tool_use"),
            message("result", "user", {"type": "tool_result", "content": "Synthetic shell output"}),
            message("answer", "assistant", {"type": "thinking", "thinking": "Private reasoning"},
                    text("Added tests."), text("All pass."), stopReason="end_turn"),
            message("other-prompt", "user", text("New task."), authorUserID="user-1"),
            message("other-answer", "assistant", text("A different response.")),
        ]},
    ])

    def provider(request):
        requests.append((request.method, str(request.url)))
        assert request.headers["authorization"] == f"Bearer {TOKEN}"
        if request.method == "POST":
            assert request.url == f"{THREAD_URL}/messages"
            assert json.loads(request.content) == {"message": "Add tests."}
            return httpx.Response(202, json={"thread": THREAD, "messageID": "new-prompt"})
        return httpx.Response(200, json=next(replies))

    state = {"thread_id": THREAD_ID}
    save = AsyncMock()
    async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
        client = AmpAPI(http, TOKEN, project="project/only-for-creation")
        assert await client.turn("Add tests.", state, save) == "Added tests.\nAll pass."
    save.assert_not_awaited()
    assert requests == [
        ("POST", f"{THREAD_URL}/messages"),
        ("GET", f"{THREAD_URL}/metadata"),
        ("GET", f"{THREAD_URL}/messages?limit=100"),
        ("GET", f"{THREAD_URL}/metadata"),
        ("GET", f"{THREAD_URL}/messages?limit=100"),
        ("GET", f"{THREAD_URL}/metadata"),
        ("GET", f"{THREAD_URL}/metadata"),
        ("GET", f"{THREAD_URL}/messages?limit=100"),
        ("GET", f"{THREAD_URL}/messages?limit=100&cursor=page-2"),
    ]


@pytest.mark.parametrize("status", [307, 401, 403, 429, 500])
async def test_http_errors_are_sanitized_and_do_not_retry_or_redirect(status):
    requests = []

    def provider(request):
        requests.append((request.method, str(request.url)))
        return httpx.Response(status, json={"error": f"Rejected {TOKEN}"},
                              headers={"Location": "https://example.invalid/redirect"})

    save = AsyncMock()
    async with httpx.AsyncClient(transport=httpx.MockTransport(provider), follow_redirects=True) as http:
        with pytest.raises(AmpError, match=f"HTTP {status}") as caught:
            await AmpAPI(http, TOKEN).turn("Test.", {}, save)
    assert caught.value.status_code == status
    assert TOKEN not in str(caught.value)
    save.assert_not_awaited()
    assert requests == [("POST", BASE)]


@pytest.mark.parametrize(("status", "error"), [
    ("error", "reported an error"),
    ("awaiting_approval", "waiting for approval"),
])
async def test_agent_error_keeps_created_thread(status, error):
    def provider(request):
        if request.method == "POST":
            return httpx.Response(201, json={"thread": {**THREAD, "agentMode": "medium"}})
        assert request.url == f"{THREAD_URL}/metadata"
        return httpx.Response(200, json=metadata(status))

    state = {}
    save = AsyncMock()
    async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
        with pytest.raises(AmpError, match=error):
            await AmpAPI(http, TOKEN).turn("Test.", state, save)
    save.assert_awaited_once_with({"thread_id": THREAD_ID})
    assert state == {"thread_id": THREAD_ID}


async def test_poll_timeout_keeps_created_thread(monkeypatch):
    monkeypatch.setattr(api, "POLL_TIMEOUT", 0.01)
    monkeypatch.setattr(api, "POLL_INTERVAL", 60)

    def provider(request):
        if request.method == "POST":
            return httpx.Response(201, json={"thread": {**THREAD, "agentMode": "medium"}})
        assert request.url == f"{THREAD_URL}/metadata"
        return httpx.Response(200, json=metadata("working"))

    state = {}
    save = AsyncMock()
    async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
        with pytest.raises(AmpError, match="Timed out waiting"):
            await AmpAPI(http, TOKEN).turn("Test.", state, save)
    save.assert_awaited_once_with({"thread_id": THREAD_ID})


async def test_malformed_message_receipt_fails_before_polling():
    def provider(request):
        assert request.method == "POST"
        return httpx.Response(202, json={"thread": THREAD})

    async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
        with pytest.raises(AmpError, match="invalid message receipt"):
            await AmpAPI(http, TOKEN).turn("Test.", {"thread_id": THREAD_ID}, AsyncMock())


async def test_request_timeout_does_not_retry_post_or_expose_raw_exception():
    requests = []

    def provider(request):
        requests.append((request.method, str(request.url)))
        raise httpx.ReadTimeout(TOKEN, request=request)

    save = AsyncMock()
    async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
        with pytest.raises(AmpError, match="request timed out") as caught:
            await AmpAPI(http, TOKEN).turn("Test.", {}, save)
    assert TOKEN not in str(caught.value)
    assert requests == [("POST", BASE)]
    save.assert_not_awaited()


async def test_repeated_message_cursor_fails_instead_of_polling_indefinitely():
    def provider(request):
        if request.method == "POST":
            return httpx.Response(202, json={"thread": THREAD, "messageID": "new-prompt"})
        if request.url.path.endswith("/metadata"):
            return httpx.Response(200, json=metadata("idle"))
        return httpx.Response(200, json={"messages": [], "nextCursor": "repeat"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
        with pytest.raises(AmpError, match="invalid message cursor"):
            await AmpAPI(http, TOKEN).turn("Test.", {"thread_id": THREAD_ID}, AsyncMock())
