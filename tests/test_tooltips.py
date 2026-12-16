"""S06: every command of the interface explains itself at the mouse hover."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QTabWidget,
    QToolButton,
    QWidget,
)
from pytestqt.qtbot import QtBot
from tests.test_gui import desktop_deck, open_window  # noqa: F401  (desktop_deck: fixture)

from mtgtool.gui.dialogs import DeleteDeckDialog, FirstRun, ImportDialog, Settings
from mtgtool.gui.edhrec_page import ThemesDialog
from mtgtool.gui.goals_dialog import GoalsDialog
from mtgtool.services.updates import UpdateCheck

KINDS = (
    QPushButton,
    QToolButton,
    QCheckBox,
    QRadioButton,
    QComboBox,
    QSpinBox,
    QDoubleSpinBox,
    QLineEdit,
)


def inner(widget: QWidget) -> bool:
    """Parts Qt builds inside other widgets (the line edit of a spin box, scroll buttons…)."""
    if widget.objectName().startswith("qt_"):
        return True
    parent = widget.parentWidget()
    return isinstance(parent, QAbstractSpinBox | QComboBox | QTabWidget) or (
        parent is not None and parent.objectName().startswith("qt_")
    )


def missing(root: QWidget, where: str) -> list[str]:
    found = []
    for widget in root.findChildren(QWidget):
        shown = isinstance(widget, KINDS) and widget.isVisibleTo(root) and not inner(widget)
        if shown and not widget.toolTip().strip():
            label = getattr(widget, "text", lambda: "")()
            found.append(f"{where}: {type(widget).__name__} {label or widget.objectName()!r}")
    return found


def visit_tabs(dialog: QDialog, where: str) -> list[str]:
    found: list[str] = []
    tabs = dialog.findChild(QTabWidget)
    assert tabs is not None
    for index in range(tabs.count()):
        tabs.setCurrentIndex(index)
        found += missing(dialog, f"{where}/{tabs.tabText(index)}")
    return found


@pytest.mark.usefixtures("desktop_deck")
def test_every_visible_command_has_a_tooltip(qtbot: QtBot) -> None:
    window, errors = open_window(qtbot)
    found: list[str] = []
    for index, name in enumerate(("Mazzo", "Analisi", "Suggerimenti")):
        window.set_area(index)
        qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
        found += missing(window, name)

    settings = Settings(window)
    qtbot.addWidget(settings)
    settings.show()
    found += visit_tabs(settings, "Impostazioni")
    settings.close()

    importer = ImportDialog(window)
    qtbot.addWidget(importer)
    importer.show()
    found += missing(importer, "Importa")
    importer.close()

    first = FirstRun(window)
    qtbot.addWidget(first)
    first.show()
    for _ in range(first.pageIds().__len__()):
        found += missing(first, f"Primo avvio/{first.currentId()}")
        first.next()
    first.close()

    window.edit_goals()
    qtbot.waitUntil(lambda: isinstance(window.dialog, GoalsDialog), timeout=20000)
    assert isinstance(window.dialog, GoalsDialog)
    found += missing(window.dialog, "Obiettivi")
    window.dialog.reject()

    window.set_area(1)
    page = window.analysis.edhrec
    window.analysis.open(page)
    qtbot.waitUntil(lambda: page.view is not None and not window.jobs.active, timeout=20000)
    found += missing(window, "Analisi/EDHREC")
    window.analysis.back()

    window.edit_themes()
    qtbot.waitUntil(lambda: isinstance(window.dialog, ThemesDialog), timeout=20000)
    assert isinstance(window.dialog, ThemesDialog)
    found += missing(window.dialog, "Temi del mazzo")
    window.dialog.reject()

    window.show_news(UpdateCheck(3, ("Mana Crypt",), (), "2026-12-01"))  # the start-up notice bar
    assert window.notice.isVisible() and window.notice.toolTip()
    found += missing(window.notice, "Avviso all'avvio")
    window.close_notice()

    delete = DeleteDeckDialog(window, "liesa", 2)
    qtbot.addWidget(delete)
    delete.show()
    found += missing(delete, "Elimina mazzo")
    delete.close()

    assert not errors
    assert not found, "widget senza tooltip:\n" + "\n".join(sorted(set(found)))
    window.close()
