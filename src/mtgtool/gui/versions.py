from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtWidgets import QComboBox, QLabel

from mtgtool.gui.analysis import DeckPage
from mtgtool.gui.charts import GOLD, Chart
from mtgtool.gui.widgets import Table, button, eur, row
from mtgtool.services import decks, history

if TYPE_CHECKING:
    from mtgtool.gui.main_window import MainWindow


class DeltaTable(Table):
    def __init__(self) -> None:
        super().__init__("Metrica", "Prima", "Dopo", "Δ")
        self.setColumnWidth(0, 170)

    def comparison(self, comp: decks.Comparison) -> None:
        before, after = comp.old_stats, comp.new_stats
        values = [("Power", before["power"], after["power"])]
        values += [(k, v, after["pillars"][k]) for k, v in before["pillars"].items()]
        values.append(
            (
                "Combo complete",
                before["combos"]["combos_complete"],
                after["combos"]["combos_complete"],
            )
        )
        rows = [(k, f"{a:.2f}", f"{b:.2f}", f"{b - a:+.3f}") for k, a, b in values]
        rows.extend(
            (m.name, f"{m.old:.3f}", f"{m.new:.3f}", f"{m.delta:+.3f} {m.arrow}")
            for m in comp.deltas
        )
        self.fill(rows)


class Versions(DeckPage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window, "Versioni")
        self.history = Table(
            "Versione",
            "Data",
            "Nota",
            "Power",
            "Consistency",
            "Efficiency",
            "Interaction",
            "Win",
            "Prezzo",
        )
        self.history.setColumnWidth(2, 180)
        self.box.addWidget(self.history)
        self.power, self.price = Chart("Power per versione"), Chart("Prezzo per versione · €")
        self.box.addLayout(row(self.power, self.price), 1)
        self.before, self.after = QComboBox(), QComboBox()
        self.before.setToolTip("Prima versione da confrontare.")
        self.after.setToolTip("Seconda versione da confrontare.")
        self.box.addLayout(
            row(
                QLabel("Confronta"),
                self.before,
                QLabel("con"),
                self.after,
                button("Apri nel mazzo", self.edit, "Apre la versione scelta nell'area Mazzo."),
                button(
                    "Esporta versione…",
                    self.export,
                    "Salva la versione in un file di testo per Moxfield.",
                ),
            )
        )
        self.changes = Table("Carta", "Modifica")
        self.changes.setColumnWidth(0, 220)
        self.deltas = DeltaTable()
        self.box.addLayout(row(self.changes, self.deltas), 1)
        self.before.currentIndexChanged.connect(self.diff)
        self.after.currentIndexChanged.connect(self.diff)
        self.history.clicked.connect(
            lambda _: self.after.setCurrentText(str(self.history.selected()[0]))
        )

    def load(self, name: str, version: int) -> None:
        self.main_window.jobs.cancel("diff")
        self.main_window.jobs.start(
            self.title,
            self.title,
            lambda s, p, c: history.revisions(s, name, p, c),
            self.show_history,
        )

    def show_history(self, rows: list[history.Revision]) -> None:
        self.history.fill(
            (
                v.meta.version,
                v.meta.created_at,
                v.meta.note,
                v.meta.power,
                *(
                    f"{v.pillars[k]:.1f}"
                    for k in ("Consistency", "Efficiency", "Interaction", "Win")
                ),
                eur(v.meta.price_cents),
            )
            for v in rows
        )
        self.power.line({v.meta.version: v.meta.power for v in rows if v.meta.power is not None})
        self.price.line({v.meta.version: v.meta.price_cents / 100 for v in rows}, GOLD)
        for box, idx in ((self.before, max(0, len(rows) - 2)), (self.after, len(rows) - 1)):
            box.blockSignals(True)
            box.clear()
            for v in rows:
                box.addItem(str(v.meta.version), v.meta.version)
            box.setCurrentIndex(idx)
            box.blockSignals(False)
        self.diff()

    def diff(self) -> None:
        a, b = self.before.currentData(), self.after.currentData()
        name = self.main_window.name
        if a and b:
            self.main_window.jobs.start(
                "diff",
                "Confronto versioni",
                lambda s, p, c: history.compare(s, name, a, b),
                self.show_diff,
            )

    def show_diff(self, comp: decks.Comparison) -> None:
        d = comp.diff
        rows: list[tuple[Any, ...]] = [(comp.names[k], f"+{v}") for k, v in d.added]
        rows += [(comp.names[k], f"−{v}") for k, v in d.removed]
        rows += [(comp.names[k], f"{a} → {b}") for k, a, b in (*d.qty_changed, *d.board_moved)]
        self.changes.fill(rows)
        self.deltas.comparison(comp)

    def edit(self) -> None:
        if self.after.currentData():
            self.main_window.bring_to_deck(self.after.currentData())

    def export(self) -> None:
        if self.after.currentData():
            self.main_window.export(self.after.currentData(), file=True)
