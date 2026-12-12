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
from mtgtool.config import Config, resolve_path
from mtgtool.db import repo_combos, repo_edhrec
from mtgtool.decks import versioning
from mtgtool.decks.pipeline import analyze
from mtgtool.domain.models import Role
from mtgtool.metrics.power import power_base
from mtgtool.optimize.candidates import Pool, build_pool, load_user_exclude
from mtgtool.optimize.local_search import Evaluator, Selection
from mtgtool.optimize.model import OptimizerError, Settings
from mtgtool.optimize.proposal import load_proposal, proposal_cards, set_status
from mtgtool.optimize.run import OptimizeResult, optimize_deck
from mtgtool.prices.profile import label
from mtgtool.settings import active_profile, load_settings


def _eur(cents: int) -> str:
    return f"{cents / 100:.2f} €".replace(".", ",")


def _render_proposal(name: str, result: OptimizeResult) -> None:
    saving = result.base_cost_cents - result.spent_cents
    out.print(
        f'[bold]Proposta #{result.proposal_id}[/bold] per "{escape(name)}" '
        f"(budget {_eur(result.budget_cents)} → spesa {_eur(result.spent_cents)}, "
        f"risparmio {_eur(saving)})"
    )
    out.print(f"Prezzi: {escape(label(active_profile(load_settings(load_cfg()))))}")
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
            allow_break_combo=allow_break_combo,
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

    @deck_app.command("suggest")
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
        cfg = load_cfg()
        _suggest(open_conn(cfg, db, create=False), cfg, name, role, max_price, version, top, json_)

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


def _suggest(
    conn: sqlite3.Connection,
    cfg: Config,
    name: str,
    role: str | None,
    max_price: float | None,
    version: int | None,
    top: int | None,
    json_: bool,
) -> None:
    deck, loaded, _entries = _load(conn, name, version)
    roles = None
    if role is not None:
        if role.upper() not in {str(r) for r in Role}:
            err.print(f"[red]Unknown role {escape(role)}.[/red] Valid: {', '.join(Role)}")
            raise typer.Exit(code=1)
        roles = [role.upper()]
    base = analyze(conn, cfg, deck, loaded)
    pool = build_pool(
        conn, cfg, deck, loaded.meta.cards, base.entries, base.report,
        base.report.base.price_total_cents, load_user_exclude(resolve_path(cfg.paths.user_exclude)),
        include_roles=roles,
    )  # fmt: skip
    ids = [c.oracle_id for c in pool.candidates] + [
        e.card.oracle_id for e in base.entries if e.board == "commander"
    ]
    pool_complete, pool_near = repo_combos.find_combos(conn, ids, pool.identity)
    prices: dict[str, int | None] = {c.oracle_id: c.price_cents for c in pool.candidates}
    prices.update({b.entry.card.oracle_id: b.price_cents for b in pool.basics})
    evaluator = Evaluator(
        cfg, pool, base.entries, base.report, prices,
        repo_edhrec.card_stats(conn, deck["commander_slug"]), base.context.rules,
        pool_complete, pool_near,
    )  # fmt: skip
    current = Selection(
        frozenset(c.oracle_id for c in pool.candidates if c.in_base),
        {b.color: b.in_base for b in pool.basics},
    )
    current_report = evaluator.report(current)
    cut = [
        m for m in evaluator.marginals(current, current_report) if not _locked(pool, m.oracle_id)
    ]
    limit = round(max_price * 100) if max_price is not None else None
    options = sorted(
        (c for c in pool.candidates if not c.in_base and (limit is None or c.price_cents <= limit)),
        key=lambda c: (-c.value, c.oracle_id),
    )[: top if top is not None else cfg.report.suggest_top]
    rows = []
    for cand in options:
        swap_out = next(
            (m for m in cut if evaluator.by_id.get(m.oracle_id) is not None
             and evaluator.by_id[m.oracle_id].entry.card.is_land == cand.entry.card.is_land),
            None,
        )  # fmt: skip
        delta_power = delta_base = None
        if swap_out is not None:
            move = evaluator.swap(current, swap_out.oracle_id, cand.oracle_id)
            if move is not None:
                report = evaluator.report(move)
                delta_power = report.power_exact - current_report.power_exact
                delta_base = power_base(report.pillars, cfg) - power_base(
                    current_report.pillars, cfg
                )
        rows.append((cand, swap_out, delta_power, delta_base))
    if json_:
        emit_json(
            [
                {
                    "card": c.entry.card.name,
                    "price_cents": c.price_cents,
                    "value": c.value,
                    "swap_out": s.name if s else None,
                    "delta_power": dp,
                    "delta_base": db,
                }
                for c, s, dp, db in rows
            ]
        )
        return
    title = f"Suggerimenti per {name} v{loaded.meta.version}" + (
        f" — ruolo {roles[0]}" if roles else ""
    )
    table = Table(title=title)
    for col in ("carta", "prezzo", "v_c", "ruoli", "al posto di", "Δ base", "Δ power"):
        table.add_column(
            col, justify="left" if col in ("carta", "ruoli", "al posto di") else "right"
        )
    for cand, swap_out, delta_power, delta_base in rows:
        top_roles = sorted(cand.entry.roles.items(), key=lambda kv: -kv[1])[:3]
        table.add_row(
            cand.entry.card.name,
            _eur(cand.price_cents),
            f"{cand.value:.2f}",
            ", ".join(r.lower() for r, _ in top_roles if r != "LAND") or "-",
            swap_out.name if swap_out else "-",
            "-" if delta_base is None else f"{delta_base:+.3f}",
            "-" if delta_power is None else f"{delta_power:+.2f}",
        )
    out.print(table)
    out.print(
        "Δ stimato = valore(D − carta meno utile + suggerita) − valore(D), con la simulazione di D "
        "riusata (pool: doc 06 §2, ordinato per v_c)."
    )


def _locked(pool: Pool, oracle_id: str) -> bool:
    return any(c.oracle_id == oracle_id and c.locked for c in pool.candidates)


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
