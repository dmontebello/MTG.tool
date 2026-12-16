"""Dialog "Obiettivi del mazzo" (tavola 4): playstyle tags and goal bands, chosen by the user.

Nothing is switched on for the user (AGENTS.md rule 9): the tags start as saved, the tags that fit
the EDHREC theme are only shown, and the goals a tag proposes appear as rows the user can change
or remove before pressing "Salva obiettivi".
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from mtgtool.gui.theme import tones
from mtgtool.gui.widgets import button
from mtgtool.metrics.goals import REGISTRY, Goal, from_shown, to_shown
from mtgtool.services import goals

WIDTH = 560
TAG_COLUMNS = 5
STATE_COLORS = {"ok": "better", "off": "worse", "unknown": "muted"}


def parse_end(metric: str, text: str) -> float | None:
    """The stored value of what the user typed in a band end (empty = open)."""
    text = text.strip().replace(",", ".")
    return from_shown(metric, float(text)) if text else None


def end_text(metric: str, value: float | None) -> str:
    return "" if value is None else goals.number_text(to_shown(metric, value))


class GoalRow:
    """One goal: dot, name, min, max, the number the version has now and a remove button."""

    def __init__(self, goal: Goal, view: goals.GoalsView) -> None:
        self.metric = goal.metric
        self.view = view
        status = view.status(Goal(goal.metric, None, None))
        self.dot = QLabel("●")
        self.name = QLabel(status.label)
        self.lo = QLineEdit(end_text(goal.metric, goal.lo))
        self.hi = QLineEdit(end_text(goal.metric, goal.hi))
        for edit in (self.lo, self.hi):
            edit.setPlaceholderText("—")
            edit.setFixedWidth(64)
            edit.setAlignment(Qt.AlignmentFlag.AlignRight)
        unit = REGISTRY[goal.metric].unit
        hint = f"Valori in {unit}." if unit else "Numeri, anche con la virgola."
        self.lo.setToolTip(f"Minimo ideale (vuoto = nessun minimo). {hint}")
        self.hi.setToolTip(f"Massimo ideale (vuoto = nessun massimo). {hint}")
        self.now = QLabel(goals.value_text(goal.metric, status.value))
        self.now.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.remove = QPushButton("✕")
        self.remove.setObjectName("ghost")
        self.remove.setFixedWidth(28)
        self.remove.setToolTip("Togli questo traguardo")
        self.widgets: tuple[QWidget, ...] = (
            self.dot,
            self.name,
            self.lo,
            self.hi,
            self.now,
            self.remove,
        )
        for edit in (self.lo, self.hi):
            edit.textChanged.connect(self.recolor)
        self.recolor()

    def goal(self) -> Goal | None:
        """The goal as typed, or ``None`` when a number cannot be read or both ends are empty."""
        try:
            lo, hi = parse_end(self.metric, self.lo.text()), parse_end(self.metric, self.hi.text())
        except ValueError:
            return None
        if (lo is None and hi is None) or (lo is not None and hi is not None and lo > hi):
            return None
        return Goal(self.metric, lo, hi)

    def recolor(self) -> None:
        """The dot says whether the version is inside the band that is typed now."""
        goal = self.goal()
        t = tones()
        state = self.view.status(goal).state if goal else "unknown"
        color = getattr(t, STATE_COLORS[state])
        self.dot.setStyleSheet(f"color: {color}")
        bad = goal is None and bool(self.lo.text().strip() or self.hi.text().strip())
        for edit in (self.lo, self.hi):
            edit.setStyleSheet(f"border: 1px solid {t.worse}" if bad else "")


class GoalsDialog(QDialog):
    """Tags as buttons that switch on and off, goals with their band and today's value."""

    saved = Signal(list, list)  # tag keys, goals

    def __init__(self, window: QWidget, name: str, view: goals.GoalsView) -> None:
        super().__init__(window)
        self.name = name
        self.view = view
        self.rows: list[GoalRow] = []
        self.setWindowTitle("Obiettivi del mazzo")
        self.setFixedWidth(WIDTH)
        box = QVBoxLayout(self)
        box.setSpacing(12)
        title = QLabel(f"Obiettivi di {view.commander}")
        title.setStyleSheet("font-size: 17px; font-weight: 600")
        box.addWidget(title)
        box.addWidget(
            self.muted(
                "Dicono al tool che cosa è «meglio» per questo mazzo. Li scegli tu; servono ai "
                "semafori dello Stato e ai Suggerimenti."
            )
        )
        box.addWidget(self.section("Come deve girare"))
        grid = QGridLayout()
        grid.setSpacing(6)
        self.tags: dict[str, QPushButton] = {}
        for i, style in enumerate(view.styles):
            tag = QPushButton(style.label)
            tag.setObjectName("tag")
            tag.setCheckable(True)
            tag.setChecked(style.key in view.saved.playstyles)
            tag.setToolTip(f"Attiva o disattiva lo stile «{style.label}» per questo mazzo.")
            tag.toggled.connect(lambda on, key=style.key: self.toggled(key, on))
            self.tags[style.key] = tag
            grid.addWidget(tag, i // TAG_COLUMNS, i % TAG_COLUMNS)
        box.addLayout(grid)
        labels = {s.key: s.label for s in view.styles}
        self.proposed = self.muted(
            "Proposti dal tema EDHREC: "
            + ", ".join(labels[k] for k in view.proposed)
            + " (non attivati: decidi tu)"
        )
        self.proposed.setVisible(bool(view.proposed))
        box.addWidget(self.proposed)
        box.addWidget(self.section("Traguardi (fascia ideale)"))
        self.table = QGridLayout()
        self.table.setHorizontalSpacing(8)
        self.table.setColumnStretch(1, 1)
        for column, text in enumerate(("", "Metrica", "min", "max", "ora", "")):
            head = self.muted(text)
            if column in (2, 3, 4):
                head.setAlignment(Qt.AlignmentFlag.AlignRight)
            self.table.addWidget(head, 0, column)
        box.addLayout(self.table)
        self.add_button = QPushButton("+ Aggiungi traguardo")
        self.add_button.setObjectName("link")
        self.add_button.setToolTip("Aggiunge un traguardo (una metrica con la sua fascia ideale).")
        self.add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_button.clicked.connect(self.add_menu)
        box.addWidget(self.add_button, 0, Qt.AlignmentFlag.AlignLeft)
        box.addWidget(
            self.muted(
                "Sopra il «max» una metrica non dà più punti: es. drain oltre 9 non conta, i "
                "cambi vanno su ciò che manca."
            )
        )
        self.error = self.muted("")
        self.error.setStyleSheet(f"color: {tones().worse}")
        box.addWidget(self.error)
        line = QHBoxLayout()
        line.addStretch(1)
        self.cancel_button = button(
            "Annulla", self.reject, "Chiude la finestra senza salvare gli obiettivi."
        )
        self.save_button = button(
            "Salva obiettivi",
            self.save,
            "Memorizza gli obiettivi di questo mazzo (non crea versioni).",
        )
        self.save_button.setObjectName("primary")
        line.addWidget(self.cancel_button)
        line.addWidget(self.save_button)
        box.addLayout(line)
        for goal in view.saved.goals:
            self.add_row(goal)
        self.refresh()

    @staticmethod
    def muted(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("muted")
        label.setWordWrap(True)
        return label

    @staticmethod
    def section(text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet("font-weight: 600")
        return label

    # ------------------------------------------------------------------ rows
    def used(self) -> set[str]:
        return {row.metric for row in self.rows}

    def add_row(self, goal: Goal) -> None:
        row = GoalRow(goal, self.view)
        self.rows.append(row)
        index = len(self.rows)
        for column, widget in enumerate(row.widgets):
            self.table.addWidget(widget, index, column)
        row.remove.clicked.connect(lambda: self.remove_row(row))
        self.refresh()

    def remove_row(self, row: GoalRow) -> None:
        self.rows.remove(row)
        for widget in row.widgets:
            self.table.removeWidget(widget)
            widget.deleteLater()
        for index, other in enumerate(self.rows, start=1):  # close the gap
            for column, widget in enumerate(other.widgets):
                self.table.addWidget(widget, index, column)
        self.refresh()

    def add_menu(self) -> None:
        menu = QMenu(self)
        for key, metric in REGISTRY.items():
            if key in self.used():
                continue
            label = metric.label.replace("{commander}", self.view.commander.split(",")[0])
            menu.addAction(label).triggered.connect(lambda checked=False, k=key: self.add_empty(k))
        menu.exec(self.add_button.mapToGlobal(self.add_button.rect().bottomLeft()))

    def add_empty(self, metric: str) -> None:
        """A new goal with an empty band: the user fills it in (nothing is proposed for them)."""
        self.add_row(Goal(metric))

    def toggled(self, key: str, on: bool) -> None:
        """Switching a tag ON proposes its goals as rows; they can be changed or removed."""
        if not on:
            return
        style = next(s for s in self.view.styles if s.key == key)
        for goal in style.default_goals:
            if goal.metric not in self.used():
                self.add_row(goal)

    def refresh(self) -> None:
        self.add_button.setEnabled(len(self.used()) < len(REGISTRY))

    # ------------------------------------------------------------------ saving
    def chosen_tags(self) -> list[str]:
        return [key for key, tag in self.tags.items() if tag.isChecked()]

    def chosen_goals(self) -> list[Goal] | None:
        """The goals as typed; ``None`` (with the reason shown) if one cannot be saved."""
        result: list[Goal] = []
        for row in self.rows:
            goal = row.goal()
            if goal is None:
                label = row.name.text()
                self.error.setText(
                    f"«{label}»: scrivi un minimo e/o un massimo (numeri, minimo ≤ massimo)."
                )
                return None
            result.append(goal)
        return result

    def save(self) -> None:
        chosen = self.chosen_goals()
        if chosen is None:
            return
        self.saved.emit(self.chosen_tags(), chosen)
        self.accept()
