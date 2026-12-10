from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

API = "https://api.factory.ai/api/v0"


@dataclass(frozen=True)
class FactoryTurn:
    session_id: str
    computer_id: str
    message_id: str


def _invalid(response: httpx.Response) -> httpx.DecodingError:
    return httpx.DecodingError("Factory returned an invalid response.", request=response.request)


def _payload(response: httpx.Response) -> dict[str, Any]:
    response.raise_for_status()
    try:
        data = response.json()
    except ValueError:
        raise _invalid(response) from None
    if not isinstance(data, dict):
        raise _invalid(response)
    return data


def _id(data: dict[str, Any], key: str, response: httpx.Response) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or value in (".", ".."):
        raise _invalid(response)
    return value


def _session_url(session_id: str) -> str:
    return f"{API}/sessions/{quote(session_id, safe='')}"


async def start_turn(
    http: httpx.AsyncClient, *, headers: Mapping[str, str], text: str, target_kind: str, target_id: str
) -> FactoryTurn:
    if target_kind == "computer":
        response = await http.post(f"{API}/sessions", headers=headers, json={"computerId": target_id}, follow_redirects=False)
        session_id = _id(_payload(response), "sessionId", response)
        response = await http.post(
            f"{_session_url(session_id)}/messages", headers=headers, json={"text": text}, follow_redirects=False
        )
        return FactoryTurn(session_id, target_id, _id(_payload(response), "messageId", response))

    fields = {"environment": "environmentId", "session": "sessionId"}
    if target_kind not in fields:
        raise ValueError("Choose a Factory environment, computer, or session.")
    response = await http.post(
        f"{API}/droid/execute",
        headers=headers,
        json={"prompt": text, "target": {"kind": target_kind, fields[target_kind]: target_id}},
        follow_redirects=False,
    )
    data = _payload(response)
    return FactoryTurn(_id(data, "sessionId", response), _id(data, "computerId", response), _id(data, "messageId", response))


def _seq(message: dict[str, Any]) -> int | None:
    value = message.get("seq")
    return value if type(value) is int else None


def _after(message: dict[str, Any], earlier: dict[str, Any]) -> bool:
    if message["createdAt"] != earlier["createdAt"]:
        return message["createdAt"] > earlier["createdAt"]
    seq, previous = _seq(message), _seq(earlier)
    return seq is not None and previous is not None and seq > previous


def _text(message: dict[str, Any]) -> str:
    content = message.get("content")
    if not isinstance(content, list):
        return ""
    return "\n\n".join(
        part["text"].strip()
        for part in content
        if isinstance(part, dict) and part.get("type") == "text"
        and isinstance(part.get("text"), str) and part["text"].strip()
    )


async def read_reply(http: httpx.AsyncClient, *, headers: Mapping[str, str], turn: FactoryTurn) -> str | None:
    session_url = _session_url(turn.session_id)
    status = await http.get(session_url, headers=headers, follow_redirects=False)
    if status.status_code == 404:
        return None
    state = _payload(status).get("status")
    if state in ("pending", "running"):
        return None
    if state != "idle":
        raise _invalid(status)

    params: dict[str, str | int] = {"limit": 100}
    cursors: set[str] = set()
    messages: dict[str, dict[str, Any]] = {}
    while True:
        response = await http.get(f"{session_url}/messages", headers=headers, params=params, follow_redirects=False)
        if response.status_code == 404:
            return None
        data = _payload(response)
        page, pagination = data.get("messages"), data.get("pagination")
        if not isinstance(page, list) or not isinstance(pagination, dict) or type(pagination.get("hasMore")) is not bool:
            raise _invalid(response)
        for message in page:
            if not isinstance(message, dict) or type(message.get("createdAt")) not in (int, float):
                raise _invalid(response)
            messages.setdefault(_id(message, "id", response), message)
        if not pagination["hasMore"]:
            break
        cursor = pagination.get("nextCursor")
        if not isinstance(cursor, str) or not cursor or cursor in cursors:
            raise _invalid(response)
        cursors.add(cursor)
        params["cursor"] = cursor

    prompt = messages.get(turn.message_id)
    if prompt is None or prompt.get("role") != "user":
        return None
    following = [message for message in messages.values() if _after(message, prompt)]
    later_prompts = [message for message in following if message.get("role") == "user"]
    replies = [
        (message["createdAt"], _seq(message) or 0, text)
        for message in following
        if message.get("role") == "assistant" and not message.get("hiddenFromUserViews")
        and all(_after(later, message) for later in later_prompts)
        and (text := _text(message))
    ]
    return max(replies, key=lambda reply: reply[:2])[2] if replies else None
