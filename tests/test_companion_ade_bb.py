import json
from importlib.resources import files

import pytest
from test_companion_ade import connected, executable, wake
from test_companion_ade import isolated as isolated

from switchboard.companion.caps._ade_manifest import drivers, manifest
from switchboard.companion.caps.ade import AdeCapability
from switchboard.companion.caps.base import CapabilityError


def test_bb_preset_loads(isolated):
    raw = files("switchboard.companion.caps").joinpath("ade_presets", "bb.json").read_bytes()
    loaded, errors = drivers()
    assert "bb.json" not in errors
    assert loaded["bb"] == manifest(raw)


async def test_bb_preset_requires_a_caller_thread(isolated, monkeypatch):
    root, _ = isolated
    monkeypatch.delenv("BB_TERMINAL_SESSION_ID", raising=False)
    executable(root, "bb", "raise SystemExit(0)")
    async with connected(cap := AdeCapability()):
        out = await cap.invoke("list", {}, None)
    assert out["unavailable"]["bb"] == "Run the companion in a bb thread."


@pytest.mark.parametrize("delivery", ["sent", "queued"])
async def test_bb_preset_lists_threads_and_sends_a_queued_mode_prompt(isolated, monkeypatch, delivery):
    root, _ = isolated
    monkeypatch.setenv("BB_TERMINAL_SESSION_ID", "term_caller")
    monkeypatch.setenv("BB_SERVER_URL", "http://127.0.0.1:49161")
    text = "--literal argument\n$(do not expand) café"
    executable(root, "bb", f'''
import json, os, sys

assert os.environ["BB_TERMINAL_SESSION_ID"] == "term_caller"
assert os.environ["BB_SERVER_URL"] == "http://127.0.0.1:49161"
args = sys.argv[1:]
if args == ["status", "--json"]:
    result = {{"thread": None}}
elif args == ["terminal", "show", "term_caller", "--json"]:
    result = {{"id": "term_caller", "threadId": "thr_caller", "status": "running"}}
elif args == ["thread", "list", "--json"]:
    result = [
        {{"id": ident, "status": status, "title": title, "environmentPath": path}}
        for ident, status, title, path in [
            ("thr_target", "idle", "Workspace thread", "/work/demo"),
            ("thr_active", "active", None, None),
            ("thr_starting", "starting", None, None),
            ("thr_stopping", "stopping", None, None),
            ("thr_error", "error", None, None),
            ("thr_pending", "pending", None, None),
            ("thr_caller", "active", None, None),
        ]
    ]
elif args == ["thread", "tell", "thr_target", "--mode", "queue", "--message-file", "-", "--json"]:
    assert sys.stdin.buffer.read().decode("utf-8") == {text!r}
    result = {{"threadId": "thr_target", "ok": True, "mode": "queue", "delivery": {delivery!r}}}
    if result["delivery"] == "sent":
        result["messageSequence"] = 42
    else:
        result["queuedMessage"] = {{"id": "qm_1", "waitingOn": {{"kind": "thread-busy"}}}}
else:
    raise SystemExit(2)
print(json.dumps(result))
''')
    async with connected(cap := AdeCapability()):
        listed = await cap.invoke("list", {}, None)
        assert [(row["session"], row["name"], row["dir"], row["state"]) for row in listed["sessions"]] == [
            ("thr_target", "Workspace thread", "demo", "idle"),
            ("thr_active", "", "", "working"),
            ("thr_starting", "", "", "working"),
            ("thr_stopping", "", "", "working"),
            ("thr_error", "", "", "blocked"),
        ]
        for ident in ("thr_active", "thr_error", "thr_pending", "thr_caller"):
            with pytest.raises(CapabilityError, match="not ready"):
                await cap.invoke("prompt", wake("bb", ident), None)
        assert await cap.invoke("prompt", wake("bb", "thr_target", text), None) == {"delivered": True}


def bb_cli(root, caller_thread):
    executable(root, "bb", f'''
import json, sys
from pathlib import Path

args = sys.argv[1:]
log = Path(__file__).parent / "calls"
log.write_text(log.read_text() + " ".join(args) + "\\n" if log.exists() else " ".join(args) + "\\n")
if args == ["status", "--json"]:
    result = {{"thread": None}}
elif args == ["terminal", "show", "term_caller", "--json"]:
    if {caller_thread!r} is None:
        raise SystemExit(1)
    result = {{"id": "term_caller", "threadId": {caller_thread!r}}}
elif args == ["thread", "list", "--json"]:
    result = [{{"id": "thr_caller", "status": "idle"}}, {{"id": "thr_other", "status": "idle"}}]
else:
    raise SystemExit(2)
print(json.dumps(result))
''')


async def test_bb_leaves_out_the_companion_thread_and_looks_it_up_once(isolated, monkeypatch):
    root, _ = isolated
    monkeypatch.setenv("BB_TERMINAL_SESSION_ID", "term_caller")
    bb_cli(root, "thr_caller")
    async with connected(cap := AdeCapability()):
        for _ in range(2):
            listed = await cap.invoke("list", {}, None)
            assert [row["session"] for row in listed["sessions"]] == ["thr_other"]
        with pytest.raises(CapabilityError, match="not ready"):
            await cap.invoke("prompt", wake("bb", "thr_caller"), None)
    assert (root / "calls").read_text().splitlines().count("terminal show term_caller --json") == 1


@pytest.mark.parametrize("caller_thread", [None, "", "-thr_caller", 7])
async def test_bb_lists_nothing_when_the_companion_thread_is_unknown(isolated, monkeypatch, caller_thread):
    root, _ = isolated
    monkeypatch.setenv("BB_TERMINAL_SESSION_ID", "term_caller")
    bb_cli(root, caller_thread)
    async with connected(cap := AdeCapability()):
        listed = await cap.invoke("list", {}, None)
    assert listed["sessions"] == []
    assert "bb" in listed["unavailable"]


@pytest.mark.parametrize(("change", "reason"), [
    (lambda data: data.pop("caller_env") and data.pop("caller_error"), "caller"),
    (lambda data: data["caller_session"].update(argv=["bb", "terminal", "show", "--json"]), "caller argument"),
    (lambda data: data["caller_session"].pop("session"), "session field"),
    (lambda data: data["caller_session"].update(session="thread..id"), "dotted path"),
    (lambda data: data["caller_session"].update(stdin="text"), "unknown"),
    (lambda data: data["caller_session"].update(timeout=6), "Timeout"),
])
def test_bb_caller_session_lookup_is_validated(change, reason):
    data = json.loads(files("switchboard.companion.caps").joinpath("ade_presets", "bb.json").read_text())
    change(data)
    with pytest.raises(ValueError, match=reason):
        manifest(json.dumps(data).encode())
