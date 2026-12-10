from __future__ import annotations

import asyncio
import json
import sys
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from types import SimpleNamespace

import pytest

from switchboard.companion import harness as harness_module
from switchboard.companion.caps import ade, registry
from switchboard.companion.caps._ade_manifest import at, manifest
from switchboard.companion.caps.ade import AdeCapability
from switchboard.companion.caps._ade_api import ApiUnavailable
from switchboard.companion.caps.base import CapabilityError, CompanionContext, JobContext
from switchboard.companion.harness import WAKE_TTL_S, Harness


def sample():
    return {
        "name": "sample-ade",
        "available": {"argv": ["sample-cli", "--version"]},
        "list": {"argv": ["sample-cli", "thread", "list", "--json"], "sessions": "/threads",
                 "id": "id", "name": "title", "dir": "cwd", "state": "status",
                 "states": {"open": "idle", "permission": "blocked", "closed": "ended"}},
        "send": {"argv": ["sample-cli", "thread", "send", "{session}", "-", "--wait", "--json"],
                 "stdin": "text", "reply": "/reply", "expect": {"threadId": "{session}"}},
    }


def write_manifest(root: Path, value: dict, name: str = "sample.json"):
    path = root / "swb" / "ade" / name
    path.parent.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.parent.mkdir(mode=0o700, exist_ok=True)
    path.write_text(json.dumps(value))
    path.chmod(0o600)


def executable(root: Path, name: str, code: str):
    path = root / name
    path.write_text(f"#!{sys.executable}\n{code}")
    path.chmod(0o700)


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("ORCA_TERMINAL_HANDLE", raising=False)
    monkeypatch.delenv("PASEO_AGENT_ID", raising=False)
    monitor = Harness()
    monkeypatch.setattr("switchboard.companion.caps.ade.harness", lambda: monitor)
    return tmp_path, monitor


@pytest.fixture
def poll_clock(monkeypatch):
    clock = SimpleNamespace(now=0)

    def monotonic():
        return clock.now

    async def sleep(delay):
        clock.now += delay
        await asyncio.sleep(0)

    monkeypatch.setattr(ade, "monotonic", monotonic)
    monkeypatch.setattr(ade, "sleep", sleep)
    monkeypatch.setattr(harness_module, "time", SimpleNamespace(monotonic=monotonic))
    return clock


@asynccontextmanager
async def connected(cap):
    events = []

    async def emit(kind, payload):
        events.append((kind, payload))
        return {}

    assert cap.available() is None
    task = asyncio.create_task(cap.run(CompanionContext("device", emit)))
    try:
        await asyncio.sleep(0)
        yield events
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


async def until_reply(events):
    async with asyncio.timeout(8):
        while not (replies := [event for kind, event in events if kind == "ade.reply"]):
            await asyncio.sleep(0.02)
    return replies


@pytest.mark.parametrize("failure", [None, ApiUnavailable("socket missing"), CapabilityError("permission denied")])
async def test_native_precedes_cli_and_fallback_is_connection_only(isolated, monkeypatch, failure):
    root, _ = isolated
    manifest_data = {**sample(), "name": "paseo"}
    cli = manifest(json.dumps(manifest_data).encode())
    monkeypatch.setattr(ade, "drivers", lambda: ({"paseo": cli}, {}))
    executable(root, "sample-cli", '''
import json, sys
if sys.argv[1:2] == ["thread"] and sys.argv[2] == "list":
    print('{"threads":[{"id":"session_1","status":"open"}]}')
elif sys.argv[1:2] == ["thread"]:
    print(json.dumps({"reply":"CLI reply", "threadId":sys.argv[3]}))
''')
    calls = []

    class Native:
        async def prompt(self, session, text, accepted):
            calls.append((session, text))
            if failure:
                raise failure
            accepted()
            return "Native reply"

    async def claim(kind, args):
        assert (kind, args) == ("ade-settings", {})
        return {"paseo": {}}

    monkeypatch.setattr(ade, "_native", lambda *_: Native())
    cap = AdeCapability()
    payload = wake("paseo", "session_1", "One message")
    async with connected(cap) as events:
        job = JobContext("job", None, claim)
        if failure is not None and not isinstance(failure, ApiUnavailable):
            with pytest.raises(CapabilityError, match="permission denied"):
                await cap.invoke("prompt", payload, job)
            assert events == []
        else:
            await cap.invoke("prompt", payload, job)
            [reply] = await until_reply(events)
            assert reply["conversation"] == "h_wake"
            assert reply["text"] == ("CLI reply" if failure else "Native reply")
    assert calls == [("session_1", "One message")]


def wake(driver, session, text="A wake", conversation="h_wake"):
    return {"harness": driver, "session": session, "text": text, "conversation": conversation, "agent": driver}


@pytest.mark.parametrize(("section", "key", "value", "reason"), [
    ("", "name", "owner", "reserved"),
    ("", "name", "codex", "reserved"),
    ("", "name", "A/B", "reserved"),
    ("", "extra", 1, "unknown"),
    ("", "linux_executable", "./path", "Linux executable"),
    ("list", "states", {"open": "busy"}, "state map"),
    ("list", "sessions", "/threads/~3", "JSON pointer"),
    ("list", "sessions", "data..threads", "dotted path"),
    ("send", "unknown", "value", "unknown"),
    ("send", "argv", ["./cli", "{session}", "{text}"], "executable"),
    ("send", "argv", ["cli.cmd", "{session}", "{text}"], "executable"),
    ("send", "argv", ["sample-cli", "{session}", "--input={text}"], "whole argument"),
    ("send", "argv", ["sample-cli", "other", "{text}"], "session and one text input"),
    ("send", "stdin", "file", "Stdin"),
    ("send", "argv", ["sample-cli", "{session}", "{text}"], "one text input"),
    ("send", "timeout", True, "Timeout"),
    ("send", "timeout", 601, "Timeout"),
    ("available", "argv", ["sample-cli", "{session}"], "Placeholders"),
])
def test_invalid_manifest_fields(section, key, value, reason):
    data = sample()
    (data[section] if section else data)[key] = value
    with pytest.raises(ValueError, match=reason):
        manifest(json.dumps(data).encode())


@pytest.mark.parametrize("argv", [
    ["sample-cli", "{session}", "{text}"],
    ["sample-cli", "--", "{session}", "{text}"],
])
def test_manifest_requires_option_separator_before_text(argv):
    data = sample()
    data["send"] = {"argv": argv}
    with pytest.raises(ValueError, match="immediately after --"):
        manifest(json.dumps(data).encode())


def test_json_pointers_and_manifest_duplicates():
    data = sample()
    data["list"]["id"] = "/segment~1key/~00/0"
    parsed = manifest(json.dumps(data).encode())
    assert at({"segment/key": {"~0": ["id"]}}, parsed.id) == "id"
    with pytest.raises(ValueError, match="Duplicate field"):
        manifest(b'{"name":"sample-ade","name":"other"}')
    with pytest.raises(ValueError, match="valid JSON"):
        manifest(b'{"value":NaN}')


def test_manifest_limits_wait_probe_timeout():
    data = sample()
    data["send"].pop("reply")
    data["read"] = {"argv": ["sample-cli", "{session}", "--json"], "reply": "/text"}
    data["wait"] = {"argv": ["sample-cli", "{session}", "--json"], "timeout": 6}
    with pytest.raises(ValueError, match="Timeout"):
        manifest(json.dumps(data).encode())


def test_unavailable_registry_checks_only_enabled_drivers(isolated, monkeypatch):
    root, _ = isolated
    write_manifest(root, {"name": "owner"})
    assert registry((), root) == ({}, {})
    assert registry(("ade",), root) == ({}, {"ade": "sample.json: Missing or unknown fields."})
    monkeypatch.setenv("XDG_CONFIG_HOME", str(root / "absent"))
    caps, unavailable = registry(("ade",), root)
    assert isinstance(caps["ade"], AdeCapability)
    assert unavailable == {}


async def test_default_config_and_relisting_ends_removed_sessions(isolated, monkeypatch):
    root, _ = isolated
    monkeypatch.delenv("XDG_CONFIG_HOME")
    monkeypatch.setenv("HOME", str(root))
    data = sample()
    data["list"]["argv"][0] = str(root / "sample-cli")
    write_manifest(root / ".config", data)
    path = root / "sessions.json"
    path.write_text('{"threads":[{"id":"removed","status":"open"}]}')
    executable(root, "sample-cli", f'''
import pathlib, sys
if sys.argv[1:] != ["--version"]:
    print(pathlib.Path({str(path)!r}).read_text())
''')
    async with connected(cap := AdeCapability()) as events:
        assert (await cap.invoke("list", {}, None))["sessions"][0]["session"] == "removed"
        path.write_text('{"threads":[]}')
        await asyncio.sleep(.05)
        assert [event["state"] for _, event in events] == ["idle"]
        assert (await cap.invoke("list", {}, None))["sessions"] == []
        assert [event["state"] for _, event in events] == ["idle", "ended"]


async def test_custom_driver_through_manifest_only_and_pending_wake(isolated, monkeypatch):
    root, monitor = isolated
    write_manifest(root, sample())
    write_manifest(root, {"name": "owner"}, "bad.json")
    monkeypatch.setenv("SWB_TEST_UNFORWARDED", "should-not-reach-driver")
    executable(root, "sample-cli", '''
import json, os, sys, time
assert "SWB_TEST_UNFORWARDED" not in os.environ
args = sys.argv[1:]
if args == ["--version"]:
    raise SystemExit(0)
if args == ["thread", "list", "--json"]:
    print(json.dumps({"threads": [
        {"id":"s_1", "title":"Example", "cwd":"/local/demo", "status":"open"},
        {"id":"s_2", "status":"permission"},
        {"id":"s_3", "status":"closed"},
        {"id":"--option", "status":"open"}
    ]}))
elif args == ["thread", "send", "s_1", "-", "--wait", "--json"]:
    text = sys.stdin.read()
    time.sleep(.15)
    print(json.dumps({"threadId":"s_1", "reply":"ANSWER: " + text}))
else:
    raise SystemExit(2)
''')
    cap = AdeCapability()
    async with connected(cap) as events:
        await asyncio.sleep(.04)
        assert not events
        found = await cap.invoke("list", {}, None)
        assert found["unavailable"]["bad.json"].endswith("Missing or unknown fields.")
        assert [(row["session"], row["name"], row["dir"], row["state"]) for row in found["sessions"]] == [
            ("s_1", "Example", "demo", "idle"), ("s_2", "", "", "blocked"),
        ]
        assert [kind for kind, _ in events] == ["ade.session", "ade.session"]
        with pytest.raises(CapabilityError, match="not ready"):
            await cap.invoke("prompt", wake("sample-ade", "s_2"), None)
        message = "hello; $(touch shouldn’t-exist)\n--literal"
        assert await cap.invoke("prompt", wake("sample-ade", "s_1", message), None) == {"queued": True}
        key = ["ade:sample-ade:s_1"]
        assert monitor.pending(key).conversation == "h_wake"
        assert not await monitor.reply(
            cap._context, "hooks", ["hooks:sample-ade:s_1", "sample-ade:s_1"], "Unrelated hook answer",
            expected_agent="sample-ade",
        )
        assert monitor.pending(key).conversation == "h_wake"
        with pytest.raises(CapabilityError, match="already pending"):
            await cap.invoke("prompt", wake("sample-ade", "s_1", conversation="h_later"), None)
        assert await until_reply(events) == [
            {"session": "s_1", "conversation": "h_wake", "agent": "sample-ade", "text": "ANSWER: " + message}
        ]
        assert monitor.pending(key) is None


@pytest.mark.parametrize("late_reply", [True, False], ids=["late-reply", "expires"])
async def test_reply_polling_backs_off_and_survives_failed_reads(isolated, monkeypatch, poll_clock, late_reply):
    _, monitor = isolated
    data = sample()
    data["send"] = {"argv": ["sample-cli", "{session}", "--", "{text}"]}
    data["read"] = {"argv": ["sample-cli", "{session}", "--json"], "reply": "/text"}
    driver = manifest(json.dumps(data).encode())
    key = ["ade:sample-ade:s_1"]
    polls = []

    async def run(_, command, bindings):
        if command is driver.list:
            return {"threads": [{"id": "s_1", "status": "open"}]}
        if command is driver.send:
            return {}
        assert command is driver.read and command.timeout <= 5
        assert monitor.pending(key).conversation == "h_wake"
        polls.append(poll_clock.now)
        if len(polls) == 1:
            raise CapabilityError("The ADE driver timed out.")
        return {"text": "Late answer."} if late_reply and poll_clock.now > 120 else {}

    monkeypatch.setattr(ade, "_run", run)
    cap = AdeCapability()
    cap._loaded = True
    cap._drivers[driver.name] = driver
    async with connected(cap) as events:
        assert await cap.invoke("prompt", wake("sample-ade", "s_1"), None) == {"delivered": True}
        assert polls == []
        assert monitor.pending(key).expires == WAKE_TTL_S
        with pytest.raises(CapabilityError, match="already pending"):
            await cap.invoke("prompt", wake("sample-ade", "s_1", conversation="h_later"), None)
        async with asyncio.timeout(2):
            while cap._active:
                await asyncio.sleep(0)
        assert polls[:6] == [0, 1, 3, 7, 15, 31]
        assert all(0 < second - first <= 30 for first, second in zip(polls, polls[1:]))
        assert 120 < polls[-1] < WAKE_TTL_S
        assert monitor.pending(key) is None
        replies = [event["text"] for kind, event in events if kind == "ade.reply"]
        assert replies == (["Late answer."] if late_reply else [])
        assert poll_clock.now == (polls[-1] if late_reply else WAKE_TTL_S)


@pytest.mark.parametrize(("script", "message"), [
    ('print("x" * 25000)', "output is too large"),
    ('import time; time.sleep(4)', "timed out"),
    ('print("invalid json")', "could not complete"),
    ('import sys; print("details", file=sys.stderr); sys.exit(2)', "could not complete"),
])
async def test_output_timeout_and_errors_are_bounded(isolated, script, message):
    root, _ = isolated
    data = sample()
    data["list"]["timeout"] = 1
    write_manifest(root, data)
    executable(root, "sample-cli", f"import sys\nif sys.argv[1] != '--version':\n    {script}\n")
    async with connected(cap := AdeCapability()) as events:
        found = await cap.invoke("list", {}, None)
        assert message in found["unavailable"]["sample-ade"]
        assert not found["sessions"] and not events


async def test_orca_reports_missing_terminal_when_installed(isolated):
    root, _ = isolated
    executable(root, "orca-ide" if sys.platform == "linux" else "orca", "raise SystemExit(2)")
    caps, unavailable = registry(("ade",), root)
    assert unavailable == {}
    async with connected(caps["ade"]):
        out = await caps["ade"].invoke("list", {}, None)
    assert out["unavailable"]["orca"] == "Run the companion in an Orca terminal."


async def test_orca_preset_never_types_and_correlates_mail_reply(isolated, monkeypatch):
    root, _ = isolated
    monkeypatch.setenv("ORCA_TERMINAL_HANDLE", "term_caller")
    executable(root, "orca-ide" if sys.platform == "linux" else "orca", '''
import json, os, sys
a = sys.argv[1:]
assert a[-1] == "--json"
terminal = {"handle":"term_target", "title":"Example", "worktreePath":"/work/foo", "connected":True,
            "writable":True, "executionHostId":"local", "agentIdentity":"claude"}
if a == ["status", "--json"]:
    result = {}
elif a == ["terminal", "list", "--json"]:
    result = {"truncated": False, "terminals": [terminal, {**terminal, "handle":"term_caller"},
        {**terminal, "handle":"term_other", "agentIdentity":None}, {**terminal, "handle":"term_blocked"}]}
elif a[:3] == ["terminal", "show", "--terminal"]:
    result = {"terminal": {**terminal, "handle":a[3], "agentWait":None if a[3] == "term_target" else {"source":"hook"}}}
elif a == ["orchestration", "send", "--from", "term_caller", "--to", "term_target", "--subject", "SwB",
           "--body-file", "-", "--json"]:
    assert sys.stdin.read() == "A wake"
    result = {"messageId":"msg_wake"}
elif a == ["orchestration", "inbox", "--terminal", "term_caller", "--limit", "6", "--full", "--json"]:
    result = {"messages":[
        {"from_handle":"term_target","to_handle":"term_caller","thread_id":"msg_old","body":"old answer"},
        {"from_handle":"term_other","to_handle":"term_caller","thread_id":"msg_wake","body":"other answer"},
        {"from_handle":"term_target","to_handle":"term_caller","thread_id":"msg_wake","body":"Orca answer"},
    ]}
else:
    raise SystemExit(2)
print(json.dumps({"ok":True, "result":result}))
''')
    async with connected(cap := AdeCapability()) as events:
        result = await cap.invoke("list", {}, None)
        assert [row["session"] for row in result["sessions"]] == ["term_target", "term_blocked"]
        with pytest.raises(CapabilityError, match="not ready"):
            await cap.invoke("prompt", wake("orca", "term_blocked"), None)
        assert await cap.invoke("prompt", wake("orca", "term_target"), None) == {"delivered": True}
        assert (await until_reply(events))[0]["text"] == "Orca answer"


@pytest.mark.parametrize("has_caller", [False, True], ids=["standalone", "queue"])
async def test_paseo_preset_sends_and_reads_only_its_turn(isolated, monkeypatch, poll_clock, has_caller):
    root, _ = isolated
    if has_caller:
        monkeypatch.setenv("PASEO_AGENT_ID", "agent_caller")
    executable(root, "orca-ide" if sys.platform == "linux" else "orca", "raise SystemExit(2)")
    executable(root, "paseo", '''
import json, os, sys
from pathlib import Path
a = sys.argv[1:]
running = Path(__file__).with_name("running")
text = "--config=/tmp/x"
assert a[-1] == "--json" or a[-2:] == ["--", text]
caller = os.environ.get("PASEO_AGENT_ID")
assert caller in (None, "agent_caller")
if a == ["daemon", "status", "--json"]:
    result = {}
elif a == ["ls", "--global", "--json"]:
    result = [{"id": ident, "name":"Example", "cwd":"/work/foo", "status":state}
        for ident, state in [("agent_target","idle"), ("agent_blocked","idle"), ("agent_active","running"),
                             ("agent_closed","closed"), ("agent_caller","idle")]]
elif a[:1] == ["inspect"]:
    status = "running" if running.exists() else "idle"
    running.unlink(missing_ok=True)
    result = {"Id":a[1], "Status":status, "Archived":False,
              "PendingPermissions":[] if a[1] == "agent_target" else ["approval"]}
elif a[:2] == ["send", "agent_target"]:
    assert a[2:] == (["--behavior", "queue"] if caller else []) + ["--no-wait", "--json", "--", text]
    running.touch()
    result = {"agentId":"agent_target","status":"queued","activeTurnBehavior":"queue"} if caller else {
        "agentId":"agent_target","status":"sent"}
elif a == ["logs", "agent_target", "--tail", "200", "--json"]:
    queued = {"type":"tool_call","agentMessage":{"event":"message","sender":{"id":"agent_caller"},"text":text}}
    direct = {"type":"user_message","text":text}
    result = {"agentId":"agent_target","items":[
        {"type":"user_message","text":text + ", not exact"},
        {"type":"assistant_message","text":"old answer"},
        queued if caller else direct,
        *[{"type":"reasoning","text":"Not a reply" * 16} for _ in range(100)],
        {"type":"assistant_message","text":"Paseo first answer"},
        {"type":"assistant_message","text":"Paseo second answer"},
    ]}
else:
    raise SystemExit(2)
print(json.dumps(result))
''')
    async with connected(cap := AdeCapability()) as events:
        result = await cap.invoke("list", {}, None)
        assert result["unavailable"]["orca"] == "Run the companion in an Orca terminal."
        expected = [
            ("agent_target", "idle"), ("agent_blocked", "idle"), ("agent_active", "working")
        ]
        if not has_caller:
            expected.append(("agent_caller", "idle"))
        assert [(row["session"], row["state"]) for row in result["sessions"]] == expected
        for ident in ("agent_blocked", "agent_active", "agent_closed"):
            with pytest.raises(CapabilityError, match="not ready"):
                await cap.invoke("prompt", wake("paseo", ident), None)
        assert await cap.invoke("prompt", wake("paseo", "agent_target", "--config=/tmp/x"), None) == {"delivered": True}
        assert (await until_reply(events))[0]["text"] == ("Paseo second answer" if has_caller else "Paseo first answer")
        assert poll_clock.now == 1


@pytest.mark.parametrize("has_caller", [False, True], ids=["standalone", "queue"])
def test_paseo_turn_boundary_refuses_an_unrelated_final(has_caller):
    raw = Path("src/switchboard/companion/caps/ade_presets/paseo.json").read_bytes()
    driver = manifest(raw)
    if has_caller:
        selector = driver.read.reply
        start = {"agentMessage": {"event": "message", "sender": {"id": "caller"}, "text": "wake"}}
    else:
        selector = driver.without_caller[1]
        start = {"type": "user_message", "text": "wake"}
    unrelated = {"type": "user_message", "text": "manual follow-up"}
    answer = {"type": "assistant_message", "text": "unrelated"}
    assert not isinstance(selector.select({"items": [start, unrelated, answer]}, {"caller": "caller", "text": "wake"}), str)
    assert not isinstance(selector.select({"items": [unrelated, answer]}, {"caller": "caller", "text": "wake"}), str)


@pytest.mark.parametrize("accepted", [True, False], ids=["reply-accepted", "reply-refused"])
async def test_two_sequential_owner_sends_to_one_idle_session(isolated, monkeypatch, poll_clock, accepted):
    _, monitor = isolated
    driver = manifest(json.dumps(sample()).encode())
    key = ["ade:sample-ade:s_1"]
    sent, replies = [], []

    async def run(_, command, bindings):
        if command is driver.list:
            return {"threads": [{"id": "s_1", "status": "open"}]}
        assert command is driver.send
        sent.append(bindings["text"])
        return {"threadId": "s_1", "reply": "ANSWER: " + bindings["text"]}

    async def emit(kind, payload):
        if kind == "ade.reply":
            replies.append(payload["conversation"])
            if not accepted:
                raise CapabilityError("SwB could not accept the device event.")
        return {}

    monkeypatch.setattr(ade, "_run", run)
    cap = AdeCapability()
    cap._loaded = True
    cap._drivers[driver.name] = driver
    task = asyncio.create_task(cap.run(CompanionContext("device", emit)))
    try:
        await asyncio.sleep(0)
        for conversation in ("h_first", "h_second"):
            prompt = wake("sample-ade", "s_1", conversation, conversation=conversation)
            assert await cap.invoke("prompt", prompt, None) == {"queued": True}
            async with asyncio.timeout(2):
                while cap._active:
                    await asyncio.sleep(0)
            pending = monitor.pending(key)
            assert (pending and pending.conversation) == (None if accepted else conversation)
        assert sent == ["h_first", "h_second"]
        assert replies == ["h_first", "h_second"]
        assert poll_clock.now == 0
    finally:
        for retry in [*monitor._retries, task]:
            retry.cancel()
        with suppress(asyncio.CancelledError):
            await task


async def test_idle_session_releases_an_unanswered_wake(isolated, monkeypatch, poll_clock):
    _, monitor = isolated
    data = sample()
    data["send"] = {"argv": ["sample-cli", "{session}", "--", "{text}"]}
    data["read"] = {"argv": ["sample-cli", "{session}", "--json"], "reply": "/text"}
    driver = manifest(json.dumps(data).encode())
    key = ["ade:sample-ade:s_1"]
    first_read, release = asyncio.Event(), asyncio.Event()

    async def run(_, command, bindings):
        if command is driver.list:
            return {"threads": [{"id": "s_1", "status": "open"}]}
        if command is driver.send:
            return {}
        if monitor.pending(key).conversation == "h_wake":
            first_read.set()
            await release.wait()
            return {"text": "Stale answer."}
        return {"text": "Second answer."}

    monkeypatch.setattr(ade, "_run", run)
    cap = AdeCapability()
    cap._loaded = True
    cap._drivers[driver.name] = driver
    async with connected(cap) as events:
        assert await cap.invoke("prompt", wake("sample-ade", "s_1"), None) == {"delivered": True}
        await asyncio.wait_for(first_read.wait(), 2)
        with pytest.raises(CapabilityError, match="already pending"):
            await cap.invoke("prompt", wake("sample-ade", "s_1", conversation="h_later"), None)
        poll_clock.now = ade._IDLE_HOLD_S
        assert await cap.invoke("prompt", wake("sample-ade", "s_1", conversation="h_later"), None) == {"delivered": True}
        release.set()
        assert [event["conversation"] for event in await until_reply(events)] == ["h_later"]
        async with asyncio.timeout(2):
            while cap._active:
                await asyncio.sleep(0)
        assert [event["text"] for kind, event in events if kind == "ade.reply"] == ["Second answer."]
        assert monitor.pending(key) is None


async def test_driver_installed_after_start_is_found_on_the_next_list(isolated):
    root, _ = isolated
    write_manifest(root, sample())
    running = sample()
    running["name"] = "running-ade"
    for section in ("available", "list", "send"):
        running[section]["argv"][0] = "running-cli"
    write_manifest(root, running, "running.json")
    executable(root, "running-cli", """
import sys
if sys.argv[1:] != ["--version"]:
    print('{"threads":[]}')
""")
    async with connected(cap := AdeCapability()):
        assert "sample-ade" in (await cap.invoke("list", {}, None)).get("unavailable", {})
        executable(root, "sample-cli", '''
import sys
if sys.argv[1:] != ["--version"]:
    print('{"threads":[{"id":"late","status":"open"}]}')
''')
        listed = await cap.invoke("list", {}, None)
        assert [row["session"] for row in listed["sessions"]] == ["late"]
        assert "sample-ade" not in listed.get("unavailable", {})
