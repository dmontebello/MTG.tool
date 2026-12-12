"""Command line interface (docs/07-decks-io-cli.md §6). Phase A: sync --cards, classify, card."""

from __future__ import annotations

import json
import sqlite3
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console
from rich.table import Table

from mtgtool import __version__
from mtgtool.classify.pipeline import classify_all, classify_one
from mtgtool.config import Config, ConfigError, load_config, resolve_path
from mtgtool.db import repo_cards
from mtgtool.db.connection import open_db
from mtgtool.domain.models import Card
from mtgtool.sync.http import HttpClient, HttpError
from mtgtool.sync.scryfall import load_game_changers, sync_cards

app = typer.Typer(
    name="mtgtool",
    help="Build, analyse and optimise Magic: The Gathering Commander decks (offline).",
    no_args_is_help=True,
    add_completion=False,
)
out = Console()
err = Console(stderr=True)

DbOption = Annotated[Path | None, typer.Option("--db", help="SQLite database path.")]
JsonOption = Annotated[bool, typer.Option("--json", help="Machine-readable JSON output.")]

NOT_YET = {
    "tags": "E6",
    "edhrec": "C1",
    "combos": "C4",
    "prices": "E1",
}


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"mtgtool {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option("--version", callback=_version_callback, is_eager=True, help="Show version."),
    ] = False,
) -> None:
    """MTG.tool command line."""
    # Card names/text contain characters outside the Windows legacy code page.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def _load_cfg() -> Config:
    try:
        return load_config()
    except ConfigError as exc:
        err.print(f"[red]config error:[/red] {exc}")
        raise typer.Exit(code=2) from exc


def _open(cfg: Config, db: Path | None, *, create: bool = True) -> sqlite3.Connection:
    path = db if db is not None else resolve_path(cfg.paths.db)
    try:
        return open_db(path, create=create)
    except FileNotFoundError as exc:
        err.print(f"[red]{exc}[/red] — run `mtgtool sync --cards` first.")
        raise typer.Exit(code=1) from exc


def _emit_json(data: Any) -> None:
    typer.echo(json.dumps(data, ensure_ascii=False, indent=2, default=str))


# ------------------------------------------------------------------------ sync
@app.command()
def sync(
    all_: Annotated[bool, typer.Option("--all", help="Run every available sync step.")] = False,
    cards: Annotated[
        bool, typer.Option("--cards", help="Scryfall bulk data → card/printing.")
    ] = False,
    tags: Annotated[bool, typer.Option("--tags", help="Scryfall Tagger otags (task E6).")] = False,
    edhrec: Annotated[
        str | None, typer.Option("--edhrec", help="EDHREC commander slug (task C1).")
    ] = None,
    combos: Annotated[
        bool, typer.Option("--combos", help="Commander Spellbook (task C4).")
    ] = False,
    prices: Annotated[bool, typer.Option("--prices", help="Price sources (task E1).")] = False,
    reparse: Annotated[
        bool, typer.Option("--reparse", help="Re-parse cached files, no network.")
    ] = False,
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Download data (the only command that uses the network) and rebuild derived tables."""
    cfg = _load_cfg()
    requested = {"tags": tags, "edhrec": edhrec is not None, "combos": combos, "prices": prices}
    pending = [name for name, wanted in requested.items() if wanted]
    for name in pending:
        err.print(
            f"[yellow]sync --{name} is not implemented yet (roadmap task {NOT_YET[name]}).[/yellow]"
        )
    if pending and not (cards or all_):
        raise typer.Exit(code=2)
    if not (cards or all_):
        err.print("Nothing to do: pass --cards (or --all).")
        raise typer.Exit(code=2)
    if all_:
        err.print(
            "[dim]--all currently runs: cards → classify (more sources in later tasks).[/dim]"
        )

    conn = _open(cfg, db)
    cache_dir = resolve_path(cfg.paths.cache_dir)
    http = HttpClient(cfg.sync, cache_dir, offline=reparse)
    started = time.monotonic()

    def progress(msg: str) -> None:
        err.print(f"[dim]{msg}[/dim]", highlight=False)

    try:
        gc = load_game_changers(resolve_path(cfg.paths.game_changers))
        summary = sync_cards(conn, http, cfg, gc, progress)
        classified = classify_all(conn, cfg)
    except HttpError as exc:
        err.print(f"[red]sync failed:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    finally:
        http.close()
    elapsed = time.monotonic() - started
    result = {**asdict(summary), "classified": classified, "seconds": round(elapsed, 1)}
    if json_:
        _emit_json(result)
        return
    table = Table(title="sync summary")
    table.add_column("table")
    table.add_column("rows", justify="right")
    table.add_row("card", str(summary.cards))
    table.add_row("printing", str(summary.printings))
    table.add_row("classified", str(classified))
    out.print(table)
    out.print(
        f"skipped printings (tokens/unknown cards): {summary.skipped_printings} · {elapsed:.1f}s"
    )


# --------------------------------------------------------------------- classify
@app.command()
def classify(
    card: Annotated[
        str | None, typer.Option("--card", help="Only this card; print the detail.")
    ] = None,
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Recompute roles, features and mechanics (deterministic, idempotent)."""
    cfg = _load_cfg()
    conn = _open(cfg, db, create=False)
    if card is None:
        count = classify_all(conn, cfg)
        if json_:
            _emit_json({"classified": count})
        else:
            out.print(f"classified {count} cards")
        return
    found = _find_or_exit(conn, card)
    classify_one(conn, cfg, found)
    _show_card(conn, found, json_)


# ------------------------------------------------------------------------- card
@app.command()
def card(
    name: Annotated[str, typer.Argument(help="Card name (case/accent-insensitive).")],
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Card sheet: roles, intensities, features, mechanics, price."""
    cfg = _load_cfg()
    conn = _open(cfg, db, create=False)
    _show_card(conn, _find_or_exit(conn, name), json_)


def _find_or_exit(conn: sqlite3.Connection, name: str) -> Card:
    found = repo_cards.find_card(conn, name)
    if found is not None:
        return found
    err.print(f"[red]Card not found:[/red] {name}")
    suggestions = repo_cards.suggest_names(conn, name)
    if suggestions:
        err.print("Did you mean: " + ", ".join(suggestions))
    raise typer.Exit(code=1)


def _show_card(conn: sqlite3.Connection, c: Card, json_: bool) -> None:
    roles = repo_cards.card_roles(conn, c.oracle_id)
    features = repo_cards.card_features(conn, c.oracle_id)
    mechanics = repo_cards.card_mechanics(conn, c.oracle_id)
    price = repo_cards.cheapest_printing_cents(conn, c.oracle_id)
    if json_:
        _emit_json(
            {
                "card": asdict(c),
                "roles": [dict(r) for r in roles],
                "features": {r["feature"]: r["value"] for r in features},
                "mechanics": [dict(r) for r in mechanics],
                "price_eur_cents": price,
            }
        )
        return
    gc = " [bold yellow]Game Changer[/bold yellow]" if c.is_game_changer else ""
    out.print(f"[bold]{c.name}[/bold]  {c.mana_cost}  (cmc {c.cmc:g}){gc}")
    out.print(f"{c.type_line}")
    if c.oracle_text:
        out.print(f"[dim]{c.oracle_text}[/dim]", highlight=False)
    if c.power is not None:
        out.print(f"{c.power}/{c.toughness}")
    out.print(
        f"identity: {''.join(c.color_identity) or 'C'}"
        f" · commander legal: {'yes' if c.legal_commander else 'no'}"
        + (f" · EDHREC rank {c.edhrec_rank}" if c.edhrec_rank else "")
    )
    out.print(
        f"price (cheapest printing, Scryfall): {'n/a' if price is None else f'{price / 100:.2f} €'}"
    )
    if roles:
        table = Table(title="roles")
        table.add_column("role")
        table.add_column("intensity", justify="right")
        table.add_column("source")
        for r in roles:
            table.add_row(r["role"], f"{r['intensity']:.2f}", r["source"])
        out.print(table)
    else:
        out.print("roles: none (run `mtgtool classify` if the DB was just synced)")
    if features:
        out.print(
            "features: " + ", ".join(f"{r['feature']}={r['value']:g}" for r in features),
            highlight=False,
        )
    for direction in ("produce", "consume"):
        names = [
            f"{r['mechanic']}" + (f" ({r['weight']:g})" if r["weight"] != 1.0 else "")
            for r in mechanics
            if r["direction"] == direction
        ]
        if names:
            out.print(f"{direction}: " + ", ".join(names), highlight=False)


if __name__ == "__main__":
    app()
