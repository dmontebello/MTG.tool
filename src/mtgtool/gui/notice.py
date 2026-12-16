"""The notice bar of the start-up check: new cards or ban changes on Scryfall (docs/11 §5.17).

It only tells; downloading starts when the user clicks "Aggiorna carte".
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from mtgtool.gui.widgets import button
from mtgtool.services.updates import UpdateCheck

MAX_NAMES = 3
TIP = "Su Scryfall ci sono novità rispetto ai tuoi dati: nessun download parte senza il tuo clic."


def names(found: tuple[str, ...]) -> str:
    """Up to three names, then "e altre N"."""
    text = ", ".join(found[:MAX_NAMES])
    return text + (f" e altre {len(found) - MAX_NAMES}" if len(found) > MAX_NAMES else "")


def news(n: int) -> str:
    return f"{n} carte nuove" if n != 1 else "1 carta nuova"


def notice_text(check: UpdateCheck) -> str:
    """ "Su Scryfall ci sono 12 carte nuove e 2 cambi di ban (bandite: …)." """
    if check.local_banned == 0 and check.newly_banned:  # a database from before S08
        late = "I tuoi dati non segnano ancora le carte bandite: aggiorna le carte per vederle."
        if check.new_cards:
            return f"Su Scryfall ci sono {news(check.new_cards)}. {late}"
        return late
    parts = []
    if check.new_cards:
        parts.append(news(check.new_cards))
    changes = len(check.newly_banned) + len(check.unbanned)
    if changes:
        parts.append(f"{changes} cambi di ban" if changes != 1 else "1 cambio di ban")
    text = "Su Scryfall ci sono " + " e ".join(parts)
    details = []
    if check.newly_banned:
        details.append(f"bandite: {names(check.newly_banned)}")
    if check.unbanned:
        details.append(f"non più bandite: {names(check.unbanned)}")
    return text + (f" ({'; '.join(details)})" if details else "") + "."


class NoticeBar(QFrame):
    update_requested = Signal()
    later_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("notice")
        self.setToolTip(TIP)
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 8, 16, 8)
        self.text = QLabel()
        self.text.setWordWrap(True)
        row.addWidget(self.text, 1)
        self.update_button = button(
            "Aggiorna carte",
            self.update_requested.emit,
            "Scarica le carte da Scryfall (come «Aggiorna dati», solo le carte).",
        )
        self.update_button.setObjectName("primary")
        self.later_button = button(
            "Più tardi",
            self.later_requested.emit,
            "Chiude l'avviso: non lo rivedi finché le novità sono le stesse.",
        )
        row.addWidget(self.update_button)
        row.addWidget(self.later_button)
        self.hide()

    def show_check(self, check: UpdateCheck) -> None:
        self.text.setText(notice_text(check))
        self.show()
