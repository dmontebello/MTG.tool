from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QDoubleSpinBox, QInputDialog, QLabel, QLineEdit

from mtgtool.gui.analysis import DeckPage
from mtgtool.gui.versions import DeltaTable
from mtgtool.gui.widgets import Table, button, eur, row
from mtgtool.services import compute, decks, editor

if TYPE_CHECKING:
    from mtgtool.gui.main_window import MainWindow


class Editor(DeckPage):
    samples = Signal(int, object)

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window, "Modifica")
        self.base: tuple[str, int] | None = None
        self.entries: list[tuple[str, int, str]] = []
        self.moves: list[tuple[str, str]] = []
        self.plan: decks.EditPlan | None = None
        self.generation = 0
        self.summary = QLabel()
        self.box.addWidget(self.summary)
        self.query = QLineEdit()
        self.query.setPlaceholderText("Cerca carte per nome, tipo o testo")
        self.role = QComboBox()
        self.role.addItems(["Tutti i ruoli", *editor.role_names()])
        self.cap = QDoubleSpinBox()
        self.cap.setRange(0, 100000)
        self.cap.setSpecialValueText("Prezzo libero")
        self.cap.setSuffix(" €")
        self.legal = QCheckBox("Solo legali")
        self.legal.setChecked(True)
        self.box.addLayout(row(self.query, self.role, self.cap, self.legal))
        self.current = Table("Mazzo attuale", "Qtà")
        self.current.setColumnWidth(0, 240)
        self.results = Table("Ricerca nei colori", "Prezzo", "Inclusion", "Synergy")
        self.results.setColumnWidth(0, 210)
        self.box.addLayout(row(self.current, self.results), 2)
        self.current.doubleClicked.connect(lambda _: self.change("−", self.current))
        self.results.doubleClicked.connect(lambda _: self.change("+", self.results))
        self.box.addLayout(
            row(
                button("Rimuovi selezionata", lambda: self.change("−", self.current)),
                button("Aggiungi selezionata", lambda: self.change("+", self.results)),
            )
        )
        self.pending = Table("In sospeso", "Carta")
        self.delta = DeltaTable()
        self.box.addLayout(row(self.pending, self.delta), 2)
        self.box.addLayout(
            row(
                button("Annulla modifica", self.undo),
                button("Simula modifiche", self.simulate),
                button("Salva versione…", self.save),
            )
        )
        self.preview_timer = QTimer(self, singleShot=True)
        self.preview_timer.timeout.connect(self.preview)
        self.search_timer = QTimer(self, singleShot=True)
        self.search_timer.timeout.connect(self.search)
        for signal in (
            self.query.textChanged,
            self.role.currentIndexChanged,
            self.cap.valueChanged,
            self.legal.toggled,
        ):
            signal.connect(self.schedule_search)
        self.samples.connect(self.show_sim)

    def load(self, name: str, version: int) -> None:
        if not self.base or self.base[0] != name:
            self.open(name, version, [])

    def open(self, name: str, version: int, moves: list[tuple[str, str]]) -> None:
        self.base = (name, version)
        self.preview_timer.setInterval(self.main_window.require_library().gui.edit_delay_ms)
        self.search_timer.setInterval(self.main_window.require_library().gui.search_delay_ms)
        self.entries = []
        self.moves = list(moves)
        self.results.fill([])
        self.changed()
        self.main_window.jobs.start(
            self.title,
            "Lettura lista",
            lambda s, p, c: decks.load_deck(s, name, version),
            self.loaded,
        )

    def loaded(self, deck: decks.DeckVersion) -> None:
        self.entries = [(e.card.name, e.qty, e.board) for e in deck.entries if e.board == "main"]
        self.draw_list()
        self.schedule_search()

    def schedule_search(self) -> None:
        self.main_window.jobs.cancel("search")
        self.results.fill([])
        self.search_timer.start()

    def search(self) -> None:
        if not self.base or not self.query.text().strip():
            return
        args = (
            *self.base,
            self.query.text(),
            self.role.currentText() if self.role.currentIndex() else "",
            round(self.cap.value() * 100) if self.cap.value() else None,
            self.legal.isChecked(),
        )
        self.main_window.jobs.start(
            "search",
            "Ricerca carte",
            lambda s, p, c: editor.search(s, *args),
            lambda hits: self.results.fill(
                (
                    h.name,
                    eur(h.cents),
                    "—" if h.inclusion is None else f"{h.inclusion:.1%}",
                    "—" if h.synergy is None else f"{h.synergy:+.1%}",
                )
                for h in hits
            ),
        )

    def change(self, sign: str, table: Table) -> None:
        if record := table.selected():
            self.moves.append((sign, record[0]))
            self.changed()

    def undo(self) -> None:
        if self.moves:
            index = self.pending.currentIndex().row()
            self.moves.pop(index if index >= 0 else -1)
            self.changed()

    def draw_list(self) -> None:
        counts = {name: qty for name, qty, _ in self.entries}
        for sign, name in self.moves:
            counts[name] = counts.get(name, 0) + (1 if sign == "+" else -1)
        self.current.fill(sorted((k, v) for k, v in counts.items() if v > 0))

    def changed(self) -> None:
        self.generation += 1
        self.plan = None
        self.main_window.jobs.cancel("preview")
        self.main_window.jobs.cancel("edit-sim")
        self.preview_timer.stop()
        self.pending.fill(self.moves)
        self.draw_list()
        self.delta.fill([])
        assert self.base is not None
        self.summary.setText(
            f"{self.base[0]} · da v{self.base[1]}   ·   {len(self.moves)} modifiche"
        )
        if self.moves:
            self.preview_timer.start()

    def preview(self) -> None:
        if not self.base or not self.moves:
            return
        name, version = self.base
        adds = [n for sign, n in self.moves if sign == "+"]
        cuts = [n for sign, n in self.moves if sign == "−"]
        self.main_window.jobs.start(
            "preview",
            "Calcolo delta",
            lambda s, p, c: decks.prepare_edit(
                s, name, adds, cuts, version, preview=True, allow_invalid=False, simulate=False
            ),
            self.show_preview,
        )

    def show_preview(self, plan: decks.EditPlan) -> None:
        self.plan = plan
        self.summary.setText(
            f"{plan.base.name} · da v{plan.base.version}   "
            + " · ".join((*plan.problems, *plan.errors, *plan.warnings))
        )
        if plan.comparison:
            self.delta.comparison(plan.comparison)

    def simulate(self) -> None:
        plan, gen = self.plan, self.generation
        if plan and plan.comparison:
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
            self.delta.fill(
                (m.name, f"{m.old:.3f}", f"{m.new:.3f}", f"{m.delta:+.3f}") for m in delta
            )

    def save(self) -> None:
        plan = self.plan
        if not plan or not plan.comparison or plan.errors:
            self.summary.setText("Per salvare occorre una lista valida con modifiche calcolate.")
            return
        note, ok = QInputDialog.getText(self, "Salva versione", "Nota obbligatoria")
        if ok and note.strip():
            self.plan = None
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
