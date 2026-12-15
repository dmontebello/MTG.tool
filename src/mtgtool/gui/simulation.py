from __future__ import annotations

from typing import TYPE_CHECKING

import pyqtgraph as pg  # type: ignore[import-untyped]
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QGridLayout, QLabel

from mtgtool.gui.analysis import DeckPage
from mtgtool.gui.charts import GOLD, TEAL, Chart
from mtgtool.gui.widgets import Table, button, row, spin
from mtgtool.services import compute, live, stats

if TYPE_CHECKING:
    from mtgtool.gui.main_window import MainWindow


class Simulation(DeckPage):
    sample = Signal(int, object)
    idle = Signal()  # the run ended (finished or cancelled)

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window, "Simulazione")
        self.games = spin(0, 0, 0, "Quante partite simulare.")
        self.seed = spin(
            0, 2147483647, 0, "Seed: lo stesso numero dà gli stessi risultati a ogni simulazione."
        )
        self.run_button = button("Avvia", self.start, "Avvia la simulazione.")
        self.cancel_button = button("Annulla", self.cancel, "Interrompe la simulazione in corso.")
        self.box.addLayout(
            row(
                QLabel("Partite"),
                self.games,
                QLabel("Seed"),
                self.seed,
                self.run_button,
                self.cancel_button,
            )
        )
        self.indicators = QLabel("Avvia la simulazione per vedere le stime cumulative.")
        self.box.addWidget(self.indicators)
        self.charts = [
            Chart(t)
            for t in (
                "Terre in curva · probabilità per turno",
                "Primo lancio del commander · distribuzione",
                "Combo assemblata · probabilità per turno",
                "Mana disponibile medio · per turno",
            )
        ]
        layout = QGridLayout()
        for i, chart in enumerate(self.charts):
            layout.addWidget(chart, i // 2, i % 2)
        self.box.addLayout(layout, 1)
        self.lines = [
            self.charts[i].plot(
                pen=pg.mkPen(color, width=2), symbol="o", symbolSize=5, symbolBrush=color
            )
            for i, color in ((0, TEAL), (2, GOLD), (3, TEAL))
        ]
        self.hist = pg.BarGraphItem(x=[], height=[], width=0.6, brush=TEAL, pen=None)
        self.charts[1].addItem(self.hist)
        self.labels: tuple[int, ...] = ()
        self.sample.connect(self.draw)
        self.deck: tuple[str, int] | None = None
        self.generation = 0
        self.last: live.SimStats | None = None
        self.cancel_button.setEnabled(False)

    def load(self, name: str, version: int) -> None:
        if self.deck != (name, version):
            self.cancel()
            self.last = None
            self.deck = (name, version)
            for line in self.lines:
                line.setData([], [])
            self.hist.setOpts(x=[], height=[])
            self.indicators.setText("Avvia la simulazione per vedere le stime cumulative.")
        prefs = self.main_window.require_library().settings.sim
        self.games.setRange(
            self.main_window.require_library().gui.min_games,
            self.main_window.require_library().gui.max_games,
        )
        for chart in self.charts:
            chart.recolor()
        self.games.setValue(prefs.n_games_default)
        self.seed.setValue(prefs.seed)

    def start(self) -> None:
        if not self.deck:
            return
        name, version = self.deck
        games, seed = self.games.value(), self.seed.value()
        self.generation += 1
        gen = self.generation
        self.last = None
        self.run_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        job = self.main_window.jobs.start(
            self.title,
            "Simulazione live",
            lambda s, p, c: compute.run(
                s,
                "goldfish",
                (name, version, games, seed),
                p,
                c,
                lambda sample: self.sample.emit(gen, sample),
            ),
            self.complete,
        )
        job.signals.finished.connect(self.finished)

    def cancel(self) -> None:
        self.generation += 1
        self.main_window.jobs.cancel(self.title)
        self.finished()

    def finished(self) -> None:
        self.run_button.setEnabled(True)
        self.cancel_button.setEnabled(False)
        self.idle.emit()

    def draw(self, generation: int, sample: live.SimStats) -> None:
        if self.generation != generation:
            return
        self.last = sample
        cdf = sample.commander_cast_turn["p_by_turn"]
        if self.labels != tuple(cdf):
            self.labels = tuple(cdf)
            ticks = [str(t) for t in cdf] + ["Mai"]
            self.charts[1].getAxis("bottom").setTicks([list(enumerate(ticks))])
        self.hist.setOpts(
            x=list(range(len(cdf) + 1)),
            height=[v - cdf.get(t - 1, 0) for t, v in cdf.items()]
            + [sample.commander_cast_turn["never"]],
        )
        for line, values in zip(
            self.lines,
            (sample.p_land_drops, sample.p_combo_by_turn, sample.mana_available),
            strict=True,
        ):
            line.setData(list(values), list(values.values()))
        self.indicators.setText(
            f"{sample.n_games} partite   ·   Mano tenuta {sample.keep7_rate:.1%}"
            f"   ·   Mulligan {sample.avg_mulligans:.2f}   ·   Screw {sample.screw_rate:.1%}"
            f"   ·   Flood {sample.flood_rate:.1%}   ·   Carte a T6 {sample.cards_cast_by_t6:.2f}"
        )

    def complete(self, sample: live.SimStats) -> None:
        self.last = sample
        self.indicators.setText(self.indicators.text() + "   ·   Salvata")


class Drain(DeckPage):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window, "Drain")
        self.summary = QLabel()
        self.chart = Chart("Danno cumulato per avversario · per turno")
        self.table = Table("Fonte", "Contributo per avversario")
        self.table.setColumnWidth(0, 320)
        self.box.addWidget(self.summary)
        self.box.addWidget(self.chart, 1)
        self.box.addWidget(self.table, 1)

    def load(self, name: str, version: int) -> None:
        self.main_window.jobs.start(
            self.title,
            self.title,
            lambda s, p, c: live.view_report(s, name, version, full_drain=True),
            self.display,
        )

    def display(self, report: stats.DeckReport) -> None:
        d = report.analysis.report.drain
        self.chart.line(d.cum_per_opp)
        self.chart.addLine(y=40, pen=GOLD)
        self.summary.setText(
            "Drain per round    "
            + "   ·   ".join(f"T{t}   {v:.2f}" for t, v in d.drain_round.items())
            + f"      |      Turni per uccidere   {d.turns_to_kill or '>20'}"
        )
        self.table.fill((name, f"{v:.3f}") for name, v in d.sources)
