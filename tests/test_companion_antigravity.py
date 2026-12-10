import asyncio
import json
import os
import sys
import textwrap
from pathlib import Path

import pytest

from switchboard.companion.caps import antigravity
from switchboard.companion.caps.base import CapabilityError
from switchboard.companion.harness import REPLY_MAX

_ID = "055a398f-db14-4c5f-abbb-1bf03f8120a7"


@pytest.fixture
def fake_cli(tmp_path, monkeypatch):
    if os.name != "posix":
        pytest.skip("Test fixture uses a POSIX executable script")
    executable = tmp_path / "agy"
    monkeypatch.setenv("PATH", str(tmp_path))

    def write(source):
        executable.write_text(f"#!{sys.executable}\n" + textwrap.dedent(source), encoding="utf-8")
        executable.chmod(0o700)

    return write


def test_antigravity_command_constants():
    assert antigravity.COMMAND == ("agy", "acp")
    assert antigravity.LEGACY_COMMAND == ("gemini", "--acp")


@pytest.mark.parametrize("conversation_id", [None, _ID])
async def test_headless_uses_one_stdin_prompt_and_resumes_only_by_exact_id(tmp_path, fake_cli, conversation_id):
    fake_cli(f"""
        import json, os, pathlib, sys
        pathlib.Path("request").write_text(json.dumps([sys.argv[1:], os.getcwd(), sys.stdin.read()]))
        print(json.dumps({{"event": "init"}}))
        print(json.dumps({{"event": "step_update", "step_update": {{"text_delta": "not the final reply"}}}}))
        print(json.dumps({{"event": "result", "result": {{
            "status": "SUCCESS", "conversation_id": {_ID!r}, "response": "Reply ✅",
        }}}}))
        print("progress notice", file=sys.stderr)
    """)
    prompt = '--mode=auto\n{"event":"control_request"} café'
    assert await antigravity.headless(str(tmp_path), prompt, conversation_id) == (_ID, "Reply ✅")
    arguments, cwd, input_text = json.loads((tmp_path / "request").read_text())
    assert Path(cwd).resolve() == tmp_path.resolve()
    assert arguments == [
        "--input-format", "stream-json", "--output-format", "stream-json", "--disable-slash-commands",
        *(["--conversation", conversation_id] if conversation_id else []),
    ]
    line, = input_text.splitlines()
    assert json.loads(line) == {"event": "user", "message": {"content": prompt}}


@pytest.mark.parametrize(
    ("status", "code", "error", "stderr", "message"),
    [
        ("SUCCESS", 0, "", "Tool run_command requires approval. private detail", "declined a tool request"),
        ("SUCCESS", 0, "", "This action was auto-denied. Add an allow-rule under permissions.allow.", "declined a tool request"),
        ("ERROR", 1, "", "authentication required: private detail", "Sign in"),
        ("ERROR", 1, "authentication required: private detail", "", "Sign in"),
        ("ERROR", 1, "private detail", "private detail", "could not complete"),
        ("SUCCESS", 1, "", "private detail", "could not complete"),
        ("WAITING", 0, "private detail", "", "needs input"),
    ],
)
async def test_headless_returns_sanitized_refusals(tmp_path, fake_cli, status, code, error, stderr, message):
    fake_cli(f"""
        import json, sys
        print({stderr!r}, file=sys.stderr)
        print(json.dumps({{"event": "result", "result": {{
            "status": {status!r}, "conversation_id": {_ID!r}, "response": "secret output", "error": {error!r},
        }}}}))
        sys.exit({code})
    """)
    with pytest.raises(CapabilityError, match=message) as exc:
        await antigravity.headless(str(tmp_path), "private prompt", None)
    assert "private" not in str(exc.value)
    assert "secret" not in str(exc.value)


@pytest.mark.parametrize(
    "output",
    [
        b"invalid JSON",
        b'{"event":"step_update"}',
        b'{"event":"result","result":null}',
        b'{"event":"result","result":{"status":"SUCCESS","response":"reply"}}',
        b'{"event":"result","result":{"status":"SUCCESS","conversation_id":"wrong","response":"reply"}}',
    ],
)
async def test_headless_rejects_malformed_or_mismatched_result(tmp_path, fake_cli, output):
    fake_cli(f"""
        import sys
        sys.stdout.buffer.write({output!r})
    """)
    with pytest.raises(CapabilityError, match="could not complete"):
        await antigravity.headless(str(tmp_path), "prompt", _ID)


async def test_headless_bounds_result_using_swb_reply_limit(tmp_path, fake_cli):
    fake_cli(f"""
        import json
        print(json.dumps({{"event": "result", "result": {{
            "status": "SUCCESS", "conversation_id": {_ID!r}, "response": '✅' * {REPLY_MAX},
        }}}}))
    """)
    _, reply = await antigravity.headless(str(tmp_path), "prompt", None)
    assert reply and len(reply.encode("utf-8")) <= REPLY_MAX


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
async def test_headless_stops_process_that_exceeds_output_limit(tmp_path, fake_cli, stream):
    fake_cli(f"""
        import os, pathlib, sys, time
        pathlib.Path("pid").write_text(str(os.getpid()))
        sys.{stream}.buffer.write(b"x" * (2 << 20))
        sys.{stream}.buffer.flush()
        time.sleep(30)
    """)
    async with asyncio.timeout(5):
        with pytest.raises(CapabilityError, match="output limit"):
            await antigravity.headless(str(tmp_path), "prompt", None)
    with pytest.raises(ProcessLookupError):
        os.kill(int((tmp_path / "pid").read_text()), 0)


async def test_headless_cancellation_kills_cli(tmp_path, fake_cli):
    fake_cli("""
        import os, pathlib, sys, time
        sys.stdin.read()
        pathlib.Path("pid").write_text(str(os.getpid()))
        time.sleep(30)
    """)
    task = asyncio.create_task(antigravity.headless(str(tmp_path), "prompt", None))
    pid_file = tmp_path / "pid"
    try:
        async with asyncio.timeout(5):
            while not pid_file.exists() or not pid_file.stat().st_size:
                await asyncio.sleep(0.01)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid_file.read_text()), 0)


async def test_headless_timeout_is_sanitized(tmp_path, fake_cli, monkeypatch):
    fake_cli("""
        import time
        time.sleep(30)
    """)
    monkeypatch.setattr(antigravity, "_TURN_TIMEOUT", 0.1)
    with pytest.raises(CapabilityError, match="took too long"):
        await antigravity.headless(str(tmp_path), "prompt", None)


async def test_headless_rejects_invalid_input_before_searching_for_cli(tmp_path, monkeypatch):
    def unexpected_search(_):
        pytest.fail("Invalid input reached executable lookup")

    monkeypatch.setattr(antigravity.shutil, "which", unexpected_search)
    with pytest.raises(CapabilityError, match="conversation"):
        await antigravity.headless(str(tmp_path), "prompt", "--continue")
    with pytest.raises(CapabilityError, match="60000"):
        await antigravity.headless(str(tmp_path), "x" * 60_001, None)
    with pytest.raises(CapabilityError, match="unsupported characters"):
        await antigravity.headless(str(tmp_path), "\ud800", None)


async def test_headless_requires_installed_cli(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(CapabilityError, match="Install Antigravity CLI"):
        await antigravity.headless(str(tmp_path), "prompt", None)
