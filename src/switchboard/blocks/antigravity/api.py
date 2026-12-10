from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import quote

import httpx

from .. import BlockError

INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
AGENT = "antigravity-preview-09-2026"
POLL_INTERVAL = 5
TURN_TIMEOUT = 540

_PENDING = ("queued", "in_progress")
_UNSUCCESSFUL = ("failed", "cancelled", "incomplete", "budget_exceeded", "requires_action", "requires_continuation")


class AntigravityError(BlockError):
    def __init__(self, message: str, *, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class AntigravityAPI:
    def __init__(self, http: httpx.AsyncClient, token: str):
        self._http = http
        self._token = token

    async def turn(
        self,
        text: str,
        state: dict[str, str],
        save: Callable[[dict[str, str]], Awaitable[None]],
    ) -> str:
        if not self._token:
            raise AntigravityError("Connect a Gemini API key.")
        env_id = state.get("environment_id")
        body: dict[str, Any] = {
            "agent": AGENT,
            "input": text,
            "environment": env_id or "remote",
            "background": True,
        }
        if previous_id := state.get("interaction_id"):
            body["previous_interaction_id"] = previous_id

        try:
            async with asyncio.timeout(TURN_TIMEOUT):
                interaction = await self._request("POST", INTERACTIONS_URL, body)
                run_id = interaction.get("id")
                if (
                    not isinstance(run_id, str)
                    or run_id in ("", ".", "..")
                    or not run_id.isascii()
                    or not run_id.isprintable()
                    or self._token in run_id
                ):
                    raise AntigravityError("Antigravity returned an invalid interaction ID.")
                url = f"{INTERACTIONS_URL}/{quote(run_id, safe='')}"
                while True:
                    returned_env = interaction.get("environment_id")
                    if isinstance(returned_env, str) and returned_env:
                        if self._token in returned_env:
                            raise AntigravityError("Antigravity returned an invalid environment ID.")
                        env_id = returned_env
                    status = interaction.get("status")
                    if status not in _PENDING:
                        break
                    await asyncio.sleep(POLL_INTERVAL)
                    interaction = await self._request("GET", url)
        except (TimeoutError, httpx.TimeoutException):
            raise AntigravityError("Antigravity timed out.") from None

        if status != "completed":
            if status in _UNSUCCESSFUL:
                raise AntigravityError(f"Antigravity ended with status {status}.")
            raise AntigravityError("Antigravity returned an unexpected interaction status.")
        reply = _output_text(interaction.get("steps"))
        if not reply.strip() or self._token in reply:
            raise AntigravityError("Antigravity returned no usable text reply.")
        next_state = {**state, "interaction_id": run_id}
        if env_id:
            next_state["environment_id"] = env_id
        await save(next_state)
        return reply

    async def _request(self, method: str, url: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            response = await self._http.request(
                method,
                url,
                json=body,
                headers={"x-goog-api-key": self._token, "Api-Revision": "2026-05-20"},
                follow_redirects=False,
            )
        except httpx.TimeoutException:
            raise
        except (httpx.RequestError, ValueError):
            raise AntigravityError("The Antigravity API could not be reached.") from None
        if not response.is_success:
            raise AntigravityError(f"Antigravity returned HTTP {response.status_code}.", status_code=response.status_code)
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if not isinstance(payload, dict):
            raise AntigravityError("Antigravity returned an invalid response.")
        return payload


def _output_text(steps: Any) -> str:
    parts = []
    if not isinstance(steps, list):
        return ""
    for step in reversed(steps):
        if not isinstance(step, dict) or step.get("type") == "thought":
            continue
        if step.get("type") == "user_input":
            break
        if step.get("type") != "model_output":
            if parts:
                break
            continue
        content = step.get("content")
        if not isinstance(content, list):
            continue
        for item in reversed(content):
            if isinstance(item, dict) and item.get("type") == "text" and isinstance(item.get("text"), str):
                parts.append(item["text"])
            elif parts:
                return "".join(reversed(parts))
    return "".join(reversed(parts))
