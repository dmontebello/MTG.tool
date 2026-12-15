"""Purchase profiles and per-profile prices (docs/12). Everything here is offline."""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass

from mtgtool.config import ConfigError
from mtgtool.config import PurchaseProfile as PurchaseProfile
from mtgtool.db import repo_prices
from mtgtool.db.repo_prices import PriceInfo
from mtgtool.prices.profile import describe, validate_profile
from mtgtool.services.errors import ServiceError
from mtgtool.services.session import Session
from mtgtool.services.settings import store_settings, user_settings
from mtgtool.settings import active_profile, with_profile, without_profile
from mtgtool.sync.prices import ProfileSummary as ProfileSummary
from mtgtool.sync.prices import compute_profile_prices


@dataclass(frozen=True, slots=True)
class ProfileRow:
    name: str
    active: bool
    description: str
    cardtrader: int  # cards priced from CardTrader listings
    cardmarket: int  # Cardmarket estimates


def _counts(session: Session, name: str) -> dict[str, int]:
    rows = session.conn.execute(
        "SELECT source, COUNT(*) FROM card_price_profile WHERE profile = ? AND source != 'basic' "
        "GROUP BY source",
        (name,),
    )
    return {r[0]: r[1] for r in rows}


def list_profiles(session: Session) -> list[ProfileRow]:
    settings = user_settings(session.cfg)
    rows = []
    for profile in settings.purchase_profile:
        repo_prices.ensure_profile_prices(session.conn, session.cfg, profile.name)
        counts = _counts(session, profile.name)
        rows.append(
            ProfileRow(
                profile.name,
                profile.name == settings.active_purchase_profile,
                describe(profile),
                counts.get("cardtrader", 0),
                counts.get("cardmarket", 0),
            )
        )
    return rows


def get_profile(session: Session, name: str | None = None) -> PurchaseProfile:
    """The named profile, or the active one."""
    try:
        return active_profile(user_settings(session.cfg), name)
    except ConfigError as exc:
        raise ServiceError(str(exc)) from exc


def apply_changes(profile: PurchaseProfile, **changes: object) -> PurchaseProfile:
    """``profile`` with the given fields changed (``None`` = keep). Lists come as CSV strings."""
    given = {k: v for k, v in changes.items() if v is not None}
    for key in ("languages", "seller_countries", "exclude_set_types"):
        if key in given:
            given[key] = tuple(x.strip() for x in str(given[key]).split(",") if x.strip())
    if "seller_countries" in given:
        given["seller_countries"] = tuple(x.upper() for x in given["seller_countries"])  # type: ignore[attr-defined]
    changed = dataclasses.replace(profile, **given)  # type: ignore[arg-type]
    problems = validate_profile(changed)
    if problems:
        raise ServiceError("\n".join(problems))
    return changed


def build_profile(base: PurchaseProfile, **fields: object) -> PurchaseProfile:
    """``base`` with typed fields (not CSV text), validated like ``apply_changes``."""
    changed = dataclasses.replace(base, **fields)  # type: ignore[arg-type]
    problems = validate_profile(changed)
    if problems:
        raise ServiceError("\n".join(problems))
    return changed


def save_profile(session: Session, profile: PurchaseProfile, *, create: bool) -> ProfileSummary:
    """Store a profile in ``settings.toml`` and (re)compute its prices."""
    settings = user_settings(session.cfg)
    exists = any(p.name == profile.name for p in settings.purchase_profile)
    if create and exists:
        raise ServiceError(f"profile {profile.name!r} already exists (use `set`).")
    store_settings(with_profile(settings, profile))
    return compute_profile_prices(session.conn, session.cfg, profile)


def use_profile(session: Session, name: str) -> PurchaseProfile:
    """Make a profile the active one: every price switches to it (no network)."""
    settings = user_settings(session.cfg)
    profile = get_profile(session, name)
    store_settings(dataclasses.replace(settings, active_purchase_profile=profile.name))
    repo_prices.set_active_state(session.conn, profile.name)
    repo_prices.ensure_profile_prices(session.conn, session.cfg, profile.name)
    return profile


def delete_profile(session: Session, name: str) -> None:
    """Delete a profile (never the active one, never the last)."""
    try:
        store_settings(without_profile(user_settings(session.cfg), name))
    except ConfigError as exc:
        raise ServiceError(str(exc)) from exc
    with session.conn:
        session.conn.execute("DELETE FROM card_price_profile WHERE profile = ?", (name,))


def price_details(session: Session, oracle_ids: list[str]) -> dict[str, PriceInfo]:
    """Price and provenance of cards under the active profile."""
    return repo_prices.price_details(session.conn, session.cfg, oracle_ids)
