# T06 — Elimina, archivia e ripristina un mazzo (servizio, CLI, menu col tasto destro)

> Codice già provato dall'architetto su `main` (con T01–T05): pytest, mypy e ruff puliti.

Branch: `feat-delete-deck` (da `main` aggiornato). PR: "T06: elimina/archivia mazzo".
Nota: la libreria diventerà un albero nel task Sonnet S04; questo task mette il menu sulla lista attuale.

## Passo 1 — `src/mtgtool/services/desktop.py`
Subito DOPO la funzione `archive` aggiungi (`ServiceError` è già importato):
```python
def unarchive(session: Session, name: str) -> None:
    with session.conn:
        session.conn.execute("UPDATE deck SET archived=0 WHERE name=?", (name,))


def delete_deck(session: Session, name: str, confirm: str) -> int:
    """Delete a deck and everything saved with it; returns how many versions were removed.

    ``confirm`` must repeat the deck name: an explicit choice of the user (AGENTS.md rule 9).
    """
    if confirm != name:
        raise ServiceError("to delete a deck, type its name exactly")
    conn = session.conn
    row = conn.execute("SELECT deck_id FROM deck WHERE name = ?", (name,)).fetchone()
    if row is None:
        raise ServiceError(f"unknown deck {name!r}")
    deck_id = int(row[0])
    count_sql = "SELECT COUNT(*) FROM deck_version WHERE deck_id = ?"
    versions = int(conn.execute(count_sql, (deck_id,)).fetchone()[0])
    tables = [
        str(r[0])
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        if r[0] not in ("deck", "deck_version")
        and any(c[1] == "deck_id" for c in conn.execute(f"PRAGMA table_info({r[0]})"))
    ]
    with conn:
        for table in tables:  # children first, then the versions, then the deck
            conn.execute(f"DELETE FROM {table} WHERE deck_id = ?", (deck_id,))
        conn.execute("DELETE FROM deck_version WHERE deck_id = ?", (deck_id,))
        conn.execute("DELETE FROM deck WHERE deck_id = ?", (deck_id,))
    return versions
```

## Passo 2 — CLI, `src/mtgtool/cli_deck.py`
1. Subito dopo la riga `from mtgtool.services import decks as decks_service` aggiungi:
   `from mtgtool.services import desktop as desktop_service`
2. In fondo al file aggiungi:
```python
@deck_app.command("archive")
@handled
def archive_cmd(name: NAME, db: DbOption = None) -> None:
    """Hide a deck from the list, keeping all its versions."""
    session = open_cli_session(db, create=False)
    decks_service.require_deck(session, name)
    desktop_service.archive(session, name)
    out.print(f"deck [bold]{escape(name)}[/bold] archived")


@deck_app.command("unarchive")
@handled
def unarchive_cmd(name: NAME, db: DbOption = None) -> None:
    """Bring an archived deck back to the list."""
    session = open_cli_session(db, create=False)
    desktop_service.unarchive(session, name)
    out.print(f"deck [bold]{escape(name)}[/bold] back in the list")


@deck_app.command("delete")
@handled
def delete_cmd(
    name: NAME,
    confirm: Annotated[
        str | None,
        typer.Option("--confirm", help="Repeat the deck name to delete without the prompt."),
    ] = None,
    db: DbOption = None,
) -> None:
    """Delete a deck and all its versions. Cannot be undone."""
    session = open_cli_session(db, create=False)
    if confirm is None:
        confirm = typer.prompt(f"This deletes {name} and all its versions. Type its name")
    removed = desktop_service.delete_deck(session, name, confirm)
    out.print(f"deck [bold]{escape(name)}[/bold] deleted ({removed} versions)")
```

## Passo 3 — GUI, `src/mtgtool/gui/main_window.py`
1. `from PySide6.QtCore import Qt, QTimer, Slot` → `from PySide6.QtCore import QPoint, Qt, QTimer, Slot`.
2. Nell'import multiplo da `PySide6.QtWidgets` aggiungi `QInputDialog,` dopo `QHBoxLayout,` e
   `QMenu,` dopo `QMainWindow,`.
3. Subito dopo `self.library_list.currentItemChanged.connect(self.selected)` aggiungi:
```python
        self.library_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.library_list.customContextMenuRequested.connect(self.library_menu)
```
4. Subito PRIMA di `def export(self, version: int | None = None, file: bool = False) -> None:` aggiungi:
```python
    def library_menu(self, pos: QPoint) -> None:
        item = self.library_list.itemAt(pos)
        if item is None:
            return
        self.library_list.setCurrentItem(item)
        menu = QMenu(self)
        menu.addAction("Copia lista per Moxfield", lambda: self.export())
        menu.addAction("Archivia", lambda: self.archive())
        menu.addSeparator()
        menu.addAction("Elimina mazzo…", lambda: self.delete_deck())
        menu.exec(self.library_list.viewport().mapToGlobal(pos))

    def delete_deck(self) -> None:
        name = self.name
        if not name:
            return
        typed, ok = QInputDialog.getText(
            self,
            "Elimina mazzo",
            f"Eliminare definitivamente «{name}» e tutte le sue versioni?\n"
            "Non si può annullare (per nasconderlo soltanto usa «Archivia»).\n\n"
            "Per confermare scrivi il nome del mazzo:",
        )
        if not ok:
            return
        if typed != name:
            QMessageBox.warning(
                self, "Elimina mazzo", "Il nome non corrisponde: il mazzo non è stato eliminato."
            )
            return
        self.jobs.start(
            "delete",
            "Eliminazione",
            lambda s, p, c: desktop.delete_deck(s, name, typed),
            lambda _: self.reload(),
        )
```

## Passo 4 — Test, nuovo file `tests/test_delete_deck.py`
```python
import pytest
from typer.testing import CliRunner

from mtgtool.services import decks, desktop
from mtgtool.services.errors import ServiceError
from mtgtool.services.session import Session


def test_delete_needs_the_exact_name(liesa: Session) -> None:
    with pytest.raises(ServiceError, match="type its name"):
        desktop.delete_deck(liesa, "liesa", "Liesa")
    decks.require_deck(liesa, "liesa")


def test_delete_removes_deck_and_versions(liesa: Session) -> None:
    removed = desktop.delete_deck(liesa, "liesa", "liesa")
    assert removed >= 1
    for table in ("deck", "deck_version", "deck_version_card", "deck_version_stats"):
        assert liesa.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    with pytest.raises(ServiceError):
        decks.require_deck(liesa, "liesa")


def test_archive_and_unarchive(liesa: Session) -> None:
    desktop.archive(liesa, "liesa")
    assert liesa.conn.execute("SELECT archived FROM deck").fetchone()[0] == 1
    desktop.unarchive(liesa, "liesa")
    assert liesa.conn.execute("SELECT archived FROM deck").fetchone()[0] == 0


def test_cli_has_delete_command() -> None:
    from mtgtool.cli import app

    result = CliRunner().invoke(app, ["deck", "delete", "--help"])
    assert result.exit_code == 0
    assert "--confirm" in result.output
```

## Passo 5 — Documentazione
1. `docs/07-decks-io-cli.md`, tabella comandi: aggiungi le righe
```
| `mtgtool deck archive NAME` / `deck unarchive NAME` | nasconde / rimette in lista un mazzo (versioni conservate) |
| `mtgtool deck delete NAME [--confirm NAME]` | elimina mazzo e versioni; senza `--confirm` chiede di scrivere il nome |
```
2. `docs/guida-utente.md`, alla fine della sezione "## 6. Modificare il mazzo" aggiungi:
```
**Archiviare o eliminare un mazzo:** tasto destro sul mazzo nella libreria. *Archivia* lo nasconde
(lo ritrovi con `mtgtool deck unarchive`); *Elimina mazzo…* lo cancella con tutte le versioni e
chiede di scriverne il nome per conferma. L'eliminazione non si può annullare.
```

## Verifica
```
uv run ruff check src tests
uv run mypy src
uv run pytest -q
```
