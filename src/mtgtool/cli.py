"""Command line interface (docs/07-decks-io-cli.md §6). Phase A: sync --cards, classify, card."""

from __future__ import annotations

import sqlite3
import sys
import time
from collections.abc import Callable
from dataclasses import asdict
from typing import Annotated, Any

import typer
from rich.markup import escape
from rich.table import Table

from mtgtool import __version__
from mtgtool.classify.pipeline import classify_all, classify_one
from mtgtool.cli_admin import config_app, db_app, register_shortcuts
from mtgtool.cli_common import (
    DbOption,
    DefaultShowGroup,
    JsonOption,
    emit_json,
    err,
    load_cfg,
    open_conn,
    out,
)
from mtgtool.cli_deck import deck_app
from mtgtool.cli_optimize import register as register_optimize
from mtgtool.cli_prices import prices_app
from mtgtool.config import Config, cache_path, resolve_path
from mtgtool.db import repo_cards, repo_decks
from mtgtool.decks import versioning
from mtgtool.decks.data import load_entries
from mtgtool.domain.models import Card
from mtgtool.secrets import SecretsError, get_secret
from mtgtool.settings import load_settings
from mtgtool.sync.cardmarket import sync_cardmarket
from mtgtool.sync.cardtrader import TOKEN_NAME as CARDTRADER_TOKEN
from mtgtool.sync.cardtrader import sync_cardtrader
from mtgtool.sync.edhrec import sync_edhrec
from mtgtool.sync.http import HttpClient, HttpError
from mtgtool.sync.prices import compute_all_profiles, refresh_scryfall_quotes
from mtgtool.sync.scryfall import load_game_changers, sync_cards
from mtgtool.sync.scryfall_tags import sync_tags
from mtgtool.sync.spellbook import deck_request_body, sync_deck_online, sync_spellbook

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
def _sync_prices(
    conn: sqlite3.Connection, http: HttpClient, cfg: Config, progress: Callable[[str], None]
) -> dict[str, Any]:
    """Cardmarket + Scryfall quotes, CardTrader when a token is set, then consolidation."""
    rows: dict[str, Any] = {}
    try:
        cm = sync_cardmarket(conn, http, cfg, progress)
        rows["cardmarket"] = f"{cm.quotes} printings quoted ({cm.products} products in the guide)"
    except HttpError as exc:  # docs/01 §6: fall back on Scryfall prices
        err.print(f"[yellow]Cardmarket price guide unavailable ({exc}); using Scryfall.[/yellow]")
    rows["scryfall"] = f"{refresh_scryfall_quotes(conn)} printings quoted"
    try:
        token = get_secret(CARDTRADER_TOKEN)
    except SecretsError as exc:
        err.print(f"[yellow]CardTrader skipped: {exc}[/yellow]")
        token = None
    if token:
        ct = sync_cardtrader(conn, http, cfg, token, progress)
        rows["cardtrader"] = (
            f"{ct.listings} listings from {ct.calls} calls ({ct.expansion_calls} per expansion, "
            f"{ct.cards_wanted} cards wanted, "
            f"{ct.cards_without_expansion} not sold on CardTrader"
            + (", stopped at the call limit" if ct.stopped_at_limit else "")
            + (f", {ct.skipped_currency} offers skipped: not EUR" if ct.skipped_currency else "")
            + ")"
        )
    else:
        err.print(
            "[yellow]CardTrader skipped: no CARDTRADER_TOKEN "
            "(set it with `mtgtool config set-token`).[/yellow]"
        )
    settings = load_settings(cfg)
    for summary in compute_all_profiles(
        conn, cfg, settings.purchase_profile, settings.active_purchase_profile
    ):
        sources = ", ".join(f"{k} {v}" for k, v in sorted(summary.by_source.items()))
        rows[f"prices[{summary.profile}]"] = (
            f"{summary.priced} priced ({sources}), {summary.unpriced} without price"
        )
    return rows


def _edhrec_slugs(conn: sqlite3.Connection, target: str | None, *, all_decks: bool) -> list[str]:
    """Commander slugs to sync: an explicit slug / deck name, or every saved deck's commander."""
    slugs: list[str] = []
    if target:
        deck = repo_decks.get_deck(conn, target)
        slugs.append(deck["commander_slug"] if deck and deck["commander_slug"] else target)
    if all_decks:
        slugs.extend(
            d["commander_slug"] for d in repo_decks.list_decks(conn) if d["commander_slug"]
        )
    return list(dict.fromkeys(slugs))


@app.command()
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
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Download data (the only command that uses the network) and rebuild derived tables."""
    cfg = load_cfg()
    do_cards = cards or all_
    do_tags = tags or all_
    do_combos = combos or all_
    do_prices = prices or all_
    if not (
        do_cards
        or do_tags
        or edhrec is not None
        or do_combos
        or do_prices
        or combos_deck is not None
    ):
        err.print(
            "Nothing to do: pass --cards, --tags, --edhrec SLUG, --combos, --prices or --all."
        )
        raise typer.Exit(code=2)
    if all_:
        err.print("[dim]--all runs: cards → tags → classify → edhrec → combos → prices.[/dim]")

    conn = open_conn(cfg, db)
    http = HttpClient(cfg.sync, cache_path(cfg), offline=reparse)
    started = time.monotonic()
    rows: dict[str, Any] = {}

    def progress(msg: str) -> None:
        err.print(f"[dim]{msg}[/dim]", highlight=False)

    try:
        if do_cards:
            gc = load_game_changers(resolve_path(cfg.paths.game_changers))
            summary = sync_cards(conn, http, cfg, gc, progress)
            rows.update(
                card=summary.cards,
                printing=summary.printings,
                skipped_printings=summary.skipped_printings,
            )
        if do_tags:
            ts = sync_tags(conn, http, cfg, progress)
            rows["otags"] = f"{ts.rows} card-tag rows from {len(ts.per_tag)} tags"
            if ts.missing:
                err.print(f"[yellow]otags not in the bulk file: {', '.join(ts.missing)}[/yellow]")
        if do_cards or do_tags:  # classification uses the otags, so it runs after both
            rows["classified"] = classify_all(conn, cfg)
        for slug in _edhrec_slugs(conn, edhrec, all_decks=all_):
            es = sync_edhrec(conn, http, cfg, slug, progress)
            rows[f"edhrec:{slug}"] = (
                f"{es.cards} cards, {len(es.themes)} themes ({es.theme_cards} rows), "
                f"{es.unresolved} unresolved, {es.salt_cards} salt"
            )
        if combos_deck is not None:
            deck = repo_decks.get_deck(conn, combos_deck)
            if deck is None:
                err.print(f"[red]Deck not found:[/red] {combos_deck}")
                raise typer.Exit(code=1)
            loaded = versioning.load_version(conn, deck["deck_id"])
            by_id = {e.card.oracle_id: e.card for e in load_entries(conn, loaded.meta.cards)}
            body = deck_request_body(
                [by_id[c.oracle_id] for c in loaded.meta.cards if c.board == "commander"],
                [(by_id[c.oracle_id], c) for c in loaded.meta.cards if c.board == "main"],
            )
            reply = sync_deck_online(conn, http, cfg, versioning.list_hash(loaded.meta.cards), body)
            rows["spellbook online"] = f"bracket tag {reply['estimate_bracket'].get('bracketTag')}"
        if do_prices:
            rows.update(_sync_prices(conn, http, cfg, progress))
        if do_combos:
            sb = sync_spellbook(conn, http, cfg, progress)
            rows["combos"] = (
                f"{sb.combos} of {sb.variants_seen} variants "
                f"(skipped: {sb.skipped_unknown_cards} unknown cards, "
                f"{sb.skipped_not_legal} not legal, {sb.skipped_status} status)"
            )
    except HttpError as exc:
        err.print(f"[red]sync failed:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    finally:
        http.close()
    rows["seconds"] = round(time.monotonic() - started, 1)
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
def classify(
    card: Annotated[
        str | None, typer.Option("--card", help="Only this card; print the detail.")
    ] = None,
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Recompute roles, features and mechanics (deterministic, idempotent)."""
    cfg = load_cfg()
    conn = open_conn(cfg, db, create=False)
    if card is None:
        count = classify_all(conn, cfg)
        if json_:
            emit_json({"classified": count})
        else:
            out.print(f"classified {count} cards")
        return
    found = _find_or_exit(conn, card)
    classify_one(conn, cfg, found)
    _show_card(conn, found, json_)


# ------------------------------------------------------------------------- card
card_app = typer.Typer(
    cls=DefaultShowGroup,
    help="Card sheet (`card NAME`) and text search (`card search TEXT`).",
    no_args_is_help=True,
)
app.add_typer(card_app, name="card")


@card_app.command("show")
def card(
    name: Annotated[str, typer.Argument(help="Card name (case/accent-insensitive).")],
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Card sheet: roles, intensities, features, mechanics, price."""
    cfg = load_cfg()
    conn = open_conn(cfg, db, create=False)
    _show_card(conn, _find_or_exit(conn, name), json_)


@card_app.command("search")
def card_search(
    text: Annotated[str, typer.Argument(help="Words of the name, type line or rules text.")],
    limit: Annotated[int, typer.Option("--limit", help="Maximum results.")] = 20,
    db: DbOption = None,
    json_: JsonOption = False,
) -> None:
    """Full-text card search (prefix match, every word must appear)."""
    cfg = load_cfg()
    conn = open_conn(cfg, db, create=False)
    rows = repo_cards.search_cards(conn, text, limit)
    if json_:
        emit_json([dict(r) for r in rows])
        return
    if not rows:
        out.print("No card matches.")
        return
    table = Table(title=f'Cards matching "{escape(text)}"')
    for column in ("Name", "Cost", "Type", "Text"):
        table.add_column(column)
    for r in rows:
        table.add_row(
            escape(r["name"]), escape(r["mana_cost"]), escape(r["type_line"]), escape(r["snippet"])
        )
    out.print(table)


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
