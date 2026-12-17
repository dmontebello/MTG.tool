"""Area "Suggerimenti" (tavola 3): what the user wants, the numbered suggestions, "Porta nel mazzo".

The tool suggests, the user chooses (AGENTS.md rule 9): the table opens with NOTHING ticked; the
box in the header ticks or unticks every visible suggestion only when the user clicks it; nothing is
saved here: "Porta nel mazzo →" only puts the chosen changes in the pending changes of the Mazzo
area, where the user saves them explicitly.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QModelIndex, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QResizeEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from mtgtool.domain.models import Card
from mtgtool.gui.image_fetch import HoverImages
from mtgtool.gui.labels import card_tip, it_error, reason_text
from mtgtool.gui.status_panel import PILLARS, PanelDelta, make_label, panel_delta
from mtgtool.gui.theme import delta_text, tones
from mtgtool.gui.widgets import eur, euro
from mtgtool.optimize.suggestions import Suggestion
from mtgtool.services import compute, decks, goals, images, optimize
from mtgtool.services.progress import CancelToken, ProgressFn
from mtgtool.services.session import Session

if TYPE_CHECKING:
    from mtgtool.gui.main_window import MainWindow

SUGGESTION_COLUMNS = (
    "",
    "#",
    "Tipo",
    "Esce",
    "Entra",
    "Perché",
    "Δ prezzo",
    "Δ power",
    "Δ pilastro",
)
REASON_COLUMN = 5
NAME_COLUMNS = (3, 4)
NAME_MAX_WIDTH = 130
REASON_MIN_WIDTH = 220  # "Perché" never shrinks below this: the name columns give way first
KIND_LABELS = {"swap": "Scambio", "out": "Uscita", "in": "Entrata", "basic": "Base"}
PILLAR_LETTERS = {"Consistency": "C", "Efficiency": "E", "Interaction": "I", "Win": "W"}
PICK_DELAY_MS = 300  # recalculation of the chosen suggestions after the last choice (doc 11 §5.9)
BUDGET_MODES = (
    ("total", "Costo totale del mazzo", "«voglio una versione da 150 €»"),
    ("spend", "Spesa per le carte nuove", "«ho 50 €, cosa compro?»"),
    ("net", "Spesa netta", "ciò che togli paga ciò che metti"),
)


class SortItem(QTableWidgetItem):
    """A cell that sorts by a number while showing formatted text."""

    def __init__(self, text: str, key: float) -> None:
        super().__init__(text)
        self.key = key

    def __lt__(self, other: QTableWidgetItem) -> bool:
        return self.key < other.key if isinstance(other, SortItem) else super().__lt__(other)


def wrapped(text: str) -> QLabel:
    label = make_label(text, "muted")
    label.setWordWrap(True)
    return label


def amount(cents: int) -> str:
    return delta_text(cents / 100, 2, " €") if cents else "±0 €"


def basics_text(n: int) -> str:
    return "1 terra base" if n == 1 else f"{n} terre base"


def count_text(suggestions: Sequence[Suggestion], limit: int) -> str:
    """The count line: the changes of doc 06 (4) leave out the basic lands, the totals do not."""
    real = [s for s in suggestions if s.kind != "basic"]
    basics = [s for s in suggestions if s.kind == "basic"]
    taken = sum(s.out_qty for s in real)  # cards of V0 taken out: the changes of doc 06 (4)
    basics_out = sum(s.out_qty for s in basics)
    basics_in = sum(s.in_qty for s in basics)
    added = sum(s.in_qty for s in real) + basics_in
    allowed = f" su {limit} consentiti" if limit else ""
    out = f"{taken + basics_out} tolte" + (f" ({basics_text(basics_out)})" if basics_out else "")
    into = f"{added} aggiunte" + (f" ({basics_text(basics_in)})" if basics_in else "")
    return (
        f"{len(suggestions)} suggerimenti · {taken} cambi{allowed}, terre base escluse "
        f"· {out}, {into}"
    )


COMBOS_SHOWN = 2


def short_list(names: Sequence[str]) -> str:
    """At most two names, then "e altre N"; "nessuna" when empty (the tooltip has them all)."""
    if not names:
        return "nessuna"
    more = f" e altre {len(names) - COMBOS_SHOWN}" if len(names) > COMBOS_SHOWN else ""
    return ", ".join(names[:COMBOS_SHOWN]) + more


def unique(names: Sequence[str]) -> list[str]:
    """``names`` without repeats, in their order (a combo can appear once per line)."""
    return list(dict.fromkeys(names))


class SuggestionTable(QTableWidget):
    """Suggestions with a choice box each. NOTHING is checked when it is filled; the box in the
    header ticks or unticks all the visible ones, only when the user clicks it (AGENTS.md
    rule 9)."""

    picked = Signal()
    card_selected = Signal(str)  # the current cell holds this card (S09: fetch its image)

    def __init__(self) -> None:
        super().__init__(0, len(SUGGESTION_COLUMNS))
        self.found: dict[str, Card] = {}
        self.images: dict[str, Path] = {}
        self.tip_width = 244
        self.currentCellChanged.connect(self.cell_changed)
        self.setHorizontalHeaderLabels(list(SUGGESTION_COLUMNS))
        self.verticalHeader().hide()
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        # sorted by "#" at first: the arrow is not drawn under the "select all" box of column 0
        self.horizontalHeader().setSortIndicator(1, Qt.SortOrder.AscendingOrder)
        self.setSortingEnabled(True)
        # "Perché" takes the room that is left; the other columns fit their content, so the table
        # never needs a horizontal scroll bar (the full text is in the tooltip).
        header = self.horizontalHeader()
        header.setStretchLastSection(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for column in range(len(SUGGESTION_COLUMNS)):
            if column == REASON_COLUMN:
                mode = QHeaderView.ResizeMode.Stretch
            elif column in NAME_COLUMNS:  # fits its content up to a cap, so "Perché" keeps room
                mode = QHeaderView.ResizeMode.Interactive
            else:
                mode = QHeaderView.ResizeMode.ResizeToContents
            header.setSectionResizeMode(column, mode)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.itemChanged.connect(self.changed)
        self.all_box = QCheckBox(header)  # "seleziona / deseleziona tutto", over the first column
        self.all_box.setToolTip(
            "Seleziona o deseleziona tutti i suggerimenti visibili (all'apertura nessuno è scelto)."
        )
        self.all_box.clicked.connect(self.toggle_all)
        header.sectionResized.connect(lambda *_: self.place_all_box())
        header.geometriesChanged.connect(self.place_all_box)

    def changed(self, item: QTableWidgetItem) -> None:
        if item.column() == 0:
            self.sync_all_box()
            self.picked.emit()

    def visible_boxes(self) -> list[QTableWidgetItem]:
        return [
            box
            for r in range(self.rowCount())
            if not self.isRowHidden(r) and (box := self.item(r, 0)) is not None
        ]

    def sync_all_box(self) -> None:
        """The header box shows whether none, some or all the visible suggestions are ticked."""
        boxes = self.visible_boxes()
        ticked = sum(b.checkState() == Qt.CheckState.Checked for b in boxes)
        if boxes and ticked == len(boxes):
            state = Qt.CheckState.Checked
        elif ticked:
            state = Qt.CheckState.PartiallyChecked
        else:
            state = Qt.CheckState.Unchecked
        self.all_box.setCheckState(state)

    def toggle_all(self) -> None:
        """Tick every visible suggestion, or untick them all if they are all ticked already."""
        boxes = self.visible_boxes()
        tick = not boxes or any(b.checkState() != Qt.CheckState.Checked for b in boxes)
        self.blockSignals(True)
        for box in boxes:
            box.setCheckState(Qt.CheckState.Checked if tick else Qt.CheckState.Unchecked)
        self.blockSignals(False)
        self.sync_all_box()
        self.viewport().update()
        self.picked.emit()

    def place_all_box(self) -> None:
        header = self.horizontalHeader()
        size = self.all_box.sizeHint()
        free = max(0, header.sectionSize(0) - size.width())
        left = header.sectionViewportPosition(0) + free // 2
        self.all_box.setGeometry(left, (header.height() - size.height()) // 2, *size.toTuple())

    def cell_changed(self, row: int, column: int, *_: int) -> None:
        item = self.item(row, column) if column in NAME_COLUMNS else None
        name = item.data(Qt.ItemDataRole.UserRole) if item else None
        if name:
            self.card_selected.emit(str(name))

    def set_card_tips(self, data: tuple[dict[str, Card], dict[str, Path]]) -> None:
        """Card text (cost, type, Oracle text) and cached image in the tooltips of Esce/Entra."""
        self.found, self.images = data
        self.refresh_tips()

    def card_name_at(self, index: QModelIndex) -> str | None:
        """The card of a name cell (the one that enters or leaves), for the image hover."""
        if not index.isValid() or index.column() not in NAME_COLUMNS:
            return None
        item = self.item(index.row(), index.column())
        name = item.data(Qt.ItemDataRole.UserRole) if item else None
        return str(name) if name else None

    def image_ready(self, name: str, path: Path) -> None:
        """A selected card's image arrived: only its tooltips change."""
        self.images[name] = path
        self.refresh_tips(name)

    def refresh_tips(self, only: str | None = None) -> None:
        for r in range(self.rowCount()):
            for c in NAME_COLUMNS:
                item = self.item(r, c)
                name = item.data(Qt.ItemDataRole.UserRole) if item else None
                card = self.found.get(name) if name else None
                if item is not None and card is not None and only in (None, name):
                    item.setToolTip(card_tip(card, self.images.get(str(name)), self.tip_width))

    def text(self, row: int, column: int) -> str:
        item = self.item(row, column)
        return item.text() if item else ""

    def fill(self, suggestions: Sequence[Suggestion]) -> None:
        t = tones()
        self.blockSignals(True)
        self.setSortingEnabled(False)
        self.setRowCount(len(suggestions))
        for r, s in enumerate(suggestions):
            box = SortItem("", 0)
            box.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            box.setCheckState(Qt.CheckState.Unchecked)
            leaving = QTableWidgetItem(
                (f"{s.out_qty} × " if s.out_qty > 1 else "") + s.out_name if s.out_name else "—"
            )
            leaving.setToolTip(leaving.text())
            leaving.setData(Qt.ItemDataRole.UserRole, s.out_name)
            leaving.setForeground(QColor(t.worse))
            entering = QTableWidgetItem(
                (f"{s.in_qty} × " if s.in_qty > 1 else "") + s.in_name if s.in_name else "—"
            )
            entering.setToolTip(entering.text())
            entering.setData(Qt.ItemDataRole.UserRole, s.in_name)
            entering.setForeground(QColor(t.better))
            reason = QTableWidgetItem(
                reason_text(s.reason) + (" (con base)" if s.with_base else "")
            )
            reason.setForeground(QColor(t.muted))
            reason.setToolTip(reason.text())
            best = max(PILLARS, key=lambda p: abs(s.delta_pillars[p]))
            pillar = SortItem(
                f"{PILLAR_LETTERS[best]} {delta_text(s.delta_pillars[best])}", s.delta_pillars[best]
            )
            pillar.setToolTip(
                "\n".join(f"{p}: {delta_text(s.delta_pillars[p])}" for p in PILLARS)
                + f"\nTerre: {delta_text(s.delta_lands, 0)}"
            )
            power = SortItem(delta_text(s.delta_power), s.delta_power)
            power.setToolTip(f"Prima di minimi e tetti: {delta_text(s.delta_base, 2)}")
            cells: list[QTableWidgetItem] = [
                box,
                SortItem(str(s.number), s.number),
                QTableWidgetItem(KIND_LABELS[s.kind]),
                leaving,
                entering,
                reason,
                SortItem(amount(s.delta_cents), s.delta_cents),
                power,
                pillar,
            ]
            for c, item in enumerate(cells):
                if c >= 6:
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                self.setItem(r, c, item)
        self.setSortingEnabled(True)
        self.fit_names()
        self.blockSignals(False)
        self.all_box.setCheckState(Qt.CheckState.Unchecked)  # never ticked when it opens
        self.place_all_box()
        self.picked.emit()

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

    def numbers(self) -> list[int]:
        """The numbers of the suggestions the user ticked."""
        return sorted(
            int(self.text(r, 1))
            for r in range(self.rowCount())
            if (box := self.item(r, 0)) and box.checkState() == Qt.CheckState.Checked
        )

    def show_kind(self, kind: str | None) -> None:
        labels = {v: k for k, v in KIND_LABELS.items()}
        for r in range(self.rowCount()):
            self.setRowHidden(r, kind is not None and labels[self.text(r, 2)] != kind)
        self.sync_all_box()


@dataclass(frozen=True, slots=True)
class Shown:
    """The suggestion set on screen (a fresh run or a saved one)."""

    proposal_id: int
    base_version: int
    budget_cents: int
    suggestions: tuple[Suggestion, ...]
    spent_cents: int
    power: float
    pillars: dict[str, float]
    relaxed: tuple[str, ...] = ()
    combos_kept: tuple[str, ...] = ()
    combos_lost: tuple[str, ...] = ()


class SuggestionsArea(QWidget):
    def __init__(self, window: MainWindow) -> None:
        super().__init__()
        self.main_window = window
        self.shown: Shown | None = None
        self.sets: list[optimize.SuggestionSet] = []
        self.context: tuple[str, int, str] | None = None
        self.limit = 0
        self.last_delta: PanelDelta | None = None
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ---- left column: what the user wants
        left = QFrame()
        left.setObjectName("statuspanel")
        left.setFixedWidth(300)
        col = QVBoxLayout(left)
        col.setContentsMargins(16, 16, 16, 16)
        col.setSpacing(8)
        title = QLabel("Cosa vuoi ottenere?")
        title.setStyleSheet("font-size: 15px; font-weight: 600")
        col.addWidget(title)
        kinds = QGroupBox("Tipo di budget")
        kinds_box = QVBoxLayout(kinds)
        self.modes = QButtonGroup(self)
        self.mode_buttons: dict[str, QRadioButton] = {}
        for key, label, hint in BUDGET_MODES:
            radio = QRadioButton(label)
            radio.setToolTip(f"{label}: {hint}")
            self.modes.addButton(radio)
            self.mode_buttons[key] = radio
            kinds_box.addWidget(radio)
            note = make_label(hint, "muted")
            note.setContentsMargins(22, 0, 0, 0)
            kinds_box.addWidget(note)
        self.mode_buttons["total"].setChecked(True)
        col.addWidget(kinds)
        self.budget = QDoubleSpinBox()
        self.budget.setRange(0, 100000)
        self.budget.setSuffix(" €")
        self.budget.setToolTip("La cifra del budget, in euro, secondo il tipo scelto sopra.")
        col.addWidget(make_label("Cifra (€)", "muted"))
        col.addWidget(self.budget)
        self.changes = QSpinBox()
        self.changes.setRange(0, 100)
        self.changes.setSpecialValueText("Predefinito")
        self.changes.setToolTip(
            "Quante carte al massimo possono cambiare (le terre base non contano)."
        )
        col.addWidget(make_label("Massimo carte da cambiare", "muted"))
        col.addWidget(self.changes)
        col.addWidget(wrapped("È un limite: cambia solo ciò che migliora il mazzo."))
        self.replace = QLineEdit()
        self.replace.setPlaceholderText("es. Esper Sentinel; Sol Ring")
        self.replace.setToolTip(
            "Carte del mazzo che vuoi sostituire: scrivi i nomi separati da punto e virgola."
        )
        col.addWidget(make_label("Carte da sostituire (facoltativo)", "muted"))
        col.addWidget(self.replace)
        self.goals = QCheckBox("Rispetta gli obiettivi del mazzo")
        self.goals.setToolTip(
            "I suggerimenti tengono conto degli obiettivi salvati per questo mazzo."
        )
        self.goals_key: tuple[object, ...] | None = None
        self.set_goals(goals.DeckGoals())
        self.theme = QCheckBox("Mantieni il tema")
        self.theme.setChecked(True)
        self.theme.setToolTip("Non propone carte che tolgono il tema del mazzo.")
        self.breaks = QCheckBox("Consenti di rompere combo")
        self.breaks.setToolTip("Permette ai suggerimenti di togliere carte che formano una combo.")
        col.addWidget(self.goals)
        col.addWidget(self.theme)
        col.addWidget(self.breaks)
        bracket = QHBoxLayout()
        bracket.addWidget(QLabel("Bracket massimo"))
        self.bracket = QComboBox()
        self.bracket.setToolTip(
            "Bracket massimo che il mazzo può raggiungere (Libero = nessun limite)."
        )
        self.bracket.addItem("Libero", 0)
        for n in range(1, 6):
            self.bracket.addItem(str(n), n)
        bracket.addWidget(self.bracket)
        bracket.addStretch(1)
        col.addLayout(bracket)
        self.start_button = QPushButton("Cerca suggerimenti")
        self.start_button.setObjectName("primary")
        self.start_button.setToolTip(
            "Cerca i cambi migliori con questi vincoli (non modifica il mazzo)."
        )
        self.start_button.clicked.connect(self.start)
        col.addWidget(self.start_button)
        col.addWidget(wrapped("Nessuna modifica al mazzo finché non scegli tu."))
        col.addStretch(1)
        outer.addWidget(left)

        # ---- centre: the table and the user's choice
        centre = QVBoxLayout()
        centre.setSpacing(0)
        head = QVBoxLayout()
        head.setContentsMargins(20, 16, 20, 10)
        self.title = make_label("Suggerimenti", "h1")
        head.addWidget(self.title)
        self.counts = make_label("", "")
        self.counts.setWordWrap(True)
        head.addWidget(self.counts)
        self.all_applied = make_label("", "")
        self.all_applied.setWordWrap(True)
        head.addWidget(self.all_applied)
        self.relaxed = make_label("", "muted")
        self.relaxed.setWordWrap(True)
        head.addWidget(self.relaxed)
        centre.addLayout(head)
        filters = QHBoxLayout()
        filters.setContentsMargins(20, 0, 20, 6)
        filters.addWidget(make_label("Mostra", "muted"))
        self.kind = QComboBox()
        self.kind.setToolTip("Mostra solo i suggerimenti di questo tipo.")
        self.kind.addItem("Tutti i tipi", None)
        for key, label in KIND_LABELS.items():
            self.kind.addItem(label, key)
        self.kind.currentIndexChanged.connect(self.refilter)
        filters.addWidget(self.kind)
        filters.addStretch(1)
        filters.addWidget(make_label("Insiemi salvati", "muted"))
        self.saved = QComboBox()
        self.saved.setToolTip("Riapre un insieme di suggerimenti già calcolato per questo mazzo.")
        self.saved.setMinimumWidth(220)
        self.saved.activated.connect(self.open_saved)
        filters.addWidget(self.saved)
        drop = QPushButton("Elimina insieme")
        drop.setObjectName("ghost")
        drop.setToolTip("Elimina l'insieme di suggerimenti aperto.")
        drop.clicked.connect(self.drop)
        filters.addWidget(drop)
        centre.addLayout(filters)
        table_row = QHBoxLayout()
        table_row.setContentsMargins(20, 0, 20, 0)
        self.table = SuggestionTable()
        self.table.card_selected.connect(window.fetcher.request)
        window.fetcher.fetched.connect(self.table.image_ready)
        HoverImages(window.fetcher, self.table, self.table.card_name_at)
        self.table.picked.connect(self.schedule_pick)
        table_row.addWidget(self.table)
        centre.addLayout(table_row, 1)
        note = make_label(
            "Nessuna casella è spuntata all'apertura: scegli tu. «(con base)»: il suggerimento "
            "singolo cambia il numero di carte, si pareggia con una terra base.",
            "muted",
        )
        note.setWordWrap(True)
        note.setContentsMargins(20, 6, 20, 8)
        centre.addWidget(note)
        bar = QFrame()
        bar.setObjectName("pendingbar")
        bottom = QHBoxLayout(bar)
        bottom.setContentsMargins(20, 12, 20, 12)
        self.chosen = QLabel("Scelti da te: 0")
        self.chosen.setStyleSheet("font-weight: 600")
        bottom.addWidget(self.chosen)
        self.chosen_detail = make_label("", "")
        self.chosen_detail.setWordWrap(True)
        bottom.addWidget(self.chosen_detail, 1)
        self.bring_button = QPushButton("Porta nel mazzo →")
        self.bring_button.setObjectName("primary")
        self.bring_button.setToolTip(
            "Porta nel mazzo, come modifiche in sospeso, i cambi spuntati."
        )
        self.bring_button.clicked.connect(self.bring)
        bottom.addWidget(self.bring_button)
        centre.addWidget(bar)
        outer.addLayout(centre, 1)

        self.pick_timer = QTimer(self, singleShot=True)
        self.pick_timer.setInterval(PICK_DELAY_MS)
        self.pick_timer.timeout.connect(self.pick_preview)
        self.bring_button.setEnabled(False)

    # ------------------------------------------------------------------ opening
    def mode(self) -> str:
        return next(k for k, b in self.mode_buttons.items() if b.isChecked())

    def load(self, name: str, version: int) -> None:
        prefs = self.main_window.require_library().settings
        key = (name, version, prefs.active_purchase_profile)
        lib = self.main_window.require_library()
        self.limit = lib.max_changes
        if self.context is None:
            self.budget.setValue(lib.gui.default_budget_eur)
        if self.context != key:
            self.context = key
            self.clear()
            self.main_window.jobs.start(
                "suggestion-sets",
                "Insiemi di suggerimenti",
                lambda s, p, c: optimize.suggestion_sets(s, name),
                self.list_sets,
            )
        self.show_delta()

    def set_goals(self, saved: goals.DeckGoals) -> None:
        """ "Rispetta gli obiettivi del mazzo": on by default only if the deck has goals; once the
        user changes it, it stays as they left it until the deck's goals change (docs/06 §8.4)."""
        self.goals.setEnabled(not saved.empty)
        self.goals.setToolTip(
            ""
            if not saved.empty
            else "Il mazzo non ha obiettivi: impostali da «Obiettivi» nello Stato del mazzo."
        )
        key = (saved.playstyles, saved.goals)
        if key != self.goals_key:
            self.goals_key = key
            self.goals.setChecked(not saved.empty)
        elif saved.empty:
            self.goals.setChecked(False)

    def refilter(self) -> None:
        self.table.show_kind(self.kind.currentData())

    def clear(self) -> None:
        self.shown = None
        self.table.fill([])
        self.counts.clear()
        self.all_applied.clear()
        self.relaxed.clear()

    # ------------------------------------------------------------------ searching
    def start(self) -> None:
        name, version = self.main_window.name, self.main_window.version
        budget = self.budget.value()
        options = {
            "from_version": version,
            "max_changes": self.changes.value() or None,
            "max_bracket": self.bracket.currentData() or None,
            "keep_theme": self.theme.isChecked(),
            "allow_break_combo": self.breaks.isChecked(),
            "budget_mode": self.mode(),
            "replace": tuple(n.strip() for n in self.replace.text().split(";") if n.strip()),
            "respect_goals": self.goals.isEnabled() and self.goals.isChecked(),
        }
        self.limit = self.changes.value() or self.main_window.require_library().max_changes
        self.start_button.setEnabled(False)
        self.clear()
        job = self.main_window.jobs.start(
            "optimize",
            "Costruzione pool",
            lambda s, p, c: compute.run(s, "optimize", (name, budget, options), p, c),
            self.proposal,
        )
        job.signals.finished.connect(self.finished)

    def finished(self) -> None:
        self.start_button.setEnabled(True)

    def proposal(self, r: optimize.OptimizeResult) -> None:
        self.show_set(
            Shown(
                r.proposal_id,
                r.base_version,
                r.budget_cents,
                r.suggestions,
                r.spent_cents,
                float(r.new_stats["power"]),  # type: ignore[arg-type]
                dict(r.new_stats["pillars"]),  # type: ignore[call-overload]
                tuple(r.relaxed),
                tuple(r.combos_kept),
                tuple(r.combos_lost),
            )
        )
        name = self.main_window.name
        self.main_window.jobs.start(
            "suggestion-sets",
            "Insiemi di suggerimenti",
            lambda s, p, c: optimize.suggestion_sets(s, name),
            self.list_sets,
        )

    def show_set(self, shown: Shown) -> None:
        self.shown = shown
        self.table.tip_width = self.main_window.require_library().gui.tooltip_image_width
        self.table.fill(shown.suggestions)
        names = [n for s in shown.suggestions for n in (s.out_name, s.in_name) if n]
        self.main_window.jobs.start(
            "card-tips",
            "Testo delle carte",
            lambda s, p, c: images.cards_with_images(s, names),
            self.table.set_card_tips,
            quiet=True,
        )
        self.title.setText(f"Suggerimenti per {self.main_window.name} · da v{shown.base_version}")
        self.counts.setText(count_text(shown.suggestions, self.limit))
        pillars = ", ".join(f"{PILLAR_LETTERS[p]} {v:.0f}" for p, v in shown.pillars.items())
        self.all_applied.setText(
            f"Se li applicassi tutti (solo informativo): spesa {euro(shown.spent_cents)} su "
            f"{euro(shown.budget_cents)}, power {shown.power:.1f}, pilastri {pillars}"
        )
        extra = f"vincoli allentati: {', '.join(shown.relaxed) or 'nessuno'}"
        if shown.combos_kept or shown.combos_lost:
            kept, lost = unique(shown.combos_kept), unique(shown.combos_lost)
            extra += f" · combo mantenute: {short_list(kept)} · perse: {short_list(lost)}"
            self.relaxed.setToolTip(
                f"Combo mantenute: {', '.join(kept) or 'nessuna'}\n"
                f"Combo perse: {', '.join(lost) or 'nessuna'}"
            )
        else:
            self.relaxed.setToolTip("")
        self.relaxed.setText(extra)

    def list_sets(self, sets: list[optimize.SuggestionSet]) -> None:
        self.sets = sets
        self.saved.clear()
        for s in sets:
            self.saved.addItem(
                f"#{s.proposal_id} · {s.created_at[:16].replace('T', ' ')} · "
                f"{eur(s.budget_cents)} · {len(s.suggestions)} suggerimenti",
                s.proposal_id,
            )
        self.saved.setCurrentIndex(-1)

    def open_saved(self, index: int) -> None:
        if 0 <= index < len(self.sets):
            s = self.sets[index]
            allp = s.report.get("all_applied", {})
            self.show_set(
                Shown(
                    s.proposal_id,
                    s.base_version,
                    s.budget_cents,
                    s.suggestions,
                    int(allp.get("spent_cents", 0)),
                    float(allp.get("power", 0.0)),
                    dict(allp.get("pillars", {})),
                    tuple(s.report.get("relaxed", ())),
                    tuple(s.report.get("combos_kept", ())),
                    tuple(s.report.get("combos_lost", ())),
                )
            )

    def drop(self) -> None:
        name, index = self.main_window.name, self.saved.currentIndex()
        if 0 <= index < len(self.sets):
            proposal_id = self.sets[index].proposal_id
            if self.shown and self.shown.proposal_id == proposal_id:
                self.clear()

            def remove(s: Session, p: ProgressFn, c: CancelToken) -> list[optimize.SuggestionSet]:
                optimize.drop_suggestion_set(s, name, proposal_id)
                return optimize.suggestion_sets(s, name)

            self.main_window.jobs.start(
                "suggestion-drop", "Elimina insieme", remove, self.list_sets
            )

    # ------------------------------------------------------------------ the user's choice
    def schedule_pick(self) -> None:
        picks = self.table.numbers()
        self.bring_button.setEnabled(bool(picks))
        self.main_window.jobs.cancel("suggestion-pick")
        self.chosen.setText(f"Scelti da te: {len(picks)}")
        if not picks:
            self.chosen_detail.clear()
            self.pick_timer.stop()
            self.last_delta = None
            self.show_delta()
            return
        self.chosen_detail.setText("calcolo…")
        self.pick_timer.start()

    def pick_preview(self) -> None:
        picks, shown = self.table.numbers(), self.shown
        if not picks or shown is None:
            return
        name = self.main_window.name
        by_number = {s.number: s for s in shown.suggestions}
        spend = sum(max(by_number[n].delta_cents, 0) for n in picks if n in by_number)
        save = sum(max(-by_number[n].delta_cents, 0) for n in picks if n in by_number)
        self.main_window.jobs.start(
            "suggestion-pick",
            "Calcolo dei selezionati",
            lambda s, p, c: optimize.edit_from_suggestions(
                s, name, shown.proposal_id, picks, preview=True, allow_invalid=True, simulate=False
            ),
            lambda plan: self.show_pick(picks, spend, save, plan),
        )

    def show_pick(self, picks: list[int], spend: int, save: int, plan: decks.EditPlan) -> None:
        if picks != self.table.numbers():
            return
        size = self.main_window.require_library().deck_size
        total = sum(c.qty for c in plan.new_cards if c.board != "maybe")
        text = f"spesa {euro(spend)} · risparmio {euro(save)} · {total or '?'} / {size} carte"
        wrong = [e for e in plan.errors if e.startswith("deck has ")]
        if wrong:
            text += (
                f" — ATTENZIONE: {it_error(wrong[0])}. Nel Mazzo aggiungi o togli carte "
                "fino ad averne esattamente 100 prima di salvare."
            )
        text += "".join(
            f"\n{it_error(m)}" for m in (*plan.problems, *plan.errors) if m not in wrong
        )
        self.chosen_detail.setText(text)
        self.last_delta = (
            panel_delta(plan.comparison.old_stats, plan.comparison.new_stats)
            if plan.comparison
            else None
        )
        self.show_delta()

    def show_delta(self) -> None:
        """The effect of the chosen suggestions next to the numbers of the status panel."""
        if self.main_window.is_area(self):
            self.main_window.status.show_delta(self.last_delta if self.table.numbers() else None)

    def bring(self) -> None:
        picks, shown = self.table.numbers(), self.shown
        if not picks or shown is None:
            return
        by_number = {s.number: s for s in shown.suggestions}
        moves: list[tuple[str, str]] = []
        for n in picks:
            adds, removes = by_number[n].edit()
            moves += [("−", name) for name in removes] + [("+", name) for name in adds]
        self.main_window.bring_to_deck(shown.base_version, moves)
