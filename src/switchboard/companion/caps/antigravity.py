from __future__ import annotations

import asyncio
import io
import json
import os
import re
import shutil
import signal
from contextlib import suppress

from ..harness import reply_text
from .base import CapabilityError

COMMAND = ("agy", "acp")
LEGACY_COMMAND = ("gemini", "--acp")
_PROMPT_MAX = 60_000
_OUTPUT_MAX = 1 << 20
_DIAGNOSTIC_MAX = 1 << 16
_TURN_TIMEOUT = 600
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,159}")
_REFUSAL = re.compile(
    rb"soft[- ]denied|permissions\.allow"
    rb"|\btool\b[^\r\n]{0,256}\b(?:denied|refused)\b"
    rb"|\b(?:permissions?|approval|confirmation)\b[^\r\n]{0,256}\b(?:denied|required|blocked)\b"
    rb"|\b(?:denied|require[ds]?|needs?|blocked)\b[^\r\n]{0,256}\b(?:permissions?|approval|confirmation)\b",
    re.IGNORECASE,
)
_FAILED = "Antigravity CLI could not complete the request."
_AUTH = "Sign in to Antigravity CLI on this device."
_PERMISSION = "Antigravity CLI declined a tool request that requires approval."


async def _write(stdin: asyncio.StreamWriter, prompt: bytes) -> None:
    try:
        stdin.write(prompt)
        await stdin.drain()
    except (BrokenPipeError, ConnectionResetError):
        pass
    finally:
        stdin.close()


async def _read(stream: asyncio.StreamReader, limit: int) -> bytes:
    data = bytearray()
    while chunk := await stream.read(16_384):
        if len(data) + len(chunk) > limit:
            raise CapabilityError("Antigravity CLI exceeded the output limit.")
        data.extend(chunk)
    return bytes(data)


async def _discard(stream: asyncio.StreamReader) -> None:
    with suppress(OSError):
        while await stream.read(16_384):
            pass


async def _exchange(
    command: list[str], cwd: str, prompt: bytes,
) -> tuple[int, bytes, bytes]:
    process = await asyncio.create_subprocess_exec(
        *command, cwd=cwd, start_new_session=os.name == "posix",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    assert process.stdin is not None and process.stdout is not None and process.stderr is not None
    tasks = (
        asyncio.create_task(_write(process.stdin, prompt)),
        asyncio.create_task(_read(process.stdout, _OUTPUT_MAX)),
        asyncio.create_task(_read(process.stderr, _DIAGNOSTIC_MAX)),
    )
    try:
        _, stdout, stderr = await asyncio.gather(*tasks)
        return await process.wait(), stdout, stderr
    except BaseException:
        with suppress(ProcessLookupError):
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        with suppress(TimeoutError):
            async with asyncio.timeout(2):
                await asyncio.gather(_discard(process.stdout), _discard(process.stderr), process.wait())
        raise


def _check_diagnostics(diagnostics: bytes) -> None:
    if b"authentication required" in diagnostics.lower():
        raise CapabilityError(_AUTH)
    if _REFUSAL.search(diagnostics):
        raise CapabilityError(_PERMISSION)


def _result(stdout: bytes, stderr: bytes, code: int, conversation_id: str | None) -> tuple[str, str]:
    _check_diagnostics(stderr)
    result = None
    for line in io.BytesIO(stdout):
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            raise CapabilityError(_FAILED) from None
        if not isinstance(event, dict):
            raise CapabilityError(_FAILED)
        if event.get("event") == "result":
            if result is not None or not isinstance(event.get("result"), dict):
                raise CapabilityError(_FAILED)
            result = event["result"]
    if result is None:
        raise CapabilityError(_FAILED)
    if isinstance(error := result.get("error"), str):
        _check_diagnostics(error.encode("utf-8", errors="replace"))
    if result.get("status") == "WAITING":
        raise CapabilityError("Antigravity CLI needs input on this device.")
    if code != 0 or result.get("status") != "SUCCESS":
        raise CapabilityError(_FAILED)
    provider_id, response = result.get("conversation_id"), result.get("response")
    if (not isinstance(provider_id, str) or not _ID.fullmatch(provider_id)
            or (conversation_id is not None and provider_id != conversation_id)
            or not isinstance(response, str) or not (reply := reply_text(response)).strip()):
        raise CapabilityError(_FAILED)
    return provider_id, reply


async def headless(cwd: str, text: str, conversation_id: str | None) -> tuple[str, str]:
    if conversation_id is not None and not _ID.fullmatch(conversation_id):
        raise CapabilityError("Choose an Antigravity CLI conversation.")
    if len(text) > _PROMPT_MAX or not text.strip():
        raise CapabilityError("Provide Antigravity CLI prompt text of up to 60000 characters.")
    try:
        prompt = json.dumps({"event": "user", "message": {"content": text}}, ensure_ascii=False).encode("utf-8") + b"\n"
    except UnicodeEncodeError:
        raise CapabilityError("Prompt text contains unsupported characters.") from None
    if not (binary := shutil.which(COMMAND[0])):
        raise CapabilityError("Install Antigravity CLI on this device.")
    command = [
        os.path.abspath(binary), "--input-format", "stream-json", "--output-format", "stream-json",
        "--disable-slash-commands",
    ]
    if conversation_id is not None:
        command.extend(("--conversation", conversation_id))
    try:
        async with asyncio.timeout(_TURN_TIMEOUT):
            code, stdout, stderr = await _exchange(command, cwd, prompt)
    except TimeoutError:
        raise CapabilityError("Antigravity CLI took too long to reply.") from None
    except CapabilityError:
        raise
    except (OSError, ValueError):
        raise CapabilityError(_FAILED) from None
    return _result(stdout, stderr, code, conversation_id)
