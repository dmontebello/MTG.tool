"""The bar at the top: the three work areas and the actions that are always at hand."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QLabel, QMenu, QPushButton

from mtgtool.gui.theme import tones

AREAS = ("Mazzo", "Analisi", "Suggerimenti")
UPDATE_TIP = "Scarica carte, prezzi e combo aggiornati."
HEIGHT = 56


class TopBar(QFrame):
    area_selected = Signal(int)

    def __init__(
        self,
        import_deck: Callable[[], object],
        update_data: Callable[[], object],
        settings: Callable[[], object],
        guide: Callable[[], object],
        news: Callable[[], object],
        about: Callable[[], object],
    ) -> None:
        super().__init__()
        self.setObjectName("topbar")
        self.setFixedHeight(HEIGHT)
        box = QHBoxLayout(self)
        box.setContentsMargins(20, 0, 20, 0)
        box.setSpacing(4)
        self.brand = QLabel()
        self.brand.setObjectName("brand")
        self.brand.setTextFormat(Qt.TextFormat.RichText)
        box.addWidget(self.brand)
        box.addSpacing(20)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.areas: list[QPushButton] = []
        for i, name in enumerate(AREAS):
            b = QPushButton(name)
            b.setObjectName("area")
            b.setCheckable(True)
            b.setToolTip(f"{name} (Ctrl+{i + 1})")
            b.clicked.connect(lambda checked=False, index=i: self.area_selected.emit(index))
            self.group.addButton(b, i)
            self.areas.append(b)
            box.addWidget(b)
        self.areas[0].setChecked(True)
        box.addStretch(1)
        self.update_button = self.action("Aggiorna dati", update_data, UPDATE_TIP)
        for text, handler, tip in (
            (
                "Importa da Moxfield",
                import_deck,
                "Importa un mazzo incollando l'export di Moxfield.",
            ),
            ("Aggiorna dati", None, ""),
            ("Impostazioni", settings, "Apre le impostazioni: dati, CardTrader, profili, aspetto."),
        ):
            if handler is None:
                box.addWidget(self.update_button)
            else:
                box.addWidget(self.action(text, handler, tip))
        self.help_button = QPushButton("? Aiuto")  # the only Aiuto: the F1 shortcut is the window's
        self.help_button.setObjectName("bar")
        self.help_button.setToolTip("Guida utente, novità e informazioni su MTGtool.")
        self.help_menu = QMenu(self.help_button)
        self.help_menu.addAction("Guida utente (F1)").triggered.connect(lambda: guide())
        self.help_menu.addAction("Novità").triggered.connect(lambda: news())
        self.help_menu.addAction("Informazioni su MTGtool").triggered.connect(lambda: about())
        self.help_button.setMenu(self.help_menu)
        box.addWidget(self.help_button)
        self.restyle()

    @staticmethod
    def action(text: str, handler: Callable[[], object], tip: str = "") -> QPushButton:
        b = QPushButton(text)
        if tip:
            b.setToolTip(tip)
        b.setObjectName("bar")
        b.clicked.connect(lambda: handler())
        return b

    def restyle(self) -> None:
        self.brand.setText(
            "<span style='font-size: 16px'>MTG"
            f"<span style='color: {tones().accent}'>tool</span></span>"
        )

    def select(self, index: int) -> None:
        self.areas[index].setChecked(True)

    def set_stale(self, stale: bool) -> None:
        """Mark "Aggiorna dati" when the data are older than the check interval."""
        self.update_button.setText("Aggiorna dati ●" if stale else "Aggiorna dati")
        self.update_button.setToolTip(
            "I dati non sono aggiornati da un po': scarica carte, prezzi e combo."
            if stale
            else UPDATE_TIP
        )
