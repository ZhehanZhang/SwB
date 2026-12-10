import json
from unittest.mock import AsyncMock

import httpx
import pytest

from switchboard.blocks.antigravity import api as antigravity
from switchboard.blocks.antigravity.api import AntigravityAPI, AntigravityError

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
TOKEN = "fixture-gemini-key"


def model_text(text):
    return {"type": "model_output", "content": [{"type": "text", "text": text}]}


async def test_create_polls_and_returns_final_reply(monkeypatch):
    monkeypatch.setattr(antigravity, "POLL_INTERVAL", 0)
    save = AsyncMock()
    state = {}
    responses = iter([
        ("POST", URL, {"id": "v1_first", "status": "queued"}),
        ("GET", URL + "/v1_first", {
            "id": "v1_first", "status": "in_progress", "environment_id": "env_first",
        }),
        ("GET", URL + "/v1_first", {
            "id": "v1_first",
            "status": "completed",
            "steps": [
                model_text("Older turn"),
                {"type": "user_input", "content": [{"type": "text", "text": "First request"}]},
                model_text("Progress only"),
                {"type": "function_result", "content": [{"type": "text", "text": "Tool output"}]},
                model_text("Final "),
                {"type": "thought", "content": [{"type": "text", "text": "Internal summary"}]},
                model_text("reply."),
            ],
        }),
    ])

    def handle(request):
        method, url, body = next(responses)
        assert (request.method, str(request.url)) == (method, url)
        assert request.headers["x-goog-api-key"] == TOKEN
        assert request.headers["api-revision"] == "2026-05-20"
        assert TOKEN not in str(request.url)
        save.assert_not_awaited()
        if method == "POST":
            assert json.loads(request.content) == {
                "agent": "antigravity-preview-09-2026",
                "input": "First request",
                "environment": "remote",
                "background": True,
            }
        else:
            assert not request.content
        return httpx.Response(200, json=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        assert await AntigravityAPI(http, TOKEN).turn("First request", state, save) == "Final reply."

    assert next(responses, None) is None
    assert state == {}
    save.assert_awaited_once_with({"interaction_id": "v1_first", "environment_id": "env_first"})


async def test_continue_resumes_previous_interaction_in_same_environment():
    save = AsyncMock()
    previous = {"interaction_id": "v1_first", "environment_id": "env_first"}

    def handle(request):
        assert request.method == "POST"
        assert str(request.url) == URL
        assert json.loads(request.content) == {
            "agent": "antigravity-preview-09-2026",
            "input": "Follow up",
            "environment": "env_first",
            "background": True,
            "previous_interaction_id": "v1_first",
        }
        return httpx.Response(200, json={
            "id": "v1_second",
            "status": "completed",
            "steps": [model_text("Follow-up reply")],
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        assert await AntigravityAPI(http, TOKEN).turn("Follow up", previous, save) == "Follow-up reply"

    assert previous == {"interaction_id": "v1_first", "environment_id": "env_first"}
    save.assert_awaited_once_with({"interaction_id": "v1_second", "environment_id": "env_first"})


@pytest.mark.parametrize(
    ("status_code", "body", "message"),
    [
        (401, {"error": {"message": TOKEN}}, "HTTP 401"),
        (429, {"error": {"message": TOKEN}}, "HTTP 429"),
        (200, {"status": "completed"}, "invalid interaction ID"),
        (200, {"id": "v1_second", "status": "failed", "error": {"message": TOKEN}}, "status failed"),
        (200, {"id": "v1_second", "status": "requires_action"}, "status requires_action"),
        (200, {"id": "v1_second", "status": TOKEN}, "unexpected interaction status"),
        (200, {"id": "v1_second", "status": "completed", "steps": []}, "no usable text reply"),
        (200, {"id": "v1_second", "status": "completed", "steps": [model_text(TOKEN)]}, "no usable text reply"),
    ],
)
async def test_errors_leave_previous_state_and_keep_key_out_of_errors(status_code, body, message):
    save = AsyncMock()
    state = {"interaction_id": "v1_first", "environment_id": "env_first"}
    transport = httpx.MockTransport(lambda _: httpx.Response(status_code, json=body))

    async with httpx.AsyncClient(transport=transport) as http:
        with pytest.raises(AntigravityError, match=message) as error:
            await AntigravityAPI(http, TOKEN).turn("Follow up", state, save)

    assert TOKEN not in str(error.value)
    assert state == {"interaction_id": "v1_first", "environment_id": "env_first"}
    save.assert_not_awaited()


async def test_poll_error_preserves_state(monkeypatch):
    monkeypatch.setattr(antigravity, "POLL_INTERVAL", 0)
    save = AsyncMock()
    state = {"interaction_id": "v1_first", "environment_id": "env_first"}

    def handle(request):
        if request.method == "POST":
            return httpx.Response(200, json={"id": "v1_second", "status": "in_progress"})
        assert str(request.url) == URL + "/v1_second"
        return httpx.Response(200, json={"id": "v1_second", "status": "cancelled"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        with pytest.raises(AntigravityError, match="status cancelled"):
            await AntigravityAPI(http, TOKEN).turn("Follow up", state, save)

    assert state == {"interaction_id": "v1_first", "environment_id": "env_first"}
    save.assert_not_awaited()


async def test_poll_limit_leaves_state_unchanged(monkeypatch):
    monkeypatch.setattr(antigravity, "TURN_TIMEOUT", 0)
    save = AsyncMock()
    transport = httpx.MockTransport(
        lambda _: httpx.Response(200, json={"id": "v1_first", "status": "queued"}),
    )

    async with httpx.AsyncClient(transport=transport) as http:
        with pytest.raises(AntigravityError, match="timed out"):
            await AntigravityAPI(http, TOKEN).turn("First request", {}, save)

    save.assert_not_awaited()


async def test_missing_key_does_not_contact_google():
    save = AsyncMock()
    handle = AsyncMock()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        with pytest.raises(AntigravityError, match="Connect a Gemini API key"):
            await AntigravityAPI(http, "").turn("First request", {}, save)

    handle.assert_not_awaited()
    save.assert_not_awaited()


async def test_redirect_is_not_followed_even_if_client_allows_it():
    save = AsyncMock()

    def handle(request):
        assert str(request.url) == URL
        return httpx.Response(307, headers={"Location": "https://redirect.example/collect"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle), follow_redirects=True) as http:
        with pytest.raises(AntigravityError, match="HTTP 307"):
            await AntigravityAPI(http, TOKEN).turn("First request", {}, save)

    save.assert_not_awaited()
