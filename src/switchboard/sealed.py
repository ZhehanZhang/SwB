from __future__ import annotations

import base64
import os
from collections.abc import Callable
from pathlib import Path
from sqlite3 import Connection
from tempfile import NamedTemporaryFile
from typing import TYPE_CHECKING

from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import ConfigError

if TYPE_CHECKING:
    from .store import Store

SEALED = {
    "block-secrets-key": ("block_secrets", "block, name, sealed", ""),
    "claim-key": ("secrets", "sealed", " WHERE sealed IS NOT NULL"),
    "files-key": ("files", "id, sealed_key", ""),
    "mcp-events.key": ("mcp_event_subscriptions", "id, secret, previous_secret", " WHERE length(secret) > 0 OR previous_secret IS NOT NULL"),
    "routine-key": ("routines", "token", ""),
}
CIPHER_ERRORS = (InvalidTag, InvalidToken, ValueError, TypeError)
CLAIM_SEALED = (
    ("agent_secrets", "sealed", ""),
    ("registrations", "result AS sealed", " WHERE kind = 'pairing' AND typeof(result) = 'blob'"),
)


def _sources(name: str) -> tuple[tuple[str, str, str], ...]:
    return (SEALED[name], *CLAIM_SEALED) if name == "claim-key" else (SEALED[name],)


def _has_source(db: Connection, table: str, tables: set[str]) -> bool:
    return table in tables and (table != "registrations" or any(row[1] == "result" for row in db.execute("PRAGMA table_info(registrations)")))


def _rows(store: Store, name: str):
    rows = []
    with store._lock:
        tables = _tables(store.db)
        for table, columns, where in _sources(name):
            if _has_source(store.db, table, tables):
                rows.extend(store.q(f"SELECT {columns} FROM {table}{where}"))
    return rows


def _require_key(db: Connection, path: Path, tables: set[str]) -> None:
    for table, _, where in _sources(path.name):
        if _has_source(db, table, tables) and db.execute(f"SELECT 1 FROM {table}{where} LIMIT 1").fetchone():
            raise ConfigError(f"Missing {path.name} in {path.parent}. Restore the original key file and start SwB again.")


def _tables(db: Connection) -> set[str]:
    return {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def check_sealed_keys(db: Connection, data_dir: Path) -> None:
    tables = _tables(db)
    for name in SEALED:
        path = data_dir / name
        if not path.is_file():
            _require_key(db, path, tables)


def key_material(store: Store, path: Path, generate: Callable[[], bytes]) -> bytes:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        with store._lock:
            _require_key(store.db, path, _tables(store.db))
    with NamedTemporaryFile(dir=path.parent) as temp:
        temp.write(generate())
        temp.flush()
        os.fsync(temp.fileno())
        try:
            path.hardlink_to(temp.name)
        except FileExistsError:
            pass
    return path.read_bytes()


def block_aad(block: str, name: str) -> bytes:
    return f"switchboard-block-secret:{block}:{name}".encode()


def file_aad(file_id: str) -> bytes:
    return f"swb-file-key:{file_id}".encode()


def open_aes(cipher: AESGCM, sealed: bytes, aad: bytes) -> bytes:
    return cipher.decrypt(sealed[:12], sealed[12:], aad)


def sealed_problems(store: Store, data_dir: Path) -> list[str]:
    problems = []
    for name in SEALED:
        rows = _rows(store, name)
        if not rows:
            continue
        try:
            material = (data_dir / name).read_bytes()
            if name == "claim-key":
                fernet = Fernet(material)
                for row in rows:
                    fernet.decrypt(row["sealed"]).decode()
            else:
                cipher = AESGCM(material)
                for row in rows:
                    if name == "block-secrets-key":
                        open_aes(cipher, base64.b64decode(row["sealed"]), block_aad(row["block"], row["name"])).decode()
                    elif name == "files-key":
                        open_aes(cipher, row["sealed_key"], file_aad(row["id"]))
                    elif name == "mcp-events.key":
                        if row["secret"]:
                            open_aes(cipher, row["secret"], row["id"].encode())
                        if row["previous_secret"] is not None:
                            open_aes(cipher, row["previous_secret"], row["id"].encode())
                    else:
                        open_aes(cipher, base64.b64decode(row["token"]), b"routine").decode()
        except (OSError, *CIPHER_ERRORS):
            problems.append(f"SwB has unreadable stored credentials. Restore the original {name} file and restart SwB.")
    return problems
