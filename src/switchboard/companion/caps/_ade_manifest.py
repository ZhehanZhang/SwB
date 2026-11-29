from __future__ import annotations

import json
import os
import re
import stat
from contextlib import ExitStack
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path, PureWindowsPath
from typing import Any

from ..harness import STATES, driver_name

_BARE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.+-]{0,127}")
_ENV_NAME = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
_PLACEHOLDER = re.compile(r"\{[a-zA-Z_][a-zA-Z0-9_]*\}")
_FIELDS = {"session", "text", "caller", "receipt"}
_MAX_FILE = 32_768
MISSING = object()


def _require(condition: Any, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _object(value: Any, required: str, optional: str = "") -> dict:
    _require(isinstance(value, dict), "Expected an object.")
    keys = set(required.split())
    _require(keys <= value.keys() <= keys | set(optional.split()), "Missing or unknown fields.")
    return value


def _unique(pairs: list[tuple[str, Any]]) -> dict:
    value = dict(pairs)
    _require(len(value) == len(pairs), "Duplicate field.")
    return value


def invalid_constant(_: str) -> None:
    raise ValueError("Use valid JSON numbers.")


def _valid_text(value: Any, maximum: int) -> bool:
    return isinstance(value, str) and len(value) <= maximum and (not value or value.isprintable())


def _valid_executable(value: Any) -> bool:
    return bool(_valid_text(value, 4096) and (
        _BARE.fullmatch(value) or Path(value).is_absolute() or PureWindowsPath(value).is_absolute()
    ) and not any(c in value for c in "{}") and not value.lower().endswith((".cmd", ".bat")))


def _path(value: Any) -> tuple[str, ...]:
    _require(_valid_text(value, 256), "Invalid JSON path.")
    if not value:
        return ()
    if value.startswith("/"):
        _require(not re.search(r"~(?![01])", value), "Invalid JSON pointer.")
        return tuple(part.replace("~1", "/").replace("~0", "~") for part in value[1:].split("/"))
    _require(all(value.split(".")), "Invalid dotted path.")
    return tuple(value.split("."))


def at(value: Any, path: tuple[str, ...]) -> Any:
    for key in path:
        if isinstance(value, dict):
            value = value.get(key, MISSING)
        elif isinstance(value, list) and re.fullmatch(r"0|[1-9][0-9]{0,5}", key) and int(key) < len(value):
            value = value[int(key)]
        else:
            return MISSING
    return value


def expand(value: Any, bindings: dict[str, str]) -> Any:
    if isinstance(value, str) and _PLACEHOLDER.fullmatch(value):
        return bindings[value[1:-1]]
    return value


Conditions = tuple[tuple[tuple[str, ...], Any], ...]


def _conditions(value: Any, fields: set[str] = frozenset()) -> Conditions:
    _require(isinstance(value, dict) and len(value) <= 12, "Invalid JSON conditions.")
    out = []
    for key, expected in value.items():
        _require(expected is None or expected == [] or type(expected) in (bool, int) or _valid_text(expected, 256),
                 "Condition values must be JSON scalars or empty arrays.")
        if isinstance(expected, str) and _PLACEHOLDER.search(expected):
            _require(expected in {"{" + field + "}" for field in fields}, "Invalid condition placeholder.")
        out.append((_path(key), expected))
    return tuple(out)


def matches(value: Any, conditions: Conditions, bindings: dict[str, str]) -> bool:
    for path, expected in conditions:
        actual, expanded = at(value, path), expand(expected, bindings)
        if type(actual) is not type(expanded) or actual != expanded:
            return False
    return True


@dataclass(frozen=True)
class Reply:
    path: tuple[str, ...]
    items: tuple[str, ...] | None = None
    match: Conditions = ()
    after: Conditions = ()
    until: tuple[Conditions, ...] = ()
    first: bool = False

    def select(self, value: Any, bindings: dict[str, str]) -> Any:
        if self.items is None:
            return at(value, self.path)
        items = at(value, self.items)
        if not isinstance(items, list):
            return MISSING
        if self.after:
            start = next((index for index in range(len(items) - 1, -1, -1)
                          if matches(items[index], self.after, bindings)), None)
            if start is None or any(matches(item, test, bindings) for item in items[start + 1:] for test in self.until):
                return MISSING
            items = items[start + 1:] if self.first else reversed(items[start + 1:])
        return next((at(item, self.path) for item in items if matches(item, self.match, bindings)), MISSING)


def _reply(value: Any, fields: set[str]) -> Reply:
    if isinstance(value, str):
        return Reply(_path(value))
    data = _object(value, "items text match", "after until first")
    until = data.get("until", [])
    _require(isinstance(until, list) and len(until) <= 8 and ("after" in data or not until), "Invalid reply boundary.")
    parsed = tuple(_conditions(test, fields) for test in until)
    _require(all(parsed), "Empty reply boundary.")
    first = data.get("first", False)
    _require(type(first) is bool and (not first or "after" in data), "Invalid reply selection order.")
    return Reply(_path(data["text"]), _path(data["items"]), _conditions(data["match"], fields),
                 _conditions(data["after"], fields) if "after" in data else (), parsed, first)


@dataclass(frozen=True)
class Command:
    argv: tuple[str, ...]
    timeout: int
    stdin: bool = False
    expect: Conditions = ()
    reply: Reply | None = None
    receipt: tuple[str, ...] | None = None


def _command(value: Any, operation: str, fields: set[str], extra: str = "") -> tuple[Command, dict]:
    default, maximum = {"available": (2, 3), "list": (3, 3), "check": (2, 2), "send": (3, 3),
                        "wait": (3, 5), "read": (3, 5)}[operation]
    options = {"available": "", "list": "expect", "check": "expect", "send": "stdin expect reply receipt",
               "wait": "expect", "read": "expect reply"}[operation]
    data = _object(value, "argv" + (" reply" if operation == "read" else ""), "timeout " + options + " " + extra)
    argv = data["argv"]
    _require(isinstance(argv, list) and 0 < len(argv) <= 64 and all(_valid_text(arg, 4096) for arg in argv),
             "Invalid argv.")
    _require(_valid_executable(argv[0]), "Use a bare or absolute executable.")
    variables = {"{" + field + "}" for field in (fields & _FIELDS)}
    _require(all(arg in variables or not _PLACEHOLDER.search(arg) for arg in argv[1:]),
             "Placeholders must occupy a whole argument.")
    stdin = "stdin" in data
    _require(not stdin or data["stdin"] == "text", "Stdin must be text.")
    if operation == "send":
        _require("{session}" in argv and (int(stdin) + argv.count("{text}") == 1),
                 "Send needs a session and one text input.")
        if "reply" in data:
            default, maximum = 120, 600
    _require(all(arg != "{text}" or argv[index - 1] == "--" for index, arg in enumerate(argv)),
             "Put {text} immediately after --.")
    timeout = data.get("timeout", default)
    _require(type(timeout) is int and 0 < timeout <= maximum, "Timeout is out of range.")
    return Command(tuple(argv), timeout, stdin, _conditions(data.get("expect", {}), fields),
                   _reply(data["reply"], fields) if "reply" in data else None,
                   _path(data["receipt"]) if "receipt" in data else None), data


@dataclass(frozen=True)
class Driver:
    name: str
    available: Command
    list: Command
    sessions: tuple[str, ...]
    id: tuple[str, ...]
    label: tuple[str, ...]
    dir: tuple[str, ...]
    state: tuple[str, ...]
    states: dict[str, str]
    where: Conditions
    present: tuple[tuple[str, ...], ...]
    caller_env: str
    caller_error: str
    environment: tuple[str, ...]
    linux_executable: str | None
    check: Command | None
    send: Command
    wait: Command | None
    read: Command | None
    without_caller: tuple[Command, Reply] | None


def manifest(raw: bytes) -> Driver:
    _require(len(raw) <= _MAX_FILE, "Manifest is too large.")
    data = _object(json.loads(raw, object_pairs_hook=_unique, parse_constant=invalid_constant), "name available list send",
                   "caller_env caller_error environment linux_executable check wait read without_caller")
    name = data["name"]
    _require(driver_name(name), "Invalid or reserved driver name.")
    caller = data.get("caller_env", "")
    caller_error = data.get("caller_error", "")
    env = data.get("environment", [])
    _require(isinstance(caller, str) and (not caller or _ENV_NAME.fullmatch(caller)), "Invalid caller variable.")
    _require(_valid_text(caller_error, 120) and (not caller_error or caller and "without_caller" not in data),
             "Invalid missing-caller message.")
    _require(isinstance(env, list) and len(env) <= 8
             and all(isinstance(item, str) and _ENV_NAME.fullmatch(item) for item in env)
             and len(set(env)) == len(env), "Invalid environment variables.")
    common = {"caller"} if caller else set()
    session_fields = common | {"session"}
    send_fields = session_fields | {"text"}
    available, _ = _command(data["available"], "available", set())
    listing, fields = _command(data["list"], "list", common, "sessions id name dir state states where present")
    _object({key: fields[key] for key in fields if key not in {"argv", "timeout", "expect"}},
            "sessions id name dir state states", "where present")
    states = fields["states"]
    _require(isinstance(states, dict) and len(states) <= 32 and all(
        _valid_text(key, 80) and state in STATES for key, state in states.items()), "Invalid state map.")
    present = fields.get("present", [])
    _require(isinstance(present, list) and len(present) <= 8, "Invalid required JSON fields.")
    send, _ = _command(data["send"], "send", send_fields)
    _require(not (send.reply and ("wait" in data or "read" in data or send.receipt)),
             "Choose a send reply or separate wait/read steps.")
    post_fields = send_fields | ({"receipt"} if send.receipt is not None else set())
    check = _command(data["check"], "check", session_fields)[0] if "check" in data else None
    wait = _command(data["wait"], "wait", post_fields)[0] if "wait" in data else None
    read = _command(data["read"], "read", post_fields)[0] if "read" in data else None
    _require(wait is None or read is not None, "A wait needs a separate read.")
    fallback = None
    if "without_caller" in data:
        alt = _object(data["without_caller"], "send reply")
        _require(caller and read and send.receipt is None, "A caller fallback needs a caller and a separate read.")
        fallback_send, _ = _command(alt["send"], "send", {"session", "text"})
        _require(fallback_send.receipt is None and fallback_send.reply is None, "A caller fallback needs a separate read.")
        fallback = fallback_send, _reply(alt["reply"], {"session", "text"})
    linux_executable = data.get("linux_executable")
    if "linux_executable" in data:
        _require(_valid_executable(linux_executable)
                 and all(command is None or command.argv[0] == available.argv[0]
                         for command in (listing, check, send, wait, read, fallback[0] if fallback else None)),
                 "Use one bare or absolute Linux executable for all operations.")
    return Driver(name, available, listing, *(_path(fields[key]) for key in ("sessions", "id", "name", "dir", "state")),
                  states, _conditions(fields.get("where", {}), common), tuple(map(_path, present)),
                  caller, caller_error, tuple(env), linux_executable, check, send, wait, read, fallback)


def drivers() -> tuple[dict[str, Driver], dict[str, str]]:
    bundled = files(__package__).joinpath("ade_presets")
    result, errors = {}, {}
    directories = [(bundled, False)]
    try:
        configured = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        directories.append((configured / "swb" / "ade", True))
    except (RuntimeError, OSError):
        errors["config"] = "ADE driver directory is unavailable."
    for directory, private in directories:
        with ExitStack() as stack:
            try:
                fd = None
                if private:
                    if os.name != "posix":
                        if directory.exists():
                            errors["config"] = "Private ADE driver manifests require Linux or macOS."
                        continue
                    fd = os.open(directory, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
                    stack.callback(os.close, fd)
                    metadata = os.fstat(fd)
                    if metadata.st_uid != os.getuid() or stat.S_IMODE(metadata.st_mode) != 0o700:
                        errors["config"] = "Use an ADE driver directory you own with permissions 0700."
                        continue
                    names = os.listdir(fd)
                else:
                    names = [file.name for file in directory.iterdir()]
            except FileNotFoundError:
                continue
            except OSError:
                errors["config"] = "ADE driver directory is unreadable."
                continue
            for name in sorted(name for name in names if name.endswith(".json")):
                label = name if _BARE.fullmatch(name) else "manifest.json"
                try:
                    if fd is None:
                        with directory.joinpath(name).open("rb") as stream:
                            raw = stream.read(_MAX_FILE + 1)
                    else:
                        file_fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
                        try:
                            metadata = os.fstat(file_fd)
                            _require(stat.S_ISREG(metadata.st_mode), "Use a regular JSON file.")
                            _require(metadata.st_uid == os.getuid() and stat.S_IMODE(metadata.st_mode) == 0o600,
                                     "Use a JSON file you own with permissions 0600.")
                            with os.fdopen(file_fd, "rb", closefd=False) as stream:
                                raw = stream.read(_MAX_FILE + 1)
                        finally:
                            os.close(file_fd)
                    driver = manifest(raw)
                    if driver.name in result:
                        raise ValueError("Driver name is already loaded.")
                    result[driver.name] = driver
                except (OSError, UnicodeError, RecursionError, json.JSONDecodeError):
                    errors[label] = f"{label}: unreadable JSON manifest."
                except ValueError as exc:
                    errors[label] = f"{label}: {exc}"
    return result, errors
