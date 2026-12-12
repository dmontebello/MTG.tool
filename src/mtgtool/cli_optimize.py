"""``mtgtool optimize`` and ``mtgtool deck accept`` (docs/06 §6, docs/07 §6)."""

from __future__ import annotations

import sqlite3
from typing import Annotated

import typer
from rich.markup import escape
from rich.table import Table

from mtgtool.cli_common import DbOption, JsonOption, emit_json, err, load_cfg, open_conn, out
from mtgtool.cli_deck import (
    _comparison_json,
    _deck_or_exit,
    _load,
    _render_comparison,
    _store_stats,
)
from mtgtool.config import Config
from mtgtool.decks import versioning
from mtgtool.optimize.model import OptimizerError, Settings
from mtgtool.optimize.proposal import load_proposal, proposal_cards, set_status
from mtgtool.optimize.run import OptimizeResult, optimize_deck


def _eur(cents: int) -> str:
    return f"{cents / 100:.2f} €".replace(".", ",")


def _render_proposal(name: str, result: OptimizeResult) -> None:
    saving = result.base_cost_cents - result.spent_cents
    out.print(
        f'[bold]Proposta #{result.proposal_id}[/bold] per "{escape(name)}" '
        f"(budget {_eur(result.budget_cents)} → spesa {_eur(result.spent_cents)}, "
        f"risparmio {_eur(saving)})"
    )
    table = Table()
    for col in ("Esce", "", "Entra", "", "Motivo"):
        table.add_column(col, justify="right" if col == "" else "left")
    for c in result.changes:
        left = f"{c.out_qty}× {c.out_name}" if c.out_qty > 1 else (c.out_name or "")
        right = f"{c.in_qty}× {c.in_name}" if c.in_qty > 1 else (c.in_name or "")
        table.add_row(
            left,
            _eur(c.out_cents * max(c.out_qty, 1)) if c.out_name else "",
            right,
            _eur(c.in_cents * max(c.in_qty, 1)) if c.in_name else "",
            c.reason,
        )
    out.print(table)
    relaxed = ", ".join(result.relaxed) if result.relaxed else "nessuno"
    out.print(f"Vincoli rilassati: {relaxed}")
    out.print(
        f"[dim]solver CP-SAT {result.solver_seconds:.1f} s · ricerca locale "
        f"{result.search_seconds:.1f} s ({result.iterations} iterazioni, obiettivo "
        f"{result.start_score:.2f} → {result.end_score:.2f}) · "
        f"max cambi {result.max_changes_used}[/dim]"
    )


def register(app: typer.Typer, deck_app: typer.Typer) -> None:
    """Attach ``optimize`` (top level) and ``deck accept``."""

    @app.command("optimize")
    def optimize_cmd(
        name: Annotated[str, typer.Argument(help="Deck name.")],
        budget: Annotated[float, typer.Option("--budget", help="Total budget in EUR.")],
        max_changes: Annotated[
            int | None, typer.Option("--max-changes", help="Max cards removed (default: config).")
        ] = None,
        keep_theme: Annotated[
            bool, typer.Option("--keep-theme/--no-keep-theme", help="Keep the deck theme.")
        ] = True,
        from_version: Annotated[
            int | None, typer.Option("--from-version", help="Start from this version.")
        ] = None,
        max_bracket: Annotated[
            int | None, typer.Option("--max-bracket", help="Do not exceed this bracket.")
        ] = None,
        apply: Annotated[
            bool, typer.Option("--apply", help="Save the proposal as a version.")
        ] = False,
        db: DbOption = None,
        json_: JsonOption = False,
    ) -> None:
        """Rebuild the deck within a budget: a proposal with the deltas (nothing is saved)."""
        cfg = load_cfg()
        conn = open_conn(cfg, db, create=False)
        deck, loaded, _entries = _load(conn, name, from_version)
        settings = Settings(
            budget_cents=round(budget * 100),
            max_changes=max_changes if max_changes is not None else cfg.opt.max_changes_default,
            keep_theme=keep_theme,
            max_bracket=max_bracket,
        )

        def progress(message: str) -> None:
            err.print(f"[dim]{message}[/dim]", highlight=False)

        try:
            result = optimize_deck(conn, cfg, deck, loaded, settings, progress)
        except OptimizerError as exc:
            err.print(f"[red]{escape(str(exc))}[/red]", highlight=False)
            raise typer.Exit(code=1) from exc
        if json_:
            emit_json(
                _comparison_json(
                    result.diff, result.old_stats, result.new_stats, result.deltas, cfg
                )
                | {"proposal_id": result.proposal_id, "relaxed": list(result.relaxed)}
            )
        else:
            _render_proposal(name, result)
            _render_comparison(
                f"[bold]{name}[/bold] v{loaded.meta.version} → proposta #{result.proposal_id}",
                f"v{loaded.meta.version}",
                "proposta",
                result.diff,
                result.names,
                result.old_stats,
                result.new_stats,
                result.deltas,
                cfg,
            )
        if apply:
            _accept(conn, cfg, name, result.proposal_id, f"optimize --budget {budget:g}")

    @deck_app.command("accept")
    def accept_cmd(
        name: Annotated[str, typer.Argument(help="Deck name.")],
        proposal_id: Annotated[int, typer.Argument(help="Proposal id.")],
        note: Annotated[str, typer.Option("--note", help="Note of the new version.")] = "",
        db: DbOption = None,
    ) -> None:
        """Save an optimizer proposal as a new version."""
        cfg = load_cfg()
        conn = open_conn(cfg, db, create=False)
        _accept(conn, cfg, name, proposal_id, note or f"proposal #{proposal_id}")


def _accept(conn: sqlite3.Connection, cfg: Config, name: str, proposal_id: int, note: str) -> None:
    deck = _deck_or_exit(conn, name)
    row = load_proposal(conn, proposal_id)
    if row is None or row["deck_id"] != deck["deck_id"]:
        err.print(f"[red]Proposal #{proposal_id} not found for deck {escape(name)}[/red]")
        raise typer.Exit(code=1)
    if row["status"] != "open":
        err.print(f"[red]Proposal #{proposal_id} is {row['status']}[/red]")
        raise typer.Exit(code=1)
    try:
        version = versioning.new_version(
            conn,
            deck["deck_id"],
            proposal_cards(row),
            note,
            parent=row["base_version"],
            budget_cents=row["budget_cents"],
        )
    except versioning.VersioningError as exc:
        err.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc
    set_status(conn, proposal_id, "accepted")
    _store_stats(conn, cfg, name, version)
    out.print(f"proposal #{proposal_id} saved as [bold]{escape(name)}[/bold] v{version}")
