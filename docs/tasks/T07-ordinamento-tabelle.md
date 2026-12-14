# T07 — Ordinamento delle tabelle: clic sull'intestazione, tasto destro "Rimuovi ordinamento"

> Codice già provato dall'architetto su `main` (con T01–T06): pytest, mypy e ruff puliti.
> Rev. 2026-12-14: corretto l'ordine decrescente (segnalato da Codex in OPEN_QUESTIONS): si invertono
> solo i valori dentro ogni categoria; numeri sempre prima del testo, vuoti sempre in fondo.

Branch: `feat-table-sort` (da `main` aggiornato). PR: "T07: ordinamento tabelle".
Vale per tutte le tabelle costruite con `Table` di `gui/widgets.py` (quasi tutte). La tabella dei
suggerimenti (`SuggestionTable`) NON si tocca: verrà rifatta nel task Sonnet S01.

## Comportamento
- Clic su un'intestazione: ordina crescente; secondo clic sulla stessa: decrescente.
- Numeri prima del testo; valori vuoti ("—") sempre in fondo. "1,234.50 €", "56%", "+0.8" sono numeri.
- Tasto destro sull'intestazione: "Ordina crescente", "Ordina decrescente", "Rimuovi ordinamento"
  (torna all'ordine originale).
- Quando la tabella si ricarica (`fill`), l'ordinamento scelto resta.

## Passo 1 — `src/mtgtool/gui/widgets.py`, import
1. `from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt` →
   `from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, QPoint, Qt`
2. Nell'import multiplo da `PySide6.QtWidgets` aggiungi `QMenu,` subito dopo `QLabel,`.

## Passo 2 — classe `Rows`
In `__init__`, dopo `self.rows: list[Sequence[Any]] = []` aggiungi:
```python
        self.original: list[Sequence[Any]] = []
```

## Passo 3 — tipo `SortKey` e funzione `sort_key`
Subito PRIMA di `class Table(QTableView):` aggiungi:
```python
SortKey = tuple[int, float, str]


def sort_key(value: Any) -> SortKey:
    """Numbers (also "1,234.50 €", "56%", "+0.8") before text; empty values last."""
    if value is None or value == "" or value == "—":
        return (2, 0.0, "")
    if isinstance(value, bool):
        return (0, float(value), "")
    if isinstance(value, int | float):
        return (0, float(value), "")
    text = str(value)
    cleaned = text.replace(",", "").replace("€", "").replace("%", "").replace("+", "").strip()
    try:
        return (0, float(cleaned), "")
    except ValueError:
        return (1, 0.0, text.casefold())


```

## Passo 4 — classe `Table`
Sostituisci tutto il blocco che va dalla riga `        self.setWordWrap(False)` (inclusa) fino
alla riga PRIMA di `    def selected(self)` con:
```python
        self.setWordWrap(False)
        header = self.horizontalHeader()
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(False)
        header.sectionClicked.connect(self.sort_by)
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(self.header_menu)
        self.sorted_column = -1
        self.descending = False

    def fill(self, rows: Iterable[Sequence[Any]]) -> None:
        self.records.beginResetModel()
        self.records.original = list(rows)
        self.records.rows = list(self.records.original)
        self.records.endResetModel()
        if self.sorted_column >= 0:
            self.apply_sort(self.sorted_column, self.descending)

    def sort_by(self, column: int) -> None:
        """Click on a header: ascending, then descending on the next click."""
        descending = column == self.sorted_column and not self.descending
        self.apply_sort(column, descending)

    def apply_sort(self, column: int, descending: bool) -> None:
        self.sorted_column, self.descending = column, descending
        self.records.beginResetModel()
        groups: dict[int, list[tuple[SortKey, Sequence[Any]]]] = {0: [], 1: [], 2: []}
        for record in self.records.original:
            key = sort_key(record[column])
            groups[key[0]].append((key, record))
        ordered: list[Sequence[Any]] = []
        for category in (0, 1, 2):  # numbers, then text, then empty: only values flip order
            items = sorted(
                groups[category], key=lambda kr: kr[0], reverse=descending and category != 2
            )
            ordered.extend(record for _, record in items)
        self.records.rows = ordered
        self.records.endResetModel()
        order = Qt.SortOrder.DescendingOrder if descending else Qt.SortOrder.AscendingOrder
        self.horizontalHeader().setSortIndicatorShown(True)
        self.horizontalHeader().setSortIndicator(column, order)

    def clear_sort(self) -> None:
        self.sorted_column, self.descending = -1, False
        self.records.beginResetModel()
        self.records.rows = list(self.records.original)
        self.records.endResetModel()
        self.horizontalHeader().setSortIndicatorShown(False)

    def header_menu(self, pos: QPoint) -> None:
        column = self.horizontalHeader().logicalIndexAt(pos)
        menu = QMenu(self)
        if column >= 0:
            menu.addAction("Ordina crescente", lambda: self.apply_sort(column, False))
            menu.addAction("Ordina decrescente", lambda: self.apply_sort(column, True))
        clear = menu.addAction("Rimuovi ordinamento", self.clear_sort)
        clear.setEnabled(self.sorted_column >= 0)
        menu.exec(self.horizontalHeader().mapToGlobal(pos))
```

## Passo 5 — Test, nuovo file `tests/test_table_sort.py`
```python
from pytestqt.qtbot import QtBot

from mtgtool.gui.widgets import Table, sort_key


def test_sort_key_numbers_text_empty() -> None:
    values = ["Zulaport", None, "1,234.50 €", 3, "56%", "abc", "—", "+0.8"]
    ordered = sorted(values, key=sort_key)
    assert ordered[:4] == ["+0.8", 3, "56%", "1,234.50 €"]
    assert ordered[4:6] == ["abc", "Zulaport"]


def test_click_sorts_and_clear_restores(qtbot: QtBot) -> None:
    table = Table("Carta", "Prezzo")
    qtbot.addWidget(table)
    table.fill([("b", 3.0), ("a", 1.0), ("c", 2.0)])
    table.sort_by(1)
    assert [r[0] for r in table.records.rows] == ["a", "c", "b"]
    table.sort_by(1)
    assert [r[0] for r in table.records.rows] == ["b", "c", "a"]
    table.fill([("x", 5.0), ("y", 4.0)])
    assert [r[0] for r in table.records.rows] == ["x", "y"]
    table.clear_sort()
    assert [r[0] for r in table.records.rows] == ["x", "y"]
    table.sort_by(0)
    table.clear_sort()
    assert table.sorted_column == -1


def test_descending_keeps_numbers_first_and_empty_last(qtbot: QtBot) -> None:
    table = Table("Valore")
    qtbot.addWidget(table)
    table.fill([(1,), ("abc",), ("—",), (2,), ("Zeta",)])
    table.sort_by(0)
    assert [r[0] for r in table.records.rows] == [1, 2, "abc", "Zeta", "—"]
    table.sort_by(0)
    assert [r[0] for r in table.records.rows] == [2, 1, "Zeta", "abc", "—"]
```

## Passo 6 — Documentazione
`docs/guida-utente.md`, sezione "## 4. Leggere l'analisi", subito dopo la tabella delle schede aggiungi:
```
In ogni tabella: **clic** sull'intestazione di una colonna = ordina (secondo clic: al contrario);
**tasto destro** sull'intestazione = *Rimuovi ordinamento*.
```

## Verifica
```
uv run ruff check src tests
uv run mypy src
uv run pytest -q
```
