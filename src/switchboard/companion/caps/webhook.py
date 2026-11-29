from __future__ import annotations

import asyncio
import base64
import hmac
import json
import logging
import os
import time
from typing import Any

from aiohttp import ClientError, ClientSession, TCPConnector
from aiohttp.abc import AbstractResolver

from ...webhook_signing import signing_key
from .. import WEBHOOK_ROUTES_EVENT, webhook_agent
from ..harness import REPLY_MAX
from ._webhook_manifest import Webhook, resolve, webhooks
from .base import ActionSpec, Capability, CapabilityError, CompanionContext, JobContext

log = logging.getLogger(__name__)
TIMEOUT_S = 10
RETRY_BACKOFF_S = (0.5, 1.0)
_FAILED = "Check the local webhook and its secret."
_PROPERTIES = {field: {"type": "string"} for field in ("agent", "conversation", "handle", "message_id", "subject", "text")}
_PROPERTIES["from"] = {"type": "object"}


class _PinnedResolver(AbstractResolver):
    def __init__(self, addresses: list[dict[str, Any]]) -> None:
        self.addresses = addresses

    async def resolve(self, host: str, port: int = 0, family: int = 0) -> list[dict[str, Any]]:
        return [address for address in self.addresses if address["hostname"] == host and address["port"] == port
                and (not family or address["family"] == family)]

    async def close(self) -> None:
        pass


def _headers(webhook: Webhook, message_id: str, body: bytes) -> dict[str, str]:
    secret = os.environ.get(webhook.secret_env, "")
    if not 0 < len(secret) <= 4096:
        raise CapabilityError(_FAILED)
    if webhook.auth == "bearer":
        if any(not "!" <= char <= "~" for char in secret):
            raise CapabilityError(_FAILED)
        return {"Authorization": f"Bearer {secret}"}
    key = signing_key(secret)
    timestamp = str(int(time.time()))
    signed = f"{message_id}.{timestamp}.".encode("ascii") + body
    signature = base64.b64encode(hmac.digest(key, signed, "sha256")).decode("ascii")
    return {"webhook-id": message_id, "webhook-timestamp": timestamp, "webhook-signature": f"v1,{signature}"}


class WebhookCapability(Capability):
    id = "webhook"
    version = "1"
    title = "Local webhook"
    actions = {"wake": ActionSpec("Send a message to a local webhook.", {
        "type": "object", "properties": _PROPERTIES, "required": list(_PROPERTIES), "additionalProperties": False,
    })}

    def __init__(self) -> None:
        self._webhooks: dict[str, Webhook] | None = None

    def available(self) -> str | None:
        if self._webhooks is None:
            self._webhooks, errors = webhooks()
            for file, reason in errors.items():
                log.warning("Webhook manifest %s. %s", file, reason)
        return None

    async def run(self, ctx: CompanionContext) -> None:
        for attempt, delay in enumerate((*RETRY_BACKOFF_S, None)):
            routes = []
            for route in (self._webhooks or {}).values():
                if key := os.environ.get(route.key_env, "").strip():
                    routes.append({"agent": route.name, "key": key})
                elif attempt == 0:
                    log.warning("Set %s to the paired agent key.", route.key_env)
            try:
                result = await ctx.emit(WEBHOOK_ROUTES_EVENT, {"routes": routes})
                if isinstance(refused := result.get("refused"), list):
                    for agent in refused:
                        if webhook_agent(agent):
                            log.warning("Use the active paired key for %s.", agent)
                return
            except CapabilityError:
                if delay is None:
                    log.warning("Check the paired agent keys for the local webhook routes.")
                    return
                await asyncio.sleep(delay)

    async def invoke(self, action: str, args: dict[str, Any], ctx: JobContext) -> dict[str, Any]:
        if (action != "wake" or args.keys() != _PROPERTIES.keys() or not isinstance(args["from"], dict)
                or not all(isinstance(args[field], str) for field in _PROPERTIES if field != "from")):
            raise CapabilityError("Use a SwB message for a webhook wake.")
        if not (webhook := (self._webhooks or {}).get(args["agent"])):
            raise CapabilityError("Add a webhook manifest for this agent.")
        handle = args["handle"]
        data = {"type": "swb.message", **args,
                "reply": f"Call the SwB reply tool with conversation={json.dumps(handle)} and your answer."}
        try:
            body = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
            for delay in (*RETRY_BACKOFF_S, None):
                headers = {"Content-Type": "application/json", **_headers(webhook, args["message_id"], body)}
                try:
                    async with asyncio.timeout(TIMEOUT_S):
                        addresses = await asyncio.to_thread(resolve, webhook)
                        connector = TCPConnector(resolver=_PinnedResolver(addresses), use_dns_cache=False)
                        async with ClientSession(connector=connector, trust_env=False, auto_decompress=False,
                                                 read_bufsize=REPLY_MAX) as client:
                            async with client.post(webhook.url, data=body, headers=headers, allow_redirects=False) as response:
                                if 200 <= response.status < 300:
                                    return {}
                                if response.status != 429 and not 500 <= response.status < 600:
                                    break
                except (ClientError, OSError):
                    pass
                if delay is None:
                    break
                await asyncio.sleep(delay)
        except (ValueError, RecursionError):
            raise CapabilityError(_FAILED) from None
        raise CapabilityError(_FAILED)
