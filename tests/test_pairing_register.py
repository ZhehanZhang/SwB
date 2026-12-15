from urllib.parse import urlparse

from conftest import OWNER, PUBLIC, base_config
from test_e2e_dots_transcript import approve


def test_agent_pairs_itself_after_one_approval(make):
    core, client = make(config=base_config(version=2, blocks={"mcp": {}}))
    asked = client.post("/connect/register", json={"agent": "night-coder", "client": "Codex CLI"})
    assert asked.status_code == 200
    out = asked.json()
    assert out["approve_link"].startswith(f"{PUBLIC}/claim/") and out["poll_url"].startswith(PUBLIC)
    poll = urlparse(out["poll_url"]).path
    bearer = {"Authorization": f"Bearer {out['poll_token']}"}
    assert client.get(poll, headers=bearer).status_code == 202
    assert client.get(poll, headers={"Authorization": "Bearer wrong"}).status_code == 404
    approve(client, out["approve_link"])
    sealed = core.store.one("SELECT result FROM registrations WHERE kind = 'pairing'")["result"]
    assert isinstance(sealed, bytes)
    got = client.get(poll, headers=bearer)
    assert got.status_code == 200 and got.json()["code"]
    assert got.json()["code"].encode() not in sealed
    assert client.get(poll, headers=bearer).status_code == 410
    key = client.post("/connect", json={"code": got.json()["code"]}).json()
    assert key["agent"] == "night-coder" and key["key"]
    assert core.connections.has_agent("night-coder")


def test_pairing_request_checks_the_name(make):
    _, client = make(config=base_config(version=2, blocks={"mcp": {}}))
    assert client.post("/connect/register", json={"agent": "Admin!"}).status_code == 400
    assert client.post("/connect/register", json={"agent": "core"}).status_code == 400


def test_approval_page_needs_the_owner(make):
    _, client = make(config=base_config(version=2, blocks={"mcp": {}}))
    link = client.post("/connect/register", json={"agent": "helper"}).json()["approve_link"]
    assert client.get(urlparse(link).path).status_code == 303
    assert client.get(urlparse(link).path, headers=OWNER).status_code == 200
