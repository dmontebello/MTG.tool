"""Page "EDHREC" (Analisi) and dialog "Temi del mazzo" (S07).

The page lists the cards EDHREC has for the commander; "Aggiungi al mazzo" puts ONE card in the
pending changes of the Mazzo area (nothing is saved, no multi-select, no "add all": rule 9).
The dialog lets the user choose the deck themes: on open only the themes the user chose before are
ticked, never the automatic ones.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
)

from mtgtool.classify.theme import ThemeResult
from mtgtool.domain.models import Card
from mtgtool.gui.analysis import DeckPage
from mtgtool.gui.image_fetch import HoverImages
from mtgtool.gui.labels import card_tip, role_label, section_label, thousands
from mtgtool.gui.widgets import Table, button, eur
from mtgtool.services import edhrec, images
from mtgtool.services.edhrec import EdhrecRow, EdhrecView, ThemeInfo
from mtgtool.services.sync import SyncRequest

if TYPE_CHECKING:
    from mtgtool.gui.main_window import MainWindow

IN_DECK = "✓"
ALL_SECTIONS = ""


def row_values(r: EdhrecRow) -> tuple[object, ...]:
    """The cells of a row, in the order of the columns."""
    return (
        r.name,
        section_label(r.list_tag),
        f"{r.inclusion:.0%}",
        f"{r.synergy:+.0%}",
        f"{thousands(r.num_decks)} / {thousands(r.potential_decks)}",
        eur(r.price_cents),
        " · ".join(role_label(x) for x in r.roles),
        IN_DECK if r.in_deck else "",
    )


class EdhrecPage(DeckPage):
    loaded = Signal(object)  # the EdhrecView, for the box in the grid

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window, "EDHREC")
        self.view: EdhrecView | None = None
        self.cards_seen: dict[str, Card] = {}
        self.images: dict[str, Path] = {}
        self.loaded_key: tuple[str, int] | None = None  # the deck and version ``view`` is of
        self.shown: list[EdhrecRow] = []
        self.empty = QLabel("Nessun dato EDHREC per questo comandante")
        self.empty.hide()
        self.box.addWidget(self.empty)
        self.download = button(
            "Scarica dati EDHREC",
            self.start_download,
            "Scarica da EDHREC le carte di questo comandante (è un aggiornamento dati).",
        )
        self.download.hide()
        self.box.addWidget(self.download)

        self.filters = QHBoxLayout()
        self.only_missing = QCheckBox("Solo quelle che non ho")
        self.only_missing.setToolTip("Nasconde le carte che sono già nel mazzo.")
        self.only_missing.toggled.connect(self.apply_filters)
        self.filters.addWidget(self.only_missing)
        self.section = QComboBox()
        self.section.setMinimumWidth(170)
        self.section.setToolTip("Mostra solo le carte di una sezione di EDHREC.")
        self.section.currentIndexChanged.connect(self.apply_filters)
        self.filters.addWidget(self.section)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Cerca per nome")
        self.search.setClearButtonEnabled(True)
        self.search.setToolTip("Filtra l'elenco per nome della carta.")
        self.search.textChanged.connect(self.apply_filters)
        self.filters.addWidget(self.search, 1)
        self.box.addLayout(self.filters)

        self.table = Table(
            "Carta", "Sezione", "Inclusione", "Sinergia", "Mazzi", "Prezzo", "Ruoli", "Nel mazzo"
        )
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setColumnWidth(0, 260)
        self.table.setColumnWidth(4, 130)
        self.table.setColumnWidth(6, 220)
        self.table.setColumnWidth(7, 90)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.doubleClicked.connect(lambda _: self.open_card())
        self.table.selectionModel().selectionChanged.connect(lambda *_: self.sync_add())
        window.fetcher.fetched.connect(self.image_ready)
        HoverImages(window.fetcher, self.table, self.table.card_name_at)
        self.box.addWidget(self.table, 1)
        self.note = QLabel("")
        self.note.setObjectName("muted")
        self.box.addWidget(self.note)
        self.add_button = button(
            "Aggiungi al mazzo",
            self.add_selected,
            "Mette la carta scelta tra le modifiche in sospeso del mazzo, senza salvare.",
        )
        self.add_button.setEnabled(False)
        row = QHBoxLayout()
        row.addWidget(self.add_button)
        row.addStretch(1)
        self.box.addLayout(row)

    # ------------------------------------------------------------------ data
    def load(self, name: str, version: int) -> None:
        self.loaded_key = (name, version)
        self.main_window.jobs.start(
            self.title,
            self.title,
            lambda s, p, c: edhrec.commander_cards(s, name, version),
            self.show_view,
        )

    def is_loaded(self, key: tuple[str, int]) -> bool:
        """The page already shows (or is loading) these cards: opening it needs no new read."""
        return self.loaded_key == key

    def show_view(self, view: EdhrecView) -> None:
        self.view = view
        self.loaded.emit(view)
        self.empty.setVisible(not view.has_data)
        self.download.setVisible(not view.has_data and bool(view.slug))
        for widget in (self.only_missing, self.section, self.search, self.table, self.add_button):
            widget.setVisible(view.has_data)
        self.note.setVisible(view.has_data)
        self.section.blockSignals(True)
        self.section.clear()
        self.section.addItem("Tutte le sezioni", ALL_SECTIONS)
        for tag in dict.fromkeys(r.list_tag for r in view.rows):
            self.section.addItem(section_label(tag), tag)
        self.section.blockSignals(False)
        self.apply_filters()
        names = [r.name for r in view.rows]
        self.main_window.jobs.start(
            "edhrec-tips",
            "Testo delle carte",
            lambda s, p, c: images.cards_with_images(s, names),
            self.set_tips,
            quiet=True,
        )

    def set_tips(self, data: tuple[dict[str, Card], dict[str, Path]]) -> None:
        self.cards_seen, self.images = data
        self.table.records.tips = {n: self.tip(n) for n in self.cards_seen}

    def tip(self, name: str) -> str:
        width = self.main_window.require_library().gui.tooltip_image_width
        return card_tip(self.cards_seen[name], self.images.get(name), width)

    def image_ready(self, name: str, path: Path) -> None:
        """A selected card's image arrived: only its tooltip changes."""
        self.images[name] = path
        if name in self.cards_seen:
            self.table.records.tips[name] = self.tip(name)

    def apply_filters(self) -> None:
        if self.view is None:
            return
        text = self.search.text().strip().casefold()
        tag = self.section.currentData()
        self.shown = [
            r
            for r in self.view.rows
            if not (self.only_missing.isChecked() and r.in_deck)
            and (not tag or r.list_tag == tag)
            and text in r.name.casefold()
        ]
        self.table.fill(row_values(r) for r in self.shown)
        self.fit_section_column()
        self.note.setText(f"{len(self.shown)} carte su {len(self.view.rows)}")
        self.sync_add()

    def fit_section_column(self) -> None:
        """ "Sezione" is as wide as the longest section name shown."""
        metrics = self.table.fontMetrics()
        longest = max(
            (metrics.horizontalAdvance(section_label(r.list_tag)) for r in self.shown), default=0
        )
        self.table.setColumnWidth(1, max(80, longest + 24))

    # ------------------------------------------------------------------ actions
    def selected_row(self) -> EdhrecRow | None:
        record = self.table.selected()
        if not record:
            return None
        return next((r for r in self.shown if r.name == record[0]), None)

    def sync_add(self) -> None:
        row = self.selected_row()
        if row is not None:
            self.main_window.fetcher.request(row.name)
        self.add_button.setEnabled(row is not None and not row.in_deck)

    def add_selected(self) -> None:
        """One card per click: it goes among the pending changes of the Mazzo area."""
        row = self.selected_row()
        if row is None or row.in_deck:
            return
        window = self.main_window
        deck = window.deck_area
        same = deck.base == (window.name, window.version)
        moves = [*(deck.moves if same else []), ("+", row.name)]
        window.bring_to_deck(window.version, list(dict.fromkeys(moves)))

    def open_card(self) -> None:
        if row := self.selected_row():
            self.detail(row.name)

    def start_download(self) -> None:
        if self.view is not None and self.view.slug:
            self.main_window.sync_data(SyncRequest(edhrec=self.view.slug))


class ThemesDialog(QDialog):
    """«Temi del mazzo»: the user picks the themes (in order); the automatic ones are only shown."""

    saved = Signal(list)  # the chosen themes, the first is the primary
    cleared = Signal()

    def __init__(
        self, window: MainWindow, name: str, infos: list[ThemeInfo], automatic: ThemeResult
    ) -> None:
        super().__init__(window)
        self.setWindowTitle(f"Temi del mazzo · {name}")
        self.resize(520, 560)
        self.infos = {i.name: i for i in infos}
        self.order = [
            i.name for i in sorted(infos, key=lambda i: i.chosen or 0) if i.chosen is not None
        ]
        box = QVBoxLayout(self)
        intro = QLabel(
            "Spunta i temi del mazzo: il primo è il principale. "
            "Se non scegli niente, il tema lo trova il programma."
        )
        intro.setWordWrap(True)
        box.addWidget(intro)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Cerca un tema")
        self.search.setClearButtonEnabled(True)
        self.search.setToolTip("Filtra l'elenco dei temi per nome.")
        self.search.textChanged.connect(self.filter)
        box.addWidget(self.search)
        self.list = QListWidget()
        self.list.setToolTip("I temi di EDHREC per questo comandante, dal più giocato.")
        for info in infos:
            item = QListWidgetItem(self.text(info))
            item.setData(Qt.ItemDataRole.UserRole, info.name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if info.chosen is not None else Qt.CheckState.Unchecked
            )
            if not info.downloaded:
                item.setToolTip("Le carte di questo tema non sono ancora state scaricate.")
            self.list.addItem(item)
        self.list.itemChanged.connect(self.toggled)
        box.addWidget(self.list, 1)
        auto = (
            " · ".join([automatic.primary or "—", *automatic.secondary])
            if automatic.primary
            else "—"
        )
        self.auto_line = QLabel(f"Automatico: {auto}")
        self.auto_line.setToolTip("Il tema che il programma trova da solo, senza la tua scelta.")
        box.addWidget(self.auto_line)
        self.chosen_line = QLabel()
        box.addWidget(self.chosen_line)
        buttons = QHBoxLayout()
        self.main_button = button(
            "Rendi principale",
            self.make_main,
            "Il tema selezionato (spuntato) diventa il principale.",
        )
        buttons.addWidget(self.main_button)
        buttons.addStretch(1)
        self.save_button = button(
            "Salva temi", self.save, "Salva i temi spuntati per questo mazzo (nessuna versione)."
        )
        self.save_button.setObjectName("primary")
        self.auto_button = button(
            "Torna all'automatico", self.clear, "Toglie la tua scelta: il tema torna automatico."
        )
        cancel = button("Annulla", self.reject, "Chiude senza cambiare niente.")
        for b in (self.save_button, self.auto_button, cancel):
            buttons.addWidget(b)
        box.addLayout(buttons)
        self.refresh()

    @staticmethod
    def text(info: ThemeInfo) -> str:
        more = "" if info.downloaded else " · da scaricare"
        return f"{info.name} — {thousands(info.decks)} mazzi{more}"

    def toggled(self, item: QListWidgetItem) -> None:
        theme = str(item.data(Qt.ItemDataRole.UserRole))
        if item.checkState() == Qt.CheckState.Checked:
            if theme not in self.order:
                self.order.append(theme)
        elif theme in self.order:
            self.order.remove(theme)
        self.refresh()

    def filter(self, text: str) -> None:
        needle = text.strip().casefold()
        for i in range(self.list.count()):
            item = self.list.item(i)
            if item is not None:
                item.setHidden(needle not in str(item.data(Qt.ItemDataRole.UserRole)).casefold())

    def make_main(self) -> None:
        item = self.list.currentItem()
        theme = str(item.data(Qt.ItemDataRole.UserRole)) if item else ""
        if theme in self.order:
            self.order.remove(theme)
            self.order.insert(0, theme)
            self.refresh()

    def refresh(self) -> None:
        if self.order:
            rest = ", ".join(self.order[1:])
            self.chosen_line.setText(
                f"Scelti: principale {self.order[0]}" + (f", poi {rest}" if rest else "")
            )
        else:
            self.chosen_line.setText("Scelti: nessuno (tema automatico)")
        self.main_button.setEnabled(bool(self.order))
        self.save_button.setEnabled(bool(self.order))

    def missing(self) -> list[str]:
        """The chosen themes whose cards are not downloaded yet."""
        return [t for t in self.order if not self.infos[t].downloaded]

    def save(self) -> None:
        self.saved.emit(list(self.order))
        self.accept()

    def clear(self) -> None:
        self.cleared.emit()
        self.accept()
