from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import stat
import tarfile
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile, TemporaryDirectory

from . import __version__
from .config import DEFAULT_BACKUP_KEEP, DEFAULT_BACKUP_MAX_AGE_DAYS, INSTANCE_CONFIG, INSTANCE_DB, LEGACY_INSTANCE_DB
from .sealed import check_sealed_keys

DATABASES = (INSTANCE_DB, "slack.db")
LEGACY_DB = "capy-bridge.db"
KEY_FILES = ("block-secrets-key", "claim-key", "files-key", "mcp-events.key", "form-secret", "owner-key", "routine-key")
DATA_FILES = (*KEY_FILES, "memory-git-known_hosts")
DATA_TREES = ("memory-git", "bot-identities", "files")
INSTANCE_FILES = (INSTANCE_CONFIG.as_posix(), ".env")
MANIFEST = "manifest.json"
SCHEMA_VERSION_KEY = "schema.swb_version"
SCHEMA_GENERATION_KEY = "schema.generation"
BACKUP_STAMP = r"[0-9]{8}T[0-9]{6}(?:[0-9]{6})?Z"
log = logging.getLogger(__name__)


class BackupError(ValueError):
    pass


def release_version(version: str) -> tuple[int, ...]:
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+){1,2})(?:(?:a|b|rc)[0-9]+)?(?:\.post[0-9]+)?(?:\.dev[0-9]+)?(?:\+[a-zA-Z0-9._-]+)?", version)
    return tuple(map(int, match[1].split("."))) if match else ()


def database_stamp(db: sqlite3.Connection) -> tuple[str | None, int]:
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'settings'").fetchone():
        return None, 0
    settings = dict(db.execute("SELECT key, value FROM settings WHERE key IN (?, ?)",
                               (SCHEMA_VERSION_KEY, SCHEMA_GENERATION_KEY)))
    return settings.get(SCHEMA_VERSION_KEY), int(settings.get(SCHEMA_GENERATION_KEY, 0))


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def _retention_candidates(directory: Path, pattern: str) -> list[tuple[datetime, Path, str]]:
    if directory.is_symlink():
        return []
    paths = []
    for path in directory.iterdir() if directory.is_dir() else ():
        if not (match := re.fullmatch(pattern, path.name)):
            continue
        stamp = match["stamp"]
        try:
            created = datetime.strptime(stamp, "%Y%m%dT%H%M%SZ" if len(stamp) == 16 else "%Y%m%dT%H%M%S%fZ")
            mode = path.stat(follow_symlinks=False).st_mode
        except (FileNotFoundError, ValueError):
            continue
        if stat.S_ISREG(mode):
            paths.append((created.replace(tzinfo=timezone.utc), path, match["kind"]))
    return sorted(paths, reverse=True)


def prune_database_backups(db_path: Path, *, keep: int = DEFAULT_BACKUP_KEEP,
                           max_age_days: int = DEFAULT_BACKUP_MAX_AGE_DAYS) -> None:
    """Limit automatic copies and age out regular pre-change copies by kind."""
    root = db_path.parent
    tree = root / "backups"
    stem = re.escape(db_path.name)
    try:
        if not tree.is_symlink():
            copies = _retention_candidates(tree / "auto", rf"{stem}\.pre-(?P<kind>.+)-(?P<stamp>{BACKUP_STAMP})")
            recognized = [path for _, path, version in copies if version == "unversioned" or release_version(version)]
            for path in recognized[max(1, keep):]:
                path.unlink(missing_ok=True)
        stems = f"{stem}|{re.escape(LEGACY_INSTANCE_DB)}" if db_path.name == INSTANCE_DB else stem
        copies = _retention_candidates(root, rf"(?:{stems})\.pre-(?P<kind>update|migration|swb)-(?P<stamp>{BACKUP_STAMP})")
        newest = set()
        now = datetime.now(timezone.utc)
        for created, path, kind in copies:
            if kind in newest and (now - created).total_seconds() / 86400 > max_age_days:
                path.unlink(missing_ok=True)
            newest.add(kind)
    except OSError as error:
        log.warning("Database backup retention needs attention (%s).", type(error).__name__)


def _read_database(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True)


def backup_database(db_path: Path, dest: Path) -> Path:
    """Copy an open or closed SQLite database to a new private file."""
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=dest.parent) as temporary:
        with closing(_read_database(db_path)) as source, closing(sqlite3.connect(temporary.name)) as copy:
            source.backup(copy)
            copy.execute("PRAGMA journal_mode=DELETE")
        os.fsync(temporary.fileno())
        dest.hardlink_to(temporary.name)
    return dest


def _private_copy(source: Path | str, dest: Path | str) -> None:
    with open(source, "rb") as original, os.fdopen(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as copy:
        shutil.copyfileobj(original, copy)
        copy.flush()
        os.fsync(copy.fileno())


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _paths(root: Path):
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise BackupError("Use regular files and folders in the snapshot.")
        yield path


def _write_manifest(root: Path, generation: int) -> None:
    files = {path.relative_to(root).as_posix(): _sha256(path) for path in _paths(root)
             if path.is_file() and path != root / MANIFEST}
    path = root / MANIFEST
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as file:
        json.dump({"version": __version__, "schema_generation": generation, "files": files}, file, indent=2)
        file.write("\n")


def snapshot_data_dir(data_dir: Path, dest_dir: Path) -> Path:
    """Save the data and its keys in a new private folder."""
    if any(dest_dir.resolve().is_relative_to((data_dir / name).resolve()) for name in DATA_TREES):
        raise BackupError("Save the snapshot outside the SwB mirror folders.")
    source = next((data_dir / name for name in (INSTANCE_DB, LEGACY_INSTANCE_DB, LEGACY_DB) if (data_dir / name).is_file()),
                  data_dir / INSTANCE_DB)
    if not source.is_file():
        raise BackupError(f"Find the SwB database in {data_dir} before you make a backup.")
    dest_dir.mkdir(mode=0o700, parents=True)
    try:
        db = backup_database(source, dest_dir / INSTANCE_DB)
        for name in DATABASES[1:]:
            if (data_dir / name).is_file():
                backup_database(data_dir / name, dest_dir / name)
        for name in DATA_FILES:
            path = data_dir / name
            if path.is_file():
                _private_copy(path, dest_dir / name)
        for name in DATA_TREES:
            root = data_dir / name
            if root.is_dir() and not root.is_symlink():
                target = dest_dir / name
                target.mkdir(mode=0o700)
                for path in _paths(root):
                    if name == "memory-git" and ".git" in path.relative_to(root).parts and (
                        path.suffix == ".lock" or path.name.startswith(("tmp_obj_", "tmp_pack_"))
                    ):
                        continue
                    dest = target / path.relative_to(root)
                    if path.is_dir():
                        dest.mkdir(mode=0o700)
                    else:
                        _private_copy(path, dest)
        with closing(_read_database(db)) as copy:
            check_sealed_keys(copy, dest_dir)
            _, generation = database_stamp(copy)
        _write_manifest(dest_dir, generation)
    except BaseException:
        shutil.rmtree(dest_dir)
        raise
    return dest_dir


def _allowed_path(name: str, *, directory: bool = False) -> bool:
    path = PurePosixPath(name)
    if not path.parts or path.as_posix() != name or path.is_absolute() or "\\" in name or ".." in path.parts:
        return False
    if path.parts[0] in DATA_TREES:
        return directory or len(path.parts) > 1
    if directory:
        return path == PurePosixPath(INSTANCE_CONFIG.parent.as_posix())
    return name in (MANIFEST, LEGACY_INSTANCE_DB, *DATABASES, *DATA_FILES, *INSTANCE_FILES)


def _verify_snapshot(root: Path) -> dict:
    if (root / MANIFEST).is_symlink():
        raise BackupError("Use a snapshot with a valid manifest.")
    try:
        manifest = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
        version, generation, files = manifest["version"], manifest["schema_generation"], manifest["files"]
        if not isinstance(version, str) or type(generation) is not int or generation < 0 or not isinstance(files, dict):
            raise ValueError
        if INSTANCE_DB not in files and LEGACY_INSTANCE_DB not in files:
            raise ValueError
    except (FileNotFoundError, KeyError, TypeError, ValueError):
        raise BackupError("Use a snapshot with a valid manifest.") from None
    running, archived = release_version(__version__), release_version(version)
    if archived[:1] > running[:1] and running:
        raise BackupError("Upgrade SwB to the archive's major version before you restore it.")
    if not archived and version != __version__:
        raise BackupError("Use a snapshot with a valid SwB version.")
    actual = set()
    for path in _paths(root):
        name = path.relative_to(root).as_posix()
        if name == MANIFEST:
            continue
        if not _allowed_path(name, directory=path.is_dir()):
            raise BackupError("Use a snapshot with supported file paths.")
        if path.is_file():
            actual.add(name)
            if _sha256(path) != files.get(name):
                raise BackupError("The snapshot file checksums must match the manifest.")
    if actual != files.keys():
        raise BackupError("The snapshot file list must match the manifest.")
    return manifest


@contextmanager
def _install_files(root: Path, sources: dict[str, Path | None]):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root, prefix=".restore-") as directory:
        staging = Path(directory)
        pending = []
        for i, (name, source) in enumerate(sources.items()):
            dest = root / name
            original = staging / f"old-{i}"
            replacement = staging / f"new-{i}" if source is not None else None
            if replacement is not None:
                if source.is_dir():
                    shutil.copytree(source, replacement, copy_function=_private_copy)
                else:
                    _private_copy(source, replacement)
            if dest.is_dir() and not dest.is_symlink() and (name not in DATA_TREES):
                raise BackupError("Use a restore folder with regular files at the SwB file paths.")
            pending.append((dest, original, replacement))
        changes = []
        try:
            for dest, original, replacement in pending:
                present = os.path.lexists(dest)
                moved = present and (replacement is None or dest.is_dir() and not dest.is_symlink())
                if moved:
                    os.replace(dest, original)
                    changes.append((dest, original))
                elif present:
                    os.link(dest, original, follow_symlinks=False)
                if replacement is not None:
                    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    os.replace(replacement, dest)
                    if not moved:
                        changes.append((dest, original if present else None))
            yield
        except BaseException:
            for dest, original in reversed(changes):
                if dest.is_dir() and not dest.is_symlink():
                    shutil.rmtree(dest)
                if original is not None:
                    os.replace(original, dest)
                else:
                    dest.unlink(missing_ok=True)
            raise


def restore_data_dir(snapshot_dir: Path, data_dir: Path) -> None:
    """Install a verified snapshot in a stopped instance."""
    manifest = _verify_snapshot(snapshot_dir)
    instance_db = snapshot_dir / (INSTANCE_DB if INSTANCE_DB in manifest["files"] else LEGACY_INSTANCE_DB)
    with closing(_read_database(instance_db)) as database:
        check_sealed_keys(database, snapshot_dir)
        stamped_version, generation = database_stamp(database)
    if generation != manifest["schema_generation"]:
        raise BackupError("The database schema generation must match the manifest.")
    running, stamped = release_version(__version__), release_version(stamped_version or "")
    if running and stamped[:1] > running[:1]:
        raise BackupError("Upgrade SwB to the database's major version before you restore it.")
    sources: dict[str, Path | None] = {}
    for database in (LEGACY_DB, LEGACY_INSTANCE_DB, *DATABASES):
        for suffix in ("-wal", "-shm", "-journal"):
            sources[database + suffix] = None
    sources[LEGACY_DB] = sources[LEGACY_INSTANCE_DB] = None
    for name in (*DATA_FILES, *DATA_TREES, *reversed(DATABASES)):
        source = instance_db if name == INSTANCE_DB else snapshot_dir / name
        sources[name] = source if source.exists() else None
    with _install_files(data_dir, sources):
        pass
    if (data_dir / INSTANCE_DB).is_file() and not os.path.lexists(data_dir / LEGACY_INSTANCE_DB):
        os.symlink(INSTANCE_DB, data_dir / LEGACY_INSTANCE_DB)


def write_archive(data_dir: Path, out: Path, instance_files: dict[str, Path]) -> Path:
    if any(out.resolve().is_relative_to((data_dir / name).resolve()) for name in DATA_TREES):
        raise BackupError("Save the archive outside the SwB mirror folders.")
    out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as temp, NamedTemporaryFile(dir=out.parent) as archive:
        snapshot = snapshot_data_dir(data_dir, Path(temp) / "snapshot")
        if instance_files:
            with closing(_read_database(snapshot / INSTANCE_DB)) as db:
                _, generation = database_stamp(db)
            for name, path in instance_files.items():
                if path.is_file():
                    target = snapshot / name
                    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    _private_copy(path, target)
            _write_manifest(snapshot, generation)
        with tarfile.open(fileobj=archive, mode="w:gz") as tar:
            for path in _paths(snapshot):
                tar.add(path, arcname=path.relative_to(snapshot).as_posix(), recursive=False)
        archive.flush()
        os.fsync(archive.fileno())
        out.hardlink_to(archive.name)
    return out


def restore_archive(archive: Path, data_dir: Path, instance_dir: Path, *, force: bool) -> None:
    if not force and any(os.path.lexists(data_dir / name) for name in (LEGACY_DB, LEGACY_INSTANCE_DB, *DATABASES)):
        raise BackupError("Choose an empty data folder or use --force to replace the database.")
    with TemporaryDirectory() as temp:
        snapshot = Path(temp)
        try:
            with tarfile.open(archive, "r:gz") as tar:
                seen = set()
                for member in tar:
                    name = member.name
                    if name in seen or not (member.isdir() or member.isfile()) or not _allowed_path(name, directory=member.isdir()):
                        raise BackupError("Use an archive with regular SwB files and folders.")
                    seen.add(name)
                    target = snapshot / name
                    if member.isdir():
                        target.mkdir(mode=0o700, parents=True, exist_ok=True)
                    else:
                        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                        with tar.extractfile(member) as source, os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as dest:
                            shutil.copyfileobj(source, dest)
        except (tarfile.TarError, EOFError):
            raise BackupError("Use a valid SwB backup archive.") from None
        manifest = _verify_snapshot(snapshot)
        instance_files = {name: snapshot / name for name in INSTANCE_FILES if name in manifest["files"]}
        if not force and any(os.path.lexists(instance_dir / name) for name in instance_files):
            raise BackupError("Choose an empty instance folder or use --force to replace its config files.")
        if instance_files:
            with _install_files(instance_dir, instance_files):
                restore_data_dir(snapshot, data_dir)
        else:
            restore_data_dir(snapshot, data_dir)
