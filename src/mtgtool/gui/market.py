from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QLabel

from mtgtool.gui.analysis import DeckPage, source
from mtgtool.gui.widgets import Table, button, eur
from mtgtool.services import combos, stats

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
        self.box.addWidget(
            button(
                "Prova nel mazzo",
                self.edit,
                "Apre il mazzo con questa carta tra le modifiche in sospeso.",
            )
        )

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
            self.main_window.bring_to_deck(self.main_window.version, [("+", record[0])])
