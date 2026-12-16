"""Help menu: the user guide and the changelog (rendered from Markdown, offline), the about box."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QDialog, QTextBrowser, QVBoxLayout, QWidget

from mtgtool import __version__


def guide_path() -> Path:
    """docs/guida-utente.md in the repository, or next to the frozen executable's data."""
    frozen = getattr(sys, "_MEIPASS", None)
    base = Path(frozen) if frozen else Path(__file__).resolve().parents[3]
    return base / "docs" / "guida-utente.md"


def changelog_path() -> Path:
    """CHANGELOG.md in the repository root, or next to the frozen executable's data."""
    frozen = getattr(sys, "_MEIPASS", None)
    base = Path(frozen) if frozen else Path(__file__).resolve().parents[3]
    return base / "CHANGELOG.md"


def about_text() -> str:
    return (
        f"MTGtool {__version__}\n\n"
        "Analisi, simulazione e suggerimenti per mazzi Commander.\n"
        "Il tool suggerisce e valuta: le scelte sul mazzo restano tue.\n\n"
        "Dati: Scryfall, EDHREC, Commander Spellbook, CardTrader, Cardmarket."
    )


class GuideDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Guida utente")
        self.resize(900, 700)
        self.view = QTextBrowser()
        path = guide_path()
        if path.exists():
            self.view.setMarkdown(path.read_text(encoding="utf-8"))
        else:
            self.view.setPlainText(f"Guida non trovata: {path}")
        QVBoxLayout(self).addWidget(self.view)


class ChangelogDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Novità")
        self.resize(800, 600)
        self.view = QTextBrowser()
        path = changelog_path()
        if path.exists():
            self.view.setMarkdown(path.read_text(encoding="utf-8"))
        else:
            self.view.setPlainText(f"Elenco delle novità non trovato: {path}")
        QVBoxLayout(self).addWidget(self.view)
