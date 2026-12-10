from __future__ import annotations

import asyncio
import hashlib
import json
import os
import plistlib
import select
import signal
import stat
import subprocess
import sys
import venv
import zipfile
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from switchboard.companion import client, commands, macos_app
from switchboard.companion.state import CompanionError, CompanionState
from switchboard.doc_links import server_version


@pytest.fixture
def native_app():
    app = os.environ.get("SWB_TEST_MAC_HELPER")
    if not app:
        pytest.skip("needs the built Mac app")
    return Path(app)


def test_native_bundle_metadata():
    source = Path(__file__).resolve().parents[1] / "native" / "companion-macos" / "Info.plist"
    info = plistlib.loads(source.read_bytes())
    assert info["CFBundleIdentifier"] == macos_app.BUNDLE_ID
    assert info["CFBundleExecutable"] == "SwBCompanion"
    assert info["CFBundleShortVersionString"] == info["CFBundleVersion"] == server_version()
    assert info["SwBCompanionServiceVersion"] == "1"
    assert info["NSAppleEventsUsageDescription"]
    assert info["CFBundleIconName"] == info["CFBundleIconFile"] == "AppIcon"
    assert (source.with_name("AppIcon.icon") / "icon.json").is_file()
    entitlements = plistlib.loads(source.with_name("Entitlements.plist").read_bytes())
    assert entitlements == {"com.apple.security.automation.apple-events": True}
    assert not any(key.startswith("NSBluetooth") for key in info)


@pytest.mark.skipif(sys.platform != "darwin", reason="needs macOS linkage tools")
def test_native_launcher_links_only_libsystem(native_app):
    info = plistlib.loads((native_app / "Contents" / "Info.plist").read_bytes())
    assert info["CFBundleShortVersionString"] == info["CFBundleVersion"] == server_version()
    assert not any(key.startswith("NSBluetooth") for key in info)
    assert all((native_app / "Contents" / "Resources" / name).stat().st_size for name in ("Assets.car", "AppIcon.icns"))
    executable = native_app / "Contents" / "MacOS" / info["CFBundleExecutable"]
    output = subprocess.check_output(["/usr/bin/otool", "-arch", "all", "-L", executable], text=True, timeout=10)
    assert {line.split()[0] for line in output.splitlines() if line.startswith("\t")} == {"/usr/lib/libSystem.B.dylib"}


def test_native_launcher_execs_fixed_module(native_app, tmp_path):
    launcher = native_app / "Contents" / "MacOS" / "SwBCompanion"
    settings = tmp_path / "settings & logs"
    settings.mkdir(mode=0o700)
    environment = tmp_path / "python env"
    venv.EnvBuilder(symlinks=True).create(environment)
    python = environment / "bin" / "python"
    env = {**os.environ, "PYTHONHOME": "/invalid", "PYTHONPATH": str(tmp_path), "PYTHONUNBUFFERED": "0"}
    env.pop("__PYVENV_LAUNCHER__", None)
    package = subprocess.check_output(
        [python, "-E", "-P", "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
        text=True, env=env, timeout=10,
    )
    module = Path(package.strip()) / "switchboard" / "companion" / "service.py"
    module.parent.mkdir(parents=True)
    module.write_text(
        """import json, os, signal, sys
signal.signal(signal.SIGTERM, lambda *_: sys.exit(37))
print("service stderr", file=sys.stderr)
print(json.dumps([os.getpid(), sys.argv[1:], sys.flags.ignore_environment, sys.flags.safe_path]))
signal.pause()
""",
        encoding="utf-8",
    )
    (tmp_path / "switchboard").mkdir()
    (tmp_path / "switchboard" / "__init__.py").write_text("raise RuntimeError('unexpected import')", encoding="utf-8")
    with subprocess.Popen(
        [launcher, python, settings], cwd=tmp_path, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    ) as process:
        try:
            assert select.select([process.stdout], [], [], 10)[0], "service did not log before exit"
            assert json.loads(process.stdout.readline()) == [process.pid, [str(settings)], 1, True]
            process.send_signal(signal.SIGTERM)
            assert process.communicate(timeout=10) == ("", "service stderr\n")
            assert process.returncode == 37
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate(timeout=10)

    settings.chmod(0o755)
    for argv in ([python, settings], [python, "settings"], ["python", settings], [python, settings, "extra"]):
        result = subprocess.run([launcher, *argv], cwd=tmp_path, timeout=10, capture_output=True)
        assert result.returncode == 2 and not result.stdout and result.stderr


def test_missing_manifest_skips_app_install(tmp_path, monkeypatch):
    monkeypatch.setattr(macos_app, "__file__", str(tmp_path / "macos_app.py"))
    monkeypatch.setattr(macos_app, "app_path", Mock(side_effect=AssertionError))
    assert macos_app.install_app() is None


@pytest.mark.parametrize("raw", [b"{", b"{}", b"null", b" " * 1025, b'{"sha256":"bad","team_id":"ABCDEFGHIJ"}'])
def test_corrupt_manifest_does_not_fall_back(tmp_path, monkeypatch, raw):
    monkeypatch.setattr(macos_app, "__file__", str(tmp_path / "macos_app.py"))
    (tmp_path / "macos-helper.json").write_bytes(raw)
    monkeypatch.setattr(macos_app, "app_path", Mock(side_effect=AssertionError))
    with pytest.raises(CompanionError, match="release manifest is invalid"):
        macos_app.install_app()


@pytest.mark.parametrize("installed", ["absent", "previous", "current"])
def test_install_app_uses_the_verified_launcher(tmp_path, monkeypatch, installed):
    app = tmp_path / "Applications" / macos_app.APP_NAME
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(macos_app, "__file__", str(tmp_path / "macos_app.py"))
    digest, team = "a" * 64, "ABCDEFGHIJ"
    (tmp_path / "macos-helper.json").write_text(
        json.dumps({"sha256": digest, "team_id": team}), encoding="utf-8",
    )

    def make_bundle(path, *, launcher=True):
        plist = path / "Contents" / "Info.plist"
        plist.parent.mkdir(parents=True)
        info = {
            "CFBundleIdentifier": macos_app.BUNDLE_ID,
            "CFBundleExecutable": "SwBCompanion",
            "CFBundleShortVersionString": macos_app.__version__,
            "CFBundleVersion": macos_app.__version__,
        }
        if launcher:
            info["SwBCompanionServiceVersion"] = "1"
        plist.write_bytes(plistlib.dumps(info))
        return path

    if installed != "absent":
        make_bundle(app, launcher=installed == "current")
    system, download = Mock(), Mock()
    monkeypatch.setattr(macos_app, "_system", system)
    monkeypatch.setattr(macos_app, "_download", download)
    monkeypatch.setattr(macos_app, "_extract", lambda _, directory: make_bundle(directory / macos_app.APP_NAME))

    def swap(src, dst, flags):
        assert flags == macos_app._RENAME_SWAP
        candidate = Path(os.fsdecode(src))
        assert system.call_args.args == ("/usr/sbin/spctl", "--assess", "--type", "execute", str(candidate))
        app.rename(candidate.with_suffix(".old"))
        candidate.rename(Path(os.fsdecode(dst)))
        return 0

    monkeypatch.setattr(macos_app.ctypes, "CDLL", Mock(return_value=Mock(renamex_np=swap)))
    assert macos_app.install_app() == (app / "Contents/MacOS/SwBCompanion", installed != "current")
    assert macos_app._bundle_info(app)["SwBCompanionServiceVersion"] == "1"
    assert system.call_count == (4 if installed == "previous" else 2)
    if installed == "current":
        download.assert_not_called()
    else:
        assert download.call_args.args[1] == digest


def test_download_uses_pinned_version_and_hash(tmp_path, monkeypatch):
    data = b"archive"
    opener = Mock()
    opener.open.side_effect = lambda *_args, **_kwargs: BytesIO(data)
    monkeypatch.setattr(macos_app.urllib.request, "build_opener", lambda *_: opener)
    archive = tmp_path / "archive.zip"
    macos_app._download(archive, hashlib.sha256(data).hexdigest())
    assert archive.read_bytes() == data
    opener.open.assert_called_once_with(
        f"https://github.com/ZhehanZhang/SwB/releases/download/v{macos_app.__version__}/swb-companion-macos.zip",
        timeout=30,
    )
    with pytest.raises(CompanionError, match="did not match"):
        macos_app._download(tmp_path / "wrong.zip", "0" * 64)


@pytest.mark.parametrize("name", ["../bad", "/bad", "SwB Companion.app/../../bad", "SwB Companion.app/good\\bad"])
def test_download_rejects_unsafe_archive_paths(tmp_path, monkeypatch, name):
    archive = tmp_path / "test.zip"
    with zipfile.ZipFile(archive, "w") as stream:
        stream.writestr(name, b"bad")
    monkeypatch.setattr(macos_app, "_system", Mock(side_effect=AssertionError))
    with pytest.raises(CompanionError, match="invalid layout"):
        macos_app._extract(archive, tmp_path)


def test_download_rejects_symlinks(tmp_path, monkeypatch):
    archive = tmp_path / "test.zip"
    with zipfile.ZipFile(archive, "w") as stream:
        entry = zipfile.ZipInfo("SwB Companion.app/Contents/link")
        entry.create_system = 3
        entry.external_attr = (stat.S_IFLNK | 0o777) << 16
        stream.writestr(entry, b"/tmp")
    monkeypatch.setattr(macos_app, "_system", Mock(side_effect=AssertionError))
    with pytest.raises(CompanionError, match="invalid layout"):
        macos_app._extract(archive, tmp_path)


def test_download_rejects_mismatched_zip_headers(tmp_path, monkeypatch):
    archive = tmp_path / "test.zip"
    name = f"{macos_app.APP_NAME}/Contents/other"
    with zipfile.ZipFile(archive, "w") as stream:
        stream.writestr(name, b"bad")
    archive.write_bytes(archive.read_bytes().replace(name.encode(), name.replace("other", "wrong").encode(), 1))
    monkeypatch.setattr(macos_app, "_system", Mock(side_effect=AssertionError))
    with pytest.raises(CompanionError, match="invalid layout"):
        macos_app._extract(archive, tmp_path)


def test_verify_pins_developer_id_and_uses_both_macos_checks(tmp_path, monkeypatch):
    app = tmp_path / macos_app.APP_NAME
    info = app / "Contents" / "Info.plist"
    info.parent.mkdir(parents=True)
    info.write_bytes(plistlib.dumps({
        "CFBundleIdentifier": macos_app.BUNDLE_ID,
        "CFBundleExecutable": "SwBCompanion",
        "CFBundleShortVersionString": macos_app.__version__,
        "CFBundleVersion": macos_app.__version__,
        "SwBCompanionServiceVersion": "1",
    }))
    system = Mock()
    monkeypatch.setattr(macos_app, "_system", system)
    macos_app.verify_app(app, "ABCDEFGHIJ", gatekeeper=True)
    verify, assess = [call.args for call in system.call_args_list]
    assert verify[:5] == ("/usr/bin/codesign", "--verify", "--deep", "--strict", "-R")
    assert verify[5].startswith("=anchor apple generic")
    assert 'certificate leaf[subject.OU] = "ABCDEFGHIJ"' in verify[5]
    assert macos_app.BUNDLE_ID in verify[5]
    assert assess[:4] == ("/usr/sbin/spctl", "--assess", "--type", "execute")


def _release_asset(data: bytes) -> dict:
    return {
        "name": "swb-companion-macos.zip",
        "state": "uploaded",
        "size": len(data),
        "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
        "browser_download_url": "https://example.test/untrusted.zip",
    }


@pytest.fixture
def macos_update(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(macos_app, "__file__", str(tmp_path / "macos_app.py"))
    monkeypatch.setattr(macos_app, "__version__", "1.0.0")
    (tmp_path / "macos-helper.json").write_text(json.dumps({"sha256": "a" * 64, "team_id": "ABCDEFGHIJ"}))
    app = macos_app.app_path()
    app_info = app / "Contents/Info.plist"
    app_info.parent.mkdir(parents=True)
    old_info = {
        "CFBundleIdentifier": macos_app.BUNDLE_ID,
        "CFBundleExecutable": "SwBCompanion",
        "CFBundleShortVersionString": "1.0.0",
        "CFBundleVersion": "1.0.0",
        "SwBCompanionServiceVersion": "1",
    }
    app_info.write_bytes(plistlib.dumps(old_info))
    new_info = {**old_info, "CFBundleShortVersionString": "1.1.0", "CFBundleVersion": "1.1.0"}
    release = {"tag_name": "v1.1.0", "draft": False, "prerelease": False, "assets": []}
    requests = []
    calls = []
    failures = set()

    def download(request, *, timeout):
        data = BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr(f"{macos_app.APP_NAME}/Contents/Info.plist", plistlib.dumps(new_info))
        contents = data.getvalue()
        if not isinstance(request, str):
            requests.append(request.full_url)
            assert request.full_url == "https://api.github.com/repos/ZhehanZhang/SwB/releases/latest"
            assert request.get_header("Accept") == "application/vnd.github+json"
            asset = _release_asset(contents)
            if "hash" in failures:
                asset["digest"] = "sha256:" + "b" * 64
            return BytesIO(json.dumps({**release, "assets": [asset] if not release["assets"] else release["assets"]}).encode())
        requests.append(request)
        assert request == "https://github.com/ZhehanZhang/SwB/releases/download/v1.1.0/swb-companion-macos.zip"
        return BytesIO(contents)

    def system(*args):
        program, *argv = args
        if program == "/usr/bin/ditto":
            phase = "extract"
            with zipfile.ZipFile(argv[-2]) as archive:
                archive.extractall(argv[-1])
        elif program == "/usr/bin/codesign":
            assert 'certificate leaf[subject.OU] = "ABCDEFGHIJ"' in argv[-2]
            phase = "old signature" if Path(argv[-1]) == app else "new signature"
        elif program == "/usr/sbin/spctl":
            phase = "old gatekeeper" if Path(argv[-1]) == app else "new gatekeeper"
        else:
            assert argv[0] == "/usr/bin/true"
            assert Path(argv[1]).parent == app.parent
            assert stat.S_IMODE(Path(argv[1]).stat().st_mode) == 0o700
            phase = "installed probe" if program == str(macos_app._executable(app)) else "staged probe"
        calls.append(phase)
        if phase in failures:
            raise CompanionError(phase)

    def swap(src, dst, flags):
        assert flags == macos_app._RENAME_SWAP
        candidate, installed = Path(os.fsdecode(src)), Path(os.fsdecode(dst))
        assert installed == app
        assert candidate.parent.parent == app.parent
        phase = "rollback" if "swap" in calls else "swap"
        calls.append(phase)
        if phase in failures:
            return 1
        intermediate = candidate.with_name("intermediate")
        installed.rename(intermediate)
        candidate.rename(installed)
        intermediate.rename(candidate)
        return 0

    monkeypatch.setattr(macos_app.urllib.request, "build_opener", lambda *_: Mock(open=download))
    monkeypatch.setattr(macos_app, "_system", system)
    monkeypatch.setattr(macos_app.ctypes, "CDLL", Mock(return_value=Mock(renamex_np=swap)))
    return app, release, new_info, requests, calls, failures


def test_automatic_update_uses_verified_release_and_preserves_settings(macos_update, tmp_path):
    app, _, _, requests, calls, _ = macos_update
    settings = tmp_path / ".config/swb/companion.json"
    settings.parent.mkdir(parents=True)
    settings.write_bytes(b"existing private companion settings")
    assert macos_app.update_app() == {"current": "1.0.0", "target": "1.1.0", "outcome": "updated"}
    assert calls == [
        "old signature", "old gatekeeper", "extract", "new signature", "new gatekeeper",
        "staged probe", "swap", "installed probe",
    ]
    assert macos_app._bundle_info(app)["CFBundleShortVersionString"] == "1.1.0"
    assert macos_app.update_app() is None
    assert macos_app.install_app() == (macos_app._executable(app), False)
    assert len(requests) == 3
    assert settings.read_bytes() == b"existing private companion settings"
    assert list(app.parent.glob(".swb-companion-*")) == []


@pytest.mark.parametrize("phase", ["hash", "new signature", "new gatekeeper", "staged probe", "swap"])
def test_automatic_update_leaves_previous_app_on_failed_checks(macos_update, phase):
    app, _, _, _, calls, failures = macos_update
    failures.add(phase)
    assert macos_app.update_app() == {"current": "1.0.0", "target": "1.1.0", "outcome": "failed"}
    if phase == "hash":
        assert "extract" not in calls
    if phase != "swap":
        assert "swap" not in calls
    assert macos_app._bundle_info(app)["CFBundleShortVersionString"] == "1.0.0"
    assert list(app.parent.glob(".swb-companion-*")) == []


@pytest.mark.parametrize("field,value", [
    ("CFBundleShortVersionString", "1.0.1"),
    ("CFBundleVersion", "1.0.1"),
    ("SwBCompanionServiceVersion", "2"),
])
def test_automatic_update_rejects_incompatible_signed_bundle(macos_update, field, value):
    app, _, new_info, _, calls, _ = macos_update
    new_info[field] = value
    assert macos_app.update_app() == {"current": "1.0.0", "target": "1.1.0", "outcome": "failed"}
    assert calls[-1] == "new gatekeeper"
    assert macos_app._bundle_info(app)["CFBundleShortVersionString"] == "1.0.0"


@pytest.mark.parametrize("rollback_fails", [False, True])
def test_automatic_update_rolls_back_failed_installed_app(macos_update, rollback_fails):
    app, _, _, _, calls, failures = macos_update
    failures.add("installed probe")
    if rollback_fails:
        failures.add("rollback")
    assert macos_app.update_app() == {
        "current": "1.0.0", "target": "1.1.0", "outcome": "failed" if rollback_fails else "rolled_back",
    }
    assert calls[-3:] == ["swap", "installed probe", "rollback"]
    if rollback_fails:
        backup, = app.parent.glob(f".swb-companion-*/{macos_app.APP_NAME}")
        assert macos_app._bundle_info(backup)["CFBundleShortVersionString"] == "1.0.0"
    else:
        assert macos_app._bundle_info(app)["CFBundleShortVersionString"] == "1.0.0"
        assert list(app.parent.glob(".swb-companion-*")) == []


@pytest.mark.parametrize("release_fields,outcome", [
    ({"tag_name": "v1.0.0"}, None),
    ({"tag_name": "v1.2.0/../../x"}, None),
    ({"draft": True}, None),
    ({"prerelease": True}, None),
    ({"tag_name": "v2.0.0"}, "major"),
    ({"assets": [{"name": "other.zip"}]}, "unavailable"),
    ({"assets": [{**_release_asset(b"x"), "digest": None}]}, "unavailable"),
    ({"assets": [{**_release_asset(b"x"), "size": True}]}, "unavailable"),
    ({"assets": [_release_asset(b"x"), _release_asset(b"x")]}, "unavailable"),
])
def test_automatic_update_skips_unusable_releases(macos_update, release_fields, outcome):
    app, release, _, requests, calls, _ = macos_update
    release.update(release_fields)
    result = macos_app.update_app()
    assert result == (
        None if outcome is None else {"current": "1.0.0", "target": release["tag_name"][1:], "outcome": outcome}
    )
    assert len(requests) == 1 and not calls
    assert macos_app._bundle_info(app)["CFBundleShortVersionString"] == "1.0.0"


def test_automatic_update_uses_same_lock_as_manual_install(macos_update):
    app, _, _, _, calls, _ = macos_update
    with macos_app._install_lock(app) as acquired:
        assert acquired
        assert macos_app.update_app() is None
        with pytest.raises(CompanionError, match="in progress"):
            macos_app.install_app()
    assert not calls


def test_automatic_update_skips_unpinned_install(macos_update, tmp_path):
    _, _, _, requests, _, _ = macos_update
    (tmp_path / "macos-helper.json").unlink()
    assert macos_app.update_app() is None and not requests


def test_automatic_update_catches_up_to_pinned_wheel(macos_update, monkeypatch):
    app, _, _, _, _, _ = macos_update
    monkeypatch.setattr(macos_app, "__version__", "1.1.0")
    install = Mock()
    monkeypatch.setattr(macos_app, "_install_archive", install)
    assert macos_app.update_app() == {"current": "1.0.0", "target": "1.1.0", "outcome": "updated"}
    install.assert_called_once_with(app, "a" * 64, "ABCDEFGHIJ", old=True, version="1.1.0")


def test_compatible_installed_launcher_survives_a_python_package_update(macos_update, monkeypatch):
    app, _, _, requests, _, _ = macos_update
    monkeypatch.setattr(macos_app, "__version__", "1.0.1")
    assert macos_app.install_app() == (app / "Contents" / "MacOS" / "SwBCompanion", False)
    assert not requests


@pytest.mark.parametrize("platform", ["linux", "darwin"])
async def test_only_macos_background_service_schedules_signed_app_updates(monkeypatch, tmp_path, platform):
    state = CompanionState("https://paired.example", "cmp_" + "1" * 24, "swbd_" + "K" * 43, (), str(tmp_path))
    monkeypatch.setattr(commands.sys, "platform", platform)
    updates = AsyncMock()
    monkeypatch.setattr(commands, "_macos_updates", updates)

    async def run(*_):
        await asyncio.sleep(0)

    monkeypatch.setattr(client, "run", run)
    await commands._background(state, tmp_path / "companion.json", {})
    if platform == "darwin":
        updates.assert_awaited_once_with(state)
    else:
        updates.assert_not_called()


async def test_macos_service_runs_scheduled_update_and_reports_result(monkeypatch, tmp_path):
    state = CompanionState("https://paired.example", "cmp_" + "1" * 24, "swbd_" + "K" * 43, (), str(tmp_path))
    status = {"current": "1.0.0", "target": "1.1.0", "outcome": "updated"}
    sleeps = []

    async def sleep(delay):
        sleeps.append(delay)
        if len(sleeps) == 2:
            raise asyncio.CancelledError

    monkeypatch.setattr(commands.asyncio, "sleep", sleep)
    monkeypatch.setattr(macos_app, "update_app", Mock(return_value=status))
    report = AsyncMock()
    monkeypatch.setattr(client, "report_update", report)
    with pytest.raises(asyncio.CancelledError):
        await commands._macos_updates(state)
    assert sleeps == [60, 24 * 60 * 60]
    report.assert_awaited_once_with(state, status)


async def test_macos_update_reports_bounded_status_only_to_paired_deployment(monkeypatch, tmp_path, capsys):
    state = CompanionState("https://paired.example", "cmp_" + "1" * 24, "swbd_" + "K" * 43, (), str(tmp_path))
    report = {"current": "1.0.0", "target": "1.1.0", "outcome": "rolled_back"}
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(303, headers={"Location": "https://elsewhere.example/"})

    construct = httpx.AsyncClient
    monkeypatch.setattr(client.httpx, "AsyncClient", lambda **kwargs: construct(
        **kwargs, transport=httpx.MockTransport(respond),
    ))
    await client.report_update(state, report)
    request, = requests
    assert str(request.url) == "https://paired.example/companion/update-status"
    assert request.headers["Authorization"] == f"Bearer {state.device_key}"
    assert json.loads(request.content) == report
    assert state.device_key not in capsys.readouterr().out


async def test_macos_update_retries_temporary_reporting_failure(monkeypatch, tmp_path, capsys):
    state = CompanionState("https://paired.example", "cmp_" + "1" * 24, "swbd_" + "K" * 43, (), str(tmp_path))
    report = {"current": "1.0.0", "target": "1.1.0", "outcome": "updated"}
    responses = iter((503, 429, 200))
    construct = httpx.AsyncClient
    monkeypatch.setattr(client.httpx, "AsyncClient", lambda **kwargs: construct(
        **kwargs, transport=httpx.MockTransport(lambda request: httpx.Response(next(responses))),
    ))
    sleep = AsyncMock()
    monkeypatch.setattr(client.asyncio, "sleep", sleep)
    await client.report_update(state, report)
    assert [call.args for call in sleep.await_args_list] == [(30,), (120,)]
    assert not capsys.readouterr().out
