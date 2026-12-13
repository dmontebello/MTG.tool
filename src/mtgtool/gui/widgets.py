from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from mtgtool.gui.theme import heading as style_heading


def button(text: str, action: Callable[[], Any]) -> QPushButton:
    b = QPushButton(text)
    b.clicked.connect(lambda: action())
    return b


def row(*widgets: QWidget) -> QHBoxLayout:
    layout = QHBoxLayout()
    for w in widgets:
        layout.addWidget(w)
    return layout


def spin(lo: int, hi: int, value: int) -> QSpinBox:
    s = QSpinBox()
    s.setRange(lo, hi)
    s.setValue(value)
    return s


def eur(cents: int | None) -> str:
    return "—" if cents is None else f"{cents / 100:,.2f} €"


class Rows(QAbstractTableModel):
    def __init__(self, headers: Sequence[str], parent: QWidget) -> None:
        super().__init__(parent)
        self.headers = headers
        self.rows: list[Sequence[Any]] = []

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
            return "—" if value is None else str(value)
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

    def fill(self, rows: Iterable[Sequence[Any]]) -> None:
        self.records.beginResetModel()
        self.records.rows = list(rows)
        self.records.endResetModel()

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
