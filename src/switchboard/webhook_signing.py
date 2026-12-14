from __future__ import annotations

import base64
import hmac
import json

SIGNATURE_HEADERS = frozenset({"webhook-id", "webhook-timestamp", "webhook-signature"})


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
                   envelope: bool = False) -> tuple[bytes, dict[str, str]]:
    if envelope:
        body = json.dumps({
            "webhook_id": event_id,
            "webhook_timestamp": timestamp,
            "webhook_signature": standard_signature(keys, event_id, timestamp, body),
            "payload": body.decode(),
        }, separators=(",", ":")).encode()
    return body, {
        "webhook-id": event_id,
        "webhook-timestamp": str(timestamp),
        "webhook-signature": standard_signature(keys, event_id, timestamp, body),
    }
