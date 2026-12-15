# T09 — Bug dopo la 0.3.0: eliminazione, partite della simulazione, plurale, token CardTrader

> Codice già provato dall'architetto su `main` (`033a60d`, con T08): ruff, mypy e pytest puliti
> (197 test, Linux, `QT_QPA_PLATFORM=offscreen`). Esegui alla lettera (AGENTS.md regola 10).
> Riferimento: `docs/BACKLOG.md` §1.

Branch: `fix-bugs-0.3` (da `main` aggiornato). PR: "T09: bug dopo la 0.3.0".

## Cosa cambia
1. Dialogo *Elimina mazzo*: **Invio** premeva «Archivia invece» (primo pulsante), anche col nome scritto.
   Ora Invio preme «Elimina», che è attivo solo col nome esatto; senza nome Invio non fa nulla.
2. Impostazioni → Simulazione: dopo il salvataggio il pulsante dell'Analisi «Simula N partite» usa subito
   il nuovo N (prima restava il vecchio fino al cambio di mazzo, e simulava davvero il vecchio numero).
3. Riga dei conteggi dei Suggerimenti: «1 terra base» al singolare.
4. Impostazioni → CardTrader: riga «Stato» (token salvato o no; il token non si mostra mai). Se un token
   c'è già, «Salva token» chiede conferma prima di sostituirlo. Il token resta dov'è già: Gestore
   credenziali di Windows (`keyring`), cifrato per utente.

## Passo 0 — Commit dei documenti dell'architetto
```powershell
git switch main; git pull --ff-only; git switch -c fix-bugs-0.3
git add docs/BACKLOG.md docs/tasks/T09-bug-dopo-0.3.0.md
git commit -m "T09 (task) e backlog dopo la 0.3.0"
```

## Passo 1 — `src/mtgtool/gui/dialogs.py`, dialogo Elimina mazzo
In `DeleteDeckDialog.__init__` sostituisci
```python
        for b in (self.archive_button, self.cancel_button, self.delete_button):
            line.addWidget(b)
```
con
```python
        for b in (self.archive_button, self.cancel_button, self.delete_button):
            b.setAutoDefault(False)
            line.addWidget(b)
        # Enter deletes only once the name is written (it is disabled before): it never archives
        self.delete_button.setDefault(True)
```

## Passo 2 — `src/mtgtool/gui/analysis_area.py`
Subito PRIMA di `def reset_run_button(self) -> None:` aggiungi:
```python
    def use_sim_settings(self, games: int, seed: int) -> None:
        """New defaults from Impostazioni: the "Simula N partite" button runs N at once."""
        gui = self.main_window.require_library().gui
        self.simulation.games.setRange(gui.min_games, gui.max_games)
        self.simulation.games.setValue(games)
        self.simulation.seed.setValue(seed)
        self.reset_run_button()

```

## Passo 3 — `src/mtgtool/gui/dialogs.py`, Impostazioni
1. In `Settings.saved` sostituisci
```python
        self.accept()
        self.main_window.reload()
```
con
```python
        self.accept()
        self.main_window.analysis.use_sim_settings(self.games.value(), self.seed.value())
        self.main_window.reload()
```
2. Subito PRIMA di `class Settings(QDialog):` aggiungi:
```python
def token_state(present: bool) -> str:
    """The CardTrader token line: the token itself is never shown."""
    if present:
        return "Token salvato ✓ (cifrato nel Gestore credenziali di Windows)"
    return "Nessun token salvato"


```
3. Nella scheda CardTrader di `Settings.__init__` sostituisci
```python
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        ct.addRow("Token", self.token)
```
con
```python
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.has_token = lib.has_token
        self.token_state = QLabel(token_state(self.has_token))
        self.token_state.setWordWrap(True)
        ct.addRow("Stato", self.token_state)
        ct.addRow("Token", self.token)
```
4. Nel pulsante «Rimuovi token», dopo la riga
   `lambda s, p, c: settings.forget_secret(settings.DEFAULT_TOKEN_NAME),` aggiungi la riga (stessa
   indentazione):
```python
                    lambda _: self.token_saved(False),
```
5. Sostituisci l'intero metodo `save_token` con:
```python
    def save_token(self) -> None:
        value = self.token.text().strip()
        if not value:
            return
        if (
            self.has_token
            and QMessageBox.question(
                self,
                "Token CardTrader",
                "C'è già un token salvato. Vuoi sostituirlo con quello nuovo?",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.main_window.jobs.start(
            "token",
            "Salvataggio token",
            lambda s, p, c: settings.store_secret(settings.DEFAULT_TOKEN_NAME, value),
            lambda _: self.token_saved(True),
        )

    def token_saved(self, present: bool) -> None:
        self.token.clear()
        self.has_token = present
        self.token_state.setText(token_state(present))
```

## Passo 4 — `src/mtgtool/services/desktop.py`
1. Nella dataclass `Library`, dopo `tree: list[DeckNode]  # every deck, archived ones included` aggiungi:
```python
    has_token: bool  # a CardTrader token is saved (credential store or environment)
```
2. In `library()`, nella chiamata `return Library(...)`, dopo `library_tree(session),` aggiungi la riga
   `has_token(),` (stessa indentazione).
3. Subito dopo la funzione `library` (prima di `def library_tree`) aggiungi:
```python
def has_token() -> bool:
    """Whether a CardTrader token is saved; an unreadable credential store counts as "no"."""
    try:
        return bool(read_secret(DEFAULT_TOKEN_NAME))
    except ServiceError:
        return False
```

## Passo 5 — `src/mtgtool/gui/suggestions_area.py`
1. Subito PRIMA di `def count_text(` aggiungi:
```python
def basics_text(n: int) -> str:
    return "1 terra base" if n == 1 else f"{n} terre base"


```
2. In `count_text` sostituisci le due righe `out = …` e `into = …` con:
```python
    out = f"{taken + basics_out} tolte" + (f" ({basics_text(basics_out)})" if basics_out else "")
    into = f"{added} aggiunte" + (f" ({basics_text(basics_in)})" if basics_in else "")
```

## Passo 6 — Test, nuovo file `tests/test_t09.py`
```python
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
```

## Passo 7 — Screenshot
`.github/review/t09/`: il dialogo Elimina mazzo e la scheda CardTrader delle Impostazioni (con «Stato»).
Bastano due `grab()` in uno script usa-e-getta, non committarlo.

## Verifica
```
uv run ruff check src tests tools
uv run mypy src
uv run pytest -q
```
Commit: `T09: bug dopo la 0.3.0`. Nella PR incolla l'output della verifica. Non mergiare: la revisione
dell'architetto viene prima del merge.
