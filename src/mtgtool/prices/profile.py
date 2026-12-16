"""Pure logic of the purchase profiles (docs/12 §1, §2, §4): which listings count, which price."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from mtgtool.config import PurchaseProfile

CONDITIONS = (
    "Mint",
    "Near Mint",
    "Slightly Played",
    "Moderately Played",
    "Played",
    "Heavily Played",
    "Poor",
)
CONDITION_ABBR = {
    "Mint": "MT",
    "Near Mint": "NM",
    "Slightly Played": "SP",
    "Moderately Played": "MP",
    "Played": "PL",
    "Heavily Played": "HP",
    "Poor": "PO",
}
LANGUAGES = (
    "en", "fr", "de", "it", "jp", "kr", "pt", "ru", "es", "zh-CN", "zh-TW", "nl", "cz", "hu", "pl",
)  # fmt: skip
# CardTrader language code -> Italian name (profile form, summaries), in the order of the form
LANGUAGE_NAMES = {
    "en": "Inglese",
    "it": "Italiano",
    "fr": "Francese",
    "de": "Tedesco",
    "es": "Spagnolo",
    "pt": "Portoghese",
    "jp": "Giapponese",
    "kr": "Coreano",
    "ru": "Russo",
    "zh-CN": "Cinese semplificato",
    "zh-TW": "Cinese tradizionale",
    "nl": "Olandese",
    "cz": "Ceco",
    "hu": "Ungherese",
    "pl": "Polacco",
}
FOIL_MODES = ("exclude", "allow", "only")
STRATEGIES = ("min", "avg_cheapest")
FALLBACKS = ("cardmarket", "none")
SOURCES = ("cardtrader", "cardmarket")

SOURCE_CARDTRADER = "cardtrader"
SOURCE_CARDMARKET = "cardmarket"
SOURCE_BASIC = "basic"
SOURCE_NONE = "none"


@dataclass(frozen=True, slots=True)
class Listing:
    """One CardTrader marketplace listing (a ``ct_listing`` row plus the printing's set type)."""

    product_id: int
    price_cents: int
    condition: str
    language: str
    foil: bool
    signed: bool
    altered: bool
    graded: bool
    ct_zero: bool
    seller_country: str | None
    quantity: int
    set_type: str | None = None


@dataclass(frozen=True, slots=True)
class ProfilePrice:
    """Result of pricing one card under a profile."""

    price_cents: int | None
    source: str
    n_listings: int
    best_product_id: int | None


def condition_rank(condition: str) -> int:
    """0 = best. Unknown conditions rank last (they never pass a minimum)."""
    return CONDITIONS.index(condition) if condition in CONDITIONS else len(CONDITIONS)


def listing_matches(listing: Listing, profile: PurchaseProfile) -> bool:
    """True when the listing respects *all* the filters of the profile (docs/12 §4)."""
    if profile.languages and listing.language not in profile.languages:
        return False
    if condition_rank(listing.condition) > condition_rank(profile.min_condition):
        return False
    if profile.foil == "exclude" and listing.foil:
        return False
    if profile.foil == "only" and not listing.foil:
        return False
    if listing.signed and not profile.allow_signed:
        return False
    if listing.altered and not profile.allow_altered:
        return False
    if listing.graded and not profile.allow_graded:
        return False
    if profile.cardtrader_zero_only and not listing.ct_zero:
        return False
    if profile.seller_countries and (listing.seller_country or "") not in profile.seller_countries:
        return False
    if listing.quantity < profile.min_quantity:
        return False
    return listing.set_type not in profile.exclude_set_types


def valid_listings(listings: Iterable[Listing], profile: PurchaseProfile) -> list[Listing]:
    """Listings passing the profile, cheapest first (ties by product id: deterministic)."""
    kept = [x for x in listings if listing_matches(x, profile)]
    kept.sort(key=lambda x: (x.price_cents, x.product_id))
    return kept


def price_from_valid(valid: Sequence[Listing], profile: PurchaseProfile) -> int | None:
    """``min``: the cheapest; ``avg_cheapest``: integer mean of the cheapest ``avg_n`` available."""
    if not valid:
        return None
    if profile.price_strategy == "min":
        return valid[0].price_cents
    chosen = valid[: max(1, profile.avg_n)]
    return sum(x.price_cents for x in chosen) // len(chosen)


def price_listings(
    listings: Iterable[Listing], profile: PurchaseProfile, fallback_cents: int | None
) -> ProfilePrice:
    """CardTrader price if any valid listing, else the Cardmarket estimate, else none.

    With ``source = "cardmarket"`` the listings are not looked at: the price is the estimate.
    """
    if profile.source == SOURCE_CARDMARKET:
        if fallback_cents is None:
            return ProfilePrice(None, SOURCE_NONE, 0, None)
        return ProfilePrice(fallback_cents, SOURCE_CARDMARKET, 0, None)
    valid = valid_listings(listings, profile)
    price = price_from_valid(valid, profile)
    if price is not None:
        return ProfilePrice(price, SOURCE_CARDTRADER, len(valid), valid[0].product_id)
    if profile.fallback == "cardmarket" and fallback_cents is not None:
        return ProfilePrice(fallback_cents, SOURCE_CARDMARKET, 0, None)
    return ProfilePrice(None, SOURCE_NONE, 0, None)


def validate_profile(profile: PurchaseProfile) -> list[str]:
    """Human-readable problems of a profile (empty = valid)."""
    problems: list[str] = []
    if not profile.name.strip():
        problems.append("name is empty")
    bad_lang = [x for x in profile.languages if x not in LANGUAGES]
    if bad_lang:
        problems.append(f"unknown languages {bad_lang}; allowed: {', '.join(LANGUAGES)}")
    if profile.min_condition not in CONDITIONS:
        problems.append(f"unknown min_condition {profile.min_condition!r}")
    if profile.foil not in FOIL_MODES:
        problems.append(f"foil must be one of {FOIL_MODES}")
    if profile.price_strategy not in STRATEGIES:
        problems.append(f"price_strategy must be one of {STRATEGIES}")
    if profile.source not in SOURCES:
        problems.append(f"source must be one of {SOURCES}")
    if profile.fallback not in FALLBACKS:
        problems.append(f"fallback must be one of {FALLBACKS}")
    if profile.avg_n < 1:
        problems.append("avg_n must be >= 1")
    if profile.min_quantity < 1:
        problems.append("min_quantity must be >= 1")
    return problems


def label(profile: PurchaseProfile) -> str:
    """``profilo Gioco (it, en · ≥ SP · no foil)`` for report headers."""
    return f"profilo {profile.name} ({describe(profile)})"


def describe(profile: PurchaseProfile) -> str:
    """Short text for reports: ``Italiano, Inglese · ≥ SP · no foil · CardTrader`` (docs/12 §5)."""
    foil = {"exclude": "no foil", "only": "solo foil", "allow": "foil ok"}[profile.foil]
    parts = [
        ", ".join(LANGUAGE_NAMES.get(c, c) for c in profile.languages)
        if profile.languages
        else "qualsiasi lingua",
        f"≥ {CONDITION_ABBR.get(profile.min_condition, profile.min_condition)}",
        foil,
    ]
    if profile.cardtrader_zero_only:
        parts.append("CT Zero")
    if profile.seller_countries:
        parts.append("venditori " + "/".join(profile.seller_countries))
    parts.append("Cardmarket" if profile.source == SOURCE_CARDMARKET else "CardTrader")
    return " · ".join(parts)
