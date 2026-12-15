# T08 — Rifiniture dopo la 0.3.0 (conteggi, combo, date, barra di stato, CLI)

> Codice già provato dall'architetto su `main` (commit `ec03790`, tag `v0.3.0`): ruff, mypy e pytest
> puliti (193 test, Linux, `QT_QPA_PLATFORM=offscreen`). Esegui alla lettera (AGENTS.md regola 10).
> Rev. 2026-12-15 (segnalazione di Codex in OPEN_QUESTIONS, passo 8): `test_reason_column_keeps_its_room`
> dipendeva dai font (a 760 px su Windows le colonne fisse occupano 518 px). Ora misura le colonne fisse e
> dimensiona la tabella di conseguenza; il codice di `src/` non cambia. Vedi «Ripresa dopo il passo 9».

Branch: `fix-polish-0.3` (da `main` aggiornato). PR: "T08: rifiniture dopo la 0.3.0".

## Cosa cambia (note S04 e prova 0.3.0)
1. Analisi, riquadro Drain: l'unità diventa quella della specifica (doc 04 §16: «PV persi dal tavolo
   per giro»), non «per avversario per turno».
2. Suggerimenti: la colonna «Perché» non scende mai sotto 220 px; si stringono prima le colonne dei nomi
   (il nome intero resta nel tooltip).
3. Suggerimenti, riga dei conteggi: le terre base tolte si vedono. Prima: «20 cambi su 20 consentiti
   (20 tolte, 36 aggiunte)». Dopo: «20 cambi su 20 consentiti, terre base escluse · 36 tolte (16 terre
   base), 36 aggiunte». Il massimo cambi NON conta le base (doc 06 §3, vincolo (4)): resta così.
4. Suggerimenti: nella riga «combo mantenute / perse» ogni nome compare una volta sola.
5. Barra di stato e Impostazioni → Dati: le date del sync in ora locale `13/12/2026 23:41`, non ISO.
   Il pulsante «Annulla» della barra di stato (interrompe l'operazione in corso) si vede solo mentre
   un'operazione è in corso, accanto alla sua barra di avanzamento.
6. CLI: la riclassificazione dopo un aggiornamento stampa una riga all'inizio e una alla fine con il
   tempo impiegato («Classificazione completata: N carte in S s»), non una riga per blocco. La GUI riceve
   il totale e mostra la percentuale.

## Passo 0 — Commit del task
```powershell
git switch main; git pull --ff-only; git switch -c fix-polish-0.3
git add docs/tasks/T08-rifiniture-dopo-0.3.0.md
git commit -m "T08 (task): rifiniture dopo la 0.3.0"
```

## Passo 1 — `src/mtgtool/gui/analysis_area.py`
Sostituisci la riga
```python
            + " <span style='font-size: 12px'>vita persa per avversario per turno, a regime</span>"
```
con
```python
            + " <span style='font-size: 12px'>PV persi dal tavolo per giro, a regime</span>"
```

## Passo 2 — `src/mtgtool/gui/suggestions_area.py`
1. Import: `from PySide6.QtGui import QColor` → `from PySide6.QtGui import QColor, QResizeEvent`
2. Subito dopo la riga `NAME_MAX_WIDTH = 130` aggiungi:
```python
REASON_MIN_WIDTH = 220  # "Perché" never shrinks below this: the name columns give way first
```
3. Subito dopo la funzione `amount` (prima di `class SuggestionTable`) aggiungi, separate da due righe
   vuote come le altre funzioni:
```python
def count_text(suggestions: Sequence[Suggestion], limit: int) -> str:
    """The count line: the changes of doc 06 (4) leave out the basic lands, the totals do not."""
    real = [s for s in suggestions if s.kind != "basic"]
    basics = [s for s in suggestions if s.kind == "basic"]
    taken = sum(s.out_qty for s in real)  # cards of V0 taken out: the changes of doc 06 (4)
    basics_out = sum(s.out_qty for s in basics)
    basics_in = sum(s.in_qty for s in basics)
    added = sum(s.in_qty for s in real) + basics_in
    allowed = f" su {limit} consentiti" if limit else ""
    out = f"{taken + basics_out} tolte" + (f" ({basics_out} terre base)" if basics_out else "")
    into = f"{added} aggiunte" + (f" ({basics_in} terre base)" if basics_in else "")
    return (
        f"{len(suggestions)} suggerimenti · {taken} cambi{allowed}, terre base escluse "
        f"· {out}, {into}"
    )


def unique(names: Sequence[str]) -> list[str]:
    """``names`` without repeats, in their order (a combo can appear once per line)."""
    return list(dict.fromkeys(names))
```
4. In `SuggestionTable.fill` sostituisci
```python
        for column in NAME_COLUMNS:
            self.setColumnWidth(column, min(self.sizeHintForColumn(column) + 12, NAME_MAX_WIDTH))
        self.blockSignals(False)
```
con
```python
        self.fit_names()
        self.blockSignals(False)
```
5. In `SuggestionTable`, subito PRIMA di `def numbers(self) -> list[int]:` aggiungi:
```python
    def fit_names(self) -> None:
        """Name columns fit their content up to a cap, and shrink further so that "Perché"
        keeps at least ``REASON_MIN_WIDTH`` (the full names stay in the tooltips)."""
        wanted = {c: min(self.sizeHintForColumn(c) + 12, NAME_MAX_WIDTH) for c in NAME_COLUMNS}
        header = self.horizontalHeader()
        others = sum(
            header.sectionSize(c)
            for c in range(self.columnCount())
            if c != REASON_COLUMN and c not in NAME_COLUMNS
        )
        room = self.viewport().width() - others - REASON_MIN_WIDTH
        share = max(60, room // len(NAME_COLUMNS))
        for column, width in wanted.items():
            self.setColumnWidth(column, min(width, share))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.fit_names()

```
6. In `SuggestionsArea.show_set` sostituisci
```python
        real = [s for s in shown.suggestions if s.kind != "basic"]
        taken = sum(s.out_qty for s in real)  # cards of V0 taken out: the changes of doc 06 (4)
        added = sum(s.in_qty for s in real)
        allowed = f" su {self.limit} consentiti" if self.limit else ""
        self.counts.setText(
            f"{len(shown.suggestions)} suggerimenti · {taken} cambi{allowed} "
            f"({taken} tolte, {added} aggiunte)"
        )
```
con
```python
        self.counts.setText(count_text(shown.suggestions, self.limit))
```
7. Sempre in `show_set` sostituisci
```python
                f" · combo mantenute: {', '.join(shown.combos_kept) or 'nessuna'}"
                f" · perse: {', '.join(shown.combos_lost) or 'nessuna'}"
```
con
```python
                f" · combo mantenute: {', '.join(unique(shown.combos_kept)) or 'nessuna'}"
                f" · perse: {', '.join(unique(shown.combos_lost)) or 'nessuna'}"
```

## Passo 3 — `src/mtgtool/gui/widgets.py`
1. Dopo `from collections.abc import Callable, Iterable, Sequence` aggiungi la riga
   `from datetime import datetime`.
2. Subito dopo la funzione `eur` (prima di `class Rows`) aggiungi:
```python
def local_time(iso: str) -> str:
    """An ISO timestamp (UTC in the database) as local "13/12/2026 23:41"; other text unchanged."""
    try:
        moment = datetime.fromisoformat(iso)
    except ValueError:
        return iso
    return moment.astimezone().strftime("%d/%m/%Y %H:%M")


def last_sync(dates: Iterable[str]) -> str:
    """The latest of the sync dates as :func:`local_time`, "" if none is a date."""
    moments = []
    for iso in dates:
        try:
            moments.append(datetime.fromisoformat(iso))
        except ValueError:
            continue
    return local_time(max(moments).isoformat()) if moments else ""
```

## Passo 4 — `src/mtgtool/gui/main_window.py`
1. `from mtgtool.gui.widgets import button` → `from mtgtool.gui.widgets import button, last_sync`
2. Dopo `self.cancel_button = button("Annulla", self.jobs.cancel)` aggiungi:
```python
        self.cancel_button.setToolTip("Interrompe l'operazione in corso")
        self.cancel_button.hide()  # only while an operation runs, next to its progress bar
```
3. In `activity`, PRIMA di `self.cancel_button.setEnabled(True)` aggiungi `self.cancel_button.show()`
   (stessa indentazione).
4. In `idle` sostituisci
```python
        self.cancel_button.setEnabled(False)
        last = self.library and max((d for _, d in self.library.sync), default="")
```
con
```python
        self.cancel_button.setEnabled(False)
        self.cancel_button.hide()
        last = self.library and last_sync(d for _, d in self.library.sync)
```

## Passo 5 — `src/mtgtool/gui/dialogs.py`
1. `from mtgtool.gui.widgets import button, spin` → `from mtgtool.gui.widgets import button, local_time, spin`
2. Nella scheda Dati di `Settings`: `data.addRow(source, QLabel(date))` →
   `data.addRow(source, QLabel(local_time(date)))`

## Passo 6 — `src/mtgtool/services/cards.py`
1. Dopo `from dataclasses import dataclass` aggiungi `from time import perf_counter`.
2. In `refresh_classification` sostituisci tutto da `progress("classify", 0, 0, "Regole cambiate: …` fino a
   `return True` (escluso il controllo `classification_is_stale` sopra) con:
```python
    total = session.conn.execute("SELECT COUNT(*) FROM card").fetchone()[0]
    progress("classify", 0, total, "Regole cambiate: aggiorno la classificazione delle carte…")
    started = perf_counter()

    def checkpoint(done: int) -> None:
        if cancel:
            cancel.check()
        progress("classify", done, total, "Classificazione carte")

    count = classify_all(session.conn, session.cfg, checkpoint)
    seconds = perf_counter() - started
    progress(
        "classify", total, total, f"Classificazione completata: {count} carte in {seconds:.0f} s"
    )
    return True
```

## Passo 7 — `src/mtgtool/cli_common.py`
In `progress_printer`, tra il ramo `if stage == "warn":` e `elif message:` aggiungi:
```python
    elif stage == "classify" and 0 < done < total:
        return  # one line at the start and one at the end, not one line per batch
```

## Passo 8 — Test, nuovo file `tests/test_polish.py`
```python
"""T08: small fixes after 0.3.0 (counts, combo names, dates, status bar, CLI classification)."""

from __future__ import annotations

import io
import re

import pytest
from pytestqt.qtbot import QtBot
from rich.console import Console
from tests.test_gui import desktop_deck, open_window  # noqa: F401  (desktop_deck: fixture)

from mtgtool import cli_common
from mtgtool.gui.suggestions_area import (
    REASON_COLUMN,
    REASON_MIN_WIDTH,
    SuggestionTable,
    count_text,
    unique,
)
from mtgtool.gui.widgets import last_sync, local_time
from mtgtool.optimize.suggestions import Suggestion

PILLARS0 = {"Consistency": 0.0, "Efficiency": 0.0, "Interaction": 0.0, "Win": 0.0}


def suggestion(
    number: int,
    kind: str,
    out: tuple[str | None, int],
    into: tuple[str | None, int],
    with_base: bool = False,
) -> Suggestion:
    return Suggestion(
        number,
        kind,
        out[0],
        out[1],
        into[0],
        into[1],
        "motivo " * 12,
        0,
        0.0,
        0.0,
        dict(PILLARS0),
        0.0,
        0.0,
        0,
        with_base,
    )


def test_count_text_says_how_many_basic_lands_leave() -> None:
    items = [suggestion(i, "swap", (f"Out {i}", 1), (f"In {i}", 1)) for i in range(1, 21)]
    items += [suggestion(20 + i, "in", (None, 0), (f"New {i}", 1), True) for i in range(1, 17)]
    items.append(suggestion(37, "basic", ("Plains", 16), (None, 0)))
    text = count_text(items, 20)
    assert text == (
        "37 suggerimenti · 20 cambi su 20 consentiti, terre base escluse "
        "· 36 tolte (16 terre base), 36 aggiunte"
    )
    assert (
        count_text(items[:2], 0)
        == "2 suggerimenti · 2 cambi, terre base escluse · 2 tolte, 2 aggiunte"
    )


def test_combo_names_are_listed_once() -> None:
    assert unique(["Mikaeus", "Reveillark", "Mikaeus", "Mikaeus"]) == ["Mikaeus", "Reveillark"]


def test_sync_dates_are_shown_as_day_month_year_hour_minute() -> None:
    text = local_time("2026-12-13T22:41:05.123456+00:00")
    assert re.fullmatch(r"\d\d/\d\d/2026 \d\d:\d\d", text)
    assert local_time("—") == "—"
    dates = ["2026-12-01T10:00:00+00:00", "—", "2026-12-13T22:41:05.123456+00:00"]
    assert last_sync(dates) == text
    assert last_sync(["—"]) == ""


def test_cli_prints_classification_start_and_end_only(monkeypatch: pytest.MonkeyPatch) -> None:
    buffer = io.StringIO()
    monkeypatch.setattr(cli_common, "err", Console(file=buffer, width=200))
    cli_common.progress_printer("classify", 0, 1000, "inizio")
    for done in (200, 400, 600, 800):
        cli_common.progress_printer("classify", done, 1000, "Classificazione carte")
    cli_common.progress_printer("classify", 1000, 1000, "fine")
    assert buffer.getvalue().splitlines() == ["inizio", "fine"]


def test_reason_column_keeps_its_room(qtbot: QtBot) -> None:
    """The width is measured on the fixed columns, so the test holds with any font."""
    table = SuggestionTable()
    qtbot.addWidget(table)
    table.show()
    long = "Una carta dal nome davvero molto lungo, più lungo della colonna"
    table.fill([suggestion(1, "swap", (long, 1), (long, 1))])
    header = table.horizontalHeader()
    others = sum(
        header.sectionSize(c) for c in range(table.columnCount()) if c not in (3, 4, REASON_COLUMN)
    )
    frame = table.width() - table.viewport().width()
    table.resize(frame + others + REASON_MIN_WIDTH + 200, 400)  # names would want 2 × 130
    qtbot.wait(50)
    assert table.columnWidth(REASON_COLUMN) >= REASON_MIN_WIDTH
    assert table.columnWidth(3) <= 100 and table.columnWidth(4) <= 100
    assert table.horizontalScrollBar().maximum() == 0


@pytest.mark.usefixtures("desktop_deck")
def test_cancel_button_only_while_something_runs(qtbot: QtBot) -> None:
    window, errors = open_window(qtbot)
    assert window.cancel_button.isHidden()
    window.activity("Lavoro in corso", 1, 3)
    assert not window.cancel_button.isHidden()
    window.idle()
    assert window.cancel_button.isHidden()
    assert "T" not in window.message.text().removeprefix("Ultimo sync · ")
    assert not errors
    window.close()
```

## Passo 9 — Documentazione
`docs/guida-utente.md`, sezione Suggerimenti, punto 1: dopo la frase che finisce con
«(mantieni tema, bracket massimo, combo).» aggiungi sulla riga successiva (stessa indentazione, 3 spazi):
```
   Le terre base non contano nel massimo dei cambi: la riga dei conteggi dice quante ne escono.
```

## Ripresa dopo il passo 9 (rev. 2026-12-15)
Solo se i passi 0–9 sono già committati con il test della versione precedente:
1. In `tests/test_polish.py` sostituisci l'intera funzione `test_reason_column_keeps_its_room` con quella
   del passo 8 qui sopra (il resto del file non cambia).
2. In `docs/OPEN_QUESTIONS.md`, nella voce «(T08, passo 8, `test_reason_column_keeps_its_room`)»: `- [ ]` →
   `- [x]` e in fondo alla voce aggiungi: « Risolto dall'architetto (rev. 2026-12-15 del task): il test misura
   le colonne fisse; `src/` invariato.»
3. Esegui la Verifica, poi commit `T08: test della colonna Perché indipendente dai font` e prosegui dal passo 10.

## Passo 10 — Screenshot
Con `tools/review_shots.py` (come in S04/S05) salva in `.github/review/t08/` almeno l'area
Suggerimenti dopo «Cerca suggerimenti» (budget 150) e l'area Analisi (riquadro Drain).

## Verifica
```
uv run ruff check src tests tools
uv run mypy src
uv run pytest -q
```
Commit: `T08: rifiniture dopo la 0.3.0`. Nella PR incolla l'output della verifica.
