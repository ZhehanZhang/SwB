import asyncio
import json
from contextlib import aclosing

import pytest
from conftest import STATIC_KEY, acall, base_config, payload
from test_companion_ade import connected

from switchboard.companion.caps.base import CapabilityError, JobContext
from switchboard.companion.caps.muse import MUSE_AGENT, MUSE_EXEC_CLAIM, MUSE_EXEC_KEY, MuseCapability
from switchboard.companion.harness import Harness, Session


class Driver:
    def __init__(self, fallback):
        self.fallback = fallback
        self.finish = asyncio.Event()

    def available(self):
        return True

    async def sessions(self):
        return {"test-session": Session(MUSE_AGENT, "test-session", MUSE_AGENT, state="idle")}

    async def send(self, session, text, *, api_key, accepted):
        assert session == "test-session" and text == "A Muse Code wake"
        if self.fallback:
            assert await api_key() == "fixture-meta-key"
        accepted()
        await self.finish.wait()
        return "A Muse Code answer"


@pytest.mark.parametrize("fallback", [False, True])
async def test_muse_admission_keeps_the_claim_open_and_relays_only_the_original_reply(monkeypatch, fallback):
    monitor = Harness()
    monkeypatch.setattr("switchboard.companion.caps.muse.harness", lambda: monitor)
    driver = Driver(fallback)
    claims = []

    async def claim(kind, payload):
        assert kind == MUSE_EXEC_CLAIM and payload == {}
        claims.append(kind)
        return {"api_key": "fixture-meta-key"}

    job = JobContext("fixture-job", None, claim)
    args = {"agent": MUSE_AGENT, "session": "test-session", "conversation": "h_muse", "text": "A Muse Code wake"}
    async with connected(cap := MuseCapability(driver)) as events:
        assert (await cap.invoke("list", {}, job))["sessions"][0]["harness"] == MUSE_AGENT
        assert await cap.invoke("prompt", args, job) == {"queued": True}
        assert claims == ([MUSE_EXEC_CLAIM] if fallback else [])
        assert [kind for kind, _ in events] == ["muse.session"]
        with pytest.raises(CapabilityError, match="already pending"):
            await cap.invoke("prompt", {**args, "conversation": "h_other"}, job)
        driver.finish.set()
        async with asyncio.timeout(1):
            while len(events) < 2:
                await asyncio.sleep(0)
        assert events[-1] == ("muse.reply", {
            "agent": MUSE_AGENT, "conversation": "h_muse", "session": "test-session", "text": "A Muse Code answer",
        })


async def test_muse_headless_key_claim_requires_a_pending_prompt_on_its_own_device(amake):
    core, client = await amake(config=base_config(version=2, blocks={"mcp": {}}))
    core.claims.save_secret(MUSE_EXEC_KEY, "fixture-meta-key")

    async def pair():
        code = payload(await acall(client, STATIC_KEY, "companion_code"))["code"]
        response = await client.post("/companion/pair", json={
            "code": code, "name": "Muse device", "platform": "linux",
            "capabilities": [{"id": "muse", "title": "Muse Code", "version": "1", "actions": ["list", "prompt"]}],
        })
        return response.json()

    device, other = await pair(), await pair()
    ident = device["companion_id"]
    auth = {"Authorization": f"Bearer {device['device_key']}"}
    wrong = {"Authorization": f"Bearer {other['device_key']}"}
    async with aclosing(core.companions.events(ident, 0.01)) as stream:
        assert (await anext(stream))[0] == "ping"
        for action in ("list", "prompt"):
            job = asyncio.create_task(core.companions.invoke(ident, "muse", action, {}, timeout_s=5))
            async with asyncio.timeout(2):
                async for kind, data in stream:
                    if kind == "job":
                        job_id = json.loads(data)["job_id"]
                        break
            claim = {"job_id": job_id, "kind": MUSE_EXEC_CLAIM, "payload": {}}
            assert (await client.post("/companion/claims", headers=wrong, json=claim)).status_code == 404
            response = await client.post("/companion/claims", headers=auth, json=claim)
            if action == "prompt":
                assert response.status_code == 200 and response.json() == {"api_key": "fixture-meta-key"}
            else:
                assert response.status_code == 404
            assert (await client.post("/companion/results", headers=auth, json={
                "job_id": job_id, "ok": True, "result": {},
            })).status_code == 200
            await job
            assert (await client.post("/companion/claims", headers=auth, json=claim)).status_code == 404
