"""The "Stato del mazzo" column shown next to the Mazzo and Suggerimenti areas (tavola 1)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from mtgtool.gui.charts import Chart
from mtgtool.gui.labels import BANNED_TIP
from mtgtool.gui.notice import names
from mtgtool.gui.theme import delta_color, delta_text, tones
from mtgtool.gui.widgets import euro
from mtgtool.services import goals, stats

PILLARS = ("Consistency", "Efficiency", "Interaction", "Win")
PANEL_WIDTH = 320


@dataclass(frozen=True, slots=True)
class PanelDelta:
    """Difference of the deck with some pending changes / chosen suggestions, against its base."""

    power: float | None = None
    pillars: Mapping[str, float] = field(default_factory=dict)
    price_cents: int | None = None


def comma(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def profile_text(label: str) -> str:
    """ "Profilo: Gioco (it, en · ≥ SP · no foil)": the label starts with "profilo " already."""
    return f"Profilo: {label.removeprefix('profilo ')}"


def make_label(text: str = "", name: str = "") -> QLabel:
    label = QLabel(text)
    if name:
        label.setObjectName(name)
    return label


def separator() -> QFrame:
    line = QFrame()
    line.setObjectName("sep")
    return line


def span(text: str, color: str, style: str = "") -> str:
    return f'<span style="color: {color}; {style}">{text}</span>'


class StatusPanel(QFrame):
    """Power, the four pillars, goals, price and mana curve of the open version.

    ``show_delta`` writes, next to each number, how much it changes; without a delta nothing is
    written next to the numbers.
    """

    profile_requested = Signal()
    goals_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("statuspanel")
        self.setFixedWidth(PANEL_WIDTH)
        self.power = 0.0
        self.pillars: dict[str, float] = {}
        self.price_cents = 0
        self.delta: PanelDelta | None = None
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 16, 16, 16)
        box.setSpacing(12)
        self.caption = make_label("STATO DEL MAZZO", "caption")
        box.addWidget(self.caption)
        head = QHBoxLayout()
        self.power_label = make_label()
        self.power_label.setStyleSheet("font-size: 40px; font-weight: 700")
        head.addWidget(self.power_label)
        head.addWidget(make_label("power", "muted"))
        head.addStretch(1)
        self.power_delta = make_label()
        self.power_delta.setTextFormat(Qt.TextFormat.RichText)
        head.addWidget(self.power_delta)
        box.addLayout(head)
        self.reason = make_label("", "muted")
        self.reason.setWordWrap(True)
        box.addWidget(self.reason)
        self.bars: dict[str, QProgressBar] = {}
        self.values: dict[str, QLabel] = {}
        for name in PILLARS:
            line = QHBoxLayout()
            line.addWidget(QLabel(name))
            line.addStretch(1)
            value = make_label()
            value.setTextFormat(Qt.TextFormat.RichText)
            self.values[name] = value
            line.addWidget(value)
            bar = QProgressBar()
            bar.setObjectName("bar6")
            bar.setRange(0, 100)
            bar.setTextVisible(False)
            self.bars[name] = bar
            column = QVBoxLayout()
            column.setSpacing(4)
            column.addLayout(line)
            column.addWidget(bar)
            box.addLayout(column)
        self.banned = make_label()
        self.banned.setTextFormat(Qt.TextFormat.RichText)
        self.banned.setWordWrap(True)
        self.banned.setToolTip(BANNED_TIP)
        self.banned.hide()
        box.addWidget(self.banned)
        box.addWidget(separator())
        goals_head = QHBoxLayout()
        title = QLabel("Obiettivi")
        title.setStyleSheet("font-weight: 600")
        goals_head.addWidget(title)
        goals_head.addStretch(1)
        self.goals_edit = QPushButton("modifica")
        self.goals_edit.setObjectName("link")
        self.goals_edit.setToolTip("Modifica gli obiettivi di questo mazzo.")
        self.goals_edit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.goals_edit.clicked.connect(lambda: self.goals_requested.emit())
        goals_head.addWidget(self.goals_edit)
        box.addLayout(goals_head)
        self.goals_rows = QVBoxLayout()  # one line per goal: dot, name and band, value
        self.goals_rows.setSpacing(4)
        box.addLayout(self.goals_rows)
        self.goals = QPushButton("Nessun obiettivo — imposta")
        self.goals.setObjectName("link")
        self.goals.setToolTip("Scegli gli obiettivi di questo mazzo: stile di gioco e traguardi.")
        self.goals.setCursor(Qt.CursorShape.PointingHandCursor)
        self.goals.clicked.connect(lambda: self.goals_requested.emit())
        box.addWidget(self.goals, 0, Qt.AlignmentFlag.AlignLeft)
        self.show_goals([])
        box.addWidget(separator())
        price = QHBoxLayout()
        price_title = QLabel("Prezzo")
        price_title.setStyleSheet("font-weight: 600")
        price.addWidget(price_title)
        price.addStretch(1)
        self.price_label = make_label()
        self.price_label.setTextFormat(Qt.TextFormat.RichText)
        price.addWidget(self.price_label)
        box.addLayout(price)
        profile = QHBoxLayout()
        self.profile = make_label("", "muted")
        self.profile.setWordWrap(True)
        profile.addWidget(self.profile, 1)
        change = QPushButton("cambia")
        change.setObjectName("link")
        change.setToolTip("Cambia il profilo d'acquisto (Impostazioni › Profili d'acquisto).")
        change.setCursor(Qt.CursorShape.PointingHandCursor)
        change.clicked.connect(lambda: self.profile_requested.emit())
        profile.addWidget(change)
        box.addLayout(profile)
        self.missing = make_label("", "muted")
        self.missing.setWordWrap(True)
        box.addWidget(self.missing)
        box.addWidget(separator())
        curve_title = QLabel("Curva di mana")
        curve_title.setStyleSheet("font-weight: 600")
        box.addWidget(curve_title)
        self.curve = Chart("")
        self.curve.setFixedHeight(120)
        box.addWidget(self.curve)
        box.addStretch(1)
        self.draw()

    def show_goals(self, statuses: Sequence[goals.GoalStatus]) -> None:
        """The deck's goals with a traffic light: blue inside, orange outside, grey unknown."""
        while self.goals_rows.count():
            item = self.goals_rows.takeAt(0)
            if item is not None and (widget := item.widget()) is not None:
                widget.deleteLater()
        t = tones()
        colors = {"ok": t.better, "off": t.worse, "unknown": t.muted}
        for s in statuses:
            line = QWidget()
            row = QHBoxLayout(line)
            row.setContentsMargins(0, 0, 0, 0)
            band = goals.band_text(s.metric, s.lo, s.hi)
            text = make_label(f"{s.label} {band}")
            text.setWordWrap(True)
            text.setToolTip(
                f"Fascia ideale {band}. Valore ora: {goals.value_text(s.metric, s.value)}"
            )
            dot = make_label(span("●", colors[s.state]))
            dot.setTextFormat(Qt.TextFormat.RichText)
            row.addWidget(dot, 0)
            row.addWidget(text, 1)
            row.addWidget(make_label(goals.value_text(s.metric, s.value), "muted"), 0)
            self.goals_rows.addWidget(line)
        self.goals.setVisible(not statuses)
        self.goals_edit.setVisible(bool(statuses))

    def set_caption(self, text: str) -> None:
        self.caption.setText(text.upper())

    def clear(self) -> None:
        self.power, self.pillars, self.price_cents, self.delta = 0.0, {}, 0, None
        self.reason.clear()
        self.profile.clear()
        self.missing.clear()
        self.curve.clear()
        self.draw()

    def show_report(self, report: stats.DeckReport) -> None:
        payload = report.payload
        self.power = float(payload["power"])
        self.pillars = {k: float(v) for k, v in dict(payload["pillars"]).items()}
        self.price_cents = int(payload["price_total_cents"])
        self.delta = None
        limits = []
        for driver in payload["drivers"]:
            if driver["kind"] in ("floor", "cap"):
                word = "Minimo" if driver["kind"] == "floor" else "Tetto"
                limits.append(f"{word} {driver['value']:g}: {driver['label_it']}.")
        self.reason.setText(" ".join(limits))
        self.profile.setText(profile_text(report.profile_label))
        banned = report.banned
        self.banned.setVisible(bool(banned))
        if banned:
            many = "carte bandite" if len(banned) != 1 else "carta bandita"
            text = f"⚠ {len(banned)} {many}: {names(banned)}"
            self.banned.setText(span(text, tones().worse))
        missing = list(payload["price_missing"])
        self.missing.setText(f"{len(missing)} carte senza prezzo" if missing else "")
        hist = report.analysis.report.base.curve.histogram
        self.curve.bars([str(i) for i in range(len(hist) - 1)] + ["7+"], hist)
        self.draw()

    def show_delta(self, delta: PanelDelta | None) -> None:
        """Show how the deck changes (``None``: no numbers next to the values)."""
        self.delta = delta
        self.draw()

    def draw(self) -> None:
        d = self.delta
        known = bool(self.pillars)
        self.power_label.setText(comma(self.power) if known else "—")
        self.power_delta.setText(
            ""
            if d is None or d.power is None
            else span(delta_text(d.power), delta_color(d.power), "font-weight: 600")
        )
        for name in PILLARS:
            value = self.pillars.get(name)
            if value is None:
                self.values[name].setText("—")
                self.bars[name].setValue(0)
                continue
            extra = ""
            if d is not None and name in d.pillars:
                extra = " " + span(delta_text(d.pillars[name]), delta_color(d.pillars[name]))
            self.values[name].setText(f"{value:.0f}{extra}")
            self.bars[name].setValue(round(value))
        extra = ""
        if d is not None and d.price_cents is not None:
            euros = d.price_cents / 100
            extra = " " + span(delta_text(euros, 2), delta_color(euros, 2, higher_is_better=False))
        self.price_label.setText(f"<b>{euro(self.price_cents) if known else '—'}</b>{extra}")


def panel_delta(old: Mapping[str, object], new: Mapping[str, object]) -> PanelDelta:
    """The difference between two stored stats (``new`` minus ``old``)."""
    old_pillars, new_pillars = dict(old["pillars"]), dict(new["pillars"])  # type: ignore[call-overload]
    return PanelDelta(
        power=float(new["power"]) - float(old["power"]),  # type: ignore[arg-type]
        pillars={k: float(new_pillars[k]) - float(old_pillars[k]) for k in PILLARS},
        price_cents=int(new["price_total_cents"]) - int(old["price_total_cents"]),  # type: ignore[call-overload]
    )
