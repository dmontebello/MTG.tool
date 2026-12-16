"""S06: purchase profile as closed choices, price source, labels."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot
from tests.test_gui import desktop_deck, open_window  # noqa: F401  (desktop_deck: fixture)

from mtgtool.config import Config, PurchaseProfile
from mtgtool.gui import choices
from mtgtool.gui.analysis import source
from mtgtool.gui.dialogs import ProfileForm, Settings
from mtgtool.prices.profile import (
    LANGUAGES,
    SOURCES,
    Listing,
    describe,
    price_listings,
    validate_profile,
)
from mtgtool.services import cards, prices
from mtgtool.services.session import Session
from mtgtool.settings import load_settings

OFFER = Listing(1, 100, "Near Mint", "en", False, False, False, False, True, "IT", 2, "expansion")


def gioco(cfg: Config) -> PurchaseProfile:
    return cfg.defaults.purchase_profile[0]


def different(cfg: Config) -> PurchaseProfile:
    """A profile with every field away from the default."""
    return PurchaseProfile(
        name="Altro",
        source="cardmarket",
        languages=("fr", "de", "jp"),
        min_condition="Played",
        foil="only",
        allow_signed=True,
        allow_altered=True,
        allow_graded=True,
        cardtrader_zero_only=True,
        seller_countries=("DE", "IT", "GB"),
        exclude_set_types=("promo", "token"),
        price_strategy="min",
        avg_n=5,
        min_quantity=2,
        fallback="none",
    )


def test_gioco_in_the_form(qtbot: QtBot, cfg: Config) -> None:
    form = ProfileForm(gioco(cfg), ("core", "funny", "memorabilia", "token"), ("IT", "DE"))
    qtbot.addWidget(form)
    values = form.values()
    assert [choices.language_label(c) for c in values["languages"]] == ["Italiano", "Inglese"]
    assert form.condition.currentText() == "Slightly Played (SP)"
    assert values["foil"] == "exclude" and form.foil_buttons["exclude"].text() == "No"
    assert values["price_strategy"] == "avg_cheapest" and values["avg_n"] == 3
    assert form.strategy_avg.isChecked() and form.avg_n.isEnabled()
    assert values["source"] == "cardtrader" and form.source_buttons["cardtrader"].isChecked()
    assert form.fallback.isChecked() and form.fallback.isEnabled()
    free_text = [
        w for w in form.findChildren(type(form.name)) if w.objectName() != "qt_spinbox_lineedit"
    ]
    assert [w for w in free_text if w is not form.name and w is not form.country_search] == []


@pytest.mark.parametrize("which", ["gioco", "different"])
def test_form_round_trip(qtbot: QtBot, cfg: Config, which: str) -> None:
    profile = gioco(cfg) if which == "gioco" else different(cfg)
    form = ProfileForm(profile, ("core", "promo", "token", "funny"), ("IT", "DE", "GB"))
    qtbot.addWidget(form)
    assert prices.build_profile(profile, **form.values()) == profile


def test_cardmarket_source_disables_the_fallback(qtbot: QtBot, cfg: Config) -> None:
    form = ProfileForm(gioco(cfg))
    qtbot.addWidget(form)
    form.source_buttons["cardmarket"].setChecked(True)
    assert not form.fallback.isEnabled() and form.values()["source"] == "cardmarket"


def test_choices_are_pure_labels() -> None:
    assert choices.set_type_label("memorabilia") == "Oggetti da collezione"
    assert choices.set_type_label("unheard_of") == "unheard_of"
    assert choices.country_label("IT") == "Italia" and choices.country_label("XX") == "XX"
    codes = choices.country_codes(("IT", "XX"))
    assert len(set(codes)) == 28 and "XX" in codes and codes.index("AT") < codes.index("IT")
    assert choices.keep_order(("it", "en"), {"en", "it", "fr"}) == ("it", "en", "fr")
    assert set(choices.LANGUAGE_NAMES) == set(LANGUAGES)


def test_source_cardmarket_ignores_cheaper_listings(session: Session) -> None:
    oid = cards.find_card(session, "Sol Ring").oracle_id
    printing = "s06-sol-ring"
    with session.conn:
        session.conn.execute(
            "INSERT INTO printing(scryfall_id, oracle_id, set_code, collector_number, lang, "
            "set_type) VALUES (?, ?, 'xxx', '1', 'en', 'expansion')",
            (printing, oid),
        )
        session.conn.execute(
            "INSERT INTO ct_listing VALUES (1,0,NULL,?,10,'EUR','Near Mint','en',"
            "0,0,0,0,1,'IT',2,NULL,'2026-01-01')",
            (oid,),
        )
        session.conn.execute(
            "INSERT INTO price_quote VALUES ('cardmarket', ?, ?, 90, '2026-01-01')",
            (printing, oid),
        )
    original = prices.get_profile(session)
    ct = prices.build_profile(original, name="ct", languages=("en",))
    prices.save_profile(session, ct, create=True)
    prices.use_profile(session, "ct")
    details = prices.price_details(session, [oid])[oid]
    assert details.cents == 10 and source(details).startswith("CT")
    cm = prices.build_profile(original, name="cm", languages=("en",), source="cardmarket")
    prices.save_profile(session, cm, create=True)
    prices.use_profile(session, "cm")
    details = prices.price_details(session, [oid])[oid]
    assert details.cents == 90 and source(details) == "CM~"


def test_price_listings_by_source(cfg: Config) -> None:
    profile = gioco(cfg)
    cardmarket = replace(profile, source="cardmarket")
    assert price_listings([OFFER], profile, 500).price_cents == 100
    priced = price_listings([OFFER], cardmarket, 500)
    assert priced.price_cents == 500 and priced.source == "cardmarket"
    assert price_listings([OFFER], cardmarket, None).price_cents is None
    assert validate_profile(replace(profile, source="x")) == [f"source must be one of {SOURCES}"]
    assert describe(profile).endswith("CardTrader") and describe(cardmarket).endswith("Cardmarket")


def test_settings_file_without_source_loads_with_cardtrader(cfg: Config, tmp_path: Path) -> None:
    file = tmp_path / "settings.toml"
    file.write_text(
        'active_purchase_profile = "Vecchio"\n\n[[purchase_profile]]\nname = "Vecchio"\n'
        'languages = ["it"]\nmin_condition = "Played"\nfoil = "allow"\nallow_signed = false\n'
        "allow_altered = false\nallow_graded = false\ncardtrader_zero_only = false\n"
        'seller_countries = []\nexclude_set_types = []\nprice_strategy = "min"\navg_n = 3\n'
        'min_quantity = 1\nfallback = "none"\n',
        encoding="utf-8",
    )
    loaded = load_settings(cfg, file).purchase_profile[0]
    assert loaded.name == "Vecchio" and loaded.source == "cardtrader"


@pytest.mark.usefixtures("desktop_deck")
def test_settings_cancel_button_only_while_something_runs(qtbot: QtBot) -> None:
    window, errors = open_window(qtbot)
    dialog = Settings(window)
    qtbot.addWidget(dialog)
    dialog.show()
    assert dialog.cancel_button.isHidden()
    dialog.show_progress("Lavoro", 0, 0)
    assert not dialog.cancel_button.isHidden()
    window.jobs.idle.emit()
    assert dialog.cancel_button.isHidden()
    assert not errors
    window.close()


@pytest.mark.usefixtures("desktop_deck")
def test_status_panel_shows_the_source(qtbot: QtBot) -> None:
    window, errors = open_window(qtbot)
    qtbot.waitUntil(lambda: "CardTrader" in window.status.profile.text(), timeout=20000)
    assert not errors
    window.close()


def test_cli_source_option_goes_through_apply_changes(cfg: Config) -> None:
    changed = prices.apply_changes(gioco(cfg), source="cardmarket")
    assert changed.source == "cardmarket"
    with pytest.raises(Exception, match="source must be one of"):
        prices.apply_changes(gioco(cfg), source="ebay")
