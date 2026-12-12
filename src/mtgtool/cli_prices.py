"""``mtgtool prices profile list|show|set|use|create|delete`` (docs/12 §1). All offline."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Annotated

import typer
from rich.markup import escape
from rich.table import Table

from mtgtool.cli_common import DbOption, JsonOption, emit_json, err, load_cfg, open_conn, out
from mtgtool.config import Config, ConfigError, PurchaseProfile
from mtgtool.db import repo_prices
from mtgtool.prices.profile import describe, validate_profile
from mtgtool.settings import (
    active_profile,
    load_settings,
    save_settings,
    with_profile,
    without_profile,
)
from mtgtool.sync.prices import compute_profile_prices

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


def _split(value: str) -> tuple[str, ...]:
    return tuple(x.strip() for x in value.split(",") if x.strip())


def _apply(profile: PurchaseProfile, **changes: object) -> PurchaseProfile:
    """``profile`` with the options that were given (``None`` = keep) applied."""
    given = {k: v for k, v in changes.items() if v is not None}
    for key in ("languages", "seller_countries", "exclude_set_types"):
        if key in given:
            given[key] = _split(str(given[key]))
    if "seller_countries" in given:
        given["seller_countries"] = tuple(x.upper() for x in given["seller_countries"])  # type: ignore[attr-defined]
    return dataclasses.replace(profile, **given)  # type: ignore[arg-type]


def _check(profile: PurchaseProfile) -> None:
    problems = validate_profile(profile)
    if problems:
        for p in problems:
            err.print(f"[red]{escape(p)}[/red]")
        raise typer.Exit(code=1)


def _profile_or_exit(cfg: Config, name: str | None) -> PurchaseProfile:
    try:
        return active_profile(load_settings(cfg), name)
    except ConfigError as exc:
        err.print(f"[red]{escape(str(exc))}[/red]")
        raise typer.Exit(code=1) from exc


def _counts(conn: object, name: str) -> dict[str, int]:
    rows = conn.execute(  # type: ignore[attr-defined]
        "SELECT source, COUNT(*) FROM card_price_profile WHERE profile = ? AND source != 'basic' "
        "GROUP BY source",
        (name,),
    )
    return {r[0]: r[1] for r in rows}


@profile_app.command("list")
def list_cmd(db: DbOption = None, as_json: JsonOption = False) -> None:
    """List the purchase profiles and how many cards each one prices."""
    cfg = load_cfg()
    settings = load_settings(cfg)
    conn = open_conn(cfg, db)
    rows = []
    for profile in settings.purchase_profile:
        repo_prices.ensure_profile_prices(conn, cfg, profile.name)
        counts = _counts(conn, profile.name)
        rows.append(
            {
                "name": profile.name,
                "active": profile.name == settings.active_purchase_profile,
                "description": describe(profile),
                "cardtrader": counts.get("cardtrader", 0),
                "cardmarket": counts.get("cardmarket", 0),
            }
        )
    if as_json:
        emit_json(rows)
        return
    table = Table(title="Purchase profiles")
    for column in ("", "Profile", "Rules", "CT", "CM~"):
        table.add_column(column)
    for r in rows:
        table.add_row(
            "*" if r["active"] else "",
            escape(str(r["name"])),
            escape(str(r["description"])),
            str(r["cardtrader"]),
            str(r["cardmarket"]),
        )
    out.print(table)
    out.print("[dim]CT = cards priced from CardTrader listings, CM~ = Cardmarket estimates.[/dim]")


@profile_app.command("show")
def show_cmd(
    name: Annotated[str | None, typer.Argument(help="Profile (default: the active one).")] = None,
    as_json: JsonOption = False,
) -> None:
    """Every field of a profile."""
    cfg = load_cfg()
    profile = _profile_or_exit(cfg, name)
    data = dataclasses.asdict(profile)
    if as_json:
        emit_json(data)
        return
    out.print(f"[bold]{escape(profile.name)}[/bold]  {escape(describe(profile))}")
    for key, value in data.items():
        if key != "name":
            out.print(f"  {key:22} {escape(str(value))}", highlight=False)


@profile_app.command("set")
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
    db: DbOption = None,
) -> None:
    """Change fields of a profile and recompute its prices (offline)."""
    cfg = load_cfg()
    settings = load_settings(cfg)
    profile = _apply(
        _profile_or_exit(cfg, name),
        languages=languages,
        min_condition=min_condition,
        foil=foil,
        allow_signed=allow_signed,
        allow_altered=allow_altered,
        allow_graded=allow_graded,
        cardtrader_zero_only=cardtrader_zero_only,
        seller_countries=seller_countries,
        exclude_set_types=exclude_set_types,
        price_strategy=price_strategy,
        avg_n=avg_n,
        min_quantity=min_quantity,
        fallback=fallback,
    )
    _check(profile)
    save_settings(with_profile(settings, profile))
    _recompute(cfg, db, profile)


@profile_app.command("create")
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
    db: DbOption = None,
) -> None:
    """Create a profile (copy of another one, with the given changes) and price it."""
    cfg = load_cfg()
    settings = load_settings(cfg)
    if any(p.name == name for p in settings.purchase_profile):
        err.print(f"[red]profile {escape(name)!r} already exists (use `set`).[/red]")
        raise typer.Exit(code=1)
    base = _profile_or_exit(cfg, copy_from)
    profile = _apply(
        dataclasses.replace(base, name=name),
        languages=languages,
        min_condition=min_condition,
        foil=foil,
        allow_signed=allow_signed,
        allow_altered=allow_altered,
        allow_graded=allow_graded,
        cardtrader_zero_only=cardtrader_zero_only,
        seller_countries=seller_countries,
        exclude_set_types=exclude_set_types,
        price_strategy=price_strategy,
        avg_n=avg_n,
        min_quantity=min_quantity,
        fallback=fallback,
    )
    _check(profile)
    save_settings(with_profile(settings, profile))
    _recompute(cfg, db, profile)


@profile_app.command("use")
def use_cmd(name: NameArg, db: DbOption = None) -> None:
    """Make a profile the active one: every price in the app switches to it (no network)."""
    cfg = load_cfg()
    settings = load_settings(cfg)
    profile = _profile_or_exit(cfg, name)
    save_settings(dataclasses.replace(settings, active_purchase_profile=profile.name))
    conn = open_conn(cfg, db)
    repo_prices.set_active_state(conn, profile.name)
    repo_prices.ensure_profile_prices(conn, cfg, profile.name)
    out.print(f"Active profile: {escape(profile.name)} ({escape(describe(profile))})")


@profile_app.command("delete")
def delete_cmd(name: NameArg, db: DbOption = None) -> None:
    """Delete a profile (not the active one)."""
    cfg = load_cfg()
    settings = load_settings(cfg)
    try:
        save_settings(without_profile(settings, name))
    except ConfigError as exc:
        err.print(f"[red]{escape(str(exc))}[/red]")
        raise typer.Exit(code=1) from exc
    conn = open_conn(cfg, db)
    with conn:
        conn.execute("DELETE FROM card_price_profile WHERE profile = ?", (name,))
    out.print(f"Profile {escape(name)} deleted")


def _recompute(cfg: Config, db: Path | None, profile: PurchaseProfile) -> None:
    conn = open_conn(cfg, db)
    summary = compute_profile_prices(conn, cfg, profile)
    sources = ", ".join(f"{k} {v}" for k, v in sorted(summary.by_source.items()))
    out.print(
        f"Profile {escape(profile.name)} ({escape(describe(profile))}): "
        f"{summary.priced} priced ({sources}), {summary.unpriced} without price"
    )
