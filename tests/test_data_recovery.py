import re
import sqlite3
import stat
from contextlib import closing

import pytest
from cryptography.fernet import Fernet
from starlette.testclient import TestClient

from conftest import STATIC_KEY, call, payload
from switchboard import cli, store
from switchboard.app import create_app
from switchboard.backup import SCHEMA_GENERATION_KEY, SCHEMA_VERSION_KEY, database_stamp
from switchboard.chat.claims import Claims
from switchboard.config import INSTANCE_DB, ConfigError
from switchboard.core import Switchboard
from switchboard.store import Store

ENV = {"SWB_KEY_OWNER": STATIC_KEY}
FAKE = "fake-only-stored-credential"


def _save_sealed(core, key):
    if key == "claim-key":
        core.claims.save_secret("TEST_TOKEN", FAKE)
    elif key == "block-secrets-key":
        Claims(core, "disabled").put("test_token", FAKE, "owner")
    elif key == "mcp-events.key":
        events = core.blocks["mcp"].events
        core.store.x(
            "INSERT INTO mcp_event_subscriptions(id, source, kind, client_id, trust, mailbox, name, arguments, url, "
            "secret, refresh_before, created_at, updated_at, verified_at) "
            "VALUES ('test', 'owner', 'key', 'test', 'owner', 'owner', 'test', '{}', 'https://example.test', ?, 0, 0, 0, 0)",
            (events._seal("test", FAKE.encode()),),
        )
    else:
        core.store.x("CREATE TABLE routines (token TEXT)")
        (core.data_dir / key).write_bytes(b"fake routine key")
        core.store.x("INSERT INTO routines VALUES ('sealed routine token')")


@pytest.mark.parametrize("key", ["claim-key", "block-secrets-key", "mcp-events.key", "routine-key"])
async def test_startup_refuses_to_replace_missing_key_for_a_sealed_row(tmp_path, key):
    core = Switchboard(data_dir=tmp_path, env=ENV)
    _save_sealed(core, key)
    await core.aclose()
    path = tmp_path / key
    path.unlink()
    with pytest.raises(ConfigError, match=rf"Missing {re.escape(key)} in {re.escape(str(tmp_path))}"):
        Switchboard(data_dir=tmp_path, env=ENV)
    assert not path.exists()


def test_serve_reports_one_clear_missing_key_error(tmp_path, monkeypatch, capsys):
    data = tmp_path / "data"
    with TestClient(create_app(Switchboard(data_dir=data, env=ENV))) as client:
        _save_sealed(client.app.starlette.state.core, "claim-key")
    (data / "claim-key").unlink()
    monkeypatch.setenv("SWB_DATA_DIR", str(data))
    with pytest.raises(SystemExit) as stopped:
        cli.main(["serve", "--dir", str(tmp_path)])
    assert stopped.value.code == 2
    assert capsys.readouterr().err.splitlines() == [
        f"swb: Missing claim-key in {data}. Restore the original key file and start SwB again."
    ]


@pytest.mark.parametrize("key, replacement", [
    ("claim-key", Fernet.generate_key()),
    ("claim-key", b"malformed-claim-key"),
    ("block-secrets-key", b"X" * 32),
    ("mcp-events.key", b"X" * 32),
    ("mcp-events.key", b"malformed-event-key"),
])
def test_mcp_and_cli_status_report_unreadable_sealed_values(tmp_path, key, replacement):
    with TestClient(create_app(Switchboard(data_dir=tmp_path, env=ENV))) as client:
        _save_sealed(client.app.starlette.state.core, key)
    (tmp_path / key).write_bytes(replacement)
    with TestClient(create_app(Switchboard(data_dir=tmp_path, env=ENV))) as client:
        status = payload(call(client, STATIC_KEY, "switchboard_status", {}))
        assert status["status"] == "degraded"
        [problem] = [message for message in status["problems"] if key in message]
        display = cli._display("switchboard_status", status)
        assert problem in display
        assert FAKE not in display
        assert client.get("/healthz").json()["status"] == "degraded"


def test_keys_for_an_empty_store_can_be_recreated(tmp_path):
    with TestClient(create_app(Switchboard(data_dir=tmp_path, env=ENV))) as client:
        assert client.app.starlette.state.core.blocks["mcp"].events.cipher is not None
    for key in ("claim-key", "mcp-events.key"):
        (tmp_path / key).unlink()
    with TestClient(create_app(Switchboard(data_dir=tmp_path, env=ENV))) as client:
        _save_sealed(client.app.starlette.state.core, "block-secrets-key")
        assert client.app.starlette.state.core.blocks["mcp"].events.cipher is not None
        assert all((tmp_path / key).is_file() for key in ("claim-key", "mcp-events.key", "block-secrets-key"))


def _stamp(path, version, generation):
    db = Store(path)
    with closing(db.db):
        db.x("UPDATE settings SET value = ? WHERE key = ?", (version, SCHEMA_VERSION_KEY))
        db.x("UPDATE settings SET value = ? WHERE key = ?", (str(generation), SCHEMA_GENERATION_KEY))


def test_pre_migration_backup_contains_unmigrated_schema(tmp_path, monkeypatch):
    path = tmp_path / INSTANCE_DB
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE projects (slug TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', "
                   "links TEXT NOT NULL DEFAULT '{}', created_at REAL NOT NULL, updated_at REAL NOT NULL, archived_at REAL)")
        db.execute("INSERT INTO projects (slug, name, created_at, updated_at) VALUES ('saved', 'Saved project', 1, 1)")
        db.commit()
    monkeypatch.setattr(store, "__version__", "1.0.1")
    db = Store(path)
    with closing(db.db):
        assert database_stamp(db.db) == ("1.0.1", store.SCHEMA_GENERATION)
        assert "private" in {row[1] for row in db.q("PRAGMA table_info(projects)")}
    [backup] = (tmp_path / "backups/auto").glob(f"{INSTANCE_DB}.pre-unversioned-*")
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    with closing(sqlite3.connect(backup)) as snapshot:
        assert database_stamp(snapshot) == (None, 0)
        assert "private" not in {row[1] for row in snapshot.execute("PRAGMA table_info(projects)")}
        assert snapshot.execute("SELECT name FROM projects").fetchone() == ("Saved project",)
    Store(path).close()
    assert list((tmp_path / "backups/auto").iterdir()) == [backup]


def test_backup_rotation_stays_in_auto_folder(tmp_path, monkeypatch):
    path = tmp_path / INSTANCE_DB
    outside = tmp_path / f"backups/{INSTANCE_DB}.pre-user"
    outside.parent.mkdir()
    outside.write_bytes(b"keep")
    other_file = tmp_path / "backups/auto/unrelated"
    other_file.parent.mkdir()
    other_file.write_bytes(b"keep")
    for patch in range(5):
        monkeypatch.setattr(store, "__version__", f"1.0.{patch}")
        Store(path, backup_keep=3).close()
    copies = list((tmp_path / "backups/auto").glob(f"{INSTANCE_DB}.pre-*"))
    assert sorted(copy.name.split("-")[1] for copy in copies) == ["1.0.1", "1.0.2", "1.0.3"]
    assert outside.read_bytes() == other_file.read_bytes() == b"keep"


def test_major_downgrade_refuses_before_backup_or_stamp(tmp_path, monkeypatch):
    path = tmp_path / INSTANCE_DB
    _stamp(path, "2.0.0", 2)
    monkeypatch.setattr(store, "__version__", "1.0.1")
    with pytest.raises(ConfigError, match="The database uses SwB 2.0.0"):
        Store(path)
    assert not (tmp_path / "backups").exists()
    with closing(sqlite3.connect(path)) as db:
        assert database_stamp(db) == ("2.0.0", 2)


@pytest.mark.parametrize("newer", ["1.0.2", "1.1.0"])
def test_minor_or_patch_downgrade_warns_and_keeps_generation(tmp_path, monkeypatch, caplog, newer):
    path = tmp_path / INSTANCE_DB
    _stamp(path, newer, 3)
    monkeypatch.setattr(store, "__version__", "1.0.1")
    db = Store(path)
    with closing(db.db):
        assert database_stamp(db.db) == ("1.0.1", 3)
    assert f"The database uses SwB {newer}. This server uses SwB 1.0.1." in caplog.text
    [backup] = (tmp_path / "backups/auto").glob(f"{INSTANCE_DB}.pre-{newer}-*")
    with closing(sqlite3.connect(backup)) as snapshot:
        assert database_stamp(snapshot) == (newer, 3)
