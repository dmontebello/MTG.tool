from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QLabel,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
)

from mtgtool.gui.analysis import DeckPage, source
from mtgtool.gui.charts import Chart
from mtgtool.gui.widgets import Table, button, eur, row, spin
from mtgtool.optimize.suggestions import Suggestion
from mtgtool.services import combos, compute, decks, optimize, prices, stats, sync
from mtgtool.services.progress import CancelToken, ProgressFn
from mtgtool.services.session import Session

if TYPE_CHECKING:
    from mtgtool.gui.main_window import MainWindow


class Combos(DeckPage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window, "Combo")
        self.box.addWidget(QLabel("Combo complete"))
        self.complete = Table("Pezzi", "Produce", "Bracket", "P entro T6")
        self.complete.setColumnWidth(0, 395)
        self.complete.setColumnWidth(1, 270)
        self.box.addWidget(self.complete)
        self.box.addWidget(QLabel("A una carta dal completamento"))
        self.near = Table("Pezzo mancante", "Prezzo", "Fonte", "Popolarità", "Pezzi della combo")
        self.near.setColumnWidth(0, 225)
        self.box.addWidget(self.near)
        self.box.addWidget(button("Prova in modifica", self.edit))

    def load(self, name: str, version: int) -> None:
        self.main_window.jobs.start(
            self.title,
            self.title,
            lambda s, p, c: combos.combo_report(s, name, version, p, c),
            self.display,
        )

    def display(self, data: tuple[stats.DeckReport, dict[str, float]]) -> None:
        r, prob = data
        a = r.analysis
        self.complete.fill(
            (
                " + ".join(v.pieces),
                ", ".join(v.produces),
                v.bracket_tag,
                f"{prob[v.variant_id]:.1%}",
            )
            for v in a.context.complete
        )
        self.near.fill(
            (
                v.missing_names[0],
                eur(a.prices[v.missing_ids[0]]),
                source(a.price_info[v.missing_ids[0]]),
                v.popularity,
                " + ".join(v.pieces),
            )
            for v in sorted(a.context.near, key=lambda v: -v.popularity)
            if v.missing_ids
        )

    def edit(self) -> None:
        if record := self.near.selected():
            self.main_window.open_editor(self.main_window.version, [("+", record[0])])


class Prices(DeckPage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window, "Prezzi")
        self.profile = QComboBox()
        self.profile.textActivated.connect(self.use)
        self.box.addLayout(
            row(
                QLabel("Profilo attivo"),
                self.profile,
                button("Gestisci profili", lambda: window.settings(2)),
                button("Aggiorna prezzi", lambda: window.sync_data(sync.SyncRequest(prices=True))),
            )
        )
        self.total = QLabel()
        self.box.addWidget(self.total)
        self.expensive, self.roles = Chart("Le 15 carte più care · €"), Chart("Spesa per ruolo · €")
        self.box.addLayout(row(self.expensive, self.roles), 1)
        self.missing = QLabel()
        self.missing.setWordWrap(True)
        self.box.addWidget(self.missing)

    def use(self, name: str) -> None:
        self.main_window.jobs.start(
            "profile",
            "Cambio profilo",
            lambda s, p, c: prices.use_profile(s, name),
            lambda _: self.main_window.reload(),
        )

    def display(self, r: stats.DeckReport) -> None:
        prefs = self.main_window.require_library().settings
        self.profile.clear()
        self.profile.addItems([p.name for p in prefs.purchase_profile])
        self.profile.setCurrentText(prefs.active_purchase_profile)
        values, missing = [], []
        roles: Counter[str] = Counter()
        total = estimated = 0
        for e in r.analysis.entries:
            if e.board == "maybe":
                continue
            info = r.analysis.price_info[e.card.oracle_id]
            if info.cents is None:
                missing.append(e.card.name)
                continue
            amount = info.cents * e.qty
            total += amount
            estimated += amount if info.source == "cardmarket" else 0
            values.append((info.cents, e.card.name))
            roles[max(e.roles, key=e.roles.__getitem__) if e.roles else "Altro"] += amount
        self.total.setText(
            f"Totale   {eur(total)}      ·      di cui stimati Cardmarket   "
            f"{eur(estimated)}      ·      {len(missing)} senza prezzo"
        )
        self.missing.setText("Senza prezzo · " + (", ".join(missing) or "nessuna carta"))
        top = sorted(values, reverse=True)[: self.main_window.require_library().gui.top_expensive][
            ::-1
        ]
        self.expensive.bars([n for _, n in top], [v / 100 for v, _ in top], True)
        groups = roles.most_common()[::-1]
        self.roles.bars([k for k, _ in groups], [v / 100 for _, v in groups], True)


SUGGESTION_COLUMNS = (
    "",
    "n°",
    "Tipo",
    "Esce",
    "Entra",
    "Motivo",
    "Δ prezzo",
    "Δ power",
    "Δ Consistency",
    "Δ Efficiency",
    "Δ Interaction",
    "Δ Win",
    "Δ terre",
)
KIND_LABELS = {"swap": "scambio", "out": "uscita", "in": "entrata", "basic": "base"}
PICK_DELAY_MS = 300  # recalculation of the chosen suggestions after the last choice (doc 11 §5.9)


class SortItem(QTableWidgetItem):
    """A cell that sorts by a number while showing formatted text."""

    def __init__(self, text: str, key: float) -> None:
        super().__init__(text)
        self.key = key

    def __lt__(self, other: QTableWidgetItem) -> bool:
        return self.key < other.key if isinstance(other, SortItem) else super().__lt__(other)


class SuggestionTable(QTableWidget):
    """Suggestions with a choice box each. NOTHING is checked when it is filled and there is no
    "select all": the user picks card by card (AGENTS.md rule 9)."""

    picked = Signal()

    def __init__(self) -> None:
        super().__init__(0, len(SUGGESTION_COLUMNS))
        self.setHorizontalHeaderLabels(list(SUGGESTION_COLUMNS))
        self.verticalHeader().hide()
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSortingEnabled(True)
        self.setColumnWidth(0, 28)
        self.setColumnWidth(3, 170)
        self.setColumnWidth(4, 170)
        self.setColumnWidth(5, 190)
        self.itemChanged.connect(self.changed)

    def changed(self, item: QTableWidgetItem) -> None:
        if item.column() == 0:
            self.picked.emit()

    def text(self, row: int, column: int) -> str:
        item = self.item(row, column)
        return item.text() if item else ""

    def fill(self, suggestions: Sequence[Suggestion]) -> None:
        self.blockSignals(True)
        self.setSortingEnabled(False)
        self.setRowCount(len(suggestions))
        for r, s in enumerate(suggestions):
            box = SortItem("", 0)
            box.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            box.setCheckState(Qt.CheckState.Unchecked)
            cells: list[QTableWidgetItem] = [
                box,
                SortItem(str(s.number), s.number),
                QTableWidgetItem(KIND_LABELS[s.kind] + (" *" if s.with_base else "")),
                QTableWidgetItem(f"{s.out_qty} × {s.out_name}" if s.out_name else "—"),
                QTableWidgetItem(f"{s.in_qty} × {s.in_name}" if s.in_name else "—"),
                QTableWidgetItem(s.reason),
                SortItem(f"{s.delta_cents / 100:+.2f} €", s.delta_cents),
                SortItem(f"{s.delta_power:+.2f} ({s.delta_base:+.2f})", s.delta_power),
                *(
                    SortItem(f"{s.delta_pillars[p]:+.1f}", s.delta_pillars[p])
                    for p in ("Consistency", "Efficiency", "Interaction", "Win")
                ),
                SortItem(f"{s.delta_lands:+.0f}", s.delta_lands),
            ]
            for c, item in enumerate(cells):
                self.setItem(r, c, item)
        self.setSortingEnabled(True)
        self.blockSignals(False)
        self.picked.emit()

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
            row_kind = labels[self.text(r, 2).removesuffix(" *")]
            self.setRowHidden(r, kind is not None and row_kind != kind)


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


BUDGET_MODE_LABELS = (
    ("Costo totale del mazzo", "total"),
    ("Spesa per le carte nuove", "spend"),
    ("Spesa netta (conta il valore delle carte tolte)", "net"),
)


class Optimize(DeckPage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window, "Suggerimenti budget")
        self.budget = QDoubleSpinBox()
        self.budget.setRange(0, 100000)
        self.budget.setSuffix(" €")
        self.changes = spin(0, 100, 0)
        self.changes.setSpecialValueText("Predefinito")
        self.bracket = spin(0, 5, 0)
        self.bracket.setSpecialValueText("Libero")
        self.theme = QCheckBox("Mantieni tema")
        self.theme.setChecked(True)
        self.breaks = QCheckBox("Consenti di rompere combo")
        self.mode = QComboBox()
        for label, key in BUDGET_MODE_LABELS:
            self.mode.addItem(label, key)
        self.replace = QLineEdit()
        self.replace.setPlaceholderText("Carte del mazzo da sostituire, separate da ;")
        self.profile = QComboBox()
        self.profile.textActivated.connect(self.use)
        self.box.addLayout(
            row(
                QLabel("Budget"),
                self.budget,
                QLabel("Max cambi"),
                self.changes,
                QLabel("Max bracket"),
                self.bracket,
                self.profile,
            )
        )
        self.start_button = button("Cerca suggerimenti", self.start)
        self.box.addLayout(row(QLabel("Tipo di budget"), self.mode, self.replace))
        self.box.addLayout(row(self.theme, self.breaks, self.start_button))
        self.saved = QComboBox()
        self.saved.activated.connect(self.open_saved)
        self.box.addLayout(
            row(QLabel("Insiemi salvati"), self.saved, button("Elimina insieme", self.drop))
        )
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.box.addWidget(self.summary)
        self.kind = QComboBox()
        self.kind.addItem("Tutti i tipi", None)
        for key, label in KIND_LABELS.items():
            self.kind.addItem(label, key)
        self.kind.currentIndexChanged.connect(self.refilter)
        self.box.addLayout(row(QLabel("Mostra"), self.kind))
        self.table = SuggestionTable()
        self.table.picked.connect(self.schedule_pick)
        self.box.addWidget(self.table, 3)
        self.chosen = QLabel("Selezionati: 0")
        self.chosen.setWordWrap(True)
        self.box.addWidget(self.chosen)
        self.all_applied = QLabel()
        self.all_applied.setWordWrap(True)
        self.box.addWidget(self.all_applied)
        self.edit_button = button("Porta in Modifica", self.edit)
        self.box.addLayout(row(self.edit_button))
        self.pick_timer = QTimer(self, singleShot=True)
        self.pick_timer.setInterval(PICK_DELAY_MS)
        self.pick_timer.timeout.connect(self.pick_preview)
        self.shown: Shown | None = None
        self.sets: list[optimize.SuggestionSet] = []
        self.context: tuple[str, int, str] | None = None
        self.edit_button.setEnabled(False)

    def load(self, name: str, version: int) -> None:
        prefs = self.main_window.require_library().settings
        key = (name, version, prefs.active_purchase_profile)
        if self.context is None:
            self.budget.setValue(self.main_window.require_library().gui.default_budget_eur)
        if self.context != key:
            self.context = key
            self.clear()
            self.profile.clear()
            self.profile.addItems([p.name for p in prefs.purchase_profile])
            self.profile.setCurrentText(prefs.active_purchase_profile)
            self.main_window.jobs.start(
                "suggestion-sets",
                "Insiemi di suggerimenti",
                lambda s, p, c: optimize.suggestion_sets(s, name),
                self.list_sets,
            )

    def refilter(self) -> None:
        self.table.show_kind(self.kind.currentData())

    def clear(self) -> None:
        self.shown = None
        self.table.fill([])
        self.summary.clear()
        self.all_applied.clear()

    def use(self, name: str) -> None:
        self.main_window.jobs.start(
            "profile",
            "Cambio profilo",
            lambda s, p, c: prices.use_profile(s, name),
            lambda _: self.main_window.reload(),
        )

    def start(self) -> None:
        name, version = self.main_window.name, self.main_window.version
        budget = self.budget.value()
        options = {
            "from_version": version,
            "max_changes": self.changes.value() or None,
            "max_bracket": self.bracket.value() or None,
            "keep_theme": self.theme.isChecked(),
            "allow_break_combo": self.breaks.isChecked(),
            "budget_mode": self.mode.currentData(),
            "replace": tuple(n.strip() for n in self.replace.text().split(";") if n.strip()),
        }
        self.start_button.setEnabled(False)
        self.clear()
        job = self.main_window.jobs.start(
            self.title,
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
            ),
            f"Combo mantenute · {', '.join(r.combos_kept) or 'nessuna'}    Perse · "
            f"{', '.join(r.combos_lost) or 'nessuna'}\nVincoli rilassati · "
            f"{', '.join(r.relaxed) or 'nessuno'}",
        )
        name = self.main_window.name
        self.main_window.jobs.start(
            "suggestion-sets",
            "Insiemi di suggerimenti",
            lambda s, p, c: optimize.suggestion_sets(s, name),
            self.list_sets,
        )

    def show_set(self, shown: Shown, extra: str = "") -> None:
        self.shown = shown
        self.table.fill(shown.suggestions)
        self.summary.setText(
            f"Suggerimenti #{shown.proposal_id} da v{shown.base_version} · budget "
            f"{eur(shown.budget_cents)}. Nessuno è selezionato né applicato: scegli tu, carta per "
            f"carta. I Δ valgono per il singolo suggerimento applicato da solo; * = valutato con "
            f"una base che tiene il mazzo a 99 carte." + (f"\n{extra}" if extra else "")
        )
        pillars = " · ".join(f"{p} {v:.1f}" for p, v in shown.pillars.items())
        self.all_applied.setText(
            f"Se li applicassi tutti (solo informativo, simulato): spesa {eur(shown.spent_cents)}"
            f" · power {shown.power:.1f} · {pillars}"
        )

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
        self.edit_button.setEnabled(bool(picks))
        self.main_window.jobs.cancel("suggestion-pick")
        if not picks:
            self.chosen.setText("Selezionati: 0")
            self.pick_timer.stop()
            return
        self.chosen.setText(f"Selezionati: {len(picks)} …")
        self.pick_timer.start()

    def pick_preview(self) -> None:
        picks, shown = self.table.numbers(), self.shown
        if not picks or shown is None:
            return
        name = self.main_window.name
        by_number = {s.number: s for s in shown.suggestions}
        saving = sum(by_number[n].delta_cents for n in picks if n in by_number)
        self.main_window.jobs.start(
            "suggestion-pick",
            "Calcolo dei selezionati",
            lambda s, p, c: optimize.edit_from_suggestions(
                s, name, shown.proposal_id, picks, preview=True, allow_invalid=True, simulate=False
            ),
            lambda plan: self.show_pick(picks, saving, plan),
        )

    def show_pick(self, picks: list[int], cents: int, plan: decks.EditPlan) -> None:
        if picks != self.table.numbers():
            return
        text = f"Selezionati: {len(picks)} · Δ prezzo {cents / 100:+.2f} €"
        size = [e for e in plan.errors if e.startswith("deck has ")]
        if size:
            text += (
                f" · ATTENZIONE: {size[0]} — in Modifica aggiungi o togli carte"
                " fino ad averne esattamente 100 prima di salvare"
            )
        if plan.comparison:
            old, new = plan.comparison.old_stats, plan.comparison.new_stats
            text += f" · power {old['power']} → {new['power']}" + "".join(
                f" · {p[0]} {float(new['pillars'][p]) - float(old['pillars'][p]):+.1f}"
                for p in ("Consistency", "Efficiency", "Interaction", "Win")
            )
        text += "".join(f"\n{m}" for m in (*plan.problems, *plan.errors))
        self.chosen.setText(text)

    def edit(self) -> None:
        picks, shown = self.table.numbers(), self.shown
        if not picks or shown is None:
            return
        by_number = {s.number: s for s in shown.suggestions}
        moves: list[tuple[str, str]] = []
        for n in picks:
            adds, removes = by_number[n].edit()
            moves += [("−", name) for name in removes] + [("+", name) for name in adds]
        self.main_window.open_editor(shown.base_version, moves)
