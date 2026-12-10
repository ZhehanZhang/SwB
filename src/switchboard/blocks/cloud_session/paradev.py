from urllib.parse import urlsplit

import httpx

API = "https://api.superset.sh"
GATE = ".sandbox.supersetusercontent.com"


async def _post(http: httpx.AsyncClient, url: str, body: dict, headers: dict) -> dict:
    response = await http.post(url, headers=headers, json={"json": body}, timeout=60)
    response.raise_for_status()
    return response.json()["result"]["data"]["json"]


async def deliver(http: httpx.AsyncClient, *, workspace: str, organization: str, agent: str | None, session: str,
                  text: str, key: str, headers: dict[str, str]) -> str:
    shared = {name: value for name, value in headers.items() if name != "Authorization"}
    auth = {"x-api-key": key} if key.startswith(("sk_live_", "sk_test_")) else {"Authorization": f"Bearer {key}"}
    ticket = await _post(http, f"{API}/api/trpc/cloudWorkspace.access", {"id": workspace, "wake": True},
                         {**shared, **auth, "x-superset-organization-id": organization})
    address = urlsplit(ticket["url"])
    host = address.hostname or ""
    if (address.scheme != "https" or address.username is not None or address.password is not None
            or address.port not in (None, 443) or address.query or address.fragment or not host.endswith(GATE)
            or not (label := host.removesuffix(GATE)) or "." in label):
        raise ValueError("Paradev returned an invalid workspace address")
    relay = f"{ticket['url'].rstrip('/')}/trpc"
    scoped = {**shared, "Authorization": f"Bearer {ticket['token']}"}
    if session:
        result = await _post(http, f"{relay}/terminal.send",
                             {"workspaceId": workspace, "terminalId": session, "text": text, "submit": True}, scoped)
        if result.get("submitted") is not True or result.get("terminalId") != session:
            raise ValueError("Paradev did not confirm terminal delivery")
        return session
    launched = await _post(http, f"{relay}/agents.run", {"workspaceId": workspace, "agent": agent, "prompt": text}, scoped)
    if launched["kind"] != "terminal":
        raise ValueError("Paradev returned an unsupported session type")
    return launched["sessionId"]
