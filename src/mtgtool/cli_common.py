"""Helpers shared by the CLI modules."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console

from mtgtool.config import Config, ConfigError, load_config, resolve_path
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
    path = db if db is not None else resolve_path(cfg.paths.db)
    try:
        return open_db(path, create=create)
    except FileNotFoundError as exc:
        err.print(f"[red]{exc}[/red] — run `mtgtool sync --cards` first.")
        raise typer.Exit(code=1) from exc


def emit_json(data: Any) -> None:
    typer.echo(json.dumps(data, ensure_ascii=False, indent=2, default=str))
