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
from mtgtool.domain.models import DeckEntry, Role
from mtgtool.domain.slugs import commander_slug
from mtgtool.metrics.report import BaseStats, compute_base_stats, metric_deltas, recommended_quota
from mtgtool.platform import ClipboardError, copy_to_clipboard, to_local_path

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
                "power": None,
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
        table.add_row(
            r["name"], f"v{r['version']}", str(r["cards"]), NA, _fmt_eur(r["price_cents"])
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
    if json_:
        emit_json({"diff": asdict(diff), "metrics": [asdict(d) for d in deltas]})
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
    """Versions with note and price (power/sparkline arrive with the full report, phase C)."""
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
             "power": None, "price_cents": total}
        )  # fmt: skip
    if json_:
        emit_json(rows)
        return
    table = Table(title=f"history — {name}")
    for col in ("version", "date", "note", "power", "price"):
        table.add_column(col)
    for r in rows:
        table.add_row(
            f"v{r['version']}", r["created_at"], r["note"], NA, _fmt_eur(r["price_cents"])
        )
    out.print(table)
    prices_series = [r["price_cents"] / 100 for r in rows]
    out.print(f"price trend: {sparkline(prices_series)}")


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
    table.add_column("S", justify="right")
    for theme, score in result.scores[:10]:
        table.add_row(theme, f"{score:.3f}")
    out.print(table)
    names = {e.card.oracle_id: e.card.name for e in entries}
    out.print(f"on theme: {result.n_on_theme} cards")
    out.print(", ".join(sorted(names[o] for o in result.on_theme)[:30]), highlight=False)


# ------------------------------------------------------------------------ stats
def _bar(value: int, peak: int, width: int = 24) -> str:
    return "█" * (round(value / peak * width) if peak else 0)


def render_stats(
    name: str,
    meta_version: int,
    note: str,
    entries: list[DeckEntry],
    stats: BaseStats,
    prices: dict[str, int | None],
    cfg: Config,
) -> None:
    """Phase-B report. Sections that need later phases print ``n/d`` with the phase."""
    gc = f" · {len(stats.game_changers)} Game Changer" if stats.game_changers else ""
    out.print(f"[bold]{name}[/bold] v{meta_version} — {note or '(no note)'}")
    out.print(
        f"Commander: {', '.join(stats.commanders)} · identity {''.join(stats.identity) or 'C'}{gc}"
    )
    missing = f" ({len(stats.price_missing)} without price)" if stats.price_missing else ""
    out.print(f"Power: {NA} (fase C) · Bracket: {NA} (fase C) · Tema: {NA} (fase C)")
    out.print(f"Prezzo totale: {_fmt_eur(stats.price_total_cents)}{missing}")
    out.print("\n[bold]Pilastri / Motivazioni / Come gira (sim)[/bold]: " + NA + " (fasi C–D)")

    l = stats.lands  # noqa: E741
    out.print("\n[bold]Mana[/bold]")
    out.print(
        f"  terre {l.land_count:g} (base {l.basic_count}, non base {l.nonbasic_count}, "
        f"bicolor {l.multicolor_land_count}, tappate {l.tapped_land_count}, "
        f"utility {l.utility_land_count})"
    )
    out.print(f"  consigliate {l.l_rec:g} · delta {l.land_delta:+g}")
    rec = stats.castability.recommended_sources
    for col, have in l.sources.items():
        wanted = rec.get(col, {})
        out.print(
            f"  fonti {col}: {have:.1f} (consigliate 1/2/3 pip: "
            f"{wanted.get(1, '-')}/{wanted.get(2, '-')}/{wanted.get(3, '-')})"
        )
    cast = stats.castability
    out.print(f"  castabilità media {cast.castability_mean:.3f}", highlight=False)
    if cast.commander_on_curve is not None:
        out.print(f"  commander in curva {cast.commander_on_curve:.3f}")
    for card_name, value in cast.least_castable:
        out.print(f"    meno castabile: {card_name} ({value:.2f})", highlight=False)

    c = stats.curve
    out.print(
        f"\n[bold]Curva[/bold] — media {c.avg_mv:.2f} · mediana {c.median_mv:g} · {c.curve_label}"
    )
    peak = max(c.histogram, default=0)
    for i, n in enumerate(c.histogram):
        label = f"{i}+" if i == len(c.histogram) - 1 else str(i)
        out.print(f"  {label:>2} {_bar(n, peak)} {n}")

    table = Table(title="Ruoli")
    for col in ("ruolo", "n", "efficace", "quota"):
        table.add_column(col, justify="left" if col == "ruolo" else "right")
    for role, rc in sorted(stats.roles.items(), key=lambda kv: -kv[1].eff):
        quota = recommended_quota(role, cfg)
        table.add_row(
            role,
            str(rc.count),
            f"{rc.eff:.1f}",
            "-" if quota is None else f"{quota[0]:g}-{quota[1]:g}",
        )
    out.print(table)
    ramp_quota = recommended_quota("RAMP", cfg)
    out.print(
        f"  RAMP totale: {stats.ramp.count} (efficace {stats.ramp.eff:.1f}), quota "
        + ("-" if ramp_quota is None else f"{ramp_quota[0]:g}-{ramp_quota[1]:g}")
    )

    t = stats.tutors
    out.print(f"\n[bold]Tutor[/bold] — {t.tutor_count} · qualità {t.tutor_quality:.1f}/20")
    for tname, intensity, scope, dest in t.tutors:
        out.print(f"  {tname} ({intensity:.2f}, scope {scope:g}, dest {dest:g})", highlight=False)
    i = stats.interaction
    counts = ", ".join(f"{k} {v}" for k, v in i.counts.items())
    out.print(f"[bold]Interazione[/bold] — {counts} · istantanea {i.instant_ratio:.0%}")
    out.print(f"[bold]Drain / Sinergia / Combo[/bold]: {NA} (fase C)")

    priced = sorted(
        ((prices.get(e.card.oracle_id) or 0, e.card.name) for e in entries if e.board != "maybe"),
        reverse=True,
    )[:10]
    out.print("\n[bold]Prezzo — 10 carte più care[/bold]")
    for cents, card_name in priced:
        out.print(f"  {cents / 100:>7.2f} €  {card_name}", highlight=False)


@deck_app.command("stats")
def stats_cmd(
    name: NAME,
    version: VERSION = None,
    no_sim: Annotated[bool, typer.Option("--no-sim", help="Skip the simulation.")] = False,
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Deck report (phase B: curve, mana, castability, roles, tutors, interaction, price)."""
    cfg = load_cfg()
    conn = open_conn(cfg, db, create=False)
    _deck, loaded, entries = _load(conn, name, version)
    stats, prices = _stats_for(conn, cfg, entries)
    if json_:
        emit_json({"deck": name, "version": loaded.meta.version, "stats": asdict(stats)})
        return
    if not no_sim:
        err.print("[dim]simulation arrives in phase D: showing the --no-sim report[/dim]")
    render_stats(name, loaded.meta.version, loaded.meta.note, entries, stats, prices, cfg)
