from __future__ import annotations

import base64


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
