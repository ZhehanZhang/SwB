import json

import httpx
import pytest

from switchboard.blocks.cloud_session.factory import FactoryTurn, read_reply, start_turn

HOST = "https://api.factory.ai/api/v0"
HEADERS = {"Authorization": "Bearer fixture-factory-key", "Idempotency-Key": "fixture-conversation"}
TURN = FactoryTurn("session-1", "computer-1", "input-1")
ACCEPTED = {"sessionId": TURN.session_id, "computerId": TURN.computer_id, "messageId": TURN.message_id}


class Factory:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.requests = []

    def http(self):
        return httpx.AsyncClient(transport=httpx.MockTransport(self.request), follow_redirects=True)

    def request(self, request):
        assert request.url.host == "api.factory.ai"
        assert request.headers["authorization"] == HEADERS["Authorization"]
        assert request.headers["idempotency-key"] == HEADERS["Idempotency-Key"]
        self.requests.append(request)
        return next(self.responses)


def assert_post(request, path, expected):
    assert request.method == "POST"
    assert str(request.url) == f"{HOST}{path}"
    assert json.loads(request.content) == expected


@pytest.mark.parametrize(("kind", "target_id", "field"), [
    ("environment", "env-1", "environmentId"),
    ("session", TURN.session_id, "sessionId"),
])
async def test_factory_executes_on_a_fresh_environment_or_an_existing_session(kind, target_id, field):
    factory = Factory(httpx.Response(202, json=ACCEPTED))
    async with factory.http() as http:
        turn = await start_turn(http, headers=HEADERS, text="Wake text", target_kind=kind, target_id=target_id)
    assert turn == TURN
    request, = factory.requests
    assert_post(request, "/droid/execute", {"prompt": "Wake text", "target": {"kind": kind, field: target_id}})


async def test_factory_creates_a_session_on_the_computer_then_posts_the_wake():
    factory = Factory(
        httpx.Response(201, json={"sessionId": TURN.session_id}),
        httpx.Response(200, json={"messageId": TURN.message_id, "status": "pending"}),
    )
    async with factory.http() as http:
        turn = await start_turn(http, headers=HEADERS, text="Wake text", target_kind="computer", target_id=TURN.computer_id)
    assert turn == TURN
    create, wake = factory.requests
    assert_post(create, "/sessions", {"computerId": TURN.computer_id})
    assert_post(wake, f"/sessions/{TURN.session_id}/messages", {"text": "Wake text"})


@pytest.mark.parametrize("status", [307, 401, 403, 429, 503])
async def test_factory_surfaces_upstream_status_and_avoids_write_retries_or_redirects(status):
    factory = Factory(httpx.Response(status, headers={"Location": "https://other.example"}))
    async with factory.http() as http:
        with pytest.raises(httpx.HTTPStatusError) as error:
            await start_turn(http, headers=HEADERS, text="Wake text", target_kind="computer", target_id=TURN.computer_id)
    assert error.value.response.status_code == status
    assert len(factory.requests) == 1


async def test_factory_surfaces_second_write_failure_without_recreating_the_session():
    factory = Factory(httpx.Response(201, json={"sessionId": TURN.session_id}), httpx.Response(409))
    async with factory.http() as http:
        with pytest.raises(httpx.HTTPStatusError) as error:
            await start_turn(http, headers=HEADERS, text="Wake text", target_kind="computer", target_id=TURN.computer_id)
    assert error.value.response.status_code == 409
    assert len(factory.requests) == 2


@pytest.mark.parametrize("response", [
    httpx.Response(202, json={"sessionId": TURN.session_id, "computerId": TURN.computer_id}),
    httpx.Response(202, content=b"invalid JSON"),
])
async def test_factory_requires_the_accepted_message_id(response):
    factory = Factory(response)
    async with factory.http() as http:
        with pytest.raises(httpx.DecodingError, match="Factory returned an invalid response"):
            await start_turn(http, headers=HEADERS, text="Wake text", target_kind="session", target_id=TURN.session_id)
    assert len(factory.requests) == 1


def message(role, message_id, when, text=None, **fields):
    content = [] if text is None else [{"type": "text", "text": text}]
    return {"id": message_id, "role": role, "createdAt": when, "updatedAt": when, "content": content, **fields}


def history(*messages, cursor=None):
    return httpx.Response(200, json={
        "messages": list(messages), "pagination": {"hasMore": cursor is not None, "nextCursor": cursor},
    })


def state(status="idle"):
    return httpx.Response(200, json={"sessionId": TURN.session_id, "status": status})


@pytest.mark.parametrize("response", [httpx.Response(404), state("pending"), state("running")])
async def test_factory_waits_for_a_readable_idle_session(response):
    factory = Factory(response)
    async with factory.http() as http:
        assert await read_reply(http, headers=HEADERS, turn=TURN) is None
    request, = factory.requests
    assert request.method == "GET" and str(request.url) == f"{HOST}/sessions/{TURN.session_id}"


@pytest.mark.parametrize("other", [
    message("assistant", "old-reply", 1, "Earlier answer"),
    message("assistant", "hidden", 3, "Hidden answer", hiddenFromUserViews=True),
    message("assistant", "tool-call", 3, content=[{"type": "tool_use", "id": "tool-1"}]),
])
async def test_factory_does_not_use_idle_or_an_unrelated_message_as_completion(other):
    factory = Factory(state(), history(message("user", TURN.message_id, 2), other))
    async with factory.http() as http:
        assert await read_reply(http, headers=HEADERS, turn=TURN) is None


async def test_factory_correlates_and_extracts_the_latest_visible_answer_across_pages():
    factory = Factory(
        state(),
        history(message("assistant", "answer-2", 2, seq=4, content=[
            {"type": "thinking", "thinking": "provider-only text"},
            {"type": "text", "text": "Done."},
            {"type": "tool_use", "id": "tool-1"},
            {"type": "text", "text": "The check passed."},
        ]), cursor="older"),
        history(message("assistant", "answer-1", 2, "Working on it", seq=3),
                message("user", TURN.message_id, 2, seq=2),
                message("assistant", "old-answer", 2, "Previous turn", seq=1)),
    )
    async with factory.http() as http:
        assert await read_reply(http, headers=HEADERS, turn=TURN) == "Done.\n\nThe check passed."
    _, first, second = factory.requests
    assert first.method == second.method == "GET"
    assert str(first.url) == f"{HOST}/sessions/{TURN.session_id}/messages?limit=100"
    assert str(second.url) == f"{HOST}/sessions/{TURN.session_id}/messages?limit=100&cursor=older"


async def test_factory_does_not_return_a_later_turns_answer():
    factory = Factory(
        state(),
        history(message("user", TURN.message_id, 1),
                message("user", "input-2", 2),
                message("assistant", "answer-2", 3, "Another conversation")),
    )
    async with factory.http() as http:
        assert await read_reply(http, headers=HEADERS, turn=TURN) is None


async def test_factory_requires_the_accepted_user_message_in_history():
    factory = Factory(state(), history(message("assistant", "answer-1", 2, "Earlier answer")))
    async with factory.http() as http:
        assert await read_reply(http, headers=HEADERS, turn=TURN) is None


async def test_factory_rejects_a_repeated_history_cursor():
    factory = Factory(state(), history(cursor="same"), history(cursor="same"))
    async with factory.http() as http:
        with pytest.raises(httpx.DecodingError, match="Factory returned an invalid response"):
            await read_reply(http, headers=HEADERS, turn=TURN)
    assert len(factory.requests) == 3
