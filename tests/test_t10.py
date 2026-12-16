"""T10: card text on hover, English role names, "select / deselect all" in Suggerimenti, profile
form without empty bands, language names in the profile summary."""

from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTabWidget
from pytestqt.qtbot import QtBot
from tests.test_gui import desktop_deck, open_window  # noqa: F401  (desktop_deck: fixture)

from mtgtool.config import Config
from mtgtool.domain.models import Card, Role
from mtgtool.gui.deck_list import NAME, ROLES
from mtgtool.gui.dialogs import Settings
from mtgtool.gui.labels import ROLE_LABELS, ROLE_MEANINGS, card_tip, role_label, roles_tip
from mtgtool.prices.profile import describe
from mtgtool.services import cards
from mtgtool.services.session import Session

CARD = Card(
    "x", "Odd <Card>", "{1}{W}", 2.0, "Creature — Cleric", "Lifelink\nWhen this enters, draw.",
    ("W",), ("W",), (), (), "1", "1", False, False, False, True, "legal", None, None,
)  # fmt: skip


def test_roles_have_english_names_and_italian_meanings() -> None:
    assert set(ROLE_LABELS) == {str(r) for r in Role} == set(ROLE_MEANINGS)
    assert role_label("DRAW") == "Draw" and role_label("BOARD_WIPE") == "Board wipe"
    assert role_label("UNKNOWN") == "UNKNOWN"
    assert roles_tip("Draw · Removal") == (
        "Draw: pesca carte\nRemoval: rimuove un permanente avversario"
    )


def test_card_tip_is_escaped_rich_text() -> None:
    tip = card_tip(CARD)
    assert tip.startswith("<qt>") and "<b>Odd &lt;Card&gt;</b> {1}{W}" in tip
    assert "<i>Creature — Cleric</i>" in tip and "Lifelink<br>When this enters, draw." in tip
    assert "<br><br>" not in card_tip(replace(CARD, oracle_text=""))


def test_cards_by_name(session: Session) -> None:
    found = cards.cards_by_name(session, ["Sol Ring", "sol ring", "No Such Card", "Sol Ring"])
    assert set(found) == {"Sol Ring", "sol ring"} and found["Sol Ring"].type_line == "Artifact"


def test_profile_summary_uses_language_names(cfg: Config) -> None:
    gioco = cfg.defaults.purchase_profile[0]
    assert describe(gioco).startswith("Italiano, Inglese · ≥ SP · no foil")
    assert describe(replace(gioco, languages=("xx",))).startswith("xx ·")


@pytest.mark.usefixtures("desktop_deck")
def test_deck_list_tooltips_and_role_filter(qtbot: QtBot) -> None:
    window, errors = open_window(qtbot)
    deck = window.deck_area
    model = deck.cards.cards
    qtbot.waitUntil(lambda: model.groups != [] and not window.jobs.active, timeout=20000)
    group = model.index(1, 0)  # first group after the commander
    name_tip = model.index(0, NAME, group).data(Qt.ItemDataRole.ToolTipRole)
    card = model.card_at(model.index(0, NAME, group))
    assert card is not None and name_tip == card.tip and "<i>" in name_tip
    roles = model.index(0, ROLES, group)
    assert ":" in roles.data(Qt.ItemDataRole.ToolTipRole)  # "Draw: pesca carte"
    assert deck.role.itemText(0) == "Tutti i ruoli" and deck.role.itemData(0) == ""
    draw = deck.role.findData("DRAW")
    assert deck.role.itemText(draw) == "Draw"
    assert not errors
    window.close()


@pytest.mark.usefixtures("desktop_deck")
def test_suggestions_select_all_only_on_click(qtbot: QtBot) -> None:
    window, errors = open_window(qtbot)
    window.set_area(2)
    area = window.suggestions
    table = area.table
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    area.budget.setValue(150)
    area.start()
    qtbot.waitUntil(lambda: table.rowCount() > 0 and not window.jobs.active, timeout=60000)
    rows = table.rowCount()
    assert table.numbers() == [] and table.all_box.checkState() == Qt.CheckState.Unchecked
    assert table.all_box.toolTip() and table.all_box.isVisible()
    table.all_box.click()  # the user's choice: every suggestion
    assert len(table.numbers()) == rows and table.all_box.checkState() == Qt.CheckState.Checked
    assert area.bring_button.isEnabled()
    item = table.item(0, 0)
    item.setCheckState(Qt.CheckState.Unchecked)
    assert table.all_box.checkState() == Qt.CheckState.PartiallyChecked
    table.all_box.click()  # some ticked: ticks the rest
    assert len(table.numbers()) == rows
    table.all_box.click()  # all ticked: unticks them all
    assert table.numbers() == [] and table.all_box.checkState() == Qt.CheckState.Unchecked
    table.all_box.click()
    table.fill(area.shown.suggestions)  # type: ignore[union-attr]  # a new fill: nothing ticked
    assert table.numbers() == [] and table.all_box.checkState() == Qt.CheckState.Unchecked
    # card text (cost, type, Oracle text) in the tooltips of "Esce" / "Entra"
    area.show_set(area.shown)  # type: ignore[arg-type]
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    named = [
        table.item(r, c)
        for r in range(table.rowCount())
        for c in (3, 4)
        if table.item(r, c).data(Qt.ItemDataRole.UserRole)
    ]
    assert named and all(item.toolTip().startswith("<qt>") for item in named)
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=30000)
    assert not errors
    window.close()


@pytest.mark.usefixtures("desktop_deck")
def test_profile_form_has_no_empty_band(qtbot: QtBot) -> None:
    window, errors = open_window(qtbot)
    dialog = Settings(window)
    qtbot.addWidget(dialog)
    dialog.resize(640, 1300)  # taller than the form: the free room must stay under it
    dialog.show()
    tabs = dialog.findChild(QTabWidget)
    assert tabs is not None
    tabs.setCurrentIndex(2)
    qtbot.wait(50)
    for checklist in (dialog.profile.languages, dialog.profile.countries):
        holder = checklist.parentWidget()
        assert holder is not None
        content = sum(
            w.height() for w in holder.findChildren(type(holder)) if w.parentWidget() is holder
        )
        spacing = holder.layout().spacing() * (holder.layout().count() - 1)
        assert holder.height() <= content + spacing + 2, (holder.height(), content)
    dialog.close()
    assert not errors
    window.close()
