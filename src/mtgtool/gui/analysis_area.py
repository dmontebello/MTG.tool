"""Area "Analisi" (tavola 2): one scrolling page of boxes, each with a full page behind "Dettagli".

"Confronta con" picks another version of the deck: every box then writes, next to its numbers,
how much they changed (blue better, orange worse, grey equal).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import asdict
from html import escape
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from mtgtool.gui.analysis import DeckPage, Mana, Overview
from mtgtool.gui.charts import Chart
from mtgtool.gui.edhrec_page import EdhrecPage
from mtgtool.gui.labels import role_label
from mtgtool.gui.market import Combos
from mtgtool.gui.simulation import Drain, Simulation
from mtgtool.gui.status_panel import PILLARS, comma, make_label, span
from mtgtool.gui.theme import delta_color, delta_text
from mtgtool.gui.versions import Versions
from mtgtool.gui.widgets import euro
from mtgtool.services import edhrec, history, live, stats

if TYPE_CHECKING:
    from mtgtool.gui.main_window import MainWindow

WIDE = 1100  # below this width the boxes go two per row instead of three
HISTORY_METRICS = ("Consistency", "Power", "Prezzo", "Efficiency", "Interaction", "Win")


def link(text: str, action: Callable[[], object], tip: str = "") -> QPushButton:
    b = QPushButton(text)
    if tip:
        b.setToolTip(tip)
    b.setObjectName("link")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.clicked.connect(lambda: action())
    return b


def rich(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setWordWrap(True)
    return label


def change(value: float | None, digits: int = 1, unit: str = "", better: bool = True) -> str:
    """The coloured difference to show next to a number ("" without a version to compare)."""
    if value is None:
        return ""
    return " " + span(delta_text(value, digits, unit), delta_color(value, digits, better))


def diff(new: float | None, old: float | None) -> float | None:
    return None if new is None or old is None else new - old


def turn(values: Mapping[Any, float], t: int) -> float | None:
    """A per-turn series, whose keys are ints when fresh and strings once stored as JSON."""
    return values.get(t, values.get(str(t)))


def last_value(values: Mapping[Any, float]) -> float | None:
    return values[max(values, key=int)] if values else None


def sim_note(sim: Mapping[str, Any], games: int, seed: int) -> str:
    note = f"{sim['n_games']} partite · seed {sim['seed']}"
    if sim["n_games"] != games or sim["seed"] != seed:
        note += " · personalizzata"
    return note


class Tile(QFrame):
    """A box of the grid: title, "Dettagli" and the body the area fills."""

    def __init__(self, title: str, details: Callable[[], object] | None) -> None:
        super().__init__()
        self.setObjectName("card")
        self.setMinimumWidth(280)
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 14, 16, 14)
        box.setSpacing(10)
        head = QHBoxLayout()
        name = QLabel(title)
        name.setObjectName("cardtitle")
        head.addWidget(name)
        head.addStretch(1)
        if details is not None:
            head.addWidget(link("Dettagli", details, "Apre la pagina completa di questo riquadro."))
        box.addLayout(head)
        self.body = QVBoxLayout()
        self.body.setSpacing(8)
        box.addLayout(self.body)
        box.addStretch(1)


def cell(name: str, value: QLabel) -> QFrame:
    frame = QFrame()
    frame.setObjectName("cell")
    box = QVBoxLayout(frame)
    box.setContentsMargins(10, 8, 10, 8)
    box.setSpacing(2)
    box.addWidget(make_label(name, "muted"))
    box.addWidget(value)
    return frame


class AnalysisArea(QWidget):
    def __init__(self, window: MainWindow) -> None:
        super().__init__()
        self.main_window = window
        self.report: stats.DeckReport | None = None
        self.other: dict[str, Any] | None = None  # stored stats of the version to compare with
        self.revisions: list[history.Revision] = []
        self.sample: dict[str, Any] | None = None  # the live simulation, once started here
        self.key: tuple[str, int] | None = None
        self.wanted: int | None = None  # version to compare with once the history is read
        self.columns = 3
        self.stack = QStackedWidget()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.stack)

        # ---- the grid
        grid_page = QWidget()
        page = QVBoxLayout(grid_page)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(20, 16, 20, 12)
        head.setSpacing(12)
        self.title = make_label("", "h1")
        head.addWidget(self.title)
        head.addWidget(make_label("Confronta con", "muted"))
        self.compare = QComboBox()
        self.compare.setToolTip("Confronta con: mostra le differenze rispetto a un'altra versione.")
        self.compare.activated.connect(self.compare_changed)
        head.addWidget(self.compare)
        head.addStretch(1)
        head.addWidget(
            make_label(
                "Le cifre blu/arancio sono la differenza rispetto alla versione scelta", "muted"
            )
        )
        page.addLayout(head)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        holder = QWidget()
        self.grid = QGridLayout(holder)
        self.grid.setContentsMargins(20, 12, 20, 20)
        self.grid.setSpacing(16)
        scroll.setWidget(holder)
        page.addWidget(scroll, 1)
        self.stack.addWidget(grid_page)

        # ---- the full pages behind "Dettagli"
        detail_page = QWidget()
        detail = QVBoxLayout(detail_page)
        top = QHBoxLayout()
        top.addWidget(link("← Indietro", self.back, "Torna alla pagina con tutti i riquadri."))
        top.addStretch(1)
        detail.addLayout(top)
        self.details = QStackedWidget()
        detail.addWidget(self.details, 1)
        self.stack.addWidget(detail_page)
        self.overview = Overview(window)
        self.mana = Mana(window)
        self.simulation = Simulation(window)
        self.drain = Drain(window)
        self.combos = Combos(window)
        self.versions = Versions(window)
        self.edhrec = EdhrecPage(window)
        self.pages: list[DeckPage] = [
            self.overview,
            self.mana,
            self.simulation,
            self.drain,
            self.combos,
            self.versions,
            self.edhrec,
        ]
        for p in self.pages:
            self.details.addWidget(p)
        self.edhrec.loaded.connect(self.show_edhrec)
        self.simulation.sample.connect(self.live_sample)
        self.simulation.idle.connect(self.sim_idle)

        # ---- the boxes
        self.pillars_tile = Tile("Pilastri e power", lambda: self.open(self.overview))
        self.power = make_label()
        self.power.setStyleSheet("font-size: 34px; font-weight: 700")
        self.power_text = rich()
        power_row = QHBoxLayout()
        power_row.addWidget(self.power)
        power_row.addWidget(self.power_text, 1)
        self.pillars_tile.body.addLayout(power_row)
        self.pillar_values = {name: rich() for name in PILLARS}
        pillar_grid = QGridLayout()
        for i, name in enumerate(PILLARS):
            pillar_grid.addWidget(cell(name, self.pillar_values[name]), i // 2, i % 2)
        self.pillars_tile.body.addLayout(pillar_grid)
        self.why = rich()
        self.why.setObjectName("muted")
        self.pillars_tile.body.addWidget(self.why)

        self.mana_tile = Tile("Mana", lambda: self.open(self.mana))
        self.lands = rich()
        self.cost = rich()
        numbers = QHBoxLayout()
        numbers.addWidget(self.lands)
        numbers.addWidget(self.cost)
        self.mana_tile.body.addLayout(numbers)
        self.curve = Chart("")
        self.curve.setFixedHeight(110)
        self.mana_tile.body.addWidget(self.curve)
        self.sources = rich()
        self.mana_tile.body.addWidget(self.sources)

        self.sim_tile = Tile("Simulazione", lambda: self.open(self.simulation))
        run = QHBoxLayout()
        self.run_button = QPushButton()
        self.run_button.setObjectName("primary")
        self.run_button.setToolTip("Simula partite di prova con il mazzo e mostra le statistiche.")
        self.run_button.clicked.connect(self.run_simulation)
        run.addWidget(self.run_button)
        self.run_note = make_label("", "muted")
        self.run_note.setToolTip(
            'Numero di partite e seed della simulazione mostrata. "Personalizzata" = diversi dalle '
            "Impostazioni."
        )
        run.addWidget(self.run_note, 1)
        self.sim_tile.body.addLayout(run)
        self.sim_text = rich()
        self.sim_tile.body.addWidget(self.sim_text)
        self.sim_chart = Chart("")
        self.sim_chart.setFixedHeight(90)
        self.sim_tile.body.addWidget(self.sim_chart)
        self.sim_caption = make_label("", "muted")
        self.sim_tile.body.addWidget(self.sim_caption)

        self.drain_tile = Tile("Drain", lambda: self.open(self.drain))
        self.drain_value = rich()
        self.drain_tile.body.addWidget(self.drain_value)
        self.drain_chart = Chart("")
        self.drain_chart.setFixedHeight(90)
        self.drain_tile.body.addWidget(self.drain_chart)
        self.drain_sources = rich()
        self.drain_sources.setObjectName("muted")
        self.drain_tile.body.addWidget(self.drain_sources)

        self.spend_tile = Tile("Spesa per ruolo", None)
        self.spend_chart = Chart("")
        self.spend_chart.setFixedHeight(140)
        self.spend_chart.setToolTip(
            "Spesa delle carte del mazzo per ruolo principale (quello con intensità maggiore). "
            "Carte senza prezzo escluse."
        )
        self.spend_tile.body.addWidget(self.spend_chart)

        self.combo_tile = Tile("Combo", lambda: self.open(self.combos))
        self.combo_numbers = rich()
        self.combo_tile.body.addWidget(self.combo_numbers)
        self.combo_list = rich()
        self.combo_tile.body.addWidget(self.combo_list)
        self.combo_tile.body.addWidget(
            link(
                "Vedi tutte",
                lambda: self.open(self.combos),
                "Apre l'elenco di tutte le combo del mazzo.",
            )
        )

        self.edhrec_tile = Tile("EDHREC", lambda: self.open(self.edhrec))
        self.edhrec_text = rich()
        self.edhrec_tile.body.addWidget(self.edhrec_text)
        self.edhrec_tile.body.addWidget(
            link(
                "Apri",
                lambda: self.open(self.edhrec),
                "Apre l'elenco delle carte di EDHREC per il comandante.",
            )
        )

        self.history_tile = Tile("Storia delle versioni", lambda: self.open(self.versions))
        self.history_chart = Chart("")
        self.history_chart.setFixedHeight(110)
        self.history_tile.body.addWidget(self.history_chart)
        shown = QHBoxLayout()
        shown.addWidget(make_label("Mostra", "muted"))
        self.metric_box = QComboBox()
        self.metric_box.setToolTip("Quale misura mostrare nel grafico della storia delle versioni.")
        self.metric_box.addItems(HISTORY_METRICS)
        self.metric_box.currentIndexChanged.connect(self.draw_history)
        shown.addWidget(self.metric_box)
        shown.addStretch(1)
        self.history_tile.body.addLayout(shown)
        self.history_text = rich()
        self.history_tile.body.addWidget(self.history_text)

        self.tiles: list[Tile] = [
            self.pillars_tile,
            self.mana_tile,
            self.sim_tile,
            self.drain_tile,
            self.spend_tile,
            self.combo_tile,
            self.edhrec_tile,
            self.history_tile,
        ]
        self.relayout()
        self.reset_run_button()

    # ------------------------------------------------------------------ layout
    def relayout(self) -> None:
        columns = 3 if self.width() >= WIDE else 2
        for i, tile in enumerate(self.tiles):
            self.grid.addWidget(tile, i // columns, i % columns)
        for c in range(3):
            self.grid.setColumnStretch(c, 1 if c < columns else 0)
        self.columns = columns

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        if (3 if self.width() >= WIDE else 2) != self.columns:
            self.relayout()

    def open(self, page: DeckPage) -> None:
        """Replace the grid with the full page of a box."""
        self.details.setCurrentWidget(page)
        self.stack.setCurrentIndex(1)
        if self.key and not (page is self.edhrec and self.edhrec.is_loaded(self.key)):
            page.load(*self.key)

    def refresh_edhrec(self) -> None:
        """New data were downloaded: read the EDHREC cards again (page and box)."""
        self.edhrec.loaded_key = None
        if self.key:
            self.edhrec.load(*self.key)

    def back(self) -> None:
        self.stack.setCurrentIndex(0)

    def cancel_jobs(self) -> None:
        for p in self.pages:
            self.main_window.jobs.cancel(p.title)
        for key in ("history", "compare"):
            self.main_window.jobs.cancel(key)

    # ------------------------------------------------------------------ data
    def load(self, name: str, version: int) -> None:
        key = (name, version)
        if key != self.key:
            self.key = key
            self.other = None
            self.sample = None
            self.report = None
            self.back()
            self.simulation.load(name, version)
            self.reset_run_button()
            shared = self.main_window.report
            if shared is not None:
                self.show_report(shared)
            self.edhrec.load(name, version)  # fills the page, and the box through ``loaded``
            self.main_window.jobs.start(
                "history",
                "Storia delle versioni",
                lambda s, p, c: history.revisions(s, name, p, c),
                self.show_history,
            )
        elif self.stack.currentIndex() == 1:
            page = self.details.currentWidget()
            if isinstance(page, DeckPage):
                page.load(name, version)

    def show_edhrec(self, view: edhrec.EdhrecView) -> None:
        """The box: the 5 most played cards the deck does not have."""
        if not view.has_data:
            self.edhrec_text.setText("Nessun dato EDHREC per questo comandante.")
            return
        top = edhrec.top_missing(view, 5)
        lines = [f"{escape(r.name)} · {r.inclusion:.0%}" for r in top]
        self.edhrec_text.setText(
            "<b>Le 5 più giocate che non hai</b><br>" + ("<br>".join(lines) or "Le hai tutte.")
        )

    def show_report(self, report: stats.DeckReport) -> None:
        if self.key == (report.deck.name, report.deck.version):
            self.report = report
            self.draw()

    def show_history(self, rows: list[history.Revision]) -> None:
        self.revisions = rows
        current = self.key[1] if self.key else 0
        older = sorted((r.meta.version for r in rows if r.meta.version < current), reverse=True)
        newer = sorted(r.meta.version for r in rows if r.meta.version > current)
        self.compare.blockSignals(True)
        self.compare.clear()
        for v in (*older, *newer):
            meta = next(r.meta for r in rows if r.meta.version == v)
            self.compare.addItem(f"v{v} · {meta.created_at[5:10].replace('-', '/')}", v)
        self.compare.addItem("nessuna", None)
        wanted, self.wanted = self.wanted, None  # a version asked for from the library menu
        index = self.compare.findData(wanted) if wanted is not None else -1
        self.compare.setCurrentIndex(index if index >= 0 else (0 if older else len(newer)))
        self.compare.blockSignals(False)
        self.draw_history()
        self.compare_changed()

    def compare_with(self, version: int) -> None:
        """Compare the open version with ``version`` (also while the history is being read)."""
        index = self.compare.findData(version)
        if index >= 0:
            self.compare.setCurrentIndex(index)
            self.compare_changed()
        else:
            self.wanted = version

    def compare_changed(self, _index: int = 0) -> None:
        version = self.compare.currentData()
        self.main_window.jobs.cancel("compare")
        if version is None or self.key is None:
            self.other = None
            self.draw()
            return
        name = self.key[0]
        self.main_window.jobs.start(
            "compare",
            "Versione da confrontare",
            lambda s, p, c: history.version_stats(s, name, version),
            self.show_other,
        )

    def show_other(self, payload: dict[str, Any]) -> None:
        self.other = payload
        self.draw()

    # ------------------------------------------------------------------ the simulation box
    def run_simulation(self) -> None:
        self.run_button.setEnabled(False)
        self.sample = None
        self.simulation.start()

    def use_sim_settings(self, games: int, seed: int) -> None:
        """New defaults from Impostazioni: the "Simula N partite" button runs N at once."""
        gui = self.main_window.require_library().gui
        self.simulation.games.setRange(gui.min_games, gui.max_games)
        self.simulation.games.setValue(games)
        self.simulation.seed.setValue(seed)
        self.reset_run_button()

    def reset_run_button(self) -> None:
        games = self.simulation.games.value()
        self.run_button.setText(f"Simula {games} partite" if games else "Simula")
        self.run_button.setEnabled(True)

    def sim_idle(self) -> None:
        self.reset_run_button()

    def live_sample(self, generation: int, sample: live.SimStats) -> None:
        self.sample = asdict(sample)
        self.render_simulation()

    # ------------------------------------------------------------------ rendering
    def draw(self) -> None:
        r = self.report
        if r is None:
            return
        self.title.setText(
            f"{', '.join(e.card.name for e in r.deck.entries if e.board == 'commander')} "
            f"· v{r.deck.version}"
        )
        p, o = r.payload, self.other
        self.power.setText(comma(float(p["power"])))
        self.power_text.setText(
            "power · bracket "
            + str(p["bracket"])
            + change(diff(float(p["power"]), None if o is None else float(o["power"])))
        )
        for name in PILLARS:
            old = None if o is None else float(o["pillars"][name])
            self.pillar_values[name].setText(
                f"<span style='font-size: 20px; font-weight: 600'>{p['pillars'][name]:.0f}</span>"
                + change(diff(float(p["pillars"][name]), old))
            )
        limits = [
            f"{'minimo' if d['kind'] == 'floor' else 'tetto'} {d['value']:g} ({d['label_it']})"
            for d in p["drivers"]
            if d["kind"] in ("floor", "cap")
        ]
        self.why.setText(
            f"Perché {p['power']:.1f}: " + "; ".join(limits) + f". Senza: {p['power_base']:.1f}."
            if limits
            else f"Nessun minimo né tetto: base {p['power_base']:.1f}."
        )
        b = r.analysis.report.base
        lands = b.lands
        old_lands = None if o is None else float(o["lands"]["land_count"])
        old_cost = None if o is None else float(o["curve"]["avg_mv"])
        self.lands.setText(
            f"Terre<br><span style='font-size: 20px; font-weight: 600'>{lands.land_count:g}</span>"
            + change(diff(lands.land_count, old_lands), 0, better=True)
            + f" <span style='font-size: 12px'>consigliate {lands.l_rec:.0f}</span>"
        )
        self.cost.setText(
            "Costo medio<br><span style='font-size: 20px; font-weight: 600'>"
            f"{comma(b.curve.avg_mv, 2)}</span>"
            + change(diff(b.curve.avg_mv, old_cost), 2, better=False)
        )
        hist = b.curve.histogram
        self.curve.bars([str(i) for i in range(len(hist) - 1)] + ["7+"], hist)
        recommended = b.castability.recommended_sources
        self.sources.setText(
            " · ".join(
                f"Fonti {c} <b>{lands.sources.get(c, 0):g}</b> (consigliate "
                f"{min(rec.values())}–{max(rec.values())})"
                for c, rec in recommended.items()
            )
        )
        self.render_simulation()
        d = r.analysis.report.drain
        now = last_value(d.drain_round)
        old_drain = None if o is None else last_value(o["drain"]["drain_round"])
        self.drain_value.setText(
            f"<span style='font-size: 20px; font-weight: 600'>{comma(now or 0.0, 2)}</span>"
            + change(diff(now, old_drain), 2)
            + " <span style='font-size: 12px'>PV persi dal tavolo per giro, a regime</span>"
        )
        self.drain_chart.bars([f"T{t}" for t in d.drain_round], list(d.drain_round.values()))
        self.drain_sources.setText("Fonti principali: " + ", ".join(n for n, _ in d.sources[:4]))
        rows = stats.spend_by_role(r)
        if rows:
            rows.reverse()
            labels = [role_label(code) if code else "Altro" for code, _ in rows]
            values = [cents / 100 for _, cents in rows]
            self.spend_chart.bars(labels, values, True)
            spend_bar_px = self.main_window.require_library().gui.spend_bar_px
            self.spend_chart.setFixedHeight(max(140, spend_bar_px * len(rows) + 40))
        else:
            self.spend_chart.clear()
            self.spend_chart.setFixedHeight(140)
        complete = list(r.analysis.context.complete)
        near = list(r.analysis.context.near)
        old_complete = None if o is None else float(o["combos"]["combos_complete"])
        self.combo_numbers.setText(
            f"<span style='font-size: 20px; font-weight: 600'>{len(complete)}</span>"
            + change(diff(len(complete), old_complete), 0)
            + " complete nel mazzo &nbsp;&nbsp; "
            f"<span style='font-size: 20px; font-weight: 600'>{len(near)}</span> "
            "a una carta (nei colori)"
        )
        self.combo_list.setText(
            "<br>".join("• " + " + ".join(v.pieces) for v in complete[:3])
            or "Nessuna combo completa."
        )
        self.draw_history()

    def render_simulation(self) -> None:
        r = self.report
        sim = self.sample or (None if r is None else r.payload.get("sim"))
        if not sim:
            self.sim_text.setText("Avvia la simulazione per vedere le stime.")
            self.sim_chart.clear()
            self.sim_caption.clear()
            self.run_note.setText("")
            return
        cast = sim["commander_cast_turn"]["p_by_turn"]
        by_t4 = turn(cast, 4)
        combo = turn(sim["p_combo_by_turn"], 8)
        lines = [
            f"Tieni la mano a 7: <b>{sim['keep7_rate']:.0%}</b>",
            f"Mulligan (in media): <b>{sim['avg_mulligans']:.2f}</b>",
            f"Senza terre (screw): <b>{sim['screw_rate']:.1%}</b>",
            f"Troppe terre (flood): <b>{sim['flood_rate']:.1%}</b>",
        ]
        if by_t4 is not None:
            lines.append(f"Comandante entro T4: <b>{by_t4:.0%}</b>")
        if combo is not None:
            lines.append(f"Combo entro T8: <b>{combo:.0%}</b>")
        self.sim_text.setText("<br>".join(lines))
        previous = 0.0
        values: list[float] = []
        for t in sorted(cast, key=int):
            values.append(cast[t] - previous)
            previous = cast[t]
        self.sim_chart.bars([f"T{t}" for t in sorted(cast, key=int)], values)
        self.sim_caption.setText("Turno in cui il comandante entra in campo")
        prefs = self.main_window.require_library().settings.sim
        self.run_note.setText(sim_note(sim, prefs.n_games_default, prefs.seed))

    def draw_history(self) -> None:
        rows = self.revisions
        if not rows:
            self.history_chart.clear()
            self.history_text.clear()
            return
        metric = self.metric_box.currentText()

        def value(rev: history.Revision) -> float:
            if metric == "Power":
                return rev.meta.power or 0.0
            if metric == "Prezzo":
                return rev.meta.price_cents / 100
            return float(rev.pillars.get(metric, 0.0))

        self.history_chart.bars([f"v{r.meta.version}" for r in rows], [value(r) for r in rows])
        current = self.key[1] if self.key else rows[-1].meta.version
        now = next((r for r in rows if r.meta.version == current), rows[-1])
        before = [r for r in rows if r.meta.version < now.meta.version]
        text = f"v{now.meta.version}: «{now.meta.note}»"
        if before:
            cents = now.meta.price_cents - before[-1].meta.price_cents
            text += f" · {'+' if cents > 0 else '−' if cents < 0 else '±'}{euro(abs(cents))}"
        self.history_text.setText(text)
        self.history_chart.setToolTip("Altezza = " + metric)
