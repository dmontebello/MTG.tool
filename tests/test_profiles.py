from dataclasses import replace

import pytest
import respx

from mtgtool.config import Config
from mtgtool.gui.analysis import source
from mtgtool.prices.profile import Listing, listing_matches, price_listings
from mtgtool.services import cards, prices
from mtgtool.services.session import Session

OFFER = Listing(1, 100, "Near Mint", "en", False, False, False, False, True, "IT", 2, "expansion")


@pytest.mark.parametrize(
    ("field", "bad", "allowed"),
    [
        ("language", "fr", {"languages": ("fr",)}),
        ("condition", "Played", {"min_condition": "Played"}),
        ("foil", True, {"foil": "only"}),
        ("signed", True, {"allow_signed": True}),
        ("altered", True, {"allow_altered": True}),
        ("graded", True, {"allow_graded": True}),
        ("set_type", "token", {"exclude_set_types": ()}),
    ],
)
def test_listing_filters(cfg: Config, field: str, bad: object, allowed: dict[str, object]) -> None:
    profile = cfg.defaults.purchase_profile[0]
    assert listing_matches(OFFER, profile)
    rejected = replace(OFFER, **{field: bad})
    assert not listing_matches(rejected, profile)
    assert listing_matches(rejected, replace(profile, **allowed))


def test_country_hub_and_quantity(cfg: Config) -> None:
    profile = replace(
        cfg.defaults.purchase_profile[0],
        seller_countries=("IT",),
        cardtrader_zero_only=True,
        min_quantity=2,
    )
    assert listing_matches(OFFER, profile)
    assert not listing_matches(replace(OFFER, seller_country="DE"), profile)
    assert not listing_matches(replace(OFFER, ct_zero=False), profile)
    assert not listing_matches(replace(OFFER, quantity=1), profile)


def test_strategy_and_fallback(cfg: Config) -> None:
    profile = replace(cfg.defaults.purchase_profile[0], avg_n=3)
    listings = [replace(OFFER, product_id=2, price_cents=201), OFFER]
    assert price_listings(listings, profile, None).price_cents == 150
    assert price_listings(listings, replace(profile, price_strategy="min"), None).price_cents == 100
    estimate = price_listings([], profile, 81)
    assert estimate.price_cents == 81 and estimate.source == "cardmarket"
    assert price_listings([], replace(profile, fallback="none"), 81).price_cents is None


def test_switch_prices_offline(session: Session) -> None:
    oid = cards.find_card(session, "Sol Ring").oracle_id
    with session.conn:
        session.conn.executemany(
            "INSERT INTO ct_listing VALUES (?,0,NULL,?,?,'EUR','Near Mint',?,"
            "0,0,0,0,1,'IT',2,NULL,'2026-01-01')",
            [(1, oid, 100, "it"), (2, oid, 300, "en")],
        )
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as http:
        original = prices.get_profile(session)
        assert source(prices.price_details(session, [oid])[oid]) == "CM~"
        for language, cents in (("it", 100), ("en", 300)):
            profile = prices.apply_changes(original, name=language, languages=language)
            prices.save_profile(session, profile, create=True)
            prices.use_profile(session, language)
            details = prices.price_details(session, [oid])[oid]
            assert details.cents == cents and source(details) == "CT (1)"
        prices.use_profile(session, original.name)
        assert prices.price_details(session, [oid])[oid].cents == 90
        prices.delete_profile(session, "it")
        assert "it" not in {r.name for r in prices.list_profiles(session)}
        assert not http.calls
