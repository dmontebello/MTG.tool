"""``mtgtool deck ...`` commands (docs/07 §6), phase B subset."""

from __future__ import annotations

import sqlite3
import sys
from dataclasses import asdict
from typing import Annotated, Any

import typer
from rich.markup import escape
from rich.table import Table

from mtgtool.cli_common import DbOption, JsonOption, emit_json, err, load_cfg, open_conn, out
from mtgtool.config import Config
from mtgtool.db import repo_decks, repo_prices
from mtgtool.decks import io_text, versioning
from mtgtool.decks.analysis import theme_for_deck
from mtgtool.decks.data import load_entries
from mtgtool.decks.diff import diff_versions
from mtgtool.decks.pipeline import analyze, ensure_stats, save_stats, stats_payload, to_stats
from mtgtool.domain.models import DeckEntry, Role
from mtgtool.domain.slugs import commander_slug
from mtgtool.metrics.report import BaseStats, compute_base_stats, metric_deltas, sim_deltas
from mtgtool.platform import ClipboardError, copy_to_clipboard, to_local_path
from mtgtool.report_render import arrow as _arrow
from mtgtool.report_render import render_report, render_sim_deltas

deck_app = typer.Typer(help="Decks: import, versions, statistics.", no_args_is_help=True)

NAME = Annotated[str, typer.Argument(help="Deck name.")]
VERSION = Annotated[int | None, typer.Option("--version", help="Version number (default: latest).")]
SPARK = "▁▂▃▄▅▆▇█"
NA = "n/d"
# Display order for the role grouping of `deck show` (first role with intensity wins ties).
GROUP_ORDER = [str(r) for r in Role]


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


def _deck_or_exit(conn: sqlite3.Connection, name: str) -> sqlite3.Row:
    deck = repo_decks.get_deck(conn, name)
    if deck is None:
        known = ", ".join(r["name"] for r in repo_decks.list_decks(conn)) or "none"
        err.print(f"[red]Deck not found:[/red] {name} (existing: {known})")
        raise typer.Exit(code=1)
    return deck


def _load(
    conn: sqlite3.Connection, name: str, version: int | None
) -> tuple[sqlite3.Row, versioning.LoadedVersion, list[DeckEntry]]:
    deck = _deck_or_exit(conn, name)
    try:
        loaded = versioning.load_version(conn, deck["deck_id"], version)
    except versioning.VersioningError as exc:
        err.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc
    return deck, loaded, load_entries(conn, loaded.meta.cards)


def _stats_for(
    conn: sqlite3.Connection, cfg: Config, entries: list[DeckEntry]
) -> tuple[BaseStats, dict[str, int | None]]:
    prices = repo_prices.reference_prices(conn, cfg, [e.card.oracle_id for e in entries])
    return compute_base_stats(entries, prices, cfg), prices


def _store_stats(conn: sqlite3.Connection, cfg: Config, name: str, version: int) -> None:
    """Compute and cache the stats of a freshly saved version (docs/07 §4)."""
    deck = repo_decks.get_deck(conn, name)
    if deck is not None:
        _power_of(conn, cfg, deck, version)


def _power_of(
    conn: sqlite3.Connection, cfg: Config, deck: sqlite3.Row, version: int | None
) -> float | None:
    """Power level of a version (cached in ``deck_version_stats``); ``None`` if not computable."""
    try:
        return float(ensure_stats(conn, cfg, deck, version)["power"])  # type: ignore[arg-type]
    except Exception as exc:  # incomplete decks (--allow-invalid) may not be analysable
        err.print(f"[dim]power of {deck['name']} v{version}: {exc}[/dim]")
        return None


def _fmt_eur(cents: int | None) -> str:
    return "n/d" if cents is None else f"{cents / 100:.2f} €"


# ------------------------------------------------------------------- import/save
@deck_app.command("import")
def import_cmd(
    name: NAME,
    file: Annotated[str, typer.Argument(help="Text file, or - for stdin.")],
    note: Annotated[str, typer.Option("--note", help="Version note.")] = "",
    allow_invalid: Annotated[
        bool, typer.Option("--allow-invalid", help="Save incomplete lists (work in progress).")
    ] = False,
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Create a deck from a Moxfield-style text list."""
    cfg = load_cfg()
    conn = open_conn(cfg, db, create=False)
    result = io_text.import_text(conn, _read_text(file), cfg, allow_invalid=allow_invalid)
    for line in (*result.errors, *result.unresolved):
        err.print(f"[red]error:[/red] {escape(line)}", highlight=False)
    for line in result.warnings:
        err.print(f"[yellow]warning:[/yellow] {escape(line)}", highlight=False)
    if not result.ok:
        err.print("[red]Import aborted: nothing was saved.[/red]")
        raise typer.Exit(code=1)
    try:
        deck_id, version = versioning.create_deck(
            conn, name, result.cards, note, commander_slug(result.commander_names) or None
        )
    except versioning.VersioningError as exc:
        err.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc
    _store_stats(conn, cfg, name, version)
    total = sum(c.qty for c in result.cards if c.board != "maybe")
    if json_:
        emit_json(
            {"deck_id": deck_id, "version": version, "cards": total, "warnings": result.warnings}
        )
    else:
        out.print(f"deck [bold]{name}[/bold] v{version} saved: {total} cards")


@deck_app.command("save")
def save_cmd(
    name: NAME,
    file: Annotated[str, typer.Argument(help="Complete list, or - for stdin.")],
    note: Annotated[str, typer.Option("--note", help="Version note.")] = "",
    allow_invalid: Annotated[bool, typer.Option("--allow-invalid")] = False,
    db: DbOption = None,
) -> None:
    """Save a new version from a complete list."""
    cfg = load_cfg()
    conn = open_conn(cfg, db, create=False)
    deck = _deck_or_exit(conn, name)
    result = io_text.import_text(conn, _read_text(file), cfg, allow_invalid=allow_invalid)
    for line in (*result.errors, *result.unresolved):
        err.print(f"[red]error:[/red] {escape(line)}", highlight=False)
    if not result.ok:
        raise typer.Exit(code=1)
    try:
        version = versioning.new_version(conn, deck["deck_id"], result.cards, note)
    except versioning.VersioningError as exc:
        err.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc
    _store_stats(conn, cfg, name, version)
    out.print(f"deck [bold]{name}[/bold] v{version} saved")


# ------------------------------------------------------------------------- list
@deck_app.command("list")
def list_cmd(db: DbOption = None, json_: JsonOption = False) -> None:
    """Decks with latest version, power and price."""
    cfg = load_cfg()
    conn = open_conn(cfg, db, create=False)
    rows: list[dict[str, Any]] = []
    for deck in repo_decks.list_decks(conn):
        version = repo_decks.latest_version(conn, deck["deck_id"])
        loaded = versioning.load_version(conn, deck["deck_id"], version)
        prices = repo_prices.reference_prices(conn, cfg, [c.oracle_id for c in loaded.meta.cards])
        total = sum(
            c.qty * (prices.get(c.oracle_id) or 0) for c in loaded.meta.cards if c.board != "maybe"
        )
        rows.append(
            {
                "name": deck["name"],
                "version": version,
                "cards": sum(c.qty for c in loaded.meta.cards if c.board != "maybe"),
                "power": _power_of(conn, cfg, deck, version),
                "price_cents": total,
            }
        )
    if json_:
        emit_json(rows)
        return
    table = Table(title="decks")
    for col in ("name", "version", "cards", "power", "price"):
        table.add_column(col, justify="left" if col == "name" else "right")
    for r in rows:
        power = NA if r["power"] is None else f"{r['power']:.1f}"
        table.add_row(
            r["name"], f"v{r['version']}", str(r["cards"]), power, _fmt_eur(r["price_cents"])
        )
    out.print(table)


# ------------------------------------------------------------------------- show
def _primary_role(e: DeckEntry) -> str:
    if not e.roles:
        return "OTHER"
    return max(e.roles, key=lambda r: (e.roles[r], -GROUP_ORDER.index(r)))


@deck_app.command("show")
def show_cmd(
    name: NAME, version: VERSION = None, db: DbOption = None, json_: JsonOption = False
) -> None:
    """Card list grouped by primary role."""
    cfg = load_cfg()
    conn = open_conn(cfg, db, create=False)
    _deck, loaded, entries = _load(conn, name, version)
    groups: dict[str, list[DeckEntry]] = {}
    for e in entries:
        key = (
            "COMMANDER"
            if e.board == "commander"
            else "MAYBE"
            if e.board == "maybe"
            else _primary_role(e)
        )
        groups.setdefault(key, []).append(e)
    order = ["COMMANDER", *GROUP_ORDER, "OTHER", "MAYBE"]
    if json_:
        emit_json(
            {
                k: [{"name": e.card.name, "qty": e.qty} for e in groups[k]]
                for k in order
                if k in groups
            }
        )
        return
    out.print(f"[bold]{name}[/bold] v{loaded.meta.version} — {loaded.meta.note or '(no note)'}")
    for key in order:
        if key not in groups:
            continue
        cards = groups[key]
        out.print(f"\n[bold]{key}[/bold] ({sum(e.qty for e in cards)})")
        for e in cards:
            out.print(f"  {e.qty} {e.card.name}", highlight=False)


# ----------------------------------------------------------------------- export
@deck_app.command("export")
def export_cmd(
    name: NAME,
    version: VERSION = None,
    clip: Annotated[bool, typer.Option("--clip", help="Copy to the clipboard.")] = False,
    sections: Annotated[bool, typer.Option("--sections", help="Commander/Deck headers.")] = False,
    include_maybe: Annotated[bool, typer.Option("--include-maybe")] = False,
    db: DbOption = None,
) -> None:
    """Export the list as Moxfield text."""
    cfg = load_cfg()
    conn = open_conn(cfg, db, create=False)
    _deck, loaded, entries = _load(conn, name, version)
    by_id = {e.card.oracle_id: e.card for e in entries}
    text = io_text.export_text(
        [(by_id[c.oracle_id], c) for c in loaded.meta.cards],
        sections=sections,
        include_maybe=include_maybe,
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
def diff_cmd(
    name: NAME,
    v1: Annotated[int, typer.Argument(help="Older version.")],
    v2: Annotated[int, typer.Argument(help="Newer version.")],
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Card diff plus metric deltas between two versions."""
    cfg = load_cfg()
    conn = open_conn(cfg, db, create=False)
    _d, old, old_entries = _load(conn, name, v1)
    _d, new, new_entries = _load(conn, name, v2)
    diff = diff_versions(old.meta.cards, new.meta.cards)
    names = {e.card.oracle_id: e.card.name for e in (*old_entries, *new_entries)}
    deltas = metric_deltas(
        _stats_for(conn, cfg, old_entries)[0], _stats_for(conn, cfg, new_entries)[0], cfg
    )
    deck = _deck_or_exit(conn, name)
    old_stats, new_stats = ensure_stats(conn, cfg, deck, v1), ensure_stats(conn, cfg, deck, v2)
    if json_:
        emit_json(
            {
                "diff": asdict(diff),
                "power": [old_stats["power"], new_stats["power"]],
                "pillars": [old_stats["pillars"], new_stats["pillars"]],
                "sim": [
                    asdict(d) for d in sim_deltas(old_stats.get("sim"), new_stats.get("sim"), cfg)
                ],
                "metrics": [asdict(d) for d in deltas],
            }
        )
        return
    out.print(f"[bold]{name}[/bold] v{v1} → v{v2}")
    for oid, qty in diff.removed:
        out.print(f"[red]- {qty} {names[oid]}[/red]", highlight=False)
    for oid, qty in diff.added:
        out.print(f"[green]+ {qty} {names[oid]}[/green]", highlight=False)
    for oid, a, b in diff.qty_changed:
        out.print(f"[yellow]~ {names[oid]}: {a} → {b}[/yellow]", highlight=False)
    for oid, a, b in diff.board_moved:
        out.print(f"[yellow]~ {names[oid]}: {a} → {b}[/yellow]", highlight=False)
    if diff.empty:
        out.print("no card changes")
    limits = cfg.report.thresholds
    power_delta = float(new_stats["power"]) - float(old_stats["power"])  # type: ignore[arg-type]
    out.print(
        f"Power {old_stats['power']} → {new_stats['power']} "
        f"{_arrow(power_delta, limits.power)} ({power_delta:+.1f})"
    )
    for pillar in ("Consistency", "Efficiency", "Interaction", "Win"):
        before = float(old_stats["pillars"][pillar])  # type: ignore[index]
        after = float(new_stats["pillars"][pillar])  # type: ignore[index]
        out.print(
            f"  {pillar:<12} {before:5.1f} → {after:5.1f} {_arrow(after - before, limits.pillar)}"
            f" ({after - before:+.1f})"
        )
    render_sim_deltas(
        out, old_stats.get("sim"), new_stats.get("sim"), cfg, f"v{v1} (simulation, same seed)"
    )
    table = Table(title="metric deltas")
    for col in ("metric", "v" + str(v1), "v" + str(v2), "delta", ""):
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
def history_cmd(name: NAME, db: DbOption = None, json_: JsonOption = False) -> None:
    """Versions with note, power and price, with sparklines."""
    cfg = load_cfg()
    conn = open_conn(cfg, db, create=False)
    deck = _deck_or_exit(conn, name)
    rows: list[dict[str, Any]] = []
    for v in repo_decks.list_versions(conn, deck["deck_id"]):
        loaded = versioning.load_version(conn, deck["deck_id"], v["version"])
        prices = repo_prices.reference_prices(conn, cfg, [c.oracle_id for c in loaded.meta.cards])
        total = sum(
            c.qty * (prices.get(c.oracle_id) or 0) for c in loaded.meta.cards if c.board != "maybe"
        )
        rows.append(
            {"version": v["version"], "created_at": v["created_at"][:16], "note": v["note"],
             "power": _power_of(conn, cfg, deck, v["version"]), "price_cents": total}
        )  # fmt: skip
    if json_:
        emit_json(rows)
        return
    table = Table(title=f"history — {name}")
    for col in ("version", "date", "note", "power", "price"):
        table.add_column(col)
    for r in rows:
        power = NA if r["power"] is None else f"{r['power']:.1f}"
        table.add_row(
            f"v{r['version']}", r["created_at"], r["note"], power, _fmt_eur(r["price_cents"])
        )
    out.print(table)
    powers = [r["power"] for r in rows if r["power"] is not None]
    out.print(f"power: {sparkline(powers)}")
    out.print(f"price: {sparkline([r['price_cents'] / 100 for r in rows])}")


# ------------------------------------------------------------------------ theme
@deck_app.command("theme")
def theme_cmd(
    name: NAME,
    set_: Annotated[str | None, typer.Option("--set", help="Force this theme.")] = None,
    clear: Annotated[bool, typer.Option("--clear", help="Remove the forced theme.")] = False,
    version: VERSION = None,
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Show (or force) the deck theme: EDHREC profiles, else mechanic fallback."""
    cfg = load_cfg()
    conn = open_conn(cfg, db, create=False)
    deck, _loaded, entries = _load(conn, name, version)
    if set_ is not None or clear:
        repo_decks.set_theme_override(conn, deck["deck_id"], None if clear else set_)
        deck = _deck_or_exit(conn, name)
    result = theme_for_deck(conn, cfg, deck, entries)
    if json_:
        emit_json(asdict(result))
        return
    forced = " (forced)" if result.source == "forced" else ""
    out.print(f"[bold]{name}[/bold] — source: {result.source}{forced}")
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
    names = {e.card.oracle_id: e.card.name for e in entries}
    out.print(f"on theme: {result.n_on_theme} cards")
    out.print(", ".join(sorted(names[o] for o in result.on_theme)[:30]), highlight=False)


# ------------------------------------------------------------------------ stats
@deck_app.command("stats")
def stats_cmd(
    name: NAME,
    version: VERSION = None,
    no_sim: Annotated[bool, typer.Option("--no-sim", help="Skip the simulation.")] = False,
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Full deck report: pillars, power, drivers, theme, how it plays, mana, roles, combos."""
    cfg = load_cfg()
    conn = open_conn(cfg, db, create=False)
    deck, loaded, entries = _load(conn, name, version)
    result = analyze(conn, cfg, deck, loaded, entries, simulate_games=not no_sim)
    stats = to_stats(result.report, result.entries)
    save_stats(conn, deck["deck_id"], loaded.meta.version, stats, result.report.sim)
    if json_:
        emit_json(
            {
                "deck": name,
                "version": loaded.meta.version,
                "stats": stats_payload(stats, result.report.sim),
            }
        )
        return
    parent = loaded.meta.parent_version
    previous = ensure_stats(conn, cfg, deck, parent, simulated=not no_sim) if parent else None
    render_report(
        out,
        name,
        loaded.meta.version,
        loaded.meta.note,
        result.entries,
        result.report,
        result.prices,
        cfg,
        previous,
        sim_seconds=result.sim_seconds,
        previous_label=f"v{parent}" if parent else "",
    )
