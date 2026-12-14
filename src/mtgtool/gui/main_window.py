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
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from mtgtool.gui.analysis import Cards, DeckPage, Mana, Overview
from mtgtool.gui.dialogs import FirstRun, ImportDialog, Settings
from mtgtool.gui.editor import Editor
from mtgtool.gui.help import GuideDialog, about_text
from mtgtool.gui.market import Combos, Optimize, Prices
from mtgtool.gui.simulation import Drain, Simulation
from mtgtool.gui.theme import apply_theme, heading
from mtgtool.gui.versions import Versions
from mtgtool.gui.widgets import button, eur, row
from mtgtool.gui.workers import Jobs
from mtgtool.services import decks, desktop, sync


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
        layout = QHBoxLayout(central)
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(248)
        left = QVBoxLayout(sidebar)
        brand = QLabel("MTGtool")
        heading(brand, 22)
        brand.setStyleSheet("color: #369886")
        brand.setObjectName("brand")
        left.addWidget(brand)
        left.addWidget(QLabel("Libreria mazzi"))
        self.library_list = QListWidget()
        self.library_list.currentItemChanged.connect(self.selected)
        self.library_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.library_list.customContextMenuRequested.connect(self.library_menu)
        left.addWidget(self.library_list)
        left.addLayout(row(button("Nuovo", self.new_deck), button("Importa", self.import_deck)))
        left.addWidget(button("Archivia…", self.archive))
        self.update_button = button(
            "Aggiorna dati", lambda: self.sync_data(sync.SyncRequest(all=True))
        )
        self.update_button.hide()
        left.addWidget(self.update_button)
        left.addWidget(button("Impostazioni", self.settings))
        layout.addWidget(sidebar)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.empty = QLabel("Importa un mazzo Commander per iniziare.")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stack.addWidget(self.empty)
        self.tabs = QTabWidget()
        self.stack.addWidget(self.tabs)
        self.status = QLabel("Avvio…")
        self.profile_label = QLabel()
        self.progress = QProgressBar()
        self.progress.setFixedWidth(130)
        self.cancel_button = button("Annulla", self.jobs.cancel)
        bar = self.statusBar()
        bar.addWidget(self.status, 1)
        for w in (self.progress, self.cancel_button, self.profile_label):
            bar.addPermanentWidget(w)
        self.pages: list[Any] = []
        self.build_pages()
        for shortcut, title, action in (
            ("Ctrl+I", "Importa", self.import_deck),
            ("Ctrl+E", "Copia lista", self.export),
            ("Ctrl+S", "Salva versione", self.save_version),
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

    def build_pages(self) -> None:
        self.editor = Editor(self)
        for page in (
            Overview(self),
            Cards(self),
            Mana(self),
            Simulation(self),
            Drain(self),
            Combos(self),
            Versions(self),
            self.editor,
            Optimize(self),
            Prices(self),
        ):
            self.add_page(page.title, page)
        self.tabs.currentChanged.connect(self.load_page)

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

    def add_page(self, title: str, page: Any) -> None:
        self.pages.append(page)
        self.tabs.addTab(page, title)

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
        self.update_button.setVisible(
            any(date != "—" and datetime.fromisoformat(date) < cutoff for _, date in lib.sync)
        )
        self.heartbeat.setInterval(lib.gui.heartbeat_ms)
        apply_theme(lib.settings.ui.theme)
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
        for page in self.pages:
            self.jobs.cancel(page.title)
        self.name, self.version = item.data(Qt.ItemDataRole.UserRole) if item else ("", 0)
        for key in ("diff", "search", "preview", "edit-sim", "detail"):
            self.jobs.cancel(key)
        self.stack.setCurrentWidget(self.tabs if item else self.empty)
        if item:
            self.load_page()

    def load_page(self) -> None:
        page = self.tabs.currentWidget()
        if self.name and isinstance(page, DeckPage):
            page.load(self.name, self.version)

    def open_editor(self, version: int, moves: list[tuple[str, str]] | None = None) -> None:
        self.editor.open(self.name, version, moves or [])
        self.tabs.setCurrentWidget(self.editor)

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
        if self.name and hasattr(self, "editor"):
            self.tabs.setCurrentWidget(self.editor)
            self.editor.save()

    def sync_data(self, request: sync.SyncRequest) -> None:
        self.jobs.start(
            "sync",
            "Aggiornamento dati",
            lambda s, p, c: sync.run_sync(s, request, p, c),
            lambda _: self.reload(),
        )

    @Slot(str, int, int)
    def activity(self, msg: str, done: int, total: int) -> None:
        self.status.setText(
            self.status.fontMetrics().elidedText(
                msg, Qt.TextElideMode.ElideRight, max(200, self.width() // 2)
            )
        )
        self.status.setToolTip(msg)
        self.progress.show()
        self.progress.setRange(0, total)
        self.progress.setValue(done)
        self.cancel_button.setEnabled(True)

    def idle(self) -> None:
        self.progress.hide()
        self.cancel_button.setEnabled(False)
        last = self.library and max((d for _, d in self.library.sync), default="")
        self.status.setText(f"Ultimo sync · {last}" if last else "Pronto")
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
