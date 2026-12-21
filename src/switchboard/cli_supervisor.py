from __future__ import annotations

import hashlib
import http.client
import json
import logging
import os
import re
import shutil
import signal
import site
import socket
import sqlite3
import stat
import subprocess
import sys
import time
import unicodedata
import zipfile
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from email.parser import BytesParser
from importlib import metadata
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from threading import Thread

from . import installed_version
from .cli import CliError
from .config import CONFIG_PATHS, INSTANCE_DB, LEGACY_INSTANCE_DB, Instance, config_path, instance_data_dir, load_config
from .deployment import PLATFORM
from .env import env_value

_PROJECT = "swb-one"
_POLL = 0.5
_START_TIMEOUT = 30
_STOP_TIMEOUT = 15
_SERVE_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1", "::"}
_DATABASES = (INSTANCE_DB, LEGACY_INSTANCE_DB, "capy-bridge.db", "slack.db")
_INSTANCE_KEYS = ("form-secret", "block-secrets-key", "claim-key", "files-key", "mcp-events.key", "routine-key", "owner-key")
_CHILD = "SWB_UPDATE_SUPERVISED"
_CANDIDATE = "SWB_UPDATE_CANDIDATE"
_SUPERVISOR = "SWB_UPDATE_SUPERVISOR"
_log = logging.getLogger("switchboard.update")


class UpdateError(Exception):
    pass


@dataclass(frozen=True)
class Release:
    version: str
    wheel: str
    sha256: str

    @classmethod
    def read(cls, value: object) -> Release:
        from packaging.version import Version

        if not isinstance(value, dict) or not all(isinstance(value.get(key), str) for key in ("version", "wheel", "sha256")):
            raise UpdateError("invalid_request")
        version, wheel, digest = value["version"], value["wheel"], value["sha256"]
        if len(version) > 128 or str(Version(version)) != version or not re.fullmatch("[0-9a-f]{64}", digest):
            raise UpdateError("invalid_request")
        return cls(version, wheel, digest)

    def json(self) -> dict[str, str]:
        return {"version": self.version, "wheel": self.wheel, "sha256": self.sha256}


def installed_tool(env: dict[str, str], host: str, *, recovering: bool = False) -> bool:
    if (os.name != "posix" or host not in _SERVE_HOSTS or sys.prefix == sys.base_prefix
            or env_value(env, PLATFORM) or env_value(env, "SWB_RELEASE")
            or not recovering and env_value(env, _SUPERVISOR) == "0"):
        return False
    prefix = Path(sys.prefix)
    try:
        version = installed_version()
        if not version or not Path(__file__).resolve().is_relative_to(prefix.resolve()):
            return False
        if (prefix / "pipx_metadata.json").is_file():
            return True
        venv = (prefix / "pyvenv.cfg").read_text(encoding="utf-8")
    except (OSError, ValueError):
        return False
    return (re.search(r"(?m)^uv\s*=", venv) is not None
            and (prefix.parent.name == "archive-v0" or (prefix / "uv-receipt.toml").is_file()))


def _sync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def _replace(path: Path, mode: int = 0o600):
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temp = Path(file.name)
        try:
            yield file
            file.flush()
            os.fchmod(file.fileno(), mode)
            os.fsync(file.fileno())
            temp.replace(path)
            _sync_dir(path.parent)
        finally:
            temp.unlink(missing_ok=True)


def _read(path: Path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise UpdateError("unsafe_instance_file")
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def _regular_mode(path: Path) -> int | None:
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(mode):
        raise UpdateError("unsafe_instance_file")
    return stat.S_IMODE(mode)


def _json(path: Path):
    try:
        with _read(path) as file:
            return json.loads(file.read(64 * 1024 + 1))
    except FileNotFoundError:
        return None


def _write_json(path: Path, value: object) -> None:
    with _replace(path) as file:
        file.write(json.dumps(value, separators=(",", ":")).encode())


def _unlink(path: Path) -> None:
    path.unlink(missing_ok=True)
    _sync_dir(path.parent)


def _location_directory(instance: Instance | None) -> Path:
    base = instance.base if instance is not None else Path.cwd()
    kind = b"service" if instance is None else b"explicit" if instance.explicit else b"instance"
    instance_id = hashlib.sha256(kind + b"\0" + os.fsencode(base)).hexdigest()
    state = Path(os.environ.get("XDG_STATE_HOME", ""))
    if not state.is_absolute():
        state = Path.home() / ".local/state"
    return state / "swb" / "supervisors" / instance_id


def _private_directory(path: Path) -> None:
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise CliError("Set private permissions on the SwB update directory.")


@contextmanager
def _locked(root: Path) -> Iterator[int]:
    import fcntl

    _private_directory(root)
    fd = os.open(root / "supervisor.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise CliError("A supervisor already manages this SwB instance.") from None
        yield fd
    finally:
        os.close(fd)


def _locator(instance: Instance | None, root: Path) -> Path:
    return _location_directory(instance) / f"{hashlib.sha256(os.fsencode(root)).hexdigest()}.json"


def _outcome(root: Path, requested: Release, outcome: str, reason: str) -> None:
    if _json(root / "request.json") == requested.json():
        _write_json(root / "result.json", {"version": requested.version, "outcome": outcome, "reason": reason})


def _finish(root: Path, transaction: dict, *, reason: str) -> None:
    requested = Release.read(transaction["release"])
    if transaction["phase"] == "committed":
        _write_json(root / "active.json", requested.json())
        _outcome(root, requested, "applied", "healthy")
    elif transaction["phase"] == "prepared":
        _restore(root, transaction["snapshot"])
        _outcome(root, requested, "rolled_back", reason)
    else:
        raise UpdateError("invalid_transaction")
    _unlink(root / "transaction.json")


def recover_before_config(instance: Instance | None) -> None:
    if not installed_tool(dict(os.environ), "127.0.0.1", recovering=True):
        return
    directory = _location_directory(instance)
    if not os.path.lexists(directory):
        return
    try:
        _private_directory(directory)
        for locator in directory.glob("*.json"):
            root = Path(_json(locator)["root"])
            if not root.is_absolute() or root.name != ".updates" or locator != _locator(instance, root):
                raise UpdateError("invalid_update_location")
            if not (root / "transaction.json").exists():
                continue
            with _locked(root):
                if (transaction := _json(root / "transaction.json")) is not None:
                    _finish(root, transaction, reason="interrupted")
                _unlink(locator)
    except (OSError, ValueError, KeyError, TypeError, UpdateError, sqlite3.Error):
        raise CliError("The SwB supervisor could not recover the pending update safely.") from None


def _check_requirements(manifest) -> None:
    from packaging.markers import default_environment
    from packaging.requirements import Requirement
    from packaging.specifiers import SpecifierSet
    from packaging.utils import canonicalize_name

    env = default_environment()
    if not SpecifierSet(manifest.get("Requires-Python", "")).contains(env["python_full_version"], prereleases=True):
        raise UpdateError("incompatible_python")
    pending = [(manifest, "")]
    checked: set[tuple[str, str]] = set()
    site_paths = site.getsitepackages([sys.prefix])
    dependencies = {}
    while pending:
        dist_meta, extra = pending.pop()
        for raw in dist_meta.get_all("Requires-Dist", ()):
            req = Requirement(raw)
            if req.marker and not req.marker.evaluate({**env, "extra": extra}):
                continue
            name = canonicalize_name(req.name)
            if req.url or name == _PROJECT:
                raise UpdateError("incompatible_dependencies")
            if name not in dependencies:
                matches = list(metadata.Distribution.discover(name=name, path=site_paths))
                if len(matches) != 1:
                    raise UpdateError("incompatible_dependencies")
                dependencies[name] = matches[0]
            dist = dependencies[name]
            if not req.specifier.contains(dist.version, prereleases=True):
                raise UpdateError("incompatible_dependencies")
            extras = {canonicalize_name(x) for x in dist.metadata.get_all("Provides-Extra", ())}
            activated_extras = {canonicalize_name(x) for x in req.extras}
            if not activated_extras <= extras:
                raise UpdateError("incompatible_dependencies")
            for activated in {"", *activated_extras}:
                if (name, activated) not in checked:
                    checked.add((name, activated))
                    pending.append((dist.metadata, activated))


@contextmanager
def _stage(root: Path, release: Release) -> Iterator[Path]:
    from packaging.tags import Tag
    from packaging.utils import canonicalize_name, parse_wheel_filename

    wheel = Path(release.wheel)
    if (not wheel.is_absolute() or wheel.parent != root or
            wheel.name != f"swb_one-{release.version}-py3-none-any.whl"):
        raise UpdateError("invalid_wheel_path")
    dist_info = f"swb_one-{release.version}.dist-info"
    with TemporaryDirectory(prefix="stage-", dir=root) as tmp:
        staging = Path(tmp)
        try:
            if _regular_mode(wheel) is None:
                raise UpdateError("invalid_wheel_path")
            project, version, _, tags = parse_wheel_filename(wheel.name)
            pure_tag = Tag("py3", "none", "any")
            if project != _PROJECT or str(version) != release.version or tags != {pure_tag}:
                raise UpdateError("invalid_wheel_metadata")
            private_wheel = staging / wheel.name
            digest = hashlib.sha256()
            with _read(wheel) as source, private_wheel.open("xb") as target:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(chunk)
                    target.write(chunk)
            if digest.hexdigest() != release.sha256:
                raise UpdateError("wheel_hash_mismatch")

            site = staging / "site"
            site.mkdir()
            with zipfile.ZipFile(private_wheel) as archive:
                names = set()
                for member in archive.infolist():
                    name = member.filename.rstrip("/")
                    parts = name.split("/")
                    key = unicodedata.normalize("NFC", name).casefold()
                    kind = stat.S_IFMT(member.external_attr >> 16)
                    if (member.orig_filename != member.filename or key in names
                            or kind not in (0, stat.S_IFDIR if member.is_dir() else stat.S_IFREG)
                            or parts[0] not in {"switchboard", dist_info}
                            or "\\" in name or any(part in ("", ".", "..") for part in parts)):
                        raise UpdateError("invalid_wheel_layout")
                    names.add(key)
                if "switchboard/__init__.py" not in archive.namelist():
                    raise UpdateError("invalid_wheel_layout")
                manifest = BytesParser().parsebytes(archive.read(f"{dist_info}/METADATA"))
                wheel_info = BytesParser().parsebytes(archive.read(f"{dist_info}/WHEEL"))
                if (canonicalize_name(manifest["Name"] or "") != _PROJECT or manifest["Version"] != release.version
                        or wheel_info["Wheel-Version"] != "1.0" or wheel_info["Root-Is-Purelib"] != "true"
                        or wheel_info.get_all("Tag") != [str(pure_tag)]):
                    raise UpdateError("invalid_wheel_metadata")
                _check_requirements(manifest)
                archive.extractall(site)
            private_wheel.unlink()
        except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile, RuntimeError) as error:
            raise UpdateError("invalid_wheel") from error
        yield site


def _snapshot(root: Path, files: tuple[tuple[Path, bool], ...]) -> dict:
    with TemporaryDirectory(prefix="snapshot-", dir=root) as temp:
        folder = Path(temp)
        entries = []
        for index, (path, sqlite) in enumerate(files):
            mode = _regular_mode(path)
            backup = folder / str(index)
            if mode is None:
                if sqlite and any(Path(f"{path}{suffix}").exists() for suffix in ("-wal", "-shm", "-journal")):
                    raise UpdateError("unsafe_instance_file")
            elif sqlite:
                try:
                    from .backup import backup_database
                except ImportError:
                    raise UpdateError("backup_unavailable") from None
                for suffix in ("-wal", "-shm", "-journal"):
                    _regular_mode(Path(f"{path}{suffix}"))
                backup_database(path, backup)
            else:
                with _read(path) as source, _replace(backup) as target:
                    shutil.copyfileobj(source, target)
            entries.append({"path": str(path), "mode": mode, "sqlite": sqlite})
        retained = folder.with_name(folder.name.replace("snapshot-", "backup-", 1))
        folder.rename(retained)
        _sync_dir(root)
    return {"backup": retained.name, "files": entries}


def _restore(root: Path, snapshot: dict) -> None:
    folder = root / snapshot["backup"]
    for index, entry in enumerate(snapshot["files"]):
        path, mode = Path(entry["path"]), entry["mode"]
        if entry["sqlite"]:
            for suffix in ("-wal", "-shm", "-journal"):
                _unlink(Path(f"{path}{suffix}"))
        if mode is None:
            if os.path.lexists(path):
                _unlink(path)
            continue
        with _read(folder / str(index)) as source, _replace(path, mode) as target:
            shutil.copyfileobj(source, target)


def _instance_files(data: Path, env: dict[str, str], instance: Instance | None) -> tuple[tuple[Path, bool], ...]:
    path = config_path(None, env, instance=instance)
    configs = [path] if path is not None else list(CONFIG_PATHS)
    if overlay := env_value(env, "SWB_OVERLAY"):
        configs.append(Path(overlay))
    else:
        configs.extend(p.with_name("local.yaml") for p in tuple(configs))
    if instance is not None:
        configs.append(instance.base / ".env")
    return (*((data / name, True) for name in _DATABASES if not (data / name).is_symlink()),
            *((data / name, False) for name in _INSTANCE_KEYS),
            *((p, False) for p in dict.fromkeys(p.absolute() for p in configs)))


_WORKER = """
import sys
site = sys.argv.pop(1)
if site:
    sys.path.insert(0, site)
from switchboard.cli_supervisor import worker
worker()
"""


@dataclass(frozen=True)
class Launch:
    host: str
    port: int
    env: dict[str, str] = field(repr=False)
    instance: Instance | None
    tunnel_url: str | None
    announce: bool
    announce_login: bool

    def args(self, data: Path) -> str:
        return json.dumps({
            "host": self.host,
            "instance": (None if self.instance is None else
                         [str(self.instance.base), self.instance.explicit, self.instance.bare_home]),
            "data": str(data),
            "tunnel_url": self.tunnel_url,
        }, separators=(",", ":"))


def worker() -> None:
    from .__main__ import main as serve
    from .cli_up import _notice_home_data

    watch, listener, lock = map(int, sys.argv[1:4])
    for fd in (watch, listener, lock):
        os.set_inheritable(fd, False)

    def watch_parent() -> None:
        with os.fdopen(watch, "rb") as pipe:
            pipe.read(1)
        os.kill(os.getpid(), signal.SIGTERM)
        time.sleep(_STOP_TIMEOUT)
        os._exit(1)

    Thread(target=watch_parent, daemon=True).start()
    launch = json.loads(sys.argv[4])
    choice = launch["instance"]
    instance = None if choice is None else Instance(Path(choice[0]), *choice[1:])
    env = dict(os.environ)
    if ((instance_data_dir(env, instance) if instance is not None else load_config(env=env).data_dir).resolve()
            != Path(launch["data"])):
        raise SystemExit("swb: The update changed the instance data directory.")
    announce, announce_login = (value == "1" for value in sys.argv[5:7])
    with socket.socket(fileno=listener) as bound:
        serve(["serve", "--host", launch["host"]], listener=bound, tunnel_url=launch["tunnel_url"],
              instance=instance, announce=announce, announce_login=announce_login,
              on_home_fallback=_notice_home_data if announce else None)


class Supervisor:
    def __init__(self, launch: Launch, root: Path, listener: socket.socket, lock: int, base_version: str) -> None:
        self.launch = launch
        self.root = root
        self.listener = listener
        self.lock = lock
        self.base_version = base_version
        self.version = base_version
        self.site: Path | None = None
        self.stage = ExitStack()
        self.stopping = False
        self.child: subprocess.Popen | None = None
        self.keepalive: int | None = None
        self.request = root / "request.json"
        self.result = root / "result.json"
        self.active = root / "active.json"
        self.transaction = root / "transaction.json"

    def _spawn(self, site: Path | None, *, candidate: str | None = None, first: bool = False) -> None:
        env = {**self.launch.env, _CHILD: "1", "PORT": str(self.launch.port)}
        env.pop(_CANDIDATE, None)
        if candidate is not None:
            env[_CANDIDATE] = candidate
        watch, keepalive = os.pipe()
        try:
            self.child = subprocess.Popen([
                sys.executable, "-I", "-c", _WORKER, str(site) if site else "",
                str(watch), str(self.listener.fileno()), str(self.lock), self.launch.args(self.root.parent),
                str(int(first and self.launch.announce)), str(int(first and self.launch.announce_login)),
            ], env=env, pass_fds=(watch, self.listener.fileno(), self.lock), start_new_session=True)
        except BaseException:
            os.close(keepalive)
            raise
        finally:
            os.close(watch)
        self.keepalive = keepalive

    def _stop(self) -> bool:
        if self.child is None:
            return True
        child = self.child
        try:
            if child.poll() is None:
                child.terminate()
                try:
                    code = child.wait(timeout=_STOP_TIMEOUT)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                    return False
            else:
                code = child.returncode
            return code in (0, -signal.SIGTERM, -signal.SIGINT)
        finally:
            if self.keepalive is not None:
                os.close(self.keepalive)
                self.keepalive = None
            self.child = None

    def _healthy(self, version: str, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        bound, port = self.listener.getsockname()[:2]
        host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(bound, bound)
        while not self.stopping and self.child is not None and self.child.poll() is None:
            connection = http.client.HTTPConnection(host, port, timeout=1)
            try:
                connection.request("GET", "/healthz")
                response = connection.getresponse()
                if response.status == 200:
                    health = json.loads(response.read(64 * 1024 + 1))
                    if (isinstance(health, dict) and health.get("version") == version
                            and health.get("status") in ("ok", "degraded") and self.child.poll() is None):
                        return True
            except (ValueError, OSError, http.client.HTTPException):
                pass
            finally:
                connection.close()
            if time.monotonic() >= deadline:
                break
            time.sleep(_POLL)
        return False

    def _outcome(self, requested: Release, outcome: str, reason: str) -> None:
        _outcome(self.root, requested, outcome, reason)

    def _finish(self, transaction: dict, *, reason: str) -> None:
        _finish(self.root, transaction, reason=reason)
        locator = _locator(self.launch.instance, self.root)
        if locator.exists():
            _unlink(locator)

    def _update(self, requested: Release) -> None:
        from packaging.version import Version

        if (Version(requested.version) <= Version(self.version)
                or Version(requested.version).major != Version(self.version).major):
            self._outcome(requested, "failed", "version_not_newer")
            return
        with ExitStack() as candidate_stage:
            try:
                site = candidate_stage.enter_context(_stage(self.root, requested))
            except (OSError, UpdateError) as error:
                self._outcome(requested, "failed", str(error) if isinstance(error, UpdateError) else "stage_failed")
                return
            if self.stopping or not self._healthy(self.version, 0):
                self._outcome(requested, "failed", "previous_unhealthy")
                return
            if not self._stop():
                self._outcome(requested, "failed", "drain_timeout")
                if not self.stopping:
                    self._spawn(self.site)
                return
            try:
                snapshot = _snapshot(self.root, _instance_files(self.root.parent, self.launch.env, self.launch.instance))
                locator = _locator(self.launch.instance, self.root)
                locator.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
                _private_directory(locator.parent)
                _write_json(locator, {"root": str(self.root)})
            except (OSError, ValueError, RuntimeError, CliError, UpdateError, sqlite3.Error):
                self._outcome(requested, "failed", "backup_failed")
                if not self.stopping:
                    self._spawn(self.site)
                return
            transaction = {"release": requested.json(), "phase": "prepared", "snapshot": snapshot}
            _write_json(self.transaction, transaction)
            reason = "candidate_start_failed"
            if not self.stopping:
                try:
                    self._spawn(site, candidate=requested.version)
                except OSError:
                    pass
                else:
                    if (self._healthy(requested.version, _START_TIMEOUT) and not self.stopping
                            and self.child is not None and self.child.poll() is None):
                        transaction["phase"] = "committed"
                        _write_json(self.transaction, transaction)
                        self._finish(transaction, reason="healthy")
                        self.stage.close()
                        self.site, self.stage, self.version = site, candidate_stage.pop_all(), requested.version
                        return
                    reason = "candidate_unhealthy"
            self._stop()
            self._finish(transaction, reason="shutdown" if self.stopping else reason)
            if not self.stopping:
                self._spawn(self.site)

    def run(self) -> int:
        from packaging.version import Version

        def stop(*_) -> None:
            self.stopping = True

        sigterm = signal.signal(signal.SIGTERM, stop)
        sigint = signal.signal(signal.SIGINT, stop)
        try:
            for pattern in ("stage-*", "snapshot-*"):
                for path in self.root.glob(pattern):
                    if path.is_dir() and not path.is_symlink():
                        shutil.rmtree(path, ignore_errors=True)
            if (transaction := _json(self.transaction)) is not None:
                self._finish(transaction, reason="interrupted")
            if (active := _json(self.active)) is not None:
                active = Release.read(active)
                if Version(active.version) > Version(self.base_version):
                    self.site = self.stage.enter_context(_stage(self.root, active))
                    self.version = active.version
            self._spawn(self.site, first=True)
            if not self._healthy(self.version, _START_TIMEOUT):
                if self.stopping:
                    return 0
                if self.child is not None and (code := self.child.poll()) is not None:
                    return code or 1
                raise UpdateError("startup_unhealthy")
            while not self.stopping:
                assert self.child is not None
                if (code := self.child.poll()) is not None:
                    return code
                try:
                    raw_request = _json(self.request)
                    requested = Release.read(raw_request) if raw_request is not None else None
                    result = _json(self.result)
                except (OSError, ValueError, UpdateError):
                    requested, result = None, None
                if requested is not None and (not isinstance(result, dict) or result.get("version") != requested.version):
                    self._update(requested)
                time.sleep(_POLL)
            return 0
        finally:
            self._stop()
            self.stage.close()
            signal.signal(signal.SIGTERM, sigterm)
            signal.signal(signal.SIGINT, sigint)


def supervise(launch: Launch, listener: socket.socket | None = None) -> None:
    from .store import ensure_private_data_dir

    version = installed_version()
    if version is None:
        raise CliError("Use an installed SwB release for supervised updates.")
    data = (instance_data_dir(launch.env, launch.instance) if launch.instance is not None
            else load_config(env=launch.env).data_dir).resolve()
    ensure_private_data_dir(data)
    root = data / ".updates"
    root.mkdir(mode=0o700, exist_ok=True)
    try:
        with _locked(root) as fd, ExitStack() as stack:
            if listener is None:
                family = socket.AF_INET6 if ":" in launch.host else socket.AF_INET
                try:
                    listener = stack.enter_context(socket.create_server((launch.host, launch.port), family=family))
                except OSError:
                    raise CliError(f"Could not bind port {launch.port}. Choose another PORT.") from None
            code = Supervisor(launch, root, listener, fd, version).run()
            if code:
                raise SystemExit(code if code > 0 else 128 - code)
    except (OSError, ValueError, KeyError, TypeError, UpdateError, sqlite3.Error):
        _log.error("The SwB supervisor could not finish safely. Check the instance update state.")
        raise SystemExit(1) from None
