from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import perf_counter
from typing import Any

from PySide6.QtCore import QPoint, Qt, QTimer, Slot
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from mtgtool.gui.analysis_area import AnalysisArea
from mtgtool.gui.deck_area import DeckArea
from mtgtool.gui.dialogs import FirstRun, ImportDialog, Settings
from mtgtool.gui.help import GuideDialog, about_text
from mtgtool.gui.status_panel import StatusPanel
from mtgtool.gui.suggestions_area import SuggestionsArea
from mtgtool.gui.theme import apply_theme, area_style
from mtgtool.gui.topbar import TopBar
from mtgtool.gui.widgets import button, eur, row
from mtgtool.gui.workers import Jobs
from mtgtool.services import decks, desktop, live, stats, sync


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("MTGtool · Commander")
        self.resize(1380, 850)
        self.jobs = Jobs(self)
        self.library: desktop.Library | None = None
        self.name = ""
        self.version = 0
        self.dialog: QDialog | None = None
        self.setup_offered = False
        self.closing = False
        self.jobs.status.connect(self.activity)
        self.jobs.idle.connect(self.idle)
        self.jobs.error.connect(self.error)
        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.topbar = TopBar(
            self.import_deck,
            lambda: self.sync_data(sync.SyncRequest(all=True)),
            self.settings,
            self.show_guide,
        )
        self.topbar.area_selected.connect(self.set_area)
        outer.addWidget(self.topbar)
        body = QHBoxLayout()
        body.setSpacing(0)
        outer.addLayout(body, 1)
        self.sidebar = QWidget()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(270)
        left = QVBoxLayout(self.sidebar)
        left.addWidget(QLabel("Libreria mazzi"))
        self.library_list = QListWidget()
        self.library_list.currentItemChanged.connect(self.selected)
        self.library_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.library_list.customContextMenuRequested.connect(self.library_menu)
        left.addWidget(self.library_list)
        left.addLayout(row(button("Nuovo", self.new_deck), button("Archivia…", self.archive)))
        body.addWidget(self.sidebar)
        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)
        self.empty = QLabel("Importa un mazzo Commander per iniziare.")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stack.addWidget(self.empty)
        self.areas = QStackedWidget()
        self.stack.addWidget(self.areas)
        self.status = StatusPanel()
        self.status.profile_requested.connect(lambda: self.settings(2))
        body.addWidget(self.status)
        self.report: stats.DeckReport | None = None
        self.deck_area = DeckArea(self)
        self.analysis = AnalysisArea(self)
        self.suggestions = SuggestionsArea(self)
        for area in (self.deck_area, self.analysis, self.suggestions):
            self.areas.addWidget(area)
        self.status.hide()
        self.fit_stack()
        self.message = QLabel("Avvio…")
        self.profile_label = QLabel()
        self.progress = QProgressBar()
        self.progress.setFixedWidth(130)
        self.cancel_button = button("Annulla", self.jobs.cancel)
        bar = self.statusBar()
        bar.addWidget(self.message, 1)
        for w in (self.progress, self.cancel_button, self.profile_label):
            bar.addPermanentWidget(w)
        for shortcut, title, action in (
            ("Ctrl+I", "Importa", self.import_deck),
            ("Ctrl+E", "Copia lista", self.export),
            ("Ctrl+S", "Salva versione", self.save_version),
            ("Ctrl+1", "Mazzo", lambda: self.set_area(0)),
            ("Ctrl+2", "Analisi", lambda: self.set_area(1)),
            ("Ctrl+3", "Suggerimenti", lambda: self.set_area(2)),
            ("F5", "Ricalcola", self.reload),
        ):
            a = QAction(title, self)
            a.setShortcut(shortcut)
            a.triggered.connect(lambda checked=False, func=action: func())
            self.addAction(a)
        help_menu = self.menuBar().addMenu("Aiuto")
        guide = help_menu.addAction("Guida utente")
        guide.setShortcut("F1")
        guide.triggered.connect(lambda checked=False: self.show_guide())
        about = help_menu.addAction("Informazioni su MTGtool")
        about.triggered.connect(lambda checked=False: self.show_about())
        self.last_tick = perf_counter()
        self.heartbeat = QTimer(self)
        self.heartbeat.setTimerType(Qt.TimerType.PreciseTimer)
        self.heartbeat.setInterval(25)
        self.heartbeat.timeout.connect(self.tick)
        QTimer.singleShot(0, self.startup)

    def require_library(self) -> desktop.Library:
        assert self.library is not None
        return self.library

    def startup(self) -> None:
        self.last_tick = perf_counter()
        self.heartbeat.start()
        self.reload()

    def tick(self) -> None:
        now = perf_counter()
        logging.debug("heartbeat %.2f ms", (now - self.last_tick) * 1000)
        self.last_tick = now

    def show_dialog(self, dialog: QDialog) -> None:
        self.dialog = dialog
        dialog.open()

    def show_guide(self) -> None:
        self.show_dialog(GuideDialog(self))

    def show_about(self) -> None:
        QMessageBox.about(self, "MTGtool", about_text())

    def reload(self, wanted: str = "") -> None:
        wanted = wanted or self.name
        self.jobs.start(
            "library",
            "Lettura libreria",
            desktop.library,
            lambda result: self.loaded(result, wanted),
        )

    def loaded(self, lib: desktop.Library, wanted: str) -> None:
        self.library = lib
        cutoff = datetime.now(UTC) - timedelta(days=lib.settings.sync.auto_check_days)
        self.topbar.set_stale(
            any(date != "—" and datetime.fromisoformat(date) < cutoff for _, date in lib.sync)
        )
        self.heartbeat.setInterval(lib.gui.heartbeat_ms)
        apply_theme(lib.settings.ui.theme)
        self.setStyleSheet(area_style())
        self.topbar.restyle()
        profile = lib.settings.active_purchase_profile
        self.profile_label.setText(f"Profilo · {profile}")
        self.library_list.blockSignals(True)
        self.library_list.clear()
        selected = 0
        for i, (deck, commander) in enumerate(lib.decks):
            power = "—" if deck.power is None else f"{deck.power:.1f}"
            item = QListWidgetItem(
                f"{deck.name}   ·   v{deck.version}\n{commander}\n"
                f"Power {power}   ·   {eur(deck.price_cents)}\n{profile}"
            )
            item.setData(Qt.ItemDataRole.UserRole, (deck.name, deck.version))
            self.library_list.addItem(item)
            if deck.name == wanted:
                selected = i
        self.library_list.blockSignals(False)
        if lib.decks:
            self.library_list.setCurrentRow(selected)
        else:
            self.selected(None)
        if not lib.settings.ui.first_run_complete and not self.setup_offered:
            self.setup_offered = True
            self.show_dialog(FirstRun(self))

    def selected(self, item: QListWidgetItem | None, previous: Any = None) -> None:
        self.analysis.cancel_jobs()
        self.name, self.version = item.data(Qt.ItemDataRole.UserRole) if item else ("", 0)
        for key in (
            "diff",
            "search",
            "preview",
            "edit-sim",
            "detail",
            "report",
            "deck-report",
            "deck-marginal",
            "suggestion-pick",
        ):
            self.jobs.cancel(key)
        self.report = None
        self.status.clear()
        self.stack.setCurrentWidget(self.areas if item else self.empty)
        self.status.setVisible(bool(item) and self.areas.currentIndex() != 1)
        self.sidebar.setVisible(self.areas.currentIndex() == 0 or not item)
        if item:
            self.load_report()
            self.load_area()

    def current_area(self) -> Any:
        return self.areas.currentWidget()

    def is_area(self, area: QWidget) -> bool:
        """Whether ``area`` is the one on screen (only it writes next to the status numbers)."""
        return self.areas.currentWidget() is area

    def load_report(self) -> None:
        name, version = self.name, self.version
        self.jobs.start(
            "report",
            "Analisi del mazzo",
            lambda s, p, c: live.view_report(s, name, version),
            self.report_ready,
        )

    def report_ready(self, report: stats.DeckReport) -> None:
        if (report.deck.name, report.deck.version) != (self.name, self.version):
            return
        self.report = report
        self.status.show_report(report)
        self.deck_area.show_report(report)
        self.analysis.show_report(report)
        self.deck_area.show_delta()
        self.suggestions.show_delta()

    def load_area(self) -> None:
        if self.name:
            self.current_area().load(self.name, self.version)

    def set_area(self, index: int) -> None:
        """Show one of the three work areas (Mazzo, Analisi, Suggerimenti)."""
        self.topbar.select(index)
        self.areas.setCurrentIndex(index)
        self.fit_stack()
        self.status.set_caption(
            "Stato del mazzo · con le tue scelte" if index == 2 else "Stato del mazzo"
        )
        self.status.setVisible(bool(self.name) and index != 1)
        self.sidebar.setVisible(index == 0 or not self.name)  # the boards 2 and 3 have no library
        if self.report is not None:
            self.status.show_report(self.report)
        self.load_area()
        self.deck_area.show_delta()
        self.suggestions.show_delta()

    def fit_stack(self) -> None:
        """Only the area on screen counts for the minimum size of the window."""
        for i in range(self.areas.count()):
            policy = (
                QSizePolicy.Policy.Preferred
                if i == self.areas.currentIndex()
                else QSizePolicy.Policy.Ignored
            )
            if (area := self.areas.widget(i)) is not None:
                area.setSizePolicy(policy, policy)

    def bring_to_deck(self, version: int, moves: list[tuple[str, str]] | None = None) -> None:
        """Open the Mazzo area on ``version`` with ``moves`` among the pending changes."""
        self.deck_area.open(self.name, version, moves or [])
        self.set_area(0)

    def import_deck(self) -> None:
        self.show_dialog(ImportDialog(self))

    def new_deck(self) -> None:
        dialog = ImportDialog(self)
        dialog.setWindowTitle("Nuovo mazzo Commander")
        dialog.form.text.setPlainText("Commander\n\nDeck\n")
        dialog.form.name.setFocus()
        self.show_dialog(dialog)

    def settings(self, index: int = 0) -> None:
        if self.library:
            dialog = Settings(self)
            dialog.tabs.setCurrentIndex(index)
            self.show_dialog(dialog)

    def archive(self) -> None:
        name = self.name
        if (
            name
            and QMessageBox.question(
                self, "Archivia mazzo", f"Archiviare {name} conservando le sue versioni?"
            )
            == QMessageBox.StandardButton.Yes
        ):
            self.jobs.start(
                "archive",
                "Archiviazione",
                lambda s, p, c: desktop.archive(s, name),
                lambda _: self.reload(),
            )

    def library_menu(self, pos: QPoint) -> None:
        item = self.library_list.itemAt(pos)
        if item is None:
            return
        self.library_list.setCurrentItem(item)
        menu = QMenu(self)
        menu.addAction("Copia lista per Moxfield", lambda: self.export())
        menu.addAction("Archivia", lambda: self.archive())
        menu.addSeparator()
        menu.addAction("Elimina mazzo…", lambda: self.delete_deck())
        menu.exec(self.library_list.viewport().mapToGlobal(pos))

    def delete_deck(self) -> None:
        name = self.name
        if not name:
            return
        typed, ok = QInputDialog.getText(
            self,
            "Elimina mazzo",
            f"Eliminare definitivamente «{name}» e tutte le sue versioni?\n"
            "Non si può annullare (per nasconderlo soltanto usa «Archivia»).\n\n"
            "Per confermare scrivi il nome del mazzo:",
        )
        if not ok:
            return
        if typed != name:
            QMessageBox.warning(
                self, "Elimina mazzo", "Il nome non corrisponde: il mazzo non è stato eliminato."
            )
            return
        self.jobs.start(
            "delete",
            "Eliminazione",
            lambda s, p, c: desktop.delete_deck(s, name, typed),
            lambda _: self.reload(),
        )

    def export(self, version: int | None = None, file: bool = False) -> None:
        name = self.name
        version = version or self.version
        if not name:
            return
        path = (
            QFileDialog.getSaveFileName(self, "Esporta", f"{name}-v{version}.txt", "Lista (*.txt)")[
                0
            ]
            if file
            else ""
        )
        if file and not path:
            return

        def export_list(s: Any, p: Any, c: Any) -> str:
            text = decks.export_text(s, name, version, sections=False, include_maybe=True)
            if path:
                Path(path).write_text(text, encoding="utf-8")
            return text

        self.jobs.start(
            "export",
            "Esportazione",
            export_list,
            None if file else QApplication.clipboard().setText,
        )

    def save_version(self) -> None:
        if self.name:
            self.set_area(0)
            self.deck_area.save()

    def sync_data(self, request: sync.SyncRequest) -> None:
        self.jobs.start(
            "sync",
            "Aggiornamento dati",
            lambda s, p, c: sync.run_sync(s, request, p, c),
            lambda _: self.reload(),
        )

    @Slot(str, int, int)
    def activity(self, msg: str, done: int, total: int) -> None:
        self.message.setText(
            self.message.fontMetrics().elidedText(
                msg, Qt.TextElideMode.ElideRight, max(200, self.width() // 2)
            )
        )
        self.message.setToolTip(msg)
        self.progress.show()
        self.progress.setRange(0, total)
        self.progress.setValue(done)
        self.cancel_button.setEnabled(True)

    def idle(self) -> None:
        self.progress.hide()
        self.cancel_button.setEnabled(False)
        last = self.library and max((d for _, d in self.library.sync), default="")
        self.message.setText(f"Ultimo sync · {last}" if last else "Pronto")
        if self.closing:
            self.close()

    def error(self, msg: str) -> None:
        box = QMessageBox(QMessageBox.Icon.Warning, "MTGtool", msg, parent=self)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.open()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.jobs.active:
            self.closing = True
            self.jobs.cancel()
            event.ignore()
        else:
            event.accept()
