"""T09: bugs found after 0.3.0 (delete dialog, simulation games, plural, CardTrader token)."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox, QWidget
from pytestqt.qtbot import QtBot
from tests.test_gui import desktop_deck, open_window  # noqa: F401  (desktop_deck: fixture)

from mtgtool.gui import dialogs
from mtgtool.gui.dialogs import DeleteDeckDialog, Settings, token_state
from mtgtool.gui.suggestions_area import basics_text
from mtgtool.services import desktop


def enter_in_delete_dialog(qtbot: QtBot, typed: str) -> tuple[list[str], bool]:
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = DeleteDeckDialog(parent, "liesa", 2)
    got: list[str] = []
    dialog.delete_confirmed.connect(lambda _: got.append("delete"))
    dialog.archive_instead.connect(lambda _: got.append("archive"))
    dialog.show()
    dialog.edit.setFocus()
    QTest.keyClicks(dialog.edit, typed)
    QTest.keyClick(dialog.edit, Qt.Key.Key_Return)
    return got, dialog.isVisible()


def test_enter_in_the_delete_dialog_never_archives(qtbot: QtBot) -> None:
    assert enter_in_delete_dialog(qtbot, "liesa") == (["delete"], False)
    assert enter_in_delete_dialog(qtbot, "") == ([], True)
    assert enter_in_delete_dialog(qtbot, "lies") == ([], True)


def test_one_basic_land_is_singular() -> None:
    assert basics_text(1) == "1 terra base"
    assert basics_text(16) == "16 terre base"


@pytest.mark.usefixtures("desktop_deck")
def test_saved_games_reach_the_analysis_button(qtbot: QtBot) -> None:
    window, errors = open_window(qtbot)
    dialog = Settings(window)
    qtbot.addWidget(dialog)
    dialog.games.setValue(7000)
    dialog.saved(None)
    assert window.analysis.run_button.text() == "Simula 7000 partite"
    assert window.analysis.simulation.games.value() == 7000
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    assert not errors
    window.close()


@pytest.mark.usefixtures("desktop_deck")
def test_a_saved_token_is_shown_and_replaced_only_after_asking(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(desktop, "has_token", lambda: True)
    stored: list[str] = []
    monkeypatch.setattr(dialogs.settings, "store_secret", lambda name, value: stored.append(value))
    window, errors = open_window(qtbot)
    dialog = Settings(window)
    qtbot.addWidget(dialog)
    assert dialog.token_state.text() == token_state(True)
    assert "Nessun" in token_state(False)
    dialog.token.setText("nuovo")
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.No)
    dialog.save_token()
    assert stored == [] and dialog.token.text() == "nuovo"  # not replaced
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Yes)
    dialog.save_token()
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    assert stored == ["nuovo"] and dialog.token.text() == ""
    assert dialog.token_state.text() == token_state(True)
    assert not errors
    window.close()
