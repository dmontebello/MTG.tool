"""S01: the status panel numbers and the two services the new areas use."""

from pytestqt.qtbot import QtBot

from mtgtool.gui.status_panel import PanelDelta, StatusPanel, euro, panel_delta
from mtgtool.gui.theme import delta_color, delta_text, tones
from mtgtool.services import decks, editor, history, live
from mtgtool.services.session import Session


def test_delta_text_uses_comma_and_real_minus() -> None:
    assert delta_text(0.84) == "+0,8"
    assert delta_text(-1.2) == "−1,2"
    assert delta_text(0.01) == "±0,0"
    assert delta_text(-17.2, 2, " €") == "−17,20 €"


def test_delta_colors_blue_better_orange_worse_grey_equal(qtbot: QtBot) -> None:
    t = tones()
    assert delta_color(0.8) == t.better
    assert delta_color(-0.8) == t.worse
    assert delta_color(0.0) == t.muted
    assert delta_color(-1.2, 2, higher_is_better=False) == t.better  # a lower price is better


def test_euro_uses_italian_separators() -> None:
    assert euro(71240) == "712,40 €"
    assert euro(123450) == "1.234,50 €"


def test_panel_shows_numbers_and_deltas_only_when_given(qtbot: QtBot, liesa: Session) -> None:
    report = live.view_report(liesa, "liesa", 1)
    panel = StatusPanel()
    qtbot.addWidget(panel)
    panel.show_report(report)
    assert panel.power_label.text() == f"{report.payload['power']:.1f}".replace(".", ",")
    assert panel.power_delta.text() == ""  # no delta: no number next to the value
    assert all("span" not in label.text() for label in panel.values.values())
    assert panel.goals.isEnabled() and not panel.goals_edit.isVisible()  # no goals yet: "imposta"
    panel.show_delta(PanelDelta(power=0.4, pillars={"Win": -1.0}, price_cents=-120))
    assert "+0,4" in panel.power_delta.text()
    assert "−1,0" in panel.values["Win"].text() and "span" not in panel.values["Consistency"].text()
    assert "−1,20" in panel.price_label.text()
    panel.show_delta(None)
    assert panel.power_delta.text() == ""


def test_panel_delta_is_new_minus_old(liesa: Session) -> None:
    old = live.view_report(liesa, "liesa", 1).payload
    new = {**old, "power": float(old["power"]) + 0.5, "price_total_cents": 0}  # type: ignore[arg-type]
    delta = panel_delta(old, new)
    assert delta.power == 0.5 and delta.price_cents == -int(old["price_total_cents"])  # type: ignore[call-overload]
    assert set(delta.pillars) == {"Consistency", "Efficiency", "Interaction", "Win"}


def test_edhrec_ideas_are_legal_new_cards_in_the_colours(liesa: Session) -> None:
    ideas = editor.edhrec_ideas(liesa, "liesa", 1)
    assert ideas
    in_deck = {e.card.name for e in decks.load_deck(liesa, "liesa", 1).entries}
    assert not {h.name for h in ideas} & in_deck
    synergies = [h.synergy or 0.0 for h in ideas]
    assert synergies == sorted(synergies, reverse=True)


def test_version_stats_of_a_saved_version(liesa: Session) -> None:
    payload = history.version_stats(liesa, "liesa", 1)
    assert {"power", "pillars", "lands", "combos", "price_total_cents"} <= set(payload)


def test_profile_text_does_not_repeat_the_word() -> None:
    from mtgtool.gui.status_panel import profile_text

    assert (
        profile_text("profilo Gioco (it, en · ≥ SP · no foil)")
        == "Profilo: Gioco (it, en · ≥ SP · no foil)"
    )
