from __future__ import annotations

import base64
import hmac
import json
from collections.abc import Callable

SIGNATURE_HEADERS = frozenset({"webhook-id", "webhook-timestamp", "webhook-signature", "webhook-key-id"})


def signing_key(secret: object) -> bytes:
    if isinstance(secret, str) and secret.startswith("whsec_") and len(secret) <= 94:
        try:
            key = base64.b64decode(secret[6:], validate=True)
        except ValueError:
            pass
        else:
            if 24 <= len(key) <= 64:
                return key
    raise ValueError("Invalid webhook signing secret")


def standard_signature(keys: tuple[bytes, ...], event_id: str, timestamp: int, body: bytes) -> str:
    message = f"{event_id}.{timestamp}.".encode() + body
    return " ".join("v1," + base64.b64encode(hmac.digest(key, message, "sha256")).decode() for key in keys)


def signed_webhook(keys: tuple[bytes, ...], event_id: str, timestamp: int, body: bytes, *,
                   envelope: bool = False,
                   signer: tuple[str, Callable[[str, int, bytes], str]] | None = None) -> tuple[bytes, dict[str, str]]:
    def sign(content: bytes) -> str:
        asymmetric = signer[1](event_id, timestamp, content) if signer is not None else ""
        shared = standard_signature(keys, event_id, timestamp, content) if keys else ""
        return " ".join(filter(None, (asymmetric, shared)))

    key_field = {"webhook_key_id": signer[0]} if signer is not None else {}
    if envelope:
        body = json.dumps({
            "webhook_id": event_id,
            "webhook_timestamp": timestamp,
            "webhook_signature": sign(body),
            **key_field,
            "payload": body.decode(),
        }, separators=(",", ":")).encode()
    return body, {
        "webhook-id": event_id,
        "webhook-timestamp": str(timestamp),
        "webhook-signature": sign(body),
        **({"webhook-key-id": signer[0]} if signer is not None else {}),
    }
