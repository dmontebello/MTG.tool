"""Helpers shared by the CLI modules."""

from __future__ import annotations

import functools
import json
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, NoReturn

import typer
from rich.console import Console
from rich.markup import escape
from typer.core import TyperGroup

from mtgtool.config import Config
from mtgtool.services import cards as cards_service
from mtgtool.services.errors import (
    CardNotFound,
    ConfigProblem,
    DatabaseMissing,
    DeckNotFound,
    ServiceError,
    SyncFailed,
    UnknownRole,
    UsageProblem,
)
from mtgtool.services.session import Session, open_session
from mtgtool.services.session import load_cfg as services_cfg

if TYPE_CHECKING:
    from typer._click import Context

out = Console()
err = Console(stderr=True)

DbOption = Annotated[Path | None, typer.Option("--db", help="SQLite database path.")]
JsonOption = Annotated[bool, typer.Option("--json", help="Machine-readable JSON output.")]


def fail(exc: ServiceError) -> NoReturn:
    """Print a service error the way the CLI always did, then exit with its status."""
    if isinstance(exc, ConfigProblem):
        err.print(f"[red]config error:[/red] {exc}")
    elif isinstance(exc, DatabaseMissing):
        err.print(f"[red]{exc}[/red] — run `mtgtool sync --cards` first.")
    elif isinstance(exc, DeckNotFound):
        err.print(
            f"[red]Deck not found:[/red] {exc.name} (existing: {', '.join(exc.known) or 'none'})"
        )
    elif isinstance(exc, CardNotFound):
        err.print(f"[red]Card not found:[/red] {exc.name}")
        if exc.suggestions:
            err.print("Did you mean: " + ", ".join(exc.suggestions))
    elif isinstance(exc, UnknownRole):
        err.print(f"[red]Unknown role {escape(exc.role)}.[/red] Valid: {', '.join(exc.valid)}")
    elif isinstance(exc, SyncFailed):
        err.print(f"[red]sync failed:[/red] {exc}")
    elif isinstance(exc, UsageProblem):
        err.print(str(exc))
    else:
        err.print(f"[red]{escape(str(exc))}[/red]", highlight=False)
    raise typer.Exit(code=exc.exit_code)


def handled[**P, R](func: Callable[P, R]) -> Callable[P, R]:
    """Command decorator: a ``ServiceError`` becomes a message and an exit status."""

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return func(*args, **kwargs)
        except ServiceError as exc:
            fail(exc)

    return wrapper


def load_cfg() -> Config:
    try:
        return services_cfg()
    except ServiceError as exc:
        fail(exc)


def open_cli_session(db: Path | None, *, create: bool = True, refresh: bool = True) -> Session:
    """Open the configured database for a command.

    ``refresh`` re-derives roles first when the rules or the app version changed since the last
    classification (``sync`` and ``classify`` pass False: they classify on their own).
    """
    try:
        session = open_session(db, create=create)
        if refresh:
            cards_service.refresh_classification(session, progress_printer)
        return session
    except ServiceError as exc:
        fail(exc)


def progress_printer(stage: str, done: int, total: int, message: str) -> None:
    """``ProgressFn`` of the CLI: messages in grey on stderr, warnings in yellow."""
    if stage == "warn":
        err.print(f"[yellow]{escape(message)}[/yellow]")
    elif stage == "classify" and 0 < done < total:
        return  # one line at the start and one at the end, not one line per batch
    elif message:
        err.print(f"[dim]{message}[/dim]", highlight=False)


def emit_json(data: Any) -> None:
    typer.echo(json.dumps(data, ensure_ascii=False, indent=2, default=str))


class DefaultRunGroup(TyperGroup):
    """A group whose default command is ``run``: ``optimize NAME …`` = ``optimize run NAME …``."""

    def resolve_command(self, ctx: Context, args: list[str]) -> tuple[str | None, Any, list[str]]:
        if args and args[0] not in self.commands and args[0] not in ctx.help_option_names:
            args = ["run", *args]
        return super().resolve_command(ctx, args)


class DefaultShowGroup(TyperGroup):
    """A group whose default command is ``show``: ``card "Sol Ring"`` = ``card show "Sol Ring"``."""

    def resolve_command(self, ctx: Context, args: list[str]) -> tuple[str | None, Any, list[str]]:
        if args and args[0] not in self.commands and args[0] not in ctx.help_option_names:
            args = ["show", *args]
        return super().resolve_command(ctx, args)
