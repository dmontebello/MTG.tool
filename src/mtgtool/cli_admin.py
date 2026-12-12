"""Maintenance commands: ``db migrate|backup|restore`` and ``config set-token`` (docs/10 §6-7)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Annotated

import typer

from mtgtool.cli_common import DbOption, JsonOption, emit_json, err, handled, load_cfg, out
from mtgtool.services import maintenance
from mtgtool.services import settings as settings_service
from mtgtool.services.settings import DEFAULT_TOKEN_NAME

db_app = typer.Typer(help="Database maintenance.", no_args_is_help=True)
config_app = typer.Typer(help="Local configuration and secrets.", no_args_is_help=True)


@db_app.command("migrate")
@handled
def migrate_cmd(db: DbOption = None, json_: JsonOption = False) -> None:
    """Create the schema or apply pending migrations (data is never touched)."""
    result = maintenance.migrate(load_cfg(), db)
    if json_:
        emit_json({"path": str(result.path), "from": result.before, "to": result.after})
    else:
        out.print(
            f"database {result.path}: schema v{result.before} → v{result.after} "
            f"(latest v{result.latest})"
        )


@db_app.command("backup")
@handled
def backup_cmd(
    dest: Annotated[
        str | None, typer.Argument(help="Destination file (default: see docs/10 §7).")
    ] = None,
    db: DbOption = None,
) -> None:
    """Copy the database to ``DEST`` (consistent, safe while the DB is in use)."""
    target = maintenance.backup(load_cfg(), db, dest)
    out.print(f"backup written: {target}", highlight=False)


@db_app.command("restore")
@handled
def restore_cmd(
    file: Annotated[str, typer.Argument(help="Backup file to restore.")],
    yes: Annotated[bool, typer.Option("--yes", help="Do not ask for confirmation.")] = False,
    db: DbOption = None,
) -> None:
    """Replace the database with a backup (asks for confirmation)."""
    cfg = load_cfg()
    source = maintenance.check_backup(file)
    target: Path = maintenance.database_path(cfg, db)
    if not yes and not typer.confirm(f"Replace {target} with {source}?"):
        raise typer.Exit(code=1)
    result = maintenance.restore(cfg, db, source)
    out.print(f"restored {result.source} → {result.target}", highlight=False)
    if result.previous:
        out.print(f"previous database kept at {result.previous}", highlight=False)


@config_app.command("set-token")
@handled
def set_token_cmd(
    name: Annotated[str, typer.Option("--name", help="Secret name.")] = DEFAULT_TOKEN_NAME,
    stdin: Annotated[bool, typer.Option("--stdin", help="Read the value from stdin.")] = False,
) -> None:
    """Store a secret (default: the CardTrader token) in the OS credential store (keyring)."""
    value = sys.stdin.readline().strip() if stdin else typer.prompt(name, hide_input=True)
    if not value:
        err.print("[red]empty value: nothing saved[/red]")
        raise typer.Exit(code=1)
    settings_service.store_secret(name, value)
    out.print(f"{name} saved in the credential store (service MTGtool)", highlight=False)


@config_app.command("remove-token")
@handled
def remove_token_cmd(
    name: Annotated[str, typer.Option("--name", help="Secret name.")] = DEFAULT_TOKEN_NAME,
) -> None:
    """Remove a secret from the OS credential store."""
    removed = settings_service.forget_secret(name)
    out.print(f"{name} removed" if removed else f"{name} was not stored")


def register_shortcuts(app: typer.Typer) -> None:
    """Top-level ``backup`` / ``restore`` aliases used by the installer (docs/10 §6-7)."""
    app.command("backup", help="Alias of `db backup`.")(backup_cmd)
    app.command("restore", help="Alias of `db restore`.")(restore_cmd)


__all__ = ["config_app", "db_app", "register_shortcuts"]
