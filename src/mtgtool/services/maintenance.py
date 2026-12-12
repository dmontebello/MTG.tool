"""Database maintenance: migrate, backup, restore (docs/10 §6-7)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from mtgtool.config import Config, db_path
from mtgtool.db.connection import latest_schema_version, open_db
from mtgtool.platform import documents_dir, to_local_path
from mtgtool.services.errors import ServiceError

BACKUP_PREFIX = "backup-"
BACKUP_STAMP = "%Y%m%d-%H%M"


@dataclass(frozen=True, slots=True)
class MigrationResult:
    path: Path
    before: int
    after: int
    latest: int


@dataclass(frozen=True, slots=True)
class RestoreResult:
    source: Path
    target: Path
    previous: Path | None


def database_path(cfg: Config, db: Path | None) -> Path:
    return db if db is not None else db_path(cfg)


def default_backup_path() -> Path:
    """``Documents/MTGtool/backup-<stamp>.sqlite``."""
    return (
        documents_dir()
        / "MTGtool"
        / f"{BACKUP_PREFIX}{datetime.now().strftime(BACKUP_STAMP)}.sqlite"
    )


def _read_version(path: Path) -> int:
    if not path.exists():
        return 0
    conn = sqlite3.connect(str(path))
    try:
        return int(conn.execute("PRAGMA user_version").fetchone()[0])
    finally:
        conn.close()


def migrate(cfg: Config, db: Path | None) -> MigrationResult:
    """Create the schema or apply pending migrations (data is never touched)."""
    path = database_path(cfg, db)
    before = _read_version(path)
    conn = open_db(path)
    after = int(conn.execute("PRAGMA user_version").fetchone()[0])
    conn.close()
    return MigrationResult(path, before, after, latest_schema_version())


def backup_database(source: Path, dest: Path) -> Path:
    """Consistent copy of a SQLite DB using the online backup API."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(str(source))
    dst = sqlite3.connect(str(dest))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return dest


def backup(cfg: Config, db: Path | None, dest: str | None) -> Path:
    """Copy the database to ``dest`` (default: Documents\\MTGtool); returns the file written."""
    source = database_path(cfg, db)
    if not source.exists():
        raise ServiceError(f"database not found: {source}")
    target = to_local_path(dest) if dest else default_backup_path()
    return backup_database(source, target)


def check_backup(file: str) -> Path:
    """Validate a backup file (exists, SQLite, integrity ok, schema not newer than this build)."""
    source = to_local_path(file)
    if not source.exists():
        raise ServiceError(f"file not found: {source}")
    check = sqlite3.connect(str(source))
    try:
        ok = check.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        version = int(check.execute("PRAGMA user_version").fetchone()[0])
    except sqlite3.DatabaseError as exc:
        raise ServiceError(f"not a SQLite database: {exc}") from exc
    finally:
        check.close()
    if not ok or version > latest_schema_version():
        raise ServiceError(f"unusable backup (integrity ok={ok}, schema v{version})")
    return source


def restore_database(backup_file: Path, target: Path) -> Path | None:
    """Replace ``target`` with ``backup_file``; the previous DB is kept as ``*.pre-restore-*``."""
    safety: Path | None = None
    if target.exists():
        safety = target.with_name(
            f"{target.name}.pre-restore-{datetime.now().strftime(BACKUP_STAMP)}"
        )
        backup_database(target, safety)
        for suffix in ("", "-wal", "-shm"):
            target.with_name(target.name + suffix).unlink(missing_ok=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    backup_database(backup_file, target)
    return safety


def restore(cfg: Config, db: Path | None, source: Path) -> RestoreResult:
    target = database_path(cfg, db)
    safety = restore_database(source, target)
    open_db(target).close()
    return RestoreResult(source, target, safety)
