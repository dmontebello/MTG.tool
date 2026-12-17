"""Area "Mazzo" (tavola 1): the card list, the search field and the pending changes bar.

The tool suggests and evaluates, it does not build (AGENTS.md rule 9): nothing is saved until the
user presses "Salva versione…" with a list of exactly 100 cards and writes the note.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from mtgtool.domain.models import Card, DeckEntry
from mtgtool.gui.analysis import open_detail
from mtgtool.gui.deck_list import NAME, VALUE, CardRow, DeckTree, GroupRows
from mtgtool.gui.image_fetch import HoverImages
from mtgtool.gui.labels import ROLE_LABELS, card_tip, it_error, role_label
from mtgtool.gui.status_panel import make_label, panel_delta
from mtgtool.gui.versions import DeltaTable
from mtgtool.gui.widgets import Table, eur
from mtgtool.services import compute, decklist, decks, editor, images, settings, stats

if TYPE_CHECKING:
    from mtgtool.gui.main_window import MainWindow

GROUP_CHOICES = (
    ("Per tipo", "type"),
    ("Per ruolo", "role"),
    ("Per costo di mana", "cost"),
    ("Nessun gruppo", "none"),
)


SAVE_TIP = "Salva le modifiche come nuova versione del mazzo (ti chiede una nota)."


def tool_button(text: str, name: str, action: Any, tip: str = "") -> QPushButton:
    b = QPushButton(text)
    if tip:
        b.setToolTip(tip)
    b.setObjectName(name)
    b.clicked.connect(lambda: action())
    return b


class DeltaDialog(QDialog):
    """Every metric before/after for the pending changes (and the simulated ones)."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle("Differenze delle modifiche in sospeso")
        self.resize(560, 520)
        box = QVBoxLayout(self)
        self.table = DeltaTable()
        box.addWidget(self.table)


class DeckArea(QWidget):
    samples = Signal(int, object)

    def __init__(self, window: MainWindow) -> None:
        super().__init__()
        self.main_window = window
        self.base: tuple[str, int] | None = None
        self.moves: list[tuple[str, str]] = []
        self.images: dict[str, Path] = {}  # card name -> cached image (tooltips)
        self.cards_seen: dict[str, Card] = {}
        self.result_cards: dict[str, Card] = {}
        self.plan: decks.EditPlan | None = None
        self.report: stats.DeckReport | None = None
        self.marginal: dict[str, float] | None = None
        self.prices: dict[str, int | None] = {}  # price of the cards added from the search
        self.count = 0
        self.generation = 0
        self.sorted_once = False
        self.group_ready = False
        self.extra: dict[str, DeckEntry] = {}  # classified cards added from the search
        self.ideas = False
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)

        head = QHBoxLayout()
        head.setContentsMargins(20, 16, 20, 12)
        head.setSpacing(6)
        self.title = make_label("", "h1")
        head.addWidget(self.title)
        self.count_chip = make_label("", "chipok")
        self.bracket_chip = make_label("", "chip")
        self.theme_chip = QPushButton()
        self.theme_chip.setObjectName("chipbtn")
        self.theme_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_chip.setToolTip(
            "I temi del mazzo: clicca per sceglierli tu (altrimenti li trova il programma)."
        )
        self.theme_chip.clicked.connect(lambda: self.main_window.edit_themes())
        for chip in (self.count_chip, self.bracket_chip, self.theme_chip):
            head.addWidget(chip)
        head.addStretch(1)
        self.group = QComboBox()
        for label, key in GROUP_CHOICES:
            self.group.addItem(label, key)
        self.group.setToolTip("Raggruppa per")
        self.group.currentIndexChanged.connect(self.group_changed)
        head.addWidget(self.group)
        box.addLayout(head)

        search = QHBoxLayout()
        search.setContentsMargins(20, 8, 20, 8)
        self.query = QLineEdit()
        self.query.setPlaceholderText("+ Aggiungi carta: nome, tipo o testo (solo carte legali)")
        self.query.setClearButtonEnabled(True)
        self.query.setToolTip(
            "Cerca una carta legale da aggiungere al mazzo per nome, tipo o testo."
        )
        search.addWidget(self.query, 1)
        search.addWidget(
            tool_button(
                "Idee da EDHREC",
                "ghost",
                self.show_ideas,
                "Mostra le carte che EDHREC consiglia per il comandante.",
            )
        )
        box.addLayout(search)

        self.finder = QFrame()
        self.finder.setObjectName("card")
        found = QVBoxLayout(self.finder)
        filters = QHBoxLayout()
        self.role = QComboBox()
        self.role.addItem("Tutti i ruoli", "")
        for code in editor.role_names():
            self.role.addItem(role_label(code), code)
        self.role.setToolTip("Mostra solo le carte con questo ruolo.")
        self.cap = QDoubleSpinBox()
        self.cap.setToolTip("Prezzo massimo delle carte cercate (0 = nessun limite).")
        self.cap.setRange(0, 100000)
        self.cap.setSpecialValueText("Prezzo libero")
        self.cap.setSuffix(" €")
        self.legal = QCheckBox("Solo legali")
        self.legal.setChecked(True)
        self.legal.setToolTip("Mostra solo le carte legali nel formato Commander.")
        for widget in (self.role, self.cap, self.legal):
            filters.addWidget(widget)
        filters.addStretch(1)
        filters.addWidget(
            tool_button(
                "Aggiungi selezionata",
                "ghost",
                self.add_selected,
                "Aggiunge la carta selezionata alle modifiche in sospeso.",
            )
        )
        found.addLayout(filters)
        self.results = Table("Carta", "Prezzo", "Inclusion", "Synergy")
        self.results.setColumnWidth(0, 260)
        self.results.setFixedHeight(150)
        found.addWidget(self.results)
        wrap = QHBoxLayout()
        wrap.setContentsMargins(20, 0, 20, 8)
        wrap.addWidget(self.finder)
        box.addLayout(wrap)
        self.finder.hide()

        self.cards = DeckTree()
        self.cards.remove_requested.connect(self.remove)
        self.cards.open_requested.connect(lambda name: open_detail(self.main_window, name))
        self.cards.card_selected.connect(self.main_window.fetcher.request)
        self.main_window.fetcher.fetched.connect(self.image_ready)
        HoverImages(
            self.main_window.fetcher,
            self.cards,
            lambda i: c.name if i.column() == NAME and (c := self.cards.cards.card_at(i)) else None,
        )
        HoverImages(self.main_window.fetcher, self.results, self.results.card_name_at)
        cards_wrap = QHBoxLayout()
        cards_wrap.setContentsMargins(20, 0, 20, 12)
        cards_wrap.addWidget(self.cards)
        box.addLayout(cards_wrap, 1)

        bar = QFrame()
        bar.setObjectName("pendingbar")
        bottom = QVBoxLayout(bar)
        bottom.setContentsMargins(20, 10, 20, 10)
        self.notice = make_label("", "muted")
        self.notice.setWordWrap(True)
        bottom.addWidget(self.notice)
        line = QHBoxLayout()
        title = QLabel("Modifiche in sospeso")
        title.setStyleSheet("font-weight: 600")
        line.addWidget(title)
        self.chips = QHBoxLayout()
        self.chips.setContentsMargins(0, 0, 0, 0)
        holder = QWidget()
        holder.setLayout(self.chips)
        chip_area = QScrollArea()  # many changes scroll sideways instead of widening the window
        chip_area.setWidget(holder)
        chip_area.setWidgetResizable(True)
        chip_area.setFrameShape(QFrame.Shape.NoFrame)
        chip_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        chip_area.setFixedHeight(40)
        chip_area.setMinimumWidth(120)
        line.addWidget(chip_area, 1)
        self.pending_count = make_label("", "muted")
        line.addWidget(self.pending_count)
        self.undo_all = tool_button(
            "Annulla tutto", "ghost", self.clear_moves, "Scarta tutte le modifiche in sospeso."
        )
        self.simulate_button = tool_button(
            "Simula modifiche",
            "ghost",
            self.simulate,
            "Mostra come cambierebbe il mazzo con le modifiche, senza salvare.",
        )
        self.save_button = tool_button("Salva versione…", "primary", self.save, SAVE_TIP)
        for w in (self.undo_all, self.simulate_button, self.save_button):
            line.addWidget(w)
        bottom.addLayout(line)
        box.addWidget(bar)

        self.delta_dialog = DeltaDialog(self)
        self.preview_timer = QTimer(self, singleShot=True)
        self.preview_timer.timeout.connect(self.preview)
        self.search_timer = QTimer(self, singleShot=True)
        self.search_timer.timeout.connect(self.search)
        self.query.textChanged.connect(self.typed)
        for signal in (
            self.role.currentIndexChanged,
            self.cap.valueChanged,
            self.legal.toggled,
        ):
            signal.connect(self.schedule_search)
        self.results.doubleClicked.connect(lambda _: self.open_result())
        self.results.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.results.customContextMenuRequested.connect(self.results_menu)
        self.results.selectionModel().currentRowChanged.connect(lambda *_: self.result_selected())
        self.results.setToolTip(
            "Doppio clic: scheda della carta. "
            "Per aggiungerla usa «Aggiungi selezionata» o il tasto destro."
        )
        self.samples.connect(self.show_sim)
        self.refresh()

    # ------------------------------------------------------------------ opening a version
    def load(self, name: str, version: int) -> None:
        if not self.base or self.base[0] != name or (not self.moves and self.base[1] != version):
            self.open(name, version, [])
        else:
            self.show_delta()

    def open(self, name: str, version: int, moves: list[tuple[str, str]]) -> None:
        """Open ``version`` of ``name`` with ``moves`` already in the pending changes."""
        self.base = (name, version)
        gui = self.main_window.require_library().gui
        self.preview_timer.setInterval(gui.edit_delay_ms)
        self.search_timer.setInterval(gui.search_delay_ms)
        self.moves = list(moves)
        self.prices = {}
        self.marginal = None
        self.report = None
        self.results.fill([])
        self.finder.hide()
        self.query.blockSignals(True)
        self.query.clear()
        self.query.blockSignals(False)
        self.sorted_once = False
        self.extra = {}
        if not self.group_ready:
            saved = self.main_window.require_library().settings.ui.group_by
            self.group.blockSignals(True)
            self.group.setCurrentIndex(max(0, self.group.findData(saved)))
            self.group.blockSignals(False)
            self.group_ready = True
        jobs = self.main_window.jobs
        jobs.cancel("deck-report")
        shared = self.main_window.report
        if shared is not None and shared.deck.name == name and shared.deck.version == version:
            self.report = shared
            self.load_images()
        else:
            jobs.start(
                "deck-report",
                "Lettura lista",
                lambda s, p, c: stats.deck_report(s, name, version, simulate=False),
                self.show_report,
            )
        jobs.start(
            "deck-marginal",
            "Valori marginali",
            lambda s, p, c: compute.run(s, "marginal", (name, version), p, c),
            self.show_marginal,
        )
        for sign, card in self.moves:
            if sign == "+":
                self.fetch_entry(card)
        self.changed()

    def show_report(self, report: stats.DeckReport) -> None:
        """The analysis of the open version (also pushed by the main window)."""
        if self.base == (report.deck.name, report.deck.version):
            self.report = report
            self.rebuild()
            self.load_images()

    def show_marginal(self, marginal: dict[str, float]) -> None:
        self.marginal = marginal
        self.rebuild()

    # ------------------------------------------------------------------ the list
    def rebuild(self) -> None:
        report = self.report
        qty: dict[str, int] = {}
        entries: dict[str, DeckEntry] = {}
        prices: dict[str, tuple[int | None, str]] = {}
        if report is not None:
            a = report.analysis
            for e in a.entries:
                if e.board == "maybe":
                    continue
                info = a.price_info[e.card.oracle_id]
                qty[e.card.name] = qty.get(e.card.name, 0) + e.qty
                entries[e.card.name] = e
                prices[e.card.name] = (info.cents, eur(info.cents) + self.estimate(info.source))
        for sign, name in self.moves:
            qty[name] = qty.get(name, 0) + (1 if sign == "+" else -1)
            if name not in entries and name in self.extra:
                entries[name] = self.extra[name]
                cents = self.prices.get(name)
                prices[name] = (cents, eur(cents))
        self.count = sum(q for q in qty.values() if q > 0)
        shown = [replace(entries[n], qty=q) for n, q in qty.items() if q > 0 and n in entries]
        mode = self.group.currentData() or "type"
        self.cards.fill(
            [
                GroupRows(
                    g.key,
                    g.label,
                    g.count,
                    tuple(self.card_row(e, prices[e.card.name]) for e in g.entries),
                )
                for g in decklist.group_cards(shown, mode, ROLE_LABELS)
            ]
        )
        if report is not None and not self.sorted_once and self.marginal is not None:
            self.sorted_once = True
            self.cards.apply_sort(VALUE, True)
        self.refresh()

    @staticmethod
    def estimate(source: str) -> str:
        return " CM~" if source == "cardmarket" else ""

    def tip(self, card: Card) -> str:
        width = self.main_window.require_library().gui.tooltip_image_width
        return card_tip(card, self.images.get(card.name), width)

    def load_images(self) -> None:
        """The images already in the cache for the cards of the list (no download)."""
        report = self.report
        if report is None:
            return
        names = [e.card.name for e in report.analysis.entries]
        self.cards_seen = {e.card.name: e.card for e in report.analysis.entries}
        self.main_window.jobs.start(
            "deck-images",
            "Immagini in cache",
            lambda s, p, c: images.cards_with_images(s, names)[1],
            self.set_images,
            quiet=True,
        )

    def set_images(self, found: dict[str, Path]) -> None:
        self.images = found
        for name in found:
            if card := self.cards_seen.get(name):
                self.cards.set_tip(name, self.tip(card))

    def image_ready(self, name: str, path: Path) -> None:
        """A selected card's image arrived: only its tooltip changes."""
        self.images[name] = path
        if card := self.cards_seen.get(name):
            self.cards.set_tip(name, self.tip(card))
        if card := self.result_cards.get(name):
            self.results.records.tips[name] = self.tip(card)

    def card_row(self, e: DeckEntry, price: tuple[int | None, str]) -> CardRow:
        top = sorted(e.roles, key=lambda r: (-e.roles[r], r))[:2]
        value = None if self.marginal is None else self.marginal.get(e.card.oracle_id)
        return CardRow(
            e.card.name,
            e.qty,
            decklist.cost_text(e.card),
            e.card.cmc,
            " · ".join(role_label(r) for r in top),
            None if e.board == "commander" else value,
            price[0],
            price[1],
            e.board != "commander",
            self.tip(e.card),
            e.card.banned,
        )

    def group_changed(self) -> None:
        self.rebuild()
        mode = str(self.group.currentData())
        if self.group_ready:  # not while the saved choice is being shown
            self.main_window.jobs.start(
                "group-save",
                "Raggruppamento",
                lambda s, p, c: settings.set_group_by(s.cfg, mode),
            )

    def refresh(self) -> None:
        """Header chips, pending changes bar and buttons."""
        report = self.report
        if report is not None:
            commander = ", ".join(
                e.card.name for e in report.deck.entries if e.board == "commander"
            )
            payload = report.payload
            theme = payload["theme"]
            self.title.setText(f"{commander or report.deck.name} · v{report.deck.version}")
            self.bracket_chip.setText(f"Bracket {payload['bracket']}")
            names = " · ".join([theme["primary"], *theme["secondary"]])
            mine = " (scelti)" if theme["source"] == "chosen" else ""
            self.theme_chip.setText(f"Tema: {names}{mine}")
        elif self.base:
            self.title.setText(f"{self.base[0]} · v{self.base[1]}")
        size = self.main_window.library.deck_size if self.main_window.library else 100
        self.count_chip.setText(f"{self.count} / {size} carte")
        self.count_chip.setObjectName("chipok" if self.count == size else "chipwarn")
        self.count_chip.style().unpolish(self.count_chip)
        self.count_chip.style().polish(self.count_chip)
        while self.chips.count():
            item = self.chips.takeAt(0)
            if item is not None and (widget := item.widget()) is not None:
                widget.deleteLater()
        for index, (sign, name) in enumerate(self.moves):
            chip = tool_button(
                f"{sign} {name} ×", "undoout" if sign == "−" else "undoin", self.undo_one(index)
            )
            chip.setToolTip("Annulla questa modifica")
            self.chips.addWidget(chip)
        self.pending_count.setText(f"{self.count} / {size} carte" if self.moves else "")
        ready = self.plan is not None and self.plan.comparison is not None and not self.plan.errors
        self.undo_all.setEnabled(bool(self.moves))
        self.simulate_button.setEnabled(ready)
        self.save_button.setEnabled(bool(self.moves) and self.count == size and ready)
        if self.moves and self.count != size:
            self.save_button.setToolTip(
                f"Servono esattamente {size} carte: ora ne hai {self.count}."
            )
        else:
            self.save_button.setToolTip(SAVE_TIP)

    # ------------------------------------------------------------------ pending changes
    def remove(self, name: str) -> None:
        """Take one copy out; taking out a card that was added here just cancels the addition."""
        if ("+", name) in self.moves:
            self.moves.remove(("+", name))
        else:
            self.moves.append(("−", name))
        self.changed()

    def add(self, name: str, cents: int | None = None) -> None:
        if ("−", name) in self.moves:
            self.moves.remove(("−", name))
        else:
            self.moves.append(("+", name))
            self.prices[name] = cents
            self.fetch_entry(name)
        self.changed()

    def fetch_entry(self, name: str) -> None:
        """Classify a card that is not in the deck so that the list can place it in a group."""
        if name not in self.extra:
            self.main_window.jobs.start(
                f"added-{name}",
                "Lettura carta",
                lambda s, p, c: decklist.entries_for(s, [name])[0],
                lambda entry: self.got_entry(name, entry),
            )

    def got_entry(self, name: str, entry: DeckEntry) -> None:
        self.extra[name] = entry
        self.rebuild()

    def undo_one(self, index: int) -> Any:
        def action() -> None:
            if 0 <= index < len(self.moves):
                self.moves.pop(index)
                self.changed()

        return action

    def clear_moves(self) -> None:
        self.moves.clear()
        self.changed()

    def changed(self) -> None:
        self.generation += 1
        self.plan = None
        jobs = self.main_window.jobs
        jobs.cancel("preview")
        jobs.cancel("edit-sim")
        self.preview_timer.stop()
        self.notice.clear()
        self.show_delta()
        self.rebuild()
        if self.moves:
            self.preview_timer.start()

    def preview(self) -> None:
        if not self.base or not self.moves:
            return
        name, version = self.base
        adds = [n for sign, n in self.moves if sign == "+"]
        cuts = [n for sign, n in self.moves if sign == "−"]
        gen = self.generation
        self.main_window.jobs.start(
            "preview",
            "Calcolo delta",
            lambda s, p, c: decks.prepare_edit(
                s, name, adds, cuts, version, preview=True, allow_invalid=True, simulate=False
            ),
            lambda plan: self.show_preview(gen, plan),
        )

    def show_preview(self, gen: int, plan: decks.EditPlan) -> None:
        if gen != self.generation:
            return
        self.plan = plan
        self.notice.setText(
            " · ".join(it_error(m) for m in (*plan.problems, *plan.errors, *plan.warnings))
        )
        if plan.comparison:
            self.delta_dialog.table.comparison(plan.comparison)
        self.show_delta()
        self.refresh()

    def show_delta(self) -> None:
        """Write the effect of the pending changes next to the numbers of the status panel."""
        if not self.main_window.is_area(self):
            return
        comparison = self.plan.comparison if self.plan else None
        self.main_window.status.show_delta(
            panel_delta(comparison.old_stats, comparison.new_stats) if comparison else None
        )

    # ------------------------------------------------------------------ search
    def typed(self) -> None:
        self.ideas = False
        self.schedule_search()

    def schedule_search(self) -> None:
        self.main_window.jobs.cancel("search")
        if self.ideas:
            return
        self.results.fill([])
        self.finder.setVisible(bool(self.query.text().strip()))
        self.search_timer.start()

    def search(self) -> None:
        if not self.base or not self.query.text().strip():
            return
        args = (
            *self.base,
            self.query.text(),
            str(self.role.currentData() or ""),
            round(self.cap.value() * 100) if self.cap.value() else None,
            self.legal.isChecked(),
        )
        self.main_window.jobs.start(
            "search",
            "Ricerca carte",
            lambda s, p, c: editor.search(s, *args),
            self.show_hits,
        )

    def show_ideas(self) -> None:
        if not self.base:
            return
        name, version = self.base
        legal = self.legal.isChecked()
        self.ideas = True
        self.main_window.jobs.cancel("search")
        self.finder.show()
        self.main_window.jobs.start(
            "search",
            "Idee da EDHREC",
            lambda s, p, c: editor.edhrec_ideas(s, name, version, legal),
            self.show_hits,
        )

    def show_hits(self, hits: list[editor.Hit]) -> None:
        self.results.fill(
            (
                h.name,
                eur(h.cents),
                "—" if h.inclusion is None else f"{h.inclusion:.1%}",
                "—" if h.synergy is None else f"{h.synergy:+.1%}",
            )
            for h in hits
        )
        names = [h.name for h in hits]
        self.main_window.jobs.start(
            "result-tips",
            "Testo delle carte",
            lambda s, p, c: images.cards_with_images(s, names),
            self.set_result_tips,
            quiet=True,
        )

    def set_result_tips(self, data: tuple[dict[str, Card], dict[str, Path]]) -> None:
        self.result_cards, found = data
        self.images.update(found)
        self.results.records.tips = {n: self.tip(c) for n, c in self.result_cards.items()}

    def selected_name(self) -> str | None:
        record = self.results.selected()
        return str(record[0]) if record else None

    def result_selected(self) -> None:
        if (name := self.selected_name()) is not None:
            self.main_window.fetcher.request(name)

    def open_result(self) -> None:
        if (name := self.selected_name()) is not None:
            open_detail(self.main_window, name)

    def result_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.addAction("Apri scheda carta", self.open_result)
        menu.addAction("Aggiungi al mazzo", self.add_selected)
        return menu

    def results_menu(self, pos: QPoint) -> None:
        index = self.results.indexAt(pos)
        if not index.isValid():
            return
        self.results.selectRow(index.row())
        self.result_menu().exec(self.results.viewport().mapToGlobal(pos))

    def add_selected(self) -> None:
        if record := self.results.selected():
            self.add(str(record[0]), self.cents(str(record[1])))

    @staticmethod
    def cents(text: str) -> int | None:
        try:
            return round(float(text.replace(",", "").replace("€", "").strip()) * 100)
        except ValueError:
            return None

    # ------------------------------------------------------------------ simulate and save
    def simulate(self) -> None:
        plan, gen = self.plan, self.generation
        if plan and plan.comparison:
            self.delta_dialog.show()
            self.main_window.jobs.start(
                "edit-sim",
                "Simulazione con seed comuni",
                lambda s, p, c: compute.run(
                    s,
                    "edit",
                    (plan.base.name, plan.base.version, plan.new_cards),
                    p,
                    c,
                    lambda delta: self.samples.emit(gen, delta),
                ),
            )

    def show_sim(self, gen: int, delta: list[editor.MetricDelta]) -> None:
        if gen == self.generation:
            self.delta_dialog.table.fill(
                (m.name, f"{m.old:.3f}", f"{m.new:.3f}", f"{m.delta:+.3f}") for m in delta
            )

    def save(self) -> None:
        if not self.save_button.isEnabled():
            self.notice.setText("Per salvare servono modifiche calcolate e esattamente 100 carte.")
            return
        plan = self.plan
        if not plan or not plan.comparison or plan.errors:
            self.notice.setText("Per salvare occorre una lista valida con modifiche calcolate.")
            return
        note, ok = QInputDialog.getText(self, "Salva versione", "Nota obbligatoria")
        if ok and note.strip():
            self.plan = None
            self.refresh()
            self.main_window.jobs.start(
                "edit-save",
                "Salvataggio versione",
                lambda s, p, c: decks.save_edit(s, plan, note.strip()),
                self.saved,
            )

    def saved(self, version: int) -> None:
        assert self.base is not None
        name = self.base[0]
        self.open(name, version, [])
        self.main_window.reload(name)
