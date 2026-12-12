"""Helpers shared by the CLI modules."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console
from typer.core import TyperGroup

from mtgtool.config import Config, ConfigError, db_path, load_config
from mtgtool.db.connection import open_db

out = Console()
err = Console(stderr=True)

DbOption = Annotated[Path | None, typer.Option("--db", help="SQLite database path.")]
JsonOption = Annotated[bool, typer.Option("--json", help="Machine-readable JSON output.")]


def load_cfg() -> Config:
    try:
        return load_config()
    except ConfigError as exc:
        err.print(f"[red]config error:[/red] {exc}")
        raise typer.Exit(code=2) from exc


def open_conn(cfg: Config, db: Path | None, *, create: bool = True) -> sqlite3.Connection:
    path = db if db is not None else db_path(cfg)
    try:
        return open_db(path, create=create)
    except FileNotFoundError as exc:
        err.print(f"[red]{exc}[/red] — run `mtgtool sync --cards` first.")
        raise typer.Exit(code=1) from exc


def emit_json(data: Any) -> None:
    typer.echo(json.dumps(data, ensure_ascii=False, indent=2, default=str))


class DefaultShowGroup(TyperGroup):
    """A group whose default command is ``show``: ``card "Sol Ring"`` = ``card show "Sol Ring"``."""

    def resolve_command(
        self, ctx: typer.Context, args: list[str]
    ) -> tuple[str | None, Any, list[str]]:
        if args and args[0] not in self.commands and args[0] not in ctx.help_option_names:
            args = ["show", *args]
        return super().resolve_command(ctx, args)
