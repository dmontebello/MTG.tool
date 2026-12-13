"""``mtgtool optimize`` and ``mtgtool deck accept`` (docs/06 §6, docs/07 §6)."""

from __future__ import annotations

from typing import Annotated

import typer
from rich.markup import escape
from rich.table import Table

from mtgtool.cli_common import (
    DbOption,
    JsonOption,
    emit_json,
    handled,
    open_cli_session,
    out,
    progress_printer,
)
from mtgtool.cli_deck import render_comparison
from mtgtool.optimize.run import OptimizeResult
from mtgtool.services import decks as decks_service
from mtgtool.services import optimize as optimize_service
from mtgtool.services.session import Session
from mtgtool.services.settings import purchase_profile_label


def _eur(cents: int) -> str:
    return f"{cents / 100:.2f} €".replace(".", ",")


def _qty_name(qty: int, name: str | None) -> str:
    return f"{qty}× {name}" if qty > 1 else (name or "")


def _basics(basics: tuple[tuple[str, int], ...]) -> str:
    return ", ".join(f"{qty}× {name}" for name, qty in basics) or "nessuna"


def _render_proposal(name: str, result: OptimizeResult, profile_label: str) -> None:
    saving = result.base_cost_cents - result.spent_cents
    out.print(
        f'[bold]Proposta #{result.proposal_id}[/bold] per "{escape(name)}" '
        f"(budget {_eur(result.budget_cents)} → spesa {_eur(result.spent_cents)}, "
        f"risparmio {_eur(saving)})"
    )
    out.print(f"Prezzi: {escape(profile_label)}")
    paired = [c for c in result.changes if c.out_name and c.in_name]
    only_out = [c for c in result.changes if c.out_name and not c.in_name]
    only_in = [c for c in result.changes if c.in_name and not c.out_name]
    if paired:
        table = Table(title="Esce / Entra (abbinamento indicativo)")
        for col in ("Esce", "", "Entra", "", "Motivo"):
            table.add_column(col, justify="right" if col == "" else "left")
        for c in paired:
            table.add_row(
                _qty_name(c.out_qty, c.out_name),
                _eur(c.out_cents * max(c.out_qty, 1)),
                _qty_name(c.in_qty, c.in_name),
                _eur(c.in_cents * max(c.in_qty, 1)),
                c.reason,
            )
        out.print(table)
    if only_out:
        table = Table(title="Altre uscite")
        for col in ("Esce", "", "Motivo"):
            table.add_column(col, justify="right" if col == "" else "left")
        for c in only_out:
            table.add_row(
                _qty_name(c.out_qty, c.out_name), _eur(c.out_cents * max(c.out_qty, 1)), c.reason
            )
        out.print(table)
    if only_in:
        table = Table(title="Altre entrate")
        for col in ("Entra", "", "Motivo"):
            table.add_column(col, justify="right" if col == "" else "left")
        for c in only_in:
            table.add_row(
                _qty_name(c.in_qty, c.in_name), _eur(c.in_cents * max(c.in_qty, 1)), c.reason
            )
        out.print(table)
    out.print(
        f"Basi tolte: {_basics(result.basics_out)} · Basi aggiunte: {_basics(result.basics_in)}"
    )
    relaxed = ", ".join(result.relaxed) if result.relaxed else "nessuno"
    out.print(f"Vincoli rilassati: {relaxed}")
    out.print(f"Cambi: {result.cards_out} carte uscite (massimo {result.max_changes_used})")
    if result.combos_kept:
        out.print(f"Combo mantenute: {escape('; '.join(result.combos_kept))}", highlight=False)
    if result.combos_lost:
        out.print(f"Combo perse: {escape('; '.join(result.combos_lost))}", highlight=False)
    if not (result.combos_kept or result.combos_lost):
        out.print("Combo mantenute: il mazzo di partenza non ha combo complete fino a 3 carte")
    out.print(
        f"[dim]solver {result.solver} {result.solver_seconds:.1f} s · ricerca locale "
        f"{result.search_seconds:.1f} s{' (limite di tempo)' if result.ls_timed_out else ''} "
        f"({result.iterations} iterazioni, obiettivo "
        f"{result.start_score:.2f} → {result.end_score:.2f}) · "
        f"max cambi {result.max_changes_used}[/dim]"
    )


def register(app: typer.Typer, deck_app: typer.Typer) -> None:
    """Attach ``optimize`` (top level) and ``deck accept``."""

    @app.command("optimize")
    @handled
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
        allow_break_combo: Annotated[
            bool,
            typer.Option(
                "--allow-break-combo",
                help="Allow losing every small combo of the deck (bonus only).",
            ),
        ] = False,
        lands: Annotated[
            int | None, typer.Option("--lands", help="Force exactly this many lands.")
        ] = None,
        apply: Annotated[
            bool, typer.Option("--apply", help="Save the proposal as a version.")
        ] = False,
        db: DbOption = None,
        json_: JsonOption = False,
    ) -> None:
        """Rebuild the deck within a budget: a proposal with the deltas (nothing is saved)."""
        session = open_cli_session(db, create=False)
        outcome = optimize_service.optimize(
            session,
            name,
            budget,
            max_changes=max_changes,
            keep_theme=keep_theme,
            from_version=from_version,
            max_bracket=max_bracket,
            allow_break_combo=allow_break_combo,
            lands=lands,
            progress=progress_printer,
        )
        result, cfg = outcome.result, session.cfg
        if json_:
            emit_json(
                decks_service.comparison_payload(
                    result.diff, result.old_stats, result.new_stats, result.deltas, cfg
                )
                | {
                    "proposal_id": result.proposal_id,
                    "relaxed": list(result.relaxed),
                    "basics_out": [list(b) for b in result.basics_out],
                    "basics_in": [list(b) for b in result.basics_in],
                }
            )
        else:
            _render_proposal(name, result, purchase_profile_label(cfg))
            render_comparison(
                f"[bold]{name}[/bold] v{outcome.deck.version} → proposta #{result.proposal_id}",
                f"v{outcome.deck.version}",
                "proposta",
                result.diff,
                result.names,
                result.old_stats,
                result.new_stats,
                result.deltas,
                cfg,
            )
        if apply:
            _accept(session, name, result.proposal_id, f"optimize --budget {budget:g}")

    @deck_app.command("suggest")
    @handled
    def suggest_cmd(
        name: Annotated[str, typer.Argument(help="Deck name.")],
        role: Annotated[
            str | None, typer.Option("--role", help="Only cards with this role.")
        ] = None,
        max_price: Annotated[
            float | None, typer.Option("--max-price", help="Maximum price in EUR.")
        ] = None,
        version: Annotated[int | None, typer.Option("--version")] = None,
        top: Annotated[int | None, typer.Option("--top", help="Rows to show.")] = None,
        db: DbOption = None,
        json_: JsonOption = False,
    ) -> None:
        """Best cards not in the deck (by v_c) with the estimated delta (docs/07 §6)."""
        session = open_cli_session(db, create=False)
        report = optimize_service.suggest(
            session, name, role=role, max_price_eur=max_price, version=version, top=top
        )
        _render_suggestions(name, report, json_)

    @deck_app.command("accept")
    @handled
    def accept_cmd(
        name: Annotated[str, typer.Argument(help="Deck name.")],
        proposal_id: Annotated[int, typer.Argument(help="Proposal id.")],
        note: Annotated[str, typer.Option("--note", help="Note of the new version.")] = "",
        db: DbOption = None,
    ) -> None:
        """Save an optimizer proposal as a new version."""
        session = open_cli_session(db, create=False)
        _accept(session, name, proposal_id, note or f"proposal #{proposal_id}")


def _render_suggestions(name: str, report: optimize_service.SuggestReport, json_: bool) -> None:
    if json_:
        emit_json(
            [
                {
                    "card": r.name,
                    "price_cents": r.price_cents,
                    "value": r.value,
                    "swap_out": r.swap_out,
                    "delta_power": r.delta_power,
                    "delta_base": r.delta_base,
                }
                for r in report.rows
            ]
        )
        return
    title = f"Suggerimenti per {name} v{report.deck.version}" + (
        f" — ruolo {report.role}" if report.role else ""
    )
    table = Table(title=title)
    for col in ("carta", "prezzo", "v_c", "ruoli", "al posto di", "Δ base", "Δ power"):
        table.add_column(
            col, justify="left" if col in ("carta", "ruoli", "al posto di") else "right"
        )
    for r in report.rows:
        table.add_row(
            r.name,
            _eur(r.price_cents),
            f"{r.value:.2f}",
            ", ".join(r.roles) or "-",
            r.swap_out or "-",
            "-" if r.delta_base is None else f"{r.delta_base:+.3f}",
            "-" if r.delta_power is None else f"{r.delta_power:+.2f}",
        )
    out.print(table)
    out.print(
        "Δ stimato = valore(D − carta meno utile + suggerita) − valore(D), con la simulazione di D "
        "riusata (pool: doc 06 §2, ordinato per v_c)."
    )


def _accept(session: Session, name: str, proposal_id: int, note: str) -> None:
    version = optimize_service.accept_proposal(session, name, proposal_id, note)
    out.print(f"proposal #{proposal_id} saved as [bold]{escape(name)}[/bold] v{version}")
