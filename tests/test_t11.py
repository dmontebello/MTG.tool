"""T11: the image line of Settings is read when the dialog opens; clearing leaves no job text."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QMessageBox
from pytestqt.qtbot import QtBot
from tests.test_gui import desktop_deck, open_window  # noqa: F401

from mtgtool.gui.dialogs import Settings, other_images_text

JPEG = (Path(__file__).parent / "fixtures" / "images" / "card.jpg").read_bytes()


def test_settings_reads_images_downloaded_after_start(
    qtbot: QtBot,
    desktop_deck: Path,  # noqa: F811
) -> None:
    window, _ = open_window(qtbot)
    folder = desktop_deck.parent / "images"
    folder.mkdir(exist_ok=True)
    for i in range(2):  # downloaded after the library was loaded
        (folder / f"{i}_normal.jpg").write_bytes(JPEG)
    dialog = Settings(window)
    qtbot.addWidget(dialog)
    expected = other_images_text(2, 2 * len(JPEG), 300)
    qtbot.waitUntil(lambda: dialog.images_info.text() == expected, timeout=20000)
    window.close()


def test_clearing_images_leaves_no_job_text(
    qtbot: QtBot,
    desktop_deck: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder = desktop_deck.parent / "images"
    folder.mkdir(exist_ok=True)
    (folder / "0_normal.jpg").write_bytes(JPEG)
    window, _ = open_window(qtbot)
    dialog = Settings(window)
    qtbot.addWidget(dialog)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    dialog.clear_images_button.click()
    qtbot.waitUntil(
        lambda: dialog.images_info.text() == other_images_text(0, 0, 300), timeout=20000
    )
    assert "Pulizia immagini" not in dialog.feedback.text()
    assert dialog.cancel_button.isHidden()
    window.close()
