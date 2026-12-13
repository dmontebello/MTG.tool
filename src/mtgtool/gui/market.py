from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QCheckBox, QComboBox, QDoubleSpinBox, QInputDialog, QLabel

from mtgtool.gui.analysis import DeckPage, source
from mtgtool.gui.charts import Chart
from mtgtool.gui.versions import DeltaTable
from mtgtool.gui.widgets import Table, button, eur, row, spin
from mtgtool.services import combos, compute, decks, optimize, prices, stats, sync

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


class Optimize(DeckPage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window, "Ottimizza")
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
        self.start_button = button("Avvia ottimizzazione", self.start)
        self.box.addLayout(row(self.theme, self.breaks, self.start_button))
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.box.addWidget(self.summary)
        self.box.addWidget(QLabel("Esce / Entra (abbinamento indicativo)"))
        self.swaps = Table("Esce", "Prezzo", "Entra", "Prezzo", "Motivo")
        self.swaps.setColumnWidth(0, 190)
        self.swaps.setColumnWidth(2, 190)
        self.box.addWidget(self.swaps, 2)
        self.box.addWidget(QLabel("Altre uscite"))
        self.leaving = Table("Esce", "Prezzo", "Motivo")
        self.leaving.setColumnWidth(0, 190)
        self.box.addWidget(self.leaving, 1)
        self.box.addWidget(QLabel("Altre entrate"))
        self.entering = Table("Entra", "Prezzo", "Motivo")
        self.entering.setColumnWidth(0, 190)
        self.box.addWidget(self.entering, 1)
        self.delta = DeltaTable()
        self.box.addWidget(self.delta, 1)
        self.apply_button = button("Applica come nuova versione…", self.accept)
        self.edit_button = button("Apri in modifica", self.edit)
        self.box.addLayout(row(self.apply_button, self.edit_button))
        self.outcome: optimize.OptimizeResult | None = None
        self.context: tuple[str, int, str] | None = None

    def load(self, name: str, version: int) -> None:
        prefs = self.main_window.require_library().settings
        key = (name, version, prefs.active_purchase_profile)
        if self.context is None:
            self.budget.setValue(self.main_window.require_library().gui.default_budget_eur)
        if self.context != key:
            self.outcome = None
            self.swaps.fill([])
            self.leaving.fill([])
            self.entering.fill([])
            self.delta.fill([])
            self.summary.clear()
            self.context = key
            self.profile.clear()
            self.profile.addItems([p.name for p in prefs.purchase_profile])
            self.profile.setCurrentText(prefs.active_purchase_profile)
        self.apply_button.setEnabled(self.outcome is not None)
        self.edit_button.setEnabled(self.outcome is not None)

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
        }
        self.start_button.setEnabled(False)
        self.outcome = None
        self.load(name, version)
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
        self.outcome = r
        self.swaps.fill(
            (
                f"{c.out_qty} × {c.out_name}",
                eur(c.out_cents),
                f"{c.in_qty} × {c.in_name}",
                eur(c.in_cents),
                c.reason,
            )
            for c in r.changes
            if c.out_name and c.in_name
        )
        self.leaving.fill(
            (f"{c.out_qty} × {c.out_name}", eur(c.out_cents), c.reason)
            for c in r.changes
            if c.out_name and not c.in_name
        )
        self.entering.fill(
            (f"{c.in_qty} × {c.in_name}", eur(c.in_cents), c.reason)
            for c in r.changes
            if c.in_name and not c.out_name
        )
        self.delta.comparison(decks.Comparison(r.diff, r.names, r.old_stats, r.new_stats, r.deltas))
        self.summary.setText(
            f"Proposta #{r.proposal_id}    {eur(r.base_cost_cents)} → "
            f"{eur(r.spent_cents)}    ·    {r.cards_out} uscite\nCombo mantenute · "
            + (", ".join(r.combos_kept) or "nessuna")
            + "    Perse · "
            + (", ".join(r.combos_lost) or "nessuna")
            + "\nBasi tolte · "
            + (", ".join(f"{q} × {n}" for n, q in r.basics_out) or "nessuna")
            + "    Aggiunte · "
            + (", ".join(f"{q} × {n}" for n, q in r.basics_in) or "nessuna")
            + "\nVincoli rilassati · "
            + (", ".join(r.relaxed) or "nessuno")
        )
        self.apply_button.setEnabled(True)
        self.edit_button.setEnabled(True)

    def accept(self) -> None:
        if not self.outcome:
            return
        note, ok = QInputDialog.getText(self, "Applica proposta", "Nota obbligatoria")
        if ok and note.strip():
            r, name = self.outcome, self.main_window.name
            self.apply_button.setEnabled(False)
            self.main_window.jobs.start(
                "accept",
                "Salvataggio proposta",
                lambda s, p, c: optimize.accept_proposal(s, name, r.proposal_id, note.strip()),
                lambda _: self.main_window.reload(),
            )

    def edit(self) -> None:
        if self.outcome:
            r = self.outcome
            moves = [
                (sign, r.names[k])
                for sign, group in (("−", r.diff.removed), ("+", r.diff.added))
                for k, qty in group
                for _ in range(qty)
            ]
            for k, old, new in r.diff.qty_changed:
                moves.extend([("+" if new > old else "−", r.names[k])] * abs(new - old))
            self.main_window.open_editor(r.base_version, moves)
