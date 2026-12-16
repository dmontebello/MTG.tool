# T11 — Riga immagini in Impostazioni e testo «Pulizia immagini»

Codice già provato dall'architetto su `main` 0.5.0 (ruff, mypy, pytest verdi). Branch: `fix-images-settings`. Titolo PR: «T11: riga immagini aggiornata e nessun testo residuo». **Non mergiare la PR.**

## Cosa cambia

Due difetti piccoli di 0.5.0 nella finestra Impostazioni:
1. La riga «Immagini: N file, X MB» è letta solo all'avvio dell'app, quindi dopo nuovi download è vecchia. Ora si rilegge ogni volta che apri Impostazioni.
2. Dopo «Svuota immagini…» resta visibile il testo del job «Pulizia immagini». Il job diventa silenzioso (`quiet=True`).

## Passo 0 — Commit dei documenti dell'architetto

```powershell
git switch main; git pull --ff-only; git switch -c fix-images-settings
git add docs/tasks/T11-riga-immagini-impostazioni.md docs/OPEN_QUESTIONS.md
git commit -m "docs: task T11 e nota di revisione R05"
```

## Passo 1 — `src/mtgtool/gui/dialogs.py`

Nel costruttore di `Settings` sostituisci le due righe

```python
        files, size = lib.images
        self.images_info = QLabel(images_text(files, size))
```

con

```python
        files, size = lib.images  # read when the library was loaded: refreshed just below
        self.images_info = QLabel(images_text(files, size))
        window.jobs.start(
            "images-size",
            "Dimensione immagini",
            lambda s, p, c: images.cache_size(s),
            lambda size: self.images_info.setText(images_text(*size)),
            quiet=True,
        )
```

## Passo 2 — stesso file, metodo `clear_images`

Nella chiamata `jobs.start("images-clear", "Pulizia immagini", ...)`, dopo la riga `lambda size: self.images_info.setText(images_text(*size)),` aggiungi la riga `quiet=True,` (stessa indentazione, prima della `)` che chiude la chiamata).

## Passo 3 — nuovo file `tests/test_t11.py` (CRLF)

```python
"""T11: the image line of Settings is read when the dialog opens; clearing leaves no job text."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QMessageBox
from pytestqt.qtbot import QtBot
from tests.test_gui import desktop_deck, open_window  # noqa: F401

from mtgtool.gui.dialogs import Settings, images_text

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
    expected = images_text(2, 2 * len(JPEG))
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
    qtbot.waitUntil(lambda: dialog.images_info.text() == "Immagini: 0 file, 0,0 MB", timeout=20000)
    assert "Pulizia immagini" not in dialog.feedback.text()
    assert dialog.cancel_button.isHidden()
    window.close()
```

## Verifica

```powershell
uv run ruff check src tests tools
$env:PYTHONPATH="src"; uv run mypy src
$env:QT_QPA_PLATFORM="offscreen"; uv run pytest -q -p no:cacheprovider
```

Tutto deve essere verde. Se un passo non corrisponde al file reale: fermati e scrivi in `docs/OPEN_QUESTIONS.md`, non improvvisare.
