"""``mtgtool optimize`` (suggestions, never a saved version) and ``deck suggest`` (doc 06 §6bis)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated, Any

import typer
from rich.markup import escape
from rich.table import Table

from mtgtool.cli_common import (
    DbOption,
    DefaultRunGroup,
    JsonOption,
    emit_json,
    handled,
    open_cli_session,
    out,
    progress_printer,
)
from mtgtool.cli_deck import render_comparison
from mtgtool.optimize.run import OptimizeResult
from mtgtool.optimize.suggestions import Suggestion
from mtgtool.services import decks as decks_service
from mtgtool.services import goals as goals_service
from mtgtool.services import optimize as optimize_service
from mtgtool.services.settings import purchase_profile_label

PILLAR_LETTERS = (("Consistency", "C"), ("Efficiency", "E"), ("Interaction", "I"), ("Win", "W"))
KIND_LABELS = {"swap": "scambio", "out": "uscita", "in": "entrata", "basic": "base"}


def _eur(cents: int) -> str:
    return f"{cents / 100:.2f} €".replace(".", ",")


def _signed_eur(cents: int) -> str:
    return f"{cents / 100:+.2f} €".replace(".", ",")


def _suggestion_json(s: Suggestion) -> dict[str, object]:
    return {
        "number": s.number,
        "kind": s.kind,
        "out": s.out_name,
        "out_qty": s.out_qty,
        "in": s.in_name,
        "in_qty": s.in_qty,
        "reason": s.reason,
        "delta_cents": s.delta_cents,
        "delta_power": s.delta_power,
        "delta_base": s.delta_base,
        "delta_pillars": s.delta_pillars,
        "delta_lands": s.delta_lands,
        "delta_castability": s.delta_castability,
        "delta_combos": s.delta_combos,
        "with_base": s.with_base,
    }


def _render_suggestions(suggestions: tuple[Suggestion, ...] | list[Suggestion]) -> None:
    """The numbered table: what each suggestion would do if applied ALONE to the current version."""
    table = Table(title="Suggerimenti (nessuno è selezionato né applicato)")
    table.add_column("n°", justify="right", no_wrap=True)
    table.add_column("tipo", no_wrap=True)
    table.add_column("Esce")
    table.add_column("Entra")
    table.add_column("Motivo")
    table.add_column("Δ prezzo", justify="right", no_wrap=True)
    table.add_column("Δ power (base)", justify="right", no_wrap=True)
    table.add_column("Δ C/E/I/W", justify="right", no_wrap=True)
    table.add_column("Δ terre", justify="right", no_wrap=True)
    table.add_column("Δ combo", justify="right", no_wrap=True)
    for s in suggestions:
        kind = KIND_LABELS[s.kind] + (" *" if s.with_base else "")
        pillars = "/".join(f"{s.delta_pillars[p]:+.1f}" for p, _ in PILLAR_LETTERS)
        table.add_row(
            str(s.number),
            kind,
            f"{s.out_qty}× {s.out_name}" if s.out_name else "",
            f"{s.in_qty}× {s.in_name}" if s.in_name else "",
            s.reason,
            _signed_eur(s.delta_cents),
            f"{s.delta_power:+.2f} ({s.delta_base:+.2f})",
            pillars,
            f"{s.delta_lands:+.0f}",
            f"{s.delta_combos:+d}",
        )
    out.print(table)
    out.print(
        "[dim]Ogni Δ vale per il suggerimento applicato DA SOLO alla versione di partenza "
        "(* = valutato con una base che tiene il mazzo a 99 carte). Scegli con "
        "`deck edit NAME --suggestions ID --pick N,N --preview`.[/dim]"
    )


def _render_goals(goals: Mapping[str, Any]) -> None:
    """The deck's playstyles and goals the run respected, V0 → the end set (docs/06 §8.3)."""
    if not goals.get("used"):
        return
    out.print(f"Obiettivi rispettati (playstyle: {escape(', '.join(goals['playstyles']) or '-')}):")
    shown = {"ok": "dentro", "off": "fuori", "unknown": "non calcolabile"}
    for row in goals["goals"]:
        metric = row["metric"]
        band = goals_service.band_text(metric, row["min"], row["max"])
        before, after = row["before"], row["after"]
        out.print(
            f"  {escape(row['label'])} {band}: "
            f"{goals_service.value_text(metric, before['value'])} ({shown[before['state']]}) → "
            f"{goals_service.value_text(metric, after['value'])} ({shown[after['state']]})",
            highlight=False,
        )


def _render_run(name: str, result: OptimizeResult, profile_label: str) -> None:
    saving = result.base_cost_cents - result.spent_cents
    out.print(
        f'[bold]Suggerimenti #{result.proposal_id}[/bold] per "{escape(name)}" '
        f"(budget {_eur(result.budget_cents)}; se li applicassi tutti: spesa "
        f"{_eur(result.spent_cents)}, risparmio {_eur(saving)})"
    )
    out.print(f"Prezzi: {escape(profile_label)}")
    _render_goals(result.goals)
    _render_suggestions(result.suggestions)
    relaxed = ", ".join(result.relaxed) if result.relaxed else "nessuno"
    out.print(f"Vincoli rilassati: {relaxed}")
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
    """Attach the ``optimize`` group (top level) and ``deck suggest``."""
    optimize_app = typer.Typer(
        cls=DefaultRunGroup,
        help="Budget suggestions (`optimize NAME --budget EUR`), `list`, `show`, `drop`.",
        no_args_is_help=True,
    )
    app.add_typer(optimize_app, name="optimize")

    @optimize_app.command("run")
    @handled
    def run_cmd(
        name: Annotated[str, typer.Argument(help="Deck name.")],
        budget: Annotated[float, typer.Option("--budget", help="EUR (see --budget-mode).")],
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
        budget_mode: Annotated[
            str,
            typer.Option(
                "--budget-mode",
                help="total: whole deck <= budget; spend: cards to buy <= budget; "
                "net: cards to buy - cards taken out <= budget.",
            ),
        ] = "total",
        replace: Annotated[
            list[str] | None,
            typer.Option("--replace", help="A card of the deck you want out (repeatable)."),
        ] = None,
        no_goals: Annotated[
            bool,
            typer.Option(
                "--no-goals",
                help="Ignore the playstyles and goals of the deck (default: respect them).",
            ),
        ] = False,
        db: DbOption = None,
        json_: JsonOption = False,
    ) -> None:
        """Numbered suggestions for a budget, each with its own delta. The deck is not changed."""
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
            budget_mode=budget_mode,
            replace=tuple(replace or ()),
            respect_goals=not no_goals,
            progress=progress_printer,
        )
        result, cfg = outcome.result, session.cfg
        if json_:
            emit_json(
                {
                    "proposal_id": result.proposal_id,
                    "base_version": result.base_version,
                    "budget_cents": result.budget_cents,
                    "relaxed": list(result.relaxed),
                    "suggestions": [_suggestion_json(s) for s in result.suggestions],
                    "all_applied": decks_service.comparison_payload(
                        result.diff, result.old_stats, result.new_stats, result.deltas, cfg
                    )
                    | {"spent_cents": result.spent_cents},
                }
            )
            return
        _render_run(name, result, purchase_profile_label(cfg))
        render_comparison(
            f"[bold]Se li applicassi tutti[/bold] (informativo, simulato): {escape(name)} "
            f"v{outcome.deck.version}",
            f"v{outcome.deck.version}",
            "tutti",
            result.diff,
            result.names,
            result.old_stats,
            result.new_stats,
            result.deltas,
            cfg,
        )

    @optimize_app.command("list")
    @handled
    def list_cmd(
        name: Annotated[str, typer.Argument(help="Deck name.")],
        db: DbOption = None,
        json_: JsonOption = False,
    ) -> None:
        """Saved suggestion sets of a deck (newest first)."""
        session = open_cli_session(db, create=False)
        sets = optimize_service.suggestion_sets(session, name)
        if json_:
            emit_json(
                [
                    {
                        "id": s.proposal_id,
                        "base_version": s.base_version,
                        "budget_cents": s.budget_cents,
                        "created_at": s.created_at,
                        "suggestions": len(s.suggestions),
                    }
                    for s in sets
                ]
            )
            return
        table = Table(title=f"Insiemi di suggerimenti per {name}")
        for col in ("id", "creato", "da versione", "budget", "suggerimenti"):
            table.add_column(col)
        for s in sets:
            table.add_row(
                str(s.proposal_id),
                s.created_at[:16].replace("T", " "),
                f"v{s.base_version}",
                _eur(s.budget_cents),
                str(len(s.suggestions)),
            )
        out.print(table)

    @optimize_app.command("show")
    @handled
    def show_cmd(
        name: Annotated[str, typer.Argument(help="Deck name.")],
        set_id: Annotated[int, typer.Argument(help="Suggestion set id.")],
        db: DbOption = None,
        json_: JsonOption = False,
    ) -> None:
        """One saved suggestion set, with the delta of each suggestion."""
        session = open_cli_session(db, create=False)
        chosen = optimize_service.get_suggestion_set(session, name, set_id)
        if json_:
            emit_json([_suggestion_json(s) for s in chosen.suggestions])
            return
        out.print(
            f'[bold]Suggerimenti #{chosen.proposal_id}[/bold] per "{escape(name)}" da '
            f"v{chosen.base_version}, budget {_eur(chosen.budget_cents)}"
        )
        _render_suggestions(chosen.suggestions)

    @optimize_app.command("drop")
    @handled
    def drop_cmd(
        name: Annotated[str, typer.Argument(help="Deck name.")],
        set_id: Annotated[int, typer.Argument(help="Suggestion set id.")],
        db: DbOption = None,
    ) -> None:
        """Delete a saved suggestion set (the deck is not touched)."""
        session = open_cli_session(db, create=False)
        optimize_service.drop_suggestion_set(session, name, set_id)
        out.print(f"suggestion set #{set_id} of [bold]{escape(name)}[/bold] deleted")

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
        _render_card_suggestions(name, report, json_)


def _render_card_suggestions(
    name: str, report: optimize_service.SuggestReport, json_: bool
) -> None:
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
        "riusata (pool: doc 06 §2, ordinato per v_c). Nessuna modifica è applicata."
    )
