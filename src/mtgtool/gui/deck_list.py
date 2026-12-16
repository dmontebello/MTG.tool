"""The deck list grouped like Moxfield (tavola 1): a tree of groups, each with its cards.

The grouping itself is ``services.decklist.group_cards``; this module only shows it. Sorting (click
on a header, right click "Rimuovi ordinamento", as in ``widgets.Table``) happens INSIDE each group:
the groups keep their order.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from PySide6.QtCore import (
    QAbstractItemModel,
    QModelIndex,
    QPersistentModelIndex,
    QPoint,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QMenu,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeView,
    QWidget,
)

from mtgtool.gui.analysis import RoleChips
from mtgtool.gui.labels import BANNED_LABEL, BANNED_TIP, roles_tip
from mtgtool.gui.theme import tones
from mtgtool.gui.widgets import SortKey, sort_key

HEADERS = ("Q.tà", "Carta", "Costo", "Ruoli", "Valore nel mazzo", "Prezzo", "")
QTY, NAME, COST, ROLES, VALUE, PRICE, REMOVE = range(7)
GROUP = 0  # internal id of the group rows; a card row has the position of its group + 1


@dataclass(frozen=True, slots=True)
class CardRow:
    name: str
    qty: int
    cost: str
    cmc: float
    roles: str  # " · "-joined role names (the two strongest)
    value: float | None  # power lost when the card leaves the deck (None: not computed yet)
    price_cents: int | None
    price: str
    removable: bool
    tip: str = ""  # tooltip of the name: cost, type and Oracle text (labels.card_tip)
    banned: bool = False  # banned in Commander: a "Bannata" chip comes before the roles


@dataclass(frozen=True, slots=True)
class GroupRows:
    key: str
    label: str
    count: int
    rows: tuple[CardRow, ...]


def roles_text(row: CardRow) -> str:
    """The Ruoli cell: the "Bannata" chip first, then the role names."""
    return " · ".join(x for x in (BANNED_LABEL if row.banned else "", row.roles) if x)


def cell_text(row: CardRow, column: int) -> str:
    return {
        QTY: str(row.qty),
        NAME: row.name,
        COST: row.cost,
        ROLES: roles_text(row),
        VALUE: "" if row.value is None else f"{row.value:+.3f}",
        PRICE: row.price,
        REMOVE: "−" if row.removable else "",
    }[column]


def sort_value(row: CardRow, column: int) -> SortKey:
    value: object = {
        QTY: row.qty,
        NAME: row.name,
        COST: row.cmc,
        ROLES: row.roles,
        VALUE: row.value,
        PRICE: row.price_cents,
        REMOVE: None,
    }[column]
    return sort_key(value)


class DeckListModel(QAbstractItemModel):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.groups: list[GroupRows] = []  # in the order the service gave them
        self.shown: list[list[CardRow]] = []  # the rows of each group, sorted as asked
        self.sorted_column = -1
        self.descending = False
        self.top_value = 0.0

    # ------------------------------------------------------------------ content
    def set_groups(self, groups: list[GroupRows]) -> None:
        self.beginResetModel()
        self.groups = groups
        self.top_value = max(
            (abs(r.value) for g in groups for r in g.rows if r.value is not None), default=0.0
        )
        self.arrange()
        self.endResetModel()

    def arrange(self) -> None:
        self.shown = [self.ordered(list(g.rows)) for g in self.groups]

    def ordered(self, rows: list[CardRow]) -> list[CardRow]:
        column = self.sorted_column
        if column < 0:
            return rows
        buckets: dict[int, list[tuple[SortKey, CardRow]]] = {0: [], 1: [], 2: []}
        for row in rows:
            key = sort_value(row, column)
            buckets[key[0]].append((key, row))
        result: list[CardRow] = []
        for category in (0, 1, 2):  # numbers, then text, then empty: only values flip order
            items = sorted(
                buckets[category],
                key=lambda kr: kr[0],
                reverse=self.descending and category != 2,
            )
            result.extend(row for _, row in items)
        return result

    def apply_sort(self, column: int, descending: bool) -> None:
        self.sorted_column, self.descending = column, descending
        self.relayout()

    def clear_sort(self) -> None:
        self.sorted_column, self.descending = -1, False
        self.relayout()

    def relayout(self) -> None:
        self.layoutAboutToBeChanged.emit()
        self.arrange()
        self.layoutChanged.emit()

    # ------------------------------------------------------------------ lookups
    def group_key(self, index: QModelIndex | QPersistentModelIndex) -> str | None:
        if index.isValid() and index.internalId() == GROUP:
            return self.groups[index.row()].key
        return None

    def card_at(self, index: QModelIndex | QPersistentModelIndex) -> CardRow | None:
        if index.isValid() and index.internalId() != GROUP:
            return self.shown[index.internalId() - 1][index.row()]
        return None

    def names(self) -> list[list[str]]:
        """The card names of each group, as shown."""
        return [[r.name for r in rows] for rows in self.shown]

    # ------------------------------------------------------------------ QAbstractItemModel
    def index(
        self,
        row: int,
        column: int,
        parent: QModelIndex | QPersistentModelIndex = QModelIndex(),  # noqa: B008
    ) -> QModelIndex:
        if not self.hasIndex(row, column, parent):
            return QModelIndex()
        if not parent.isValid():
            return self.createIndex(row, column, GROUP)
        return self.createIndex(row, column, parent.row() + 1)

    def parent(self, child: QModelIndex | QPersistentModelIndex) -> QModelIndex:  # type: ignore[override]
        if not child.isValid() or child.internalId() == GROUP:
            return QModelIndex()
        return self.createIndex(child.internalId() - 1, 0, GROUP)

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:  # noqa: B008
        if not parent.isValid():
            return len(self.groups)
        if parent.internalId() == GROUP:
            return len(self.shown[parent.row()])
        return 0

    def columnCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:  # noqa: B008
        return len(HEADERS)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        /,
        role: int = Qt.ItemDataRole.DisplayRole.value,
    ) -> object:
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return HEADERS[section]
        return None

    def flags(self, index: QModelIndex | QPersistentModelIndex) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        if index.internalId() == GROUP:
            return Qt.ItemFlag.ItemIsEnabled  # a group row cannot be selected
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole.value,
    ) -> object:
        if not index.isValid():
            return None
        if index.internalId() == GROUP:
            group = self.groups[index.row()]
            if index.column() != 0:
                return None
            if role == Qt.ItemDataRole.DisplayRole:
                return f"{group.label or 'Tutte le carte'} ({group.count})"
            if role == Qt.ItemDataRole.ForegroundRole:
                return QColor(tones().accent)
            if role == Qt.ItemDataRole.FontRole:
                font = QFont()
                font.setBold(True)
                return font
            return None
        card = self.card_at(index)
        assert card is not None
        column = index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            return cell_text(card, column)
        if role == Qt.ItemDataRole.ToolTipRole and column == NAME:
            return card.tip or card.name
        if role == Qt.ItemDataRole.ToolTipRole and column == ROLES:
            return "\n".join(
                x for x in (BANNED_TIP if card.banned else "", roles_tip(card.roles)) if x
            )
        if role == Qt.ItemDataRole.ToolTipRole and column == PRICE:
            return cell_text(card, column)
        if role == Qt.ItemDataRole.UserRole and column == VALUE:
            return card.value
        if role == Qt.ItemDataRole.TextAlignmentRole and column in (PRICE, REMOVE):
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return None


class ValueBar(QStyledItemDelegate):
    """ "Valore nel mazzo": a bar (as long as the value, against the highest one) and the number."""

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        model = index.model()
        value = index.data(Qt.ItemDataRole.UserRole)
        top = model.top_value if isinstance(model, DeckListModel) else 0.0
        super().paint(painter, option, index)
        if value is None or top <= 0:
            return
        painter.save()
        painter.setClipRect(option.rect)
        width = max(0, round(60 * min(abs(value) / top, 1.0)))
        height = 6
        y = option.rect.center().y() - height // 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(tones().accent if value >= 0 else tones().worse))
        painter.drawRoundedRect(option.rect.left() + 4, y, width, height, 3, 3)
        painter.restore()

    def initStyleOption(self, option: QStyleOptionViewItem, index: QModelIndex) -> None:  # type: ignore[override]
        super().initStyleOption(option, index)
        option.displayAlignment = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


class DeckTree(QTreeView):
    """The grouped list. Groups open and close (the state is kept for the session)."""

    remove_requested = Signal(str)
    open_requested = Signal(str)
    card_selected = Signal(str)  # a card row became the current one (S09: its image is fetched)

    def __init__(self) -> None:
        super().__init__()
        self.cards = DeckListModel(self)
        self.setModel(self.cards)
        self.closed: set[str] = set()
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setRootIsDecorated(True)
        self.setExpandsOnDoubleClick(False)  # a double click opens the card detail
        self.setUniformRowHeights(True)
        self.setStyleSheet("QTreeView::item { padding: 4px 0; }")  # room for the role chips
        self.setItemDelegateForColumn(ROLES, RoleChips(self))
        self.setItemDelegateForColumn(VALUE, ValueBar(self))
        header = self.header()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(False)
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(False)
        header.sectionClicked.connect(self.sort_by)
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(self.header_menu)
        for column, width in enumerate((60, 200, 70, 170, 125, 110, 30)):
            self.setColumnWidth(column, width)
        self.expanded.connect(lambda i: self.closed.discard(self.cards.group_key(i) or ""))
        self.collapsed.connect(lambda i: self.closed.add(self.cards.group_key(i) or ""))
        self.clicked.connect(self.clicked_cell)
        self.selectionModel().currentChanged.connect(self.current_changed)
        self.doubleClicked.connect(self.opened_cell)

    def fill(self, groups: list[GroupRows]) -> None:
        self.cards.set_groups(groups)
        for row, group in enumerate(groups):
            self.setFirstColumnSpanned(row, QModelIndex(), True)
            self.setExpanded(self.cards.index(row, 0), group.key not in self.closed)

    @property
    def sorted_column(self) -> int:
        return self.cards.sorted_column

    @property
    def descending(self) -> bool:
        return self.cards.descending

    def sort_by(self, column: int) -> None:
        """Click on a header: ascending, then descending on the next click (inside each group)."""
        self.apply_sort(column, column == self.sorted_column and not self.descending)

    def apply_sort(self, column: int, descending: bool) -> None:
        self.cards.apply_sort(column, descending)
        order = Qt.SortOrder.DescendingOrder if descending else Qt.SortOrder.AscendingOrder
        self.header().setSortIndicatorShown(True)
        self.header().setSortIndicator(column, order)

    def clear_sort(self) -> None:
        self.cards.clear_sort()
        self.header().setSortIndicatorShown(False)

    def header_menu(self, pos: QPoint) -> None:
        column = self.header().logicalIndexAt(pos)
        menu = QMenu(self)
        if column >= 0:
            menu.addAction("Ordina crescente", lambda: self.apply_sort(column, False))
            menu.addAction("Ordina decrescente", lambda: self.apply_sort(column, True))
        clear = menu.addAction("Rimuovi ordinamento", self.clear_sort)
        clear.setEnabled(self.sorted_column >= 0)
        menu.exec(self.header().mapToGlobal(pos))

    def current_changed(self, index: QModelIndex) -> None:
        card = self.cards.card_at(index)
        if card is not None:
            self.card_selected.emit(card.name)

    def set_tip(self, name: str, tip: str) -> None:
        """A new tooltip for one card; the list is not rebuilt."""
        self.cards.groups = [
            replace(g, rows=tuple(replace(r, tip=tip) if r.name == name else r for r in g.rows))
            for g in self.cards.groups
        ]
        self.cards.arrange()

    def clicked_cell(self, index: QModelIndex) -> None:
        if self.cards.group_key(index) is not None:
            self.setExpanded(index, not self.isExpanded(index))
        elif (card := self.cards.card_at(index)) and index.column() == REMOVE and card.removable:
            self.remove_requested.emit(card.name)

    def opened_cell(self, index: QModelIndex) -> None:
        card = self.cards.card_at(index)
        if card is not None and index.column() != REMOVE:
            self.open_requested.emit(card.name)
