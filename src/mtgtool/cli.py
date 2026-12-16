"""Command line interface (docs/07-decks-io-cli.md §6). Phase A: sync --cards, classify, card."""

from __future__ import annotations

import sys
from dataclasses import asdict
from typing import Annotated

import typer
from rich.markup import escape
from rich.table import Table

from mtgtool import __version__
from mtgtool.cli_admin import config_app, db_app, register_shortcuts
from mtgtool.cli_common import (
    DbOption,
    DefaultShowGroup,
    JsonOption,
    emit_json,
    err,
    handled,
    open_cli_session,
    out,
    progress_printer,
)
from mtgtool.cli_deck import deck_app
from mtgtool.cli_optimize import register as register_optimize
from mtgtool.cli_prices import prices_app
from mtgtool.services import cards as cards_service
from mtgtool.services import updates as updates_service
from mtgtool.services.cards import CardSheet
from mtgtool.services.sync import SyncRequest, run_sync

app = typer.Typer(
    name="mtgtool",
    help="Build, analyse and optimise Magic: The Gathering Commander decks (offline).",
    no_args_is_help=True,
    add_completion=False,
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"mtgtool {__version__}")
        raise typer.Exit()


app.add_typer(deck_app, name="deck")
app.add_typer(db_app, name="db")
app.add_typer(config_app, name="config")
app.add_typer(prices_app, name="prices")
register_shortcuts(app)
register_optimize(app, deck_app)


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


# ------------------------------------------------------------------------ sync
@app.command()
@handled
def sync(
    all_: Annotated[bool, typer.Option("--all", help="Run every available sync step.")] = False,
    cards: Annotated[
        bool, typer.Option("--cards", help="Scryfall bulk data → card/printing.")
    ] = False,
    tags: Annotated[
        bool, typer.Option("--tags", help="Scryfall Tagger otags (bulk oracle_tags).")
    ] = False,
    edhrec: Annotated[
        str | None,
        typer.Option("--edhrec", help="EDHREC commander slug (or deck name): commander + themes."),
    ] = None,
    theme: Annotated[
        list[str] | None,
        typer.Option("--theme", help="With --edhrec: download only the pages of these themes."),
    ] = None,
    combos: Annotated[
        bool, typer.Option("--combos", help="Commander Spellbook bulk dump (810 MB).")
    ] = False,
    combos_deck: Annotated[
        str | None,
        typer.Option(
            "--combos-deck", help="Online Spellbook check (combos + bracket) of one deck."
        ),
    ] = None,
    prices: Annotated[
        bool, typer.Option("--prices", help="Cardmarket, CardTrader (token) and Scryfall prices.")
    ] = False,
    reparse: Annotated[
        bool, typer.Option("--reparse", help="Re-parse cached files, no network.")
    ] = False,
    check: Annotated[
        bool,
        typer.Option("--check", help="Only ask Scryfall for new cards and ban changes."),
    ] = False,
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Download data (the only command that uses the network) and rebuild derived tables."""
    if check:  # two small searches, nothing is downloaded
        session = open_cli_session(db, refresh=False)
        found = updates_service.check_updates(session)
        if found is None:
            err.print("No check: no cards sync yet, or Scryfall cannot be reached.")
            raise typer.Exit(code=1)
        if json_:
            emit_json(
                {
                    "new_cards": found.new_cards,
                    "newly_banned": list(found.newly_banned),
                    "unbanned": list(found.unbanned),
                    "since": found.since,
                }
            )
            return
        out.print(f"new cards (since {found.since}): {found.new_cards}")
        out.print(f"newly banned: {', '.join(found.newly_banned) or '-'}")
        out.print(f"unbanned: {', '.join(found.unbanned) or '-'}")
        return
    request = SyncRequest(
        cards=cards, tags=tags, edhrec=edhrec, edhrec_themes=tuple(theme or ()),
        combos=combos, combos_deck=combos_deck,
        prices=prices, all=all_, reparse=reparse,
    )  # fmt: skip
    if request.nothing:  # same exit status and message as the service, before opening the DB
        err.print(
            "Nothing to do: pass --cards, --tags, --edhrec SLUG, --combos, --prices or --all."
        )
        raise typer.Exit(code=2)
    if all_:
        err.print("[dim]--all runs: cards → tags → classify → edhrec → combos → prices.[/dim]")
    session = open_cli_session(db, refresh=False)
    rows = run_sync(session, request, progress_printer)
    if json_:
        emit_json(rows)
        return
    table = Table(title="sync summary")
    table.add_column("table")
    table.add_column("rows", justify="right")
    for key, value in rows.items():
        table.add_row(key, str(value))
    out.print(table)


# --------------------------------------------------------------------- classify
@app.command()
@handled
def classify(
    card: Annotated[
        str | None, typer.Option("--card", help="Only this card; print the detail.")
    ] = None,
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Recompute roles, features and mechanics (deterministic, idempotent)."""
    session = open_cli_session(db, create=False, refresh=False)
    if card is None:
        count = cards_service.classify_cards(session)
        if json_:
            emit_json({"classified": count})
        else:
            out.print(f"classified {count} cards")
        return
    found = cards_service.find_card(session, card)
    cards_service.classify_card(session, found)
    _show_card(cards_service.card_sheet(session, found), json_)


# ------------------------------------------------------------------------- card
card_app = typer.Typer(
    cls=DefaultShowGroup,
    help="Card sheet (`card NAME`) and text search (`card search TEXT`).",
    no_args_is_help=True,
)
app.add_typer(card_app, name="card")


@card_app.command("show")
@handled
def card(
    name: Annotated[str, typer.Argument(help="Card name (case/accent-insensitive).")],
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Card sheet: roles, intensities, features, mechanics, price."""
    session = open_cli_session(db, create=False)
    found = cards_service.find_card(session, name)
    _show_card(cards_service.card_sheet(session, found), json_)


@card_app.command("search")
@handled
def card_search(
    text: Annotated[str, typer.Argument(help="Words of the name, type line or rules text.")],
    limit: Annotated[int, typer.Option("--limit", help="Maximum results.")] = 20,
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Full-text card search (prefix match, every word must appear)."""
    session = open_cli_session(db, create=False)
    hits = cards_service.search_cards(session, text, limit)
    if json_:
        emit_json([asdict(h) for h in hits])
        return
    if not hits:
        out.print("No card matches.")
        return
    table = Table(title=f'Cards matching "{escape(text)}"')
    for column in ("Name", "Cost", "Type", "Text"):
        table.add_column(column)
    for h in hits:
        table.add_row(escape(h.name), escape(h.mana_cost), escape(h.type_line), escape(h.snippet))
    out.print(table)


COMMANDER_STATUS = {"legal": "legal", "banned": "banned", "not_legal": "not legal"}


def _show_card(sheet: CardSheet, json_: bool) -> None:
    c = sheet.card
    roles, features, mechanics = sheet.roles, sheet.features, sheet.mechanics
    price = sheet.price_cents
    if json_:
        emit_json(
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
        f" · commander: {COMMANDER_STATUS.get(c.commander_status, c.commander_status)}"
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
