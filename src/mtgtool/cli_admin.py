"""Maintenance commands: ``db migrate|backup|restore`` and ``config set-token`` (docs/10 §6-7)."""

from __future__ import annotations

import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Annotated

import typer

from mtgtool.cli_common import DbOption, JsonOption, emit_json, err, load_cfg, out
from mtgtool.config import Config, data_dir, db_path
from mtgtool.db.connection import latest_schema_version, open_db
from mtgtool.platform import to_local_path, windows_documents_dir
from mtgtool.secrets import SecretsError, delete_secret, set_secret

db_app = typer.Typer(help="Database maintenance.", no_args_is_help=True)
config_app = typer.Typer(help="Local configuration and secrets.", no_args_is_help=True)

BACKUP_PREFIX = "backup-"
BACKUP_STAMP = "%Y%m%d-%H%M"
DEFAULT_TOKEN_NAME = "CARDTRADER_TOKEN"


def _db(cfg: Config, db: Path | None) -> Path:
    return db if db is not None else db_path(cfg)


def default_backup_path(cfg: Config) -> Path:
    """``Documents/MTGtool/backup-<stamp>.sqlite`` (Windows side in WSL), else under data dir."""
    folder = windows_documents_dir()
    base = folder / "MTGtool" if folder else data_dir(cfg) / "backups"
    return base / f"{BACKUP_PREFIX}{datetime.now().strftime(BACKUP_STAMP)}.sqlite"


def _read_version(path: Path) -> int:
    if not path.exists():
        return 0
    conn = sqlite3.connect(str(path))
    try:
        return int(conn.execute("PRAGMA user_version").fetchone()[0])
    finally:
        conn.close()


@db_app.command("migrate")
def migrate_cmd(db: DbOption = None, json_: JsonOption = False) -> None:
    """Create the schema or apply pending migrations (data is never touched)."""
    cfg = load_cfg()
    path = _db(cfg, db)
    before = _read_version(path)
    conn = open_db(path)
    after = int(conn.execute("PRAGMA user_version").fetchone()[0])
    conn.close()
    if json_:
        emit_json({"path": str(path), "from": before, "to": after})
    else:
        out.print(
            f"database {path}: schema v{before} → v{after} (latest v{latest_schema_version()})"
        )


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


@db_app.command("backup")
def backup_cmd(
    dest: Annotated[
        str | None, typer.Argument(help="Destination file (default: see docs/10 §7).")
    ] = None,
    db: DbOption = None,
) -> None:
    """Copy the database to ``DEST`` (consistent, safe while the DB is in use)."""
    cfg = load_cfg()
    source = _db(cfg, db)
    if not source.exists():
        err.print(f"[red]database not found:[/red] {source}")
        raise typer.Exit(code=1)
    target = to_local_path(dest) if dest else default_backup_path(cfg)
    backup_database(source, target)
    out.print(f"backup written: {target}", highlight=False)


def restore_database(backup: Path, target: Path) -> Path | None:
    """Replace ``target`` with ``backup``; the previous DB is kept as ``*.pre-restore-*``."""
    safety: Path | None = None
    if target.exists():
        safety = target.with_name(
            f"{target.name}.pre-restore-{datetime.now().strftime(BACKUP_STAMP)}"
        )
        backup_database(target, safety)
        for suffix in ("", "-wal", "-shm"):
            target.with_name(target.name + suffix).unlink(missing_ok=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    backup_database(backup, target)
    return safety


@db_app.command("restore")
def restore_cmd(
    file: Annotated[str, typer.Argument(help="Backup file to restore.")],
    yes: Annotated[bool, typer.Option("--yes", help="Do not ask for confirmation.")] = False,
    db: DbOption = None,
) -> None:
    """Replace the database with a backup (asks for confirmation)."""
    cfg = load_cfg()
    source = to_local_path(file)
    target = _db(cfg, db)
    if not source.exists():
        err.print(f"[red]file not found:[/red] {source}")
        raise typer.Exit(code=1)
    check = sqlite3.connect(str(source))
    try:
        ok = check.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        version = int(check.execute("PRAGMA user_version").fetchone()[0])
    except sqlite3.DatabaseError as exc:
        err.print(f"[red]not a SQLite database:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    finally:
        check.close()
    if not ok or version > latest_schema_version():
        err.print(f"[red]unusable backup[/red] (integrity ok={ok}, schema v{version})")
        raise typer.Exit(code=1)
    if not yes and not typer.confirm(f"Replace {target} with {source}?"):
        raise typer.Exit(code=1)
    safety = restore_database(source, target)
    conn = open_db(target)
    conn.close()
    out.print(f"restored {source} → {target}", highlight=False)
    if safety:
        out.print(f"previous database kept at {safety}", highlight=False)


@config_app.command("set-token")
def set_token_cmd(
    name: Annotated[str, typer.Option("--name", help="Secret name.")] = DEFAULT_TOKEN_NAME,
    stdin: Annotated[bool, typer.Option("--stdin", help="Read the value from stdin.")] = False,
) -> None:
    """Store a secret (default: the CardTrader token) in the OS credential store (keyring)."""
    value = sys.stdin.readline().strip() if stdin else typer.prompt(name, hide_input=True)
    if not value:
        err.print("[red]empty value: nothing saved[/red]")
        raise typer.Exit(code=1)
    try:
        set_secret(name, value)
    except SecretsError as exc:
        err.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc
    out.print(f"{name} saved in the credential store (service MTGtool)", highlight=False)


@config_app.command("remove-token")
def remove_token_cmd(
    name: Annotated[str, typer.Option("--name", help="Secret name.")] = DEFAULT_TOKEN_NAME,
) -> None:
    """Remove a secret from the OS credential store."""
    try:
        removed = delete_secret(name)
    except SecretsError as exc:
        err.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc
    out.print(f"{name} removed" if removed else f"{name} was not stored")


def register_shortcuts(app: typer.Typer) -> None:
    """Top-level ``backup`` / ``restore`` aliases used by the installer (docs/10 §6-7)."""
    app.command("backup", help="Alias of `db backup`.")(backup_cmd)
    app.command("restore", help="Alias of `db restore`.")(restore_cmd)


__all__ = ["backup_database", "config_app", "db_app", "register_shortcuts", "restore_database"]
