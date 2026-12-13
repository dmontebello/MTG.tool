# T02 — Guida utente nell'app (menu Aiuto)

> Codice già provato dall'architetto: con questi passi pytest, mypy e ruff sono puliti.

Branch: `feat-help-menu` (da `main` aggiornato, DOPO il merge di T01). PR: "T02: menu Aiuto e guida".
La guida è già scritta: `docs/guida-utente.md`. Non modificarne il testo.

## Passo 1 — nuovo file `src/mtgtool/gui/help.py`
```python
"""Help menu: the user guide (rendered from Markdown, offline) and the about box."""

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
```

## Passo 2 — `src/mtgtool/gui/main_window.py`
1. Subito dopo la riga `from mtgtool.gui.editor import Editor` aggiungi:
```python
from mtgtool.gui.help import GuideDialog, about_text
```
   (`QMessageBox` è già importato.)
2. In `__init__`, subito DOPO il ciclo `for shortcut, title, action in (...)` (che termina con
   `self.addAction(a)`), aggiungi:
```python
        help_menu = self.menuBar().addMenu("Aiuto")
        guide = help_menu.addAction("Guida utente")
        guide.setShortcut("F1")
        guide.triggered.connect(lambda checked=False: self.show_guide())
        about = help_menu.addAction("Informazioni su MTGtool")
        about.triggered.connect(lambda checked=False: self.show_about())
```
3. Aggiungi questi metodi alla classe `MainWindow`, subito PRIMA di `def reload(`:
```python
    def show_guide(self) -> None:
        self.show_dialog(GuideDialog(self))

    def show_about(self) -> None:
        QMessageBox.about(self, "MTGtool", about_text())
```

## Passo 3 — `packaging/mtgtool.spec`
Nella lista `DATAS` aggiungi come ultima voce:
```python
    (str(ROOT / "docs" / "guida-utente.md"), "docs"),
```

## Passo 4 — Test, nuovo file `tests/test_help.py`
```python
from pytestqt.qtbot import QtBot

from mtgtool.gui.help import GuideDialog, about_text, guide_path


def test_guide_file_exists() -> None:
    assert guide_path().exists()


def test_guide_dialog_renders(qtbot: QtBot) -> None:
    dialog = GuideDialog()
    qtbot.addWidget(dialog)
    assert "Suggerimenti budget" in dialog.view.toPlainText()


def test_about_has_version() -> None:
    from mtgtool import __version__

    assert __version__ in about_text()
```

## Passo 5 — `README.md`
Aggiungi in cima, subito dopo il titolo, questa sezione:
```
## Per chi usa il tool

- Installazione: scarica l'MSI dalla pagina Releases del repository e aprilo (non servono diritti
  di amministratore).
- Guida: [docs/guida-utente.md](docs/guida-utente.md), disponibile anche nell'app (menu Aiuto → F1).
```

## Verifica
```
uv run ruff check src tests
uv run mypy src
uv run pytest -q
```
Avvia `uv run python -m mtgtool.gui`, premi F1, fai uno screenshot della guida aperta e allegalo alla PR.
