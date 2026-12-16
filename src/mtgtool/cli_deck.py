"""``mtgtool deck ...`` commands (docs/07 §6): argument parsing and rendering over the services."""

from __future__ import annotations

import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from typing import Annotated, Any

import typer
from rich.markup import escape
from rich.table import Table

from mtgtool.cli_common import (
    DbOption,
    JsonOption,
    emit_json,
    err,
    fail,
    handled,
    open_cli_session,
    out,
)
from mtgtool.config import Config
from mtgtool.decks.diff import DeckDiff
from mtgtool.metrics.pillars import PILLAR_NAMES
from mtgtool.metrics.report import MetricDelta
from mtgtool.platform import ClipboardError, copy_to_clipboard, to_local_path
from mtgtool.report_render import arrow as _arrow
from mtgtool.report_render import render_report, render_sim_deltas
from mtgtool.services import decks as decks_service
from mtgtool.services import desktop as desktop_service
from mtgtool.services import edhrec as edhrec_service
from mtgtool.services import goals as goals_service
from mtgtool.services import optimize as optimize_service
from mtgtool.services import stats as stats_service
from mtgtool.services.errors import CardNotFound, ServiceError

deck_app = typer.Typer(help="Decks: import, versions, statistics.", no_args_is_help=True)

NAME = Annotated[str, typer.Argument(help="Deck name.")]
VERSION = Annotated[int | None, typer.Option("--version", help="Version number (default: latest).")]
SPARK = "▁▂▃▄▅▆▇█"
NA = "n/d"


def _read_text(source: str) -> str:
    if source == "-":
        if hasattr(sys.stdin, "reconfigure"):
            sys.stdin.reconfigure(encoding="utf-8")
        return sys.stdin.read()
    path = to_local_path(source)
    try:
        return path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        err.print(f"[red]cannot read {source}:[/red] {exc}")
        raise typer.Exit(code=1) from exc


def _dim(message: str) -> None:
    err.print(f"[dim]{message}[/dim]")


def _fmt_eur(cents: int | None) -> str:
    return "n/d" if cents is None else f"{cents / 100:.2f} €"


def _print_import_messages(errors: Sequence[str], warnings: Sequence[str]) -> None:
    for line in errors:
        err.print(f"[red]error:[/red] {escape(line)}", highlight=False)
    for line in warnings:
        err.print(f"[yellow]warning:[/yellow] {escape(line)}", highlight=False)


# ------------------------------------------------------------------- import/save
@deck_app.command("import")
@handled
def import_cmd(
    name: NAME,
    file: Annotated[str, typer.Argument(help="Text file, or - for stdin.")],
    note: Annotated[str, typer.Option("--note", help="Version note.")] = "",
    commander: Annotated[
        list[str] | None,
        typer.Option(
            "--commander",
            help="Commander name (repeat for partners); overrides the list.",
        ),
    ] = None,
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Create a deck from a Moxfield-style text list."""
    session = open_cli_session(db, create=False)
    outcome = decks_service.import_deck(
        session,
        name,
        _read_text(file),
        note,
        allow_invalid=False,
        on_note=_dim,
        commanders=tuple(commander or ()),
    )
    _print_import_messages(outcome.errors, outcome.warnings)
    if not outcome.ok:
        err.print("[red]Import aborted: nothing was saved.[/red]")
        raise typer.Exit(code=1)
    if outcome.failure:
        raise ServiceError(outcome.failure)
    if json_:
        emit_json(
            {
                "deck_id": outcome.deck_id,
                "version": outcome.version,
                "cards": outcome.total_cards,
                "warnings": list(outcome.warnings),
            }
        )
    else:
        out.print(f"deck [bold]{name}[/bold] v{outcome.version} saved: {outcome.total_cards} cards")


@deck_app.command("save")
@handled
def save_cmd(
    name: NAME,
    file: Annotated[str, typer.Argument(help="Complete list, or - for stdin.")],
    note: Annotated[str, typer.Option("--note", help="Version note.")] = "",
    db: DbOption = None,
) -> None:
    """Save a new version from a complete list."""
    session = open_cli_session(db, create=False)
    decks_service.require_deck(session, name)
    outcome = decks_service.save_version(
        session, name, _read_text(file), note, allow_invalid=False, on_note=_dim
    )
    for line in outcome.errors:
        err.print(f"[red]error:[/red] {escape(line)}", highlight=False)
    if not outcome.ok:
        raise typer.Exit(code=1)
    if outcome.failure:
        raise ServiceError(outcome.failure)
    out.print(f"deck [bold]{name}[/bold] v{outcome.version} saved")


# ------------------------------------------------------------------------- list
@deck_app.command("list")
@handled
def list_cmd(db: DbOption = None, json_: JsonOption = False) -> None:
    """Decks with latest version, power and price."""
    session = open_cli_session(db, create=False)
    rows = decks_service.list_decks(session, _dim)
    if json_:
        emit_json(
            [
                {
                    "name": r.name,
                    "version": r.version,
                    "cards": r.cards,
                    "power": r.power,
                    "price_cents": r.price_cents,
                }
                for r in rows
            ]
        )
        return
    table = Table(title="decks")
    for col in ("name", "version", "cards", "power", "price"):
        table.add_column(col, justify="left" if col == "name" else "right")
    for r in rows:
        power = NA if r.power is None else f"{r.power:.1f}"
        table.add_row(r.name, f"v{r.version}", str(r.cards), power, _fmt_eur(r.price_cents))
    out.print(table)


# ------------------------------------------------------------------------- show
@deck_app.command("show")
@handled
def show_cmd(
    name: NAME, version: VERSION = None, db: DbOption = None, json_: JsonOption = False
) -> None:
    """Card list grouped by primary role."""
    session = open_cli_session(db, create=False)
    deck = decks_service.load_deck(session, name, version)
    groups = decks_service.grouped(deck.entries)
    if json_:
        emit_json({k: [{"name": e.card.name, "qty": e.qty} for e in v] for k, v in groups.items()})
        return
    out.print(f"[bold]{name}[/bold] v{deck.version} — {deck.note or '(no note)'}")
    for key, cards in groups.items():
        out.print(f"\n[bold]{key}[/bold] ({sum(e.qty for e in cards)})")
        for e in cards:
            out.print(f"  {e.qty} {e.card.name}", highlight=False)


# ----------------------------------------------------------------------- export
@deck_app.command("export")
@handled
def export_cmd(
    name: NAME,
    version: VERSION = None,
    clip: Annotated[bool, typer.Option("--clip", help="Copy to the clipboard.")] = False,
    sections: Annotated[bool, typer.Option("--sections", help="Commander/Deck headers.")] = False,
    include_maybe: Annotated[bool, typer.Option("--include-maybe")] = False,
    db: DbOption = None,
) -> None:
    """Export the list as Moxfield text."""
    session = open_cli_session(db, create=False)
    text = decks_service.export_text(
        session, name, version, sections=sections, include_maybe=include_maybe
    )
    if clip:
        try:
            copy_to_clipboard(text)
        except (ClipboardError, OSError) as exc:
            err.print(f"[red]clipboard:[/red] {exc}")
            raise typer.Exit(code=1) from exc
        err.print("copied to the clipboard")
        return
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.stdout.write(text)


# ------------------------------------------------------------------ diff/history
@deck_app.command("diff")
@handled
def diff_cmd(
    name: NAME,
    v1: Annotated[int, typer.Argument(help="Older version.")],
    v2: Annotated[int, typer.Argument(help="Newer version.")],
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Card diff plus metric deltas between two versions."""
    session = open_cli_session(db, create=False)
    cmp = decks_service.compare_versions(session, name, v1, v2)
    if json_:
        emit_json(
            decks_service.comparison_payload(
                cmp.diff, cmp.old_stats, cmp.new_stats, cmp.deltas, session.cfg
            )
        )
        return
    render_comparison(
        f"[bold]{name}[/bold] v{v1} → v{v2}", f"v{v1}", f"v{v2}", cmp.diff, cmp.names,
        cmp.old_stats, cmp.new_stats, cmp.deltas, session.cfg,
    )  # fmt: skip


def render_comparison(
    title: str,
    old_label: str,
    new_label: str,
    diff: DeckDiff,
    names: Mapping[str, str],
    old_stats: Mapping[str, Any],
    new_stats: Mapping[str, Any],
    deltas: Sequence[MetricDelta],
    cfg: Config,
) -> None:
    """Cards changed, power/pillar deltas, simulation deltas and base metric deltas."""
    out.print(title)
    for oid, qty in diff.removed:
        out.print(f"[red]- {qty} {names[oid]}[/red]", highlight=False)
    for oid, qty in diff.added:
        out.print(f"[green]+ {qty} {names[oid]}[/green]", highlight=False)
    for oid, a, b in diff.qty_changed:
        out.print(f"[yellow]~ {names[oid]}: {a} → {b}[/yellow]", highlight=False)
    for oid, origin, destination in diff.board_moved:
        out.print(f"[yellow]~ {names[oid]}: {origin} → {destination}[/yellow]", highlight=False)
    if diff.empty:
        out.print("no card changes")
    limits = cfg.report.thresholds
    power_delta = float(new_stats["power"]) - float(old_stats["power"])
    out.print(
        f"Power {old_stats['power']} → {new_stats['power']} "
        f"{_arrow(power_delta, limits.power)} ({power_delta:+.1f})"
    )
    for pillar in ("Consistency", "Efficiency", "Interaction", "Win"):
        before = float(old_stats["pillars"][pillar])
        after = float(new_stats["pillars"][pillar])
        out.print(
            f"  {pillar:<12} {before:5.1f} → {after:5.1f} {_arrow(after - before, limits.pillar)}"
            f" ({after - before:+.1f})"
        )
    render_sim_deltas(
        out,
        old_stats.get("sim"),
        new_stats.get("sim"),
        cfg,
        f"{old_label} (same seed and shuffles)",
    )
    table = Table(title="metric deltas")
    for col in ("metric", old_label, new_label, "delta", ""):
        table.add_column(col, justify="left" if col == "metric" else "right")
    for d in deltas:
        color = "green" if d.good else "red" if d.good is False else "white"
        table.add_row(
            d.name,
            f"{d.old:.2f}",
            f"{d.new:.2f}",
            f"{d.delta:+.2f}",
            f"[{color}]{d.arrow}[/{color}]",
        )
    out.print(table)


def sparkline(values: list[float]) -> str:
    """Unicode sparkline of a numeric series (empty string for empty input)."""
    if not values:
        return ""
    low, high = min(values), max(values)
    span = high - low
    return "".join(
        SPARK[0 if span == 0 else round((v - low) / span * (len(SPARK) - 1))] for v in values
    )


@deck_app.command("history")
@handled
def history_cmd(name: NAME, db: DbOption = None, json_: JsonOption = False) -> None:
    """Versions with note, power and price, with sparklines."""
    session = open_cli_session(db, create=False)
    rows = decks_service.history(session, name, _dim)
    if json_:
        emit_json(
            [
                {
                    "version": r.version,
                    "created_at": r.created_at,
                    "note": r.note,
                    "power": r.power,
                    "price_cents": r.price_cents,
                }
                for r in rows
            ]
        )
        return
    table = Table(title=f"history — {name}")
    for col in ("version", "date", "note", "power", "price"):
        table.add_column(col)
    for r in rows:
        power = NA if r.power is None else f"{r.power:.1f}"
        table.add_row(f"v{r.version}", r.created_at, r.note, power, _fmt_eur(r.price_cents))
    out.print(table)
    out.print(f"power: {sparkline([r.power for r in rows if r.power is not None])}")
    out.print(f"price: {sparkline([r.price_cents / 100 for r in rows])}")


# ------------------------------------------------------------------------ theme
@deck_app.command("theme")
@handled
def theme_cmd(
    name: NAME,
    set_: Annotated[
        list[str] | None,
        typer.Option("--set", help="Choose this theme (repeat: the first is the primary)."),
    ] = None,
    clear: Annotated[bool, typer.Option("--clear", help="Back to the automatic theme.")] = False,
    list_: Annotated[
        bool, typer.Option("--list", help="List the themes of the commander and exit.")
    ] = False,
    version: VERSION = None,
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Show (or choose) the deck themes: your choice, else EDHREC profiles, else mechanics."""
    session = open_cli_session(db, create=False)
    if list_:
        infos = edhrec_service.commander_themes(session, name)
        if json_:
            emit_json([asdict(i) for i in infos])
            return
        table = Table(title="themes of the commander")
        for column in ("theme", "decks", "chosen", "cards"):
            table.add_column(column)
        for info in infos:
            table.add_row(
                info.name,
                f"{info.decks:,}",
                "-" if info.chosen is None else str(info.chosen + 1),
                "yes" if info.downloaded else "to download (sync --edhrec SLUG --theme NAME)",
            )
        out.print(table if infos else "No EDHREC data for this commander (sync --edhrec).")
        return
    if set_:
        edhrec_service.set_themes(session, name, set_)
    deck, result = decks_service.theme(session, name, version, set_=(), clear=clear)
    if json_:
        emit_json(asdict(result))
        return
    chosen = " (your choice)" if result.source == "chosen" else ""
    out.print(f"[bold]{name}[/bold] — source: {result.source}{chosen}")
    out.print(f"primary: {result.primary or NA}")
    out.print(f"secondary: {', '.join(result.secondary) or '-'}")
    table = Table(title="theme scores")
    table.add_column("theme")
    table.add_column("S*", justify="right")
    table.add_column("S", justify="right")
    raw = dict(result.raw_scores)
    for theme, score in result.scores[:10]:
        table.add_row(theme, f"{score:.3f}", f"{raw.get(theme, score):.3f}")
    out.print(table)
    names = {e.card.oracle_id: e.card.name for e in deck.entries}
    out.print(f"on theme: {result.n_on_theme} cards")
    out.print(", ".join(sorted(names[o] for o in result.on_theme)[:30]), highlight=False)


# ------------------------------------------------------------------------ stats
@deck_app.command("stats")
@handled
def stats_cmd(
    name: NAME,
    version: VERSION = None,
    no_sim: Annotated[bool, typer.Option("--no-sim", help="Skip the simulation.")] = False,
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Full deck report: pillars, power, drivers, theme, how it plays, mana, roles, combos."""
    session = open_cli_session(db, create=False)
    report = stats_service.deck_report(session, name, version, simulate=not no_sim)
    if json_:
        emit_json(stats_service.stats_json(report))
        return
    result = report.analysis
    render_report(
        out,
        name,
        report.deck.version,
        report.deck.note,
        result.entries,
        result.report,
        result.prices,
        session.cfg,
        report.previous,
        sim_seconds=result.sim_seconds,
        previous_label=f"v{report.parent_version}" if report.parent_version else "",
        price_info=result.price_info,
        profile_label=report.profile_label,
    )


# --------------------------------------------------------------------- marginal
@deck_app.command("marginal")
@handled
def marginal_cmd(
    name: NAME,
    top: Annotated[int | None, typer.Option("--top", help="Rows to show.")] = None,
    version: VERSION = None,
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Marginal value per card: the least useful first (docs/04 §13)."""
    session = open_cli_session(db, create=False)
    report = stats_service.marginal_report(session, name, version)
    values = report.values
    shown = values[: top if top is not None else session.cfg.report.marginal_top]
    if json_:
        emit_json({"seconds": report.seconds, "marginal": [asdict(m) for m in shown]})
        return
    table = Table(title=f"Valore marginale — {name} v{report.deck.version} (meno utili in alto)")
    table.add_column("carta")
    table.add_column("Δ base", justify="right")
    table.add_column("Δ power", justify="right")
    for pillar in PILLAR_NAMES:
        table.add_column(f"Δ {pillar[:4]}", justify="right")
    table.add_column("sostituita da")
    for m in shown:
        table.add_row(
            m.name,
            f"{m.delta_base:+.3f}",
            f"{m.delta_power:+.2f}",
            *(f"{m.delta_pillars[p]:+.1f}" for p in PILLAR_NAMES),
            m.replaced_by or "-",
        )
    out.print(table)
    if report.violations:
        err.print(
            f"[red]BUG:[/red] togliere {', '.join(report.violations)} abbassa Efficiency "
            "(viola l'invariante di doc 04 §13)"
        )
    out.print(
        f"Invariante doc 04 §13 (togliere una carta non-ramp con cmc > media non abbassa "
        f"Efficiency): {report.checked} carte controllate, {len(report.violations)} violazioni."
    )
    out.print(
        f"{len(values)} carte valutate in {report.seconds:.2f} s (simulazione di D riusata). "
        "Δ = valore(D) − valore(D senza la carta): negativo = senza la carta il punteggio SALE "
        "(candidata al taglio), positivo = la carta aiuta. Ordine: Δ base (power prima di "
        "pavimenti/tetti), poi somma dei Δ pilastri; Δ power è dopo pavimenti/tetti."
    )


# --------------------------------------------------------------------------- edit
def _parse_picks(text: str | None) -> list[int]:
    """``"1,4,7"`` → ``[1, 4, 7]``; empty or malformed is an error (nothing is pre-selected)."""
    try:
        return [int(part) for part in (text or "").replace(" ", "").split(",") if part]
    except ValueError as exc:
        err.print(f"[red]--pick expects numbers like 1,4,7, got {text!r}[/red]")
        raise typer.Exit(code=2) from exc


@deck_app.command("edit")
@handled
def edit_cmd(
    name: NAME,
    add: Annotated[
        list[str] | None, typer.Option("--add", help="Card to add (repeatable).")
    ] = None,
    remove: Annotated[
        list[str] | None, typer.Option("--remove", help="Card to remove (repeatable).")
    ] = None,
    note: Annotated[str, typer.Option("--note", help="Note of the new version.")] = "",
    preview: Annotated[
        bool, typer.Option("--preview", help="Show the deltas without saving.")
    ] = False,
    from_version: Annotated[
        int | None, typer.Option("--from-version", help="Version to edit (default: latest).")
    ] = None,
    suggestions: Annotated[
        int | None,
        typer.Option("--suggestions", help="Start from a saved suggestion set (optimize list)."),
    ] = None,
    pick: Annotated[
        str | None,
        typer.Option("--pick", help="Suggestion numbers you choose, e.g. 1,4,7 (no default)."),
    ] = None,
    save: Annotated[
        bool,
        typer.Option("--save", help="With --suggestions: store the result (needs --note)."),
    ] = False,
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Edit the list: save a new version, or with --preview only show the deltas.

    With --suggestions ID --pick N,N the edit starts from the suggestions YOU picked; it is only
    shown (preview) unless you also pass --save --note TEXT.
    """
    session = open_cli_session(db, create=False)
    if suggestions is None and (pick is not None or save):
        err.print("[red]--pick and --save need --suggestions ID[/red]")
        raise typer.Exit(code=2)
    if suggestions is not None:
        if from_version is not None:
            err.print("[red]--from-version cannot be used with --suggestions[/red]")
            raise typer.Exit(code=2)
        if save and not note.strip():
            err.print("[red]--save needs --note TEXT[/red]")
            raise typer.Exit(code=2)
        preview = preview or not save  # suggestions are never saved without an explicit --save
    try:
        if suggestions is not None:
            plan = optimize_service.edit_from_suggestions(
                session, name, suggestions, _parse_picks(pick), add or [], remove or [],
                preview=preview, allow_invalid=False,
            )  # fmt: skip
        else:
            plan = decks_service.prepare_edit(
                session, name, add or [], remove or [], from_version,
                preview=preview, allow_invalid=False,
            )  # fmt: skip
    except CardNotFound as exc:
        hints = f" — did you mean: {', '.join(exc.suggestions)}" if exc.suggestions else ""
        err.print(f"[red]Card not found:[/red] {escape(exc.name)}{escape(hints)}", highlight=False)
        raise typer.Exit(code=1) from exc
    except ServiceError as exc:
        if str(exc).startswith("nothing to do"):
            err.print("[red]nothing to do:[/red] pass --add and/or --remove")
            raise typer.Exit(code=1) from exc
        fail(exc)
    for line in plan.problems:
        err.print(f"[red]error:[/red] {escape(line)}", highlight=False)
    if plan.problems:
        raise typer.Exit(code=1)
    for line in plan.warnings:
        err.print(f"[yellow]warning:[/yellow] {escape(line)}", highlight=False)
    for line in plan.errors:
        err.print(f"[red]invalid:[/red] {escape(line)}", highlight=False)
    if plan.blocked or plan.comparison is None:
        raise typer.Exit(code=1)
    cmp = plan.comparison
    base = plan.base
    if json_:
        emit_json(
            decks_service.comparison_payload(
                cmp.diff, cmp.old_stats, cmp.new_stats, cmp.deltas, session.cfg
            )
        )
    else:
        label = "anteprima" if preview else "nuova versione"
        render_comparison(
            f"[bold]{name}[/bold] v{base.version} → {label}",
            f"v{base.version}",
            "edit",
            cmp.diff,
            cmp.names,
            cmp.old_stats,
            cmp.new_stats,
            cmp.deltas,
            session.cfg,
        )
        if plan.sim_seconds is not None:
            out.print(f"[dim]simulazione: {plan.sim_seconds:.2f} s[/dim]")
    if preview:
        if not json_:
            out.print("[dim]--preview: nothing was saved.[/dim]")
        return
    number = decks_service.save_edit(session, plan, note, _dim)
    out.print(f"deck [bold]{name}[/bold] v{number} saved")


@deck_app.command("archive")
@handled
def archive_cmd(name: NAME, db: DbOption = None) -> None:
    """Hide a deck from the list, keeping all its versions."""
    session = open_cli_session(db, create=False)
    decks_service.require_deck(session, name)
    desktop_service.archive(session, name)
    out.print(f"deck [bold]{escape(name)}[/bold] archived")


@deck_app.command("unarchive")
@handled
def unarchive_cmd(name: NAME, db: DbOption = None) -> None:
    """Bring an archived deck back to the list."""
    session = open_cli_session(db, create=False)
    desktop_service.unarchive(session, name)
    out.print(f"deck [bold]{escape(name)}[/bold] back in the list")


@deck_app.command("rename")
@handled
def rename_cmd(
    old: Annotated[str, typer.Argument(help="Current name of the deck.")],
    new: Annotated[str, typer.Argument(help="New name of the deck.")],
    db: DbOption = None,
) -> None:
    """Give a deck another name (versions and statistics follow it)."""
    session = open_cli_session(db, create=False)
    desktop_service.rename_deck(session, old, new)
    out.print(f"deck [bold]{escape(old)}[/bold] is now [bold]{escape(new.strip())}[/bold]")


@deck_app.command("note")
@handled
def note_cmd(
    name: NAME,
    version: Annotated[int, typer.Argument(help="Version number.")],
    text: Annotated[str, typer.Argument(help="New note of the version (not empty).")],
    db: DbOption = None,
) -> None:
    """Change the note of a saved version; its cards do not change."""
    session = open_cli_session(db, create=False)
    desktop_service.set_version_note(session, name, version, text)
    out.print(f"deck [bold]{escape(name)}[/bold] v{version}: note changed")


@deck_app.command("goals")
@handled
def goals_cmd(
    name: NAME,
    set_playstyle: Annotated[
        str | None,
        typer.Option(
            "--set-playstyle",
            help='Replace the playstyles: "Drain,Aristocratici" ("" removes them all).',
        ),
    ] = None,
    goal: Annotated[
        list[str] | None,
        typer.Option(
            "--goal",
            help="Add or replace a goal as metric:min:max (probabilities in %; empty end = open).",
        ),
    ] = None,
    remove_goal: Annotated[
        list[str] | None, typer.Option("--remove-goal", help="Remove the goal of a metric.")
    ] = None,
    version: VERSION = None,
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Show the playstyles and goals of a deck (chosen by you), or change them."""
    session = open_cli_session(db, create=False)
    saved = goals_service.get(session, name)
    if set_playstyle is not None or goal or remove_goal:
        tags = (
            goals_service.resolve_tags(session, set_playstyle)
            if set_playstyle is not None
            else saved.playstyles
        )
        kept = {g.metric: g for g in saved.goals}
        for metric in remove_goal or ():
            if kept.pop(metric, None) is None:
                raise ServiceError(f"{name} has no goal for {metric}")
        for text in goal or ():
            parsed = goals_service.parse_goal(text)
            kept[parsed.metric] = parsed
        saved = goals_service.set_goals(session, name, tags, list(kept.values()))
    statuses = goals_service.evaluate(session, name, version)
    styles = goals_service.playstyles(session).styles
    if json_:
        emit_json(
            {
                "playstyles": list(saved.playstyles),
                "goals": [
                    {
                        "metric": s.metric,
                        "min": s.lo,
                        "max": s.hi,
                        "value": s.value,
                        "score": s.score,
                        "state": s.state,
                    }
                    for s in statuses
                ],
            }
        )
        return
    labels = ", ".join(styles[t].label for t in saved.playstyles) or "nessuno"
    out.print(f"[bold]{escape(name)}[/bold] — playstyle: {escape(labels)}")
    if not statuses:
        out.print("nessun traguardo (aggiungine uno con --goal metrica:min:max)")
        return
    table = Table("Traguardo", "Fascia", "Ora", "Stato")
    shown = {"ok": "dentro", "off": "fuori", "unknown": "non calcolabile"}
    for s in statuses:
        table.add_row(
            s.label,
            goals_service.band_text(s.metric, s.lo, s.hi),
            goals_service.value_text(s.metric, s.value),
            shown[s.state],
        )
    out.print(table)


@deck_app.command("delete")
@handled
def delete_cmd(
    name: NAME,
    confirm: Annotated[
        str | None,
        typer.Option("--confirm", help="Repeat the deck name to delete without the prompt."),
    ] = None,
    db: DbOption = None,
) -> None:
    """Delete a deck and all its versions. Cannot be undone."""
    session = open_cli_session(db, create=False)
    if confirm is None:
        confirm = typer.prompt(f"This deletes {name} and all its versions. Type its name")
    removed = desktop_service.delete_deck(session, name, confirm)
    out.print(f"deck [bold]{escape(name)}[/bold] deleted ({removed} versions)")
