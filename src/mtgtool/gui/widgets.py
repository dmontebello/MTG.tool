from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from datetime import datetime
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, QPoint, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QPushButton,
    QSpinBox,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from mtgtool.gui.theme import heading as style_heading


def button(text: str, action: Callable[[], Any], tip: str = "") -> QPushButton:
    b = QPushButton(text)
    if tip:
        b.setToolTip(tip)
    b.clicked.connect(lambda: action())
    return b


def row(*widgets: QWidget) -> QHBoxLayout:
    layout = QHBoxLayout()
    for w in widgets:
        layout.addWidget(w)
    return layout


def spin(lo: int, hi: int, value: int, tip: str = "") -> QSpinBox:
    s = QSpinBox()
    if tip:
        s.setToolTip(tip)
    s.setRange(lo, hi)
    s.setValue(value)
    return s


def euro(cents: int) -> str:
    """ "1.234,50 €" (Italian separators): the one price format of the whole interface."""
    text = f"{cents / 100:,.2f}".replace(",", "\0").replace(".", ",").replace("\0", ".")
    return f"{text} €"


def eur(cents: int | None) -> str:
    """Like :func:`euro`, with "—" for a missing price."""
    return "—" if cents is None else euro(cents)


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


class Rows(QAbstractTableModel):
    def __init__(self, headers: Sequence[str], parent: QWidget) -> None:
        super().__init__(parent)
        self.headers = headers
        self.rows: list[Sequence[Any]] = []
        self.original: list[Sequence[Any]] = []
        self.tips: dict[str, str] = {}  # text of the first column -> its tooltip (card text)

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.headers)

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole.value,
    ) -> Any:
        if index.isValid() and role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            value = self.rows[index.row()][index.column()]
            text = "—" if value is None else str(value)
            if role == Qt.ItemDataRole.ToolTipRole and index.column() == 0 and text in self.tips:
                return self.tips[text]
            return text
        return None

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        /,
        role: int = Qt.ItemDataRole.DisplayRole.value,
    ) -> Any:
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.headers[section]
        return None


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


class Table(QTableView):
    def __init__(self, *headers: str) -> None:
        super().__init__()
        self.records = Rows(headers, self)
        self.setModel(self.records)
        self.verticalHeader().hide()
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.horizontalHeader().setStretchLastSection(True)
        self.setWordWrap(False)
        header = self.horizontalHeader()
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(False)
        header.sectionClicked.connect(self.sort_by)
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(self.header_menu)
        self.sorted_column = -1
        self.descending = False

    def card_name_at(self, index: QModelIndex) -> str | None:
        """The text of the first column of the row (the card name), for the image hover."""
        if not index.isValid() or index.column() != 0:
            return None
        return str(self.records.rows[index.row()][0])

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

    def selected(self) -> Sequence[Any]:
        index = self.currentIndex()
        return self.records.rows[index.row()] if index.isValid() else ()


class Page(QWidget):
    def __init__(self, title: str) -> None:
        super().__init__()
        self.box = QVBoxLayout(self)
        heading = QLabel(title)
        style_heading(heading, 18)
        heading.setObjectName("heading")
        self.box.addWidget(heading)
