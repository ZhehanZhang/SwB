import json
import os
import stat
from types import SimpleNamespace

import pytest

from switchboard.companion.caps import _ade_manifest
from switchboard.companion.caps._ade_manifest import drivers

pytestmark = pytest.mark.skipif(os.name != "posix", reason="UID and mode checks require POSIX")


@pytest.fixture
def user_manifest(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    directory = tmp_path / "swb" / "ade"
    directory.mkdir(mode=0o700, parents=True)
    path = directory / "sample.json"
    path.write_text(json.dumps({
        "name": "sample-ade",
        "available": {"argv": ["sample-cli", "version"]},
        "list": {"argv": ["sample-cli", "list"], "sessions": "", "id": "id", "name": "name",
                 "dir": "dir", "state": "state", "states": {}},
        "send": {"argv": ["sample-cli", "send", "{session}"], "stdin": "text"},
    }))
    path.chmod(0o600)
    return path


@pytest.mark.parametrize(("part", "mode", "message"), [
    ("directory", 0o750, "0700"),
    ("file", 0o640, "0600"),
])
def test_user_manifest_requires_private_modes(user_manifest, part, mode, message):
    assert "sample-ade" in drivers()[0]
    (user_manifest.parent if part == "directory" else user_manifest).chmod(mode)
    loaded, errors = drivers()
    assert "sample-ade" not in loaded
    assert message in errors["config" if part == "directory" else user_manifest.name]
    assert {"orca", "paseo"} <= loaded.keys()


@pytest.mark.parametrize(("is_part", "error_key"), [(stat.S_ISDIR, "config"), (stat.S_ISREG, "sample.json")])
def test_user_manifest_requires_current_uid(user_manifest, monkeypatch, is_part, error_key):
    fstat = os.fstat

    def foreign_owner(fd):
        metadata = fstat(fd)
        if is_part(metadata.st_mode):
            return SimpleNamespace(st_mode=metadata.st_mode, st_uid=metadata.st_uid + 1)
        return metadata

    monkeypatch.setattr(_ade_manifest, "os", SimpleNamespace(**{**vars(os), "fstat": foreign_owner}))
    loaded, errors = drivers()
    assert "sample-ade" not in loaded
    assert "you own" in errors[error_key]


def test_user_manifest_refuses_a_symlink_even_to_a_private_file(user_manifest, tmp_path):
    target = tmp_path / "outside.json"
    user_manifest.rename(target)
    user_manifest.symlink_to(target)
    loaded, errors = drivers()
    assert "sample-ade" not in loaded
    assert "unreadable" in errors[user_manifest.name]
