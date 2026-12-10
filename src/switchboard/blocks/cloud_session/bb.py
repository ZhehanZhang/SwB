from base64 import urlsafe_b64encode
from dataclasses import dataclass
from hashlib import sha256
from time import time
from urllib.parse import quote
from uuid import uuid4

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import ec


@dataclass(frozen=True)
class Access:
    private: int
    token: str
    expires: int

    def proof(self, method: str, url: str, *, include_hash: bool = False) -> str:
        key = ec.derive_private_key(self.private, ec.SECP256R1())
        payload = {"htm": method, "htu": str(httpx.URL(url)), "iat": int(time()), "jti": uuid4().hex}
        if include_hash:
            payload["ath"] = urlsafe_b64encode(sha256(self.token.encode()).digest()).rstrip(b"=").decode()
        jwk = jwt.algorithms.ECAlgorithm.to_jwk(key.public_key(), as_dict=True)
        return jwt.encode(payload, key, algorithm="ES256", headers={"typ": "dpop+jwt", "jwk": jwk})

    def headers(self, method: str, url: str) -> dict[str, str]:
        return {"Authorization": f"DPoP {self.token}", "DPoP": self.proof(method, url, include_hash=True)}


def _access(private: int, response: httpx.Response) -> Access:
    response.raise_for_status()
    body = response.json()
    return Access(private, body["accessToken"], body["accessTokenExpiresAt"])


async def pair(http: httpx.AsyncClient, server: str, code: str, *, label: str) -> Access:
    url = f"{server}/api/v1/access/pairings/redeem"
    key = ec.generate_private_key(ec.SECP256R1())
    access = Access(key.private_numbers().private_value, "", 0)
    response = await http.post(url, headers={"DPoP": access.proof("POST", url)},
                               json={"kind": "device", "code": code, "label": label})
    paired = _access(access.private, response)
    if response.json()["kind"] != "device":
        raise ValueError("bb returned a different pairing type")
    return paired


async def renew(http: httpx.AsyncClient, server: str, access: Access) -> Access:
    url = f"{server}/api/v1/access/token"
    response = await http.post(url, headers={"Authorization": f"DPoP {access.token}", "DPoP": access.proof("POST", url)})
    return _access(access.private, response)


async def read_thread(http: httpx.AsyncClient, server: str, access: Access, session: str) -> dict:
    url = f"{server}/api/v1/threads/{quote(session, safe='')}"
    response = await http.get(url, headers=access.headers("GET", url))
    response.raise_for_status()
    return response.json()


async def deliver(http: httpx.AsyncClient, *, server: str, access: Access, session: str, project: str | None,
                  provider: str | None, text: str, idempotency_key: str) -> str:
    url = f"{server}/api/v1/threads"
    prompt = [{"type": "text", "text": text, "mentions": []}]
    if session:
        thread = await read_thread(http, server, access, session)
        if thread["id"] != session or (project and thread["projectId"] != project):
            raise ValueError("bb returned a different thread")
        url += f"/{quote(session, safe='')}/send"
        body = {"input": prompt, "mode": "queue-if-active"}
    else:
        body = {"input": prompt, "projectId": project, "origin": "sdk", "environment": {"type": "project-default"}}
        if provider:
            body["providerId"] = provider
    response = await http.post(url, headers={**access.headers("POST", url), "Idempotency-Key": idempotency_key}, json=body)
    response.raise_for_status()
    result = response.json()
    if session:
        if result.get("ok") is not True:
            raise ValueError("bb did not confirm thread delivery")
        return session
    return result["id"]
