"""The library as a tree (tavola 1, left): decks are folders, their versions are inside.

A click opens a deck (its latest version) or one of its versions. A right click opens the menu of
the deck or of the version WITHOUT changing what is open, because some actions ("Confronta con
quella aperta", "Riparti da questa") work between the clicked version and the open one.
"""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLineEdit,
    QMenu,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from mtgtool.gui.theme import tones
from mtgtool.services.desktop import DeckNode, VersionNode

KIND = Qt.ItemDataRole.UserRole
NAME = Qt.ItemDataRole.UserRole + 1
VERSION = Qt.ItemDataRole.UserRole + 2
NOTE = Qt.ItemDataRole.UserRole + 3
DECK, VERSION_ROW, ARCHIVE = "deck", "version", "archive"
MARGIN = 4


def short_date(created_at: str) -> str:
    """ "2026-12-14T18:03:11" → "14/12"."""
    return f"{created_at[8:10]}/{created_at[5:7]}"


MENU_TIPS = {
    "open": "Apre il mazzo (o la versione) nell'area Mazzo.",
    "rename": "Cambia il nome del mazzo.",
    "goals": "Sceglie gli obiettivi di questo mazzo.",
    "themes": "Sceglie i temi del mazzo, tra quelli di EDHREC per il comandante.",
    "copy": "Copia la lista negli appunti, nel formato di Moxfield.",
    "unarchive": "Rimette il mazzo nella lista principale.",
    "archive": "Toglie il mazzo dalla lista senza eliminarlo: lo ritrovi in Archiviati.",
    "delete": "Elimina definitivamente il mazzo (chiede conferma).",
    "compare": "Confronta questa versione con quella aperta, nell'area Analisi.",
    "restart": "Apre l'area Mazzo con le modifiche che portano a questa versione.",
    "note": "Cambia la nota di questa versione.",
}


class VersionDelegate(QStyledItemDelegate):
    """A version: "v3 · 14/12" and, below it in grey, its note (cut, the tooltip has it all)."""

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        if index.data(KIND) != VERSION_ROW or index.column() != 0:
            super().paint(painter, option, index)
            return
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        plain = QStyleOptionViewItem(option)
        plain.text = ""
        style = option.widget.style() if option.widget else None
        if style is not None:
            style.drawControl(style.ControlElement.CE_ItemViewItem, plain, painter, option.widget)
        painter.save()
        painter.setClipRect(option.rect)
        metrics = option.fontMetrics
        left = option.rect.left() + MARGIN
        width = option.rect.width() - 2 * MARGIN
        first = QRect(left, option.rect.top() + 3, width, metrics.height())
        second = QRect(left, first.bottom() + 1, width, metrics.height())
        t = tones()
        painter.setPen(QColor(t.text if not selected else "#ffffff"))
        painter.drawText(first, Qt.AlignmentFlag.AlignVCenter, str(index.data()))
        note = metrics.elidedText(str(index.data(NOTE) or ""), Qt.TextElideMode.ElideRight, width)
        painter.setPen(QColor(t.muted if not selected else "#e6e6e6"))
        painter.drawText(second, Qt.AlignmentFlag.AlignVCenter, note)
        painter.restore()

    def sizeHint(
        self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> QSize:
        size = super().sizeHint(option, index)
        if index.data(KIND) == VERSION_ROW:
            size.setHeight(2 * option.fontMetrics.height() + 10)
        else:
            size.setHeight(option.fontMetrics.height() + 12)
        return size


class LibraryTree(QWidget):
    """Search field and tree of decks and versions."""

    opened = Signal(str, int)  # (deck, version) chosen by the user; ("", 0) when there is none
    chosen = Signal(str, str, int)  # (action, deck, version) from a context menu

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("library")
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Cerca mazzo…")
        self.search.setClearButtonEnabled(True)
        self.search.setToolTip("Cerca un mazzo per nome o per nota di una sua versione.")
        self.search.textChanged.connect(self.filter)
        box.addWidget(self.search)
        self.model_ = QStandardItemModel(self)
        self.tree = QTreeView()
        self.tree.setModel(self.model_)
        self.tree.setHeaderHidden(True)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tree.setItemDelegate(VersionDelegate(self.tree))
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.menu_at)
        self.tree.setExpandsOnDoubleClick(False)
        self.tree.clicked.connect(self.clicked)
        self.tree.selectionModel().currentChanged.connect(lambda current, _: self.choose(current))
        self.tree.setUniformRowHeights(False)
        box.addWidget(self.tree)
        self.nodes: list[DeckNode] = []
        self.expanded_decks: set[str] = set()
        self.archive_open = False  # the "Archiviati" folder is closed by default
        self.tree.expanded.connect(self.remember)
        self.tree.collapsed.connect(self.remember)
        self.current_choice: tuple[str, int] = ("", 0)

    # ------------------------------------------------------------------ content
    def populate(self, nodes: list[DeckNode], select: tuple[str, int | None] = ("", None)) -> None:
        """Show ``nodes``; open ``select`` (a deck's name and a version, ``None`` = the latest)."""
        self.nodes = nodes
        self.tree.blockSignals(True)  # no expanded/collapsed events while the rows change
        self.tree.selectionModel().blockSignals(True)
        self.tree.setCurrentIndex(QModelIndex())  # nothing may point into the rows that go
        self.tree.selectionModel().clear()
        self.model_.clear()
        self.model_.setColumnCount(2)  # name and colours, also when there is no deck
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        active = [n for n in nodes if not n.archived]
        archived = [n for n in nodes if n.archived]
        for node in active:
            self.model_.appendRow(self.deck_row(node))
        if archived:
            folder = QStandardItem(f"Archiviati ({len(archived)})")
            folder.setData(ARCHIVE, KIND)
            folder.setForeground(QColor(tones().muted))
            self.model_.appendRow([folder, QStandardItem()])
            for node in archived:
                folder.appendRow(self.deck_row(node))
        self.tree.selectionModel().blockSignals(False)
        self.tree.blockSignals(False)
        self.restore_expansion()
        self.filter(self.search.text())
        wanted, version = select
        found = self.index_of(wanted, version)
        if found is None and active:
            found = self.index_of(active[0].name, None)
        if found is not None:
            self.tree.setCurrentIndex(found)  # fires ``opened``
        else:
            self.current_choice = ("", 0)
            self.opened.emit("", 0)

    def deck_row(self, node: DeckNode) -> list[QStandardItem]:
        name = QStandardItem(node.name)
        name.setData(DECK, KIND)
        name.setData(node.name, NAME)
        name.setToolTip(f"{node.name}\n{node.commander}")
        colors = QStandardItem(node.colors)
        colors.setForeground(QColor(tones().muted))
        colors.setData(DECK, KIND)
        colors.setData(node.name, NAME)
        for v in node.versions:
            name.appendRow([self.version_item(node.name, v), QStandardItem()])
        return [name, colors]

    @staticmethod
    def version_item(deck: str, v: VersionNode) -> QStandardItem:
        item = QStandardItem(f"v{v.version} · {short_date(v.created_at)}")
        item.setData(VERSION_ROW, KIND)
        item.setData(deck, NAME)
        item.setData(v.version, VERSION)
        item.setData(v.note, NOTE)
        item.setToolTip(f"v{v.version} · {v.created_at[:16].replace('T', ' ')}\n{v.note}")
        return item

    def restore_expansion(self) -> None:
        for row in range(self.model_.rowCount()):
            item = self.model_.item(row, 0)
            if item.data(KIND) == ARCHIVE:
                self.tree.setExpanded(item.index(), self.archive_open)
                for sub in range(item.rowCount()):
                    child = item.child(sub, 0)
                    if child is not None:
                        self.tree.setExpanded(child.index(), child.text() in self.expanded_decks)
            else:
                self.tree.setExpanded(item.index(), item.text() in self.expanded_decks)

    def remember(self, index: QModelIndex) -> None:
        kind, expanded = index.data(KIND), self.tree.isExpanded(index)
        if kind == ARCHIVE:
            self.archive_open = expanded
        elif kind == DECK:
            (self.expanded_decks.add if expanded else self.expanded_decks.discard)(
                str(index.data(NAME))
            )

    def index_of(self, name: str, version: int | None) -> QModelIndex | None:
        """The index of a deck row (``version`` None) or of one of its version rows."""

        def walk(parent: QStandardItem | None) -> QModelIndex | None:
            count = self.model_.rowCount() if parent is None else parent.rowCount()
            for row in range(count):
                item = self.model_.item(row, 0) if parent is None else parent.child(row, 0)
                if item.data(KIND) == DECK and item.data(NAME) == name:
                    if version is None:
                        return item.index()
                    for sub in range(item.rowCount()):
                        child = item.child(sub, 0)
                        if child is not None and child.data(VERSION) == version:
                            return child.index()
                    return item.index()
                if item.data(KIND) == ARCHIVE and (found := walk(item)) is not None:
                    return found
            return None

        return walk(None)

    def current(self) -> tuple[str, int]:
        """The deck and version that are open (latest version for a deck row)."""
        return self.current_choice

    def select(self, name: str, version: int | None = None) -> None:
        index = self.index_of(name, version)
        if index is not None:
            self.tree.setCurrentIndex(index)

    def clicked(self, index: QModelIndex) -> None:
        kind = index.data(KIND)
        if kind in (DECK, ARCHIVE):
            self.tree.setExpanded(index, not self.tree.isExpanded(index))

    def choose(self, index: QModelIndex) -> None:
        """Open what became the current row (a click, the keyboard or ``select``)."""
        if index.data(KIND) not in (DECK, VERSION_ROW):
            return
        name = str(index.data(NAME))
        version = index.data(VERSION)
        if version is None:
            node = self.node(name)
            version = node.versions[0].version if node and node.versions else 0
        self.current_choice = (name, int(version))
        self.opened.emit(name, int(version))

    def node(self, name: str) -> DeckNode | None:
        return next((n for n in self.nodes if n.name == name), None)

    # ------------------------------------------------------------------ search
    def filter(self, text: str) -> None:
        """Show the decks whose name (or a version note) has ``text``."""
        wanted = text.strip().casefold()
        for row in range(self.model_.rowCount()):
            item = self.model_.item(row, 0)
            if item.data(KIND) == ARCHIVE:
                any_match = False
                for sub in range(item.rowCount()):
                    child = item.child(sub, 0)
                    match = child is not None and self.matches(child.text(), wanted)
                    self.tree.setRowHidden(sub, item.index(), not match)
                    any_match = any_match or match
                self.tree.setRowHidden(row, QModelIndex(), bool(wanted) and not any_match)
                if wanted and any_match:
                    self.tree.setExpanded(item.index(), True)
            else:
                match = self.matches(item.text(), wanted)
                self.tree.setRowHidden(row, QModelIndex(), not match)
                if wanted and match:
                    self.tree.setExpanded(item.index(), True)

    def matches(self, name: str, wanted: str) -> bool:
        if not wanted:
            return True
        node = self.node(name)
        notes = " ".join(v.note for v in node.versions) if node else ""
        return wanted in name.casefold() or wanted in notes.casefold()

    # ------------------------------------------------------------------ menus
    def menu_at(self, pos: QPoint) -> None:
        index = self.tree.indexAt(pos)
        menu = self.menu_for(index)
        if menu is not None:
            menu.exec(self.tree.viewport().mapToGlobal(pos))

    def menu_for(self, index: QModelIndex) -> QMenu | None:
        kind = index.data(KIND)
        if kind == DECK:
            return self.deck_menu(str(index.data(NAME)))
        if kind == VERSION_ROW:
            return self.version_menu(str(index.data(NAME)), int(index.data(VERSION)))
        return None

    def add(
        self, menu: QMenu, action: str, text: str, name: str, version: int, on: bool = True
    ) -> None:
        entry = menu.addAction(text)
        entry.setToolTip(MENU_TIPS.get(action, text))
        menu.setToolTipsVisible(True)
        entry.setEnabled(on)
        entry.triggered.connect(lambda checked=False: self.chosen.emit(action, name, version))

    def deck_menu(self, name: str) -> QMenu:
        node = self.node(name)
        latest = node.versions[0].version if node and node.versions else 0
        archived = bool(node and node.archived)
        menu = QMenu(self)
        menu.setObjectName("deckmenu")
        self.add(menu, "open", "Apri ultima versione", name, latest)
        self.add(menu, "rename", "Rinomina…", name, latest)
        self.add(menu, "goals", "Obiettivi del mazzo…", name, latest)
        self.add(menu, "themes", "Temi del mazzo…", name, latest)
        self.add(menu, "copy", "Copia lista per Moxfield", name, latest)
        if archived:
            self.add(menu, "unarchive", "Ripristina dall'archivio", name, latest)
        else:
            self.add(menu, "archive", "Archivia", name, latest)
        menu.addSeparator()
        self.add(menu, "delete", "Elimina mazzo…", name, latest)
        return menu

    def version_menu(self, name: str, version: int) -> QMenu:
        open_name, open_version = self.current_choice
        here = open_name == name  # the two comparisons need the open version of the same deck
        menu = QMenu(self)
        menu.setObjectName("versionmenu")
        self.add(menu, "open", "Apri", name, version)
        self.add(
            menu,
            "compare",
            "Confronta con quella aperta",
            name,
            version,
            here and open_version != version,
        )
        self.add(
            menu,
            "restart",
            "Riparti da questa (nuova versione)",
            name,
            version,
            here and open_version != version,
        )
        self.add(menu, "note", "Modifica la nota…", name, version)
        self.add(menu, "copy", "Copia lista per Moxfield", name, version)
        return menu
