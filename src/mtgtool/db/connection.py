"""SQLite connection helper and schema migrations (docs/02-database.md)."""

from __future__ import annotations

import re
import sqlite3
from importlib import resources
from pathlib import Path

SCHEMA_RESOURCE = "schema.sql"
BASE_SCHEMA_VERSION = 1  # schema.sql creates version 1; migrations/NNN_*.sql add N >= 2
_MIGRATION_RE = re.compile(r"^(?P<n>\d{3})_.+\.sql$")


def _package_files() -> resources.abc.Traversable:
    return resources.files("mtgtool.db")


def _migrations() -> list[tuple[int, str]]:
    """Return ``(version, sql)`` for every migration file, ordered by version."""
    folder = _package_files() / "migrations"
    found: list[tuple[int, str]] = []
    if folder.is_dir():
        for entry in folder.iterdir():
            match = _MIGRATION_RE.match(entry.name)
            if match:
                found.append((int(match["n"]), entry.read_text(encoding="utf-8")))
    return sorted(found)


def latest_schema_version() -> int:
    """Highest schema version known to this build."""
    return max([BASE_SCHEMA_VERSION, *(n for n, _ in _migrations())])


def schema_version(conn: sqlite3.Connection) -> int:
    """Current ``PRAGMA user_version``."""
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def migrate(conn: sqlite3.Connection) -> int:
    """Create the schema on a fresh DB and apply pending migrations in order.

    Returns the resulting schema version.
    """
    version = schema_version(conn)
    if version == 0:
        conn.executescript(_package_files().joinpath(SCHEMA_RESOURCE).read_text(encoding="utf-8"))
        version = BASE_SCHEMA_VERSION
        conn.execute(f"PRAGMA user_version = {version}")
    for number, sql in _migrations():
        if number <= version:
            continue
        # executescript commits implicitly; wrap each migration in its own transaction.
        conn.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
        version = number
    return version


def open_db(path: str | Path, *, create: bool = True) -> sqlite3.Connection:
    """Open (and migrate) the database with WAL and foreign keys enabled."""
    db_path = Path(path)
    if str(db_path) != ":memory:":
        if not db_path.exists() and not create:
            raise FileNotFoundError(f"database not found: {db_path}")
        db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    migrate(conn)
    return conn
