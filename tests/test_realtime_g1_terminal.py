from __future__ import annotations

import asyncio
import json
import re
import sys
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import pytest

from switchboard.companion.caps._ade_manifest import drivers, manifest
from switchboard.companion.caps.ade import AdeCapability
from switchboard.companion.caps.base import CapabilityError, CompanionContext
from switchboard.companion.harness import Harness

ROOT = Path(__file__).resolve().parents[1]
REALTIME = {"claude-squad": "claude-squad", "agent-of-empires": "agent-of-empires", "cmux": "cmux", "emdash": "emdash",
            "orca": "orca", "paseo": "paseo"}
CAPABILITIES = {"herdr": "herdr", "rex": "rex"}


def executable(root: Path, name: str, code: str) -> None:
    path = root / name
    path.write_text(f"#!{sys.executable}\n{code}")
    path.chmod(0o700)


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    for name in ("TMUX", "CMUX_SURFACE_ID", "CMUX_WORKSPACE_ID", "ORCA_TERMINAL_HANDLE", "PASEO_AGENT_ID"):
        monkeypatch.delenv(name, raising=False)
    monitor = Harness()
    monkeypatch.setattr("switchboard.companion.caps.ade.harness", lambda: monitor)
    return tmp_path, monitor


@asynccontextmanager
async def connected(cap):
    async def emit(kind, payload):
        return {}

    assert cap.available() is None
    task = asyncio.create_task(cap.run(CompanionContext("device", emit)))
    try:
        await asyncio.sleep(0)
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


def wake(driver, session, text="A wake"):
    return {"harness": driver, "session": session, "text": text, "conversation": "h_wake", "agent": driver}


def facts() -> dict[str, str]:
    source = (ROOT / "site" / "lib" / "app-facts.ts").read_text()
    body = source.split("export const appFacts = {", 1)[1].split("} as const", 1)[0]
    return {key.strip("'"): delivery for key, delivery in re.findall(r"^\s*('[^']+'|[\w-]+): \['\w+', '(\w+)'", body, re.M)}


@pytest.mark.parametrize("app", sorted({**REALTIME, **CAPABILITIES}))
def test_session_delivery_matches_a_bundled_driver(app):
    assert facts()[app] == "session"
    bundled, errors = drivers()
    assert not errors
    if app in REALTIME:
        assert REALTIME[app] in bundled
    else:
        assert (ROOT / "src" / "switchboard" / "companion" / "caps" / f"{CAPABILITIES[app]}.py").exists()


@pytest.mark.parametrize("change", [
    {"list": {"output": "none"}},
    {"send": {"output": "lines"}},
    {"send": {"output": "none", "expect": {"ok": True}}},
    {"available": {"output": "json"}},
])
def test_output_formats_are_limited(change):
    data = json.loads((ROOT / "src/switchboard/companion/caps/ade_presets/agent-of-empires.json").read_text())
    for section, values in change.items():
        data[section] = {**data[section], **values}
    with pytest.raises(ValueError, match="output format|unknown fields"):
        manifest(json.dumps(data).encode())


def test_tmux_formats_stay_literal_and_partial_placeholders_stay_rejected():
    data = json.loads((ROOT / "src/switchboard/companion/caps/ade_presets/claude-squad.json").read_text())
    assert "#{session_name}" in " ".join(manifest(json.dumps(data).encode()).list.argv)
    data["list"]["argv"][-1] = "name={session}"
    with pytest.raises(ValueError, match="whole argument"):
        manifest(json.dumps(data).encode())


async def test_cmux_cli_fallback_requires_a_cmux_terminal(isolated):
    root, _ = isolated
    executable(root, "cmux", "raise SystemExit(0)")
    cap = AdeCapability()
    assert cap.available() is None
    async with connected(cap):
        result = await cap.invoke("list", {}, None)
    assert result["unavailable"]["cmux"] == "Run the companion in a cmux terminal."


async def test_cmux_pastes_and_submits_into_a_workspace_terminal(isolated, monkeypatch):
    root, monitor = isolated
    caller, target = "8F1C2D3E-0000-4000-8000-000000000001", "8F1C2D3E-0000-4000-8000-000000000002"
    monkeypatch.setenv("CMUX_SURFACE_ID", caller)
    monkeypatch.setenv("CMUX_WORKSPACE_ID", "W1")
    log = root / "cmux.log"
    executable(root, "cmux", f'''
import json, os, sys
a = sys.argv[1:]
assert os.environ["CMUX_WORKSPACE_ID"] == "W1"
if a == ["ping"]:
    raise SystemExit(0)
if a == ["--json", "--id-format", "uuids", "list-panels"]:
    print(json.dumps({{"surfaces": [
        {{"id": {caller!r}, "type": "terminal", "title": "companion"}},
        {{"id": {target!r}, "type": "terminal", "title": "claude"}},
        {{"id": "B0", "type": "browser", "title": "docs"}},
    ]}}))
elif a == ["--json", "--id-format", "uuids", "paste", "--surface", {target!r}, "--submit", "-"]:
    open({str(log)!r}, "w").write(sys.stdin.read())
    print(json.dumps({{"surface_id": {target!r}, "submitted": os.environ.get("SUBMIT", "1") == "1"}}))
else:
    raise SystemExit(2)
''')
    async with connected(cap := AdeCapability()):
        found = await cap.invoke("list", {}, None)
        assert [(row["session"], row["name"]) for row in found["sessions"]] == [(target, "claude")]
        assert await cap.invoke("prompt", wake("cmux", target, "Line one\nLine two"), None) == {"delivered": True}
        assert log.read_text() == "Line one\nLine two"
        assert monitor.pending([f"ade:cmux:{target}"]).conversation == "h_wake"


async def test_cmux_reports_an_unsubmitted_paste(isolated, monkeypatch):
    root, monitor = isolated
    monkeypatch.setenv("CMUX_SURFACE_ID", "caller")
    executable(root, "cmux", '''
import json, sys
a = sys.argv[1:]
if a == ["ping"]:
    raise SystemExit(0)
if a[-1] == "list-panels":
    print(json.dumps({"surfaces": [{"id": "target", "type": "terminal"}]}))
else:
    sys.stdin.read()
    print(json.dumps({"submitted": False, "submit_error": "dialog"}))
''')
    async with connected(cap := AdeCapability()):
        with pytest.raises(CapabilityError, match="could not complete"):
            await cap.invoke("prompt", wake("cmux", "target"), None)
        assert monitor.pending(["ade:cmux:target"]) is None


async def test_tmux_presets_send_one_paste_and_enter(isolated):
    root, monitor = isolated
    log = root / "tmux.log"
    executable(root, "cs", "raise SystemExit(0)")
    executable(root, "tmux", f'''
import json, sys
a = sys.argv[1:]
if a == ["-V"]:
    raise SystemExit(0)
if a[0] == "list-sessions":
    if "#{{m:claudesquad_*,#{{session_name}}}}" in a:
        print('{{"id":"claudesquad_fix","dir":"/work/fix","state":"live"}}')
        print('broken "line')
    raise SystemExit(0)
open({str(log)!r}, "w").write(json.dumps({{"argv": a, "stdin": sys.stdin.read()}}))
''')
    async with connected(cap := AdeCapability()):
        found = await cap.invoke("list", {}, None)
        assert [(row["harness"], row["session"], row["dir"]) for row in found["sessions"]] == [
            ("claude-squad", "claudesquad_fix", "fix")]
        assert await cap.invoke("prompt", wake("claude-squad", "claudesquad_fix", "Hi"), None) == {"delivered": True}
    sent = json.loads(log.read_text())
    assert sent == {"stdin": "Hi", "argv": [
        "load-buffer", "-b", "claudesquad_fix", "-", ";", "paste-buffer", "-d", "-p", "-b", "claudesquad_fix", "-t",
        "claudesquad_fix", ";", "send-keys", "-t", "claudesquad_fix", "Enter"]}
