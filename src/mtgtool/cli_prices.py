"""``mtgtool prices profile list|show|set|use|create|delete`` (docs/12 §1). All offline."""

from __future__ import annotations

import dataclasses
from typing import Annotated

import typer
from rich.markup import escape
from rich.table import Table

from mtgtool.cli_common import DbOption, JsonOption, emit_json, handled, open_cli_session, out
from mtgtool.config import PurchaseProfile
from mtgtool.prices.profile import describe
from mtgtool.services import prices as prices_service
from mtgtool.services.prices import ProfileSummary

prices_app = typer.Typer(help="Prices and purchase profiles.", no_args_is_help=True)
profile_app = typer.Typer(help="Purchase profiles (docs/12).", no_args_is_help=True)
prices_app.add_typer(profile_app, name="profile")

NameArg = Annotated[str, typer.Argument(help="Profile name.")]
Languages = Annotated[
    str | None, typer.Option("--languages", help='CardTrader codes, e.g. "it,en"; "" = any.')
]
MinCondition = Annotated[
    str | None, typer.Option("--min-condition", help="Worst accepted condition, e.g. 'Played'.")
]
Foil = Annotated[str | None, typer.Option("--foil", help="exclude | allow | only.")]
Signed = Annotated[bool | None, typer.Option("--allow-signed/--no-signed")]
Altered = Annotated[bool | None, typer.Option("--allow-altered/--no-altered")]
Graded = Annotated[bool | None, typer.Option("--allow-graded/--no-graded")]
ZeroOnly = Annotated[bool | None, typer.Option("--ct-zero-only/--any-seller")]
Countries = Annotated[
    str | None, typer.Option("--seller-countries", help='ISO codes, e.g. "IT,DE"; "" = any.')
]
SetTypes = Annotated[str | None, typer.Option("--exclude-set-types", help="Scryfall set types.")]
Strategy = Annotated[str | None, typer.Option("--price-strategy", help="min | avg_cheapest.")]
AvgN = Annotated[int | None, typer.Option("--avg-n", help="Listings averaged by avg_cheapest.")]
MinQty = Annotated[int | None, typer.Option("--min-quantity", help="Minimum listing quantity.")]
Fallback = Annotated[str | None, typer.Option("--fallback", help="cardmarket | none.")]
Source = Annotated[
    str | None, typer.Option("--source", help="cardtrader | cardmarket: where prices come from.")
]


def _changes(
    languages: str | None,
    min_condition: str | None,
    foil: str | None,
    allow_signed: bool | None,
    allow_altered: bool | None,
    allow_graded: bool | None,
    cardtrader_zero_only: bool | None,
    seller_countries: str | None,
    exclude_set_types: str | None,
    price_strategy: str | None,
    avg_n: int | None,
    min_quantity: int | None,
    fallback: str | None,
    source: str | None,
) -> dict[str, object]:
    return {
        "source": source,
        "languages": languages,
        "min_condition": min_condition,
        "foil": foil,
        "allow_signed": allow_signed,
        "allow_altered": allow_altered,
        "allow_graded": allow_graded,
        "cardtrader_zero_only": cardtrader_zero_only,
        "seller_countries": seller_countries,
        "exclude_set_types": exclude_set_types,
        "price_strategy": price_strategy,
        "avg_n": avg_n,
        "min_quantity": min_quantity,
        "fallback": fallback,
    }


@profile_app.command("list")
@handled
def list_cmd(db: DbOption = None, as_json: JsonOption = False) -> None:
    """List the purchase profiles and how many cards each one prices."""
    rows = prices_service.list_profiles(open_cli_session(db))
    if as_json:
        emit_json([dataclasses.asdict(r) for r in rows])
        return
    table = Table(title="Purchase profiles")
    for column in ("", "Profile", "Rules", "CT", "CM~"):
        table.add_column(column)
    for r in rows:
        table.add_row(
            "*" if r.active else "",
            escape(r.name),
            escape(r.description),
            str(r.cardtrader),
            str(r.cardmarket),
        )
    out.print(table)
    out.print("[dim]CT = cards priced from CardTrader listings, CM~ = Cardmarket estimates.[/dim]")


@profile_app.command("show")
@handled
def show_cmd(
    name: Annotated[str | None, typer.Argument(help="Profile (default: the active one).")] = None,
    as_json: JsonOption = False,
) -> None:
    """Every field of a profile."""
    profile = prices_service.get_profile(open_cli_session(None), name)
    data = dataclasses.asdict(profile)
    if as_json:
        emit_json(data)
        return
    out.print(f"[bold]{escape(profile.name)}[/bold]  {escape(describe(profile))}")
    for key, value in data.items():
        if key != "name":
            out.print(f"  {key:22} {escape(str(value))}", highlight=False)


@profile_app.command("set")
@handled
def set_cmd(
    name: NameArg,
    languages: Languages = None,
    min_condition: MinCondition = None,
    foil: Foil = None,
    allow_signed: Signed = None,
    allow_altered: Altered = None,
    allow_graded: Graded = None,
    cardtrader_zero_only: ZeroOnly = None,
    seller_countries: Countries = None,
    exclude_set_types: SetTypes = None,
    price_strategy: Strategy = None,
    avg_n: AvgN = None,
    min_quantity: MinQty = None,
    fallback: Fallback = None,
    source: Source = None,
    db: DbOption = None,
) -> None:
    """Change fields of a profile and recompute its prices (offline)."""
    session = open_cli_session(db)
    profile = prices_service.apply_changes(
        prices_service.get_profile(session, name),
        **_changes(
            languages, min_condition, foil, allow_signed, allow_altered, allow_graded,
            cardtrader_zero_only, seller_countries, exclude_set_types, price_strategy, avg_n,
            min_quantity, fallback, source,
        ),
    )  # fmt: skip
    _report(profile, prices_service.save_profile(session, profile, create=False))


@profile_app.command("create")
@handled
def create_cmd(
    name: NameArg,
    copy_from: Annotated[
        str | None, typer.Option("--from", help="Start from this profile (default: the active).")
    ] = None,
    languages: Languages = None,
    min_condition: MinCondition = None,
    foil: Foil = None,
    allow_signed: Signed = None,
    allow_altered: Altered = None,
    allow_graded: Graded = None,
    cardtrader_zero_only: ZeroOnly = None,
    seller_countries: Countries = None,
    exclude_set_types: SetTypes = None,
    price_strategy: Strategy = None,
    avg_n: AvgN = None,
    min_quantity: MinQty = None,
    fallback: Fallback = None,
    source: Source = None,
    db: DbOption = None,
) -> None:
    """Create a profile (copy of another one, with the given changes) and price it."""
    session = open_cli_session(db)
    base = prices_service.get_profile(session, copy_from)
    profile = prices_service.apply_changes(
        dataclasses.replace(base, name=name),
        **_changes(
            languages, min_condition, foil, allow_signed, allow_altered, allow_graded,
            cardtrader_zero_only, seller_countries, exclude_set_types, price_strategy, avg_n,
            min_quantity, fallback, source,
        ),
    )  # fmt: skip
    _report(profile, prices_service.save_profile(session, profile, create=True))


@profile_app.command("use")
@handled
def use_cmd(name: NameArg, db: DbOption = None) -> None:
    """Make a profile the active one: every price in the app switches to it (no network)."""
    profile = prices_service.use_profile(open_cli_session(db), name)
    out.print(f"Active profile: {escape(profile.name)} ({escape(describe(profile))})")


@profile_app.command("delete")
@handled
def delete_cmd(name: NameArg, db: DbOption = None) -> None:
    """Delete a profile (not the active one)."""
    prices_service.delete_profile(open_cli_session(db), name)
    out.print(f"Profile {escape(name)} deleted")


def _report(profile: PurchaseProfile, summary: ProfileSummary) -> None:
    sources = ", ".join(f"{k} {v}" for k, v in sorted(summary.by_source.items()))
    out.print(
        f"Profile {escape(profile.name)} ({escape(describe(profile))}): "
        f"{summary.priced} priced ({sources}), {summary.unpriced} without price"
    )
