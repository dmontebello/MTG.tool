from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import perf_counter
from typing import Any

from PySide6.QtCore import Qt, QTimer, Slot
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from mtgtool.gui.analysis_area import AnalysisArea
from mtgtool.gui.deck_area import DeckArea
from mtgtool.gui.dialogs import DeleteDeckDialog, FirstRun, ImportDialog, Settings
from mtgtool.gui.edhrec_page import ThemesDialog
from mtgtool.gui.goals_dialog import GoalsDialog
from mtgtool.gui.help import ChangelogDialog, GuideDialog, about_text
from mtgtool.gui.image_fetch import ImageFetcher
from mtgtool.gui.labels import it_error
from mtgtool.gui.library_tree import LibraryTree
from mtgtool.gui.notice import NoticeBar
from mtgtool.gui.status_panel import StatusPanel
from mtgtool.gui.suggestions_area import SuggestionsArea
from mtgtool.gui.theme import apply_theme, area_style
from mtgtool.gui.topbar import TopBar
from mtgtool.gui.widgets import button, last_sync
from mtgtool.gui.workers import Jobs
from mtgtool.metrics.goals import Goal
from mtgtool.services import decklist, decks, desktop, edhrec, goals, live, stats, sync, updates
from mtgtool.services.progress import CancelToken, ProgressFn
from mtgtool.services.session import Session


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
            self.show_changelog,
            self.show_about,
        )
        self.topbar.area_selected.connect(self.set_area)
        outer.addWidget(self.topbar)
        self.notice = NoticeBar()
        self.notice.update_requested.connect(self.update_cards)
        self.notice.later_requested.connect(self.update_later)
        outer.addWidget(self.notice)
        self.pending_check: updates.UpdateCheck | None = None
        self.data_stale = False
        self.update_checked = False  # the start-up check runs once per start
        body = QHBoxLayout()
        body.setSpacing(0)
        outer.addLayout(body, 1)
        self.sidebar = QWidget()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(270)
        left = QVBoxLayout(self.sidebar)
        self.library_tree = LibraryTree()
        self.library_tree.opened.connect(self.selected)
        self.library_tree.chosen.connect(self.library_action)
        left.addWidget(self.library_tree)
        left.addWidget(button("Nuovo", self.new_deck, "Crea un nuovo mazzo Commander."))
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
        self.status.goals_requested.connect(lambda: self.edit_goals())
        body.addWidget(self.status)
        self.report: stats.DeckReport | None = None
        self.fetcher = ImageFetcher(self)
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
        self.progress.setTextVisible(True)
        self.progress.setFormat("%p%")
        self.cancel_button = button("Annulla", self.jobs.cancel)
        self.cancel_button.setToolTip("Interrompe l'operazione in corso")
        self.cancel_button.hide()  # only while an operation runs, next to its progress bar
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
            ("F1", "Guida utente", self.show_guide),
        ):
            a = QAction(title, self)
            a.setShortcut(shortcut)
            a.triggered.connect(lambda checked=False, func=action: func())
            self.addAction(a)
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

    def show_changelog(self) -> None:
        self.show_dialog(ChangelogDialog(self))

    def show_about(self) -> None:
        QMessageBox.about(self, "MTGtool", about_text())

    def reload(self, wanted: str = "", version: int | None = None) -> None:
        """Read the library again and open ``wanted`` (default: what is open now).

        ``version`` None opens the latest version of ``wanted``.
        """
        if not wanted:
            wanted, version = self.name, self.version
        self.jobs.start(
            "library",
            "Lettura libreria",
            desktop.library,
            lambda result: self.loaded(result, wanted, version),
        )

    def loaded(self, lib: desktop.Library, wanted: str, version: int | None = None) -> None:
        self.library = lib
        cutoff = datetime.now(UTC) - timedelta(days=lib.settings.sync.auto_check_days)
        self.data_stale = any(
            date != "—" and datetime.fromisoformat(date) < cutoff for _, date in lib.sync
        )
        self.topbar.set_stale(self.data_stale or self.pending_check is not None)
        self.heartbeat.setInterval(lib.gui.heartbeat_ms)
        apply_theme(lib.settings.ui.theme)
        self.setStyleSheet(area_style())
        self.topbar.restyle()
        self.profile_label.setText(f"Profilo · {lib.settings.active_purchase_profile}")
        self.library_tree.populate(lib.tree, (wanted, version))
        self.fetcher.prefetch()  # start, import and new versions all reload the library
        if not lib.settings.ui.first_run_complete and not self.setup_offered:
            self.setup_offered = True
            self.show_dialog(FirstRun(self))
        if lib.settings.sync.check_on_start and not self.update_checked:
            self.update_checked = True
            self.jobs.start(
                "update-check",
                "Controllo dati nuovi…",
                lambda s, p, c: self.find_news(s),
                self.show_news,
            )

    @staticmethod
    def find_news(session: Session) -> updates.UpdateCheck | None:
        """The start-up check (a background job): None when there is nothing to tell."""
        check = updates.check_updates(session)
        if check is None or not check.anything or updates.is_dismissed(session, check):
            return None
        return check

    def show_news(self, check: updates.UpdateCheck | None) -> None:
        if check is None:
            return
        self.pending_check = check
        self.notice.show_check(check)
        self.topbar.set_stale(True)

    def close_notice(self) -> None:
        self.pending_check = None
        self.notice.hide()
        self.topbar.set_stale(self.data_stale)

    def update_cards(self) -> None:
        """«Aggiorna carte»: the only way the check leads to a download."""
        self.close_notice()
        self.sync_data(sync.SyncRequest(cards=True))

    def update_later(self) -> None:
        check = self.pending_check
        self.close_notice()
        if check is not None:
            self.jobs.start(
                "update-later", "Avviso rimandato", lambda s, p, c: updates.dismiss(s, check)
            )

    def selected(self, name: str, version: int) -> None:
        """A deck (its latest version) or a version was chosen in the library tree."""
        item = bool(name)
        self.analysis.cancel_jobs()
        self.name, self.version = name, version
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
            "goals",
        ):
            self.jobs.cancel(key)
        self.report = None
        self.stack.setCurrentWidget(self.areas if item else self.empty)
        self.status.setVisible(item and self.areas.currentIndex() != 1)
        self.sidebar.setVisible(self.areas.currentIndex() == 0 or not item)
        self.status.clear()
        self.status.show_goals([])
        self.suggestions.set_goals(goals.DeckGoals())
        if item:
            self.load_report()
            self.load_goals()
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

    def load_goals(self) -> None:
        """The deck's goals with their traffic lights (from the stored stats of the version)."""
        name, version = self.name, self.version

        def read(
            s: Session, p: object, c: object
        ) -> tuple[goals.DeckGoals, list[goals.GoalStatus]]:
            return goals.get(s, name), goals.evaluate(s, name, version)

        self.jobs.start(
            "goals",
            "Obiettivi del mazzo",
            read,
            lambda result: self.goals_ready(name, version, *result),
        )

    def goals_ready(
        self, name: str, version: int, saved: goals.DeckGoals, statuses: list[goals.GoalStatus]
    ) -> None:
        if (name, version) != (self.name, self.version):
            return
        self.status.show_goals(statuses)
        self.suggestions.set_goals(saved)

    def edit_goals(self, name: str | None = None) -> None:
        """Open the goals dialog of a deck (the open one by default)."""
        name = name or self.name
        if not name:
            return
        version = self.version if name == self.name else None
        self.jobs.start(
            "goals-view",
            "Obiettivi del mazzo",
            lambda s, p, c: goals.view(s, name, version),
            lambda view: self.show_goals_dialog(name, view),
        )

    def edit_themes(self, name: str | None = None) -> None:
        """Open «Temi del mazzo» for a deck (the open one by default)."""
        name = name or self.name
        if not name:
            return
        version = self.version if name == self.name else None
        self.jobs.start(
            "themes-view",
            "Temi del mazzo",
            lambda s, p, c: edhrec.themes_view(s, name, version),
            lambda view: self.show_themes_dialog(name, view),
        )

    def show_themes_dialog(self, name: str, view: edhrec.ThemesView) -> None:
        dialog = ThemesDialog(self, name, view.themes, view.automatic)
        dialog.saved.connect(lambda themes: self.save_themes(name, view, dialog.missing(), themes))
        dialog.cleared.connect(lambda: self.save_themes(name, view, [], []))
        self.show_dialog(dialog)

    def save_themes(
        self, name: str, view: edhrec.ThemesView, missing: list[str], themes: list[str]
    ) -> None:
        """Store the chosen themes (no version is created); offer to download the missing ones."""
        download = False
        if missing and view.slug:
            download = (
                QMessageBox.question(
                    self,
                    "Temi del mazzo",
                    f"Scaricare ora le carte di {len(missing)} temi da EDHREC?",
                )
                == QMessageBox.StandardButton.Yes
            )

        def work(s: Session, p: ProgressFn, c: CancelToken) -> None:
            edhrec.set_themes(s, name, themes)
            if download and view.slug:
                sync.run_sync(
                    s, sync.SyncRequest(edhrec=view.slug, edhrec_themes=tuple(missing)), p, c
                )

        self.jobs.start("themes-save", "Salvataggio temi", work, lambda _: self.reload())

    def show_goals_dialog(self, name: str, view: goals.GoalsView) -> None:
        dialog = GoalsDialog(self, name, view)
        dialog.saved.connect(lambda tags, chosen: self.save_goals(name, tags, chosen))
        self.show_dialog(dialog)

    def save_goals(self, name: str, tags: list[str], chosen: list[Goal]) -> None:
        """ "Salva obiettivi": the user's choice is stored for the deck (no version is created)."""
        self.jobs.start(
            "goals-save",
            "Salvataggio obiettivi",
            lambda s, p, c: goals.set_goals(s, name, tags, chosen),
            lambda _: self.load_goals() if name == self.name else None,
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

    def library_action(self, action: str, name: str, version: int) -> None:
        """A choice of a context menu of the library tree."""
        if action == "open":
            self.library_tree.select(name, version or None)
        elif action == "rename":
            self.rename_deck(name)
        elif action == "copy":
            self.export(version, name=name)
        elif action == "archive":
            self.archive(name)
        elif action == "unarchive":
            self.run_and_reload("archive", "Ripristino", lambda s: desktop.unarchive(s, name), name)
        elif action == "delete":
            self.delete_deck(name)
        elif action == "compare":
            self.compare_with(version)
        elif action == "restart":
            self.restart_from(name, version)
        elif action == "note":
            self.edit_note(name, version)
        elif action == "goals":
            self.edit_goals(name)
        elif action == "themes":
            self.edit_themes(name)

    def run_and_reload(
        self, key: str, title: str, work: Callable[[Session], object], wanted: str = ""
    ) -> None:
        self.jobs.start(
            key,
            title,
            lambda s, p, c: work(s),
            lambda _: self.reload(wanted) if wanted else self.reload(),
        )

    def archive(self, name: str | None = None) -> None:
        name = name or self.name
        if (
            name
            and QMessageBox.question(
                self, "Archivia mazzo", f"Archiviare {name} conservando le sue versioni?"
            )
            == QMessageBox.StandardButton.Yes
        ):
            self.apply_archive(name)

    def apply_archive(self, name: str) -> None:
        self.jobs.start(
            "archive",
            "Archiviazione",
            lambda s, p, c: desktop.archive(s, name),
            lambda _: self.reload(),
        )

    def rename_deck(self, old: str) -> None:
        new, ok = QInputDialog.getText(self, "Rinomina mazzo", "Nuovo nome", text=old)
        if ok and new.strip() and new.strip() != old:
            self.apply_rename(old, new.strip())

    def apply_rename(self, old: str, new: str) -> None:
        """Rename a deck; the tree keeps what was open (the same version of the renamed deck)."""
        keep = (new, self.version) if old == self.name else (self.name, self.version)
        self.jobs.start(
            "rename",
            "Rinomina",
            lambda s, p, c: desktop.rename_deck(s, old, new),
            lambda _: self.reload(*keep),
        )

    def edit_note(self, name: str, version: int) -> None:
        node = self.library_tree.node(name)
        current = next((v.note for v in node.versions if v.version == version), "") if node else ""
        note, ok = QInputDialog.getText(
            self, "Modifica la nota", "Nota della versione", text=current
        )
        if ok and note.strip():
            self.apply_note(name, version, note.strip())

    def apply_note(self, name: str, version: int, note: str) -> None:
        self.jobs.start(
            "note",
            "Nota della versione",
            lambda s, p, c: desktop.set_version_note(s, name, version, note),
            lambda _: self.reload(),
        )

    def compare_with(self, version: int) -> None:
        """Analisi with "Confronta con" set to ``version``."""
        self.set_area(1)
        self.analysis.compare_with(version)

    def restart_from(self, name: str, version: int) -> None:
        """Pending changes = what turns the open version into ``version`` (nothing is saved)."""
        if name != self.name or version == self.version:
            return
        base = self.version
        self.jobs.start(
            "restart",
            "Differenze tra le versioni",
            lambda s, p, c: decklist.moves_between(s, name, base, version),
            lambda moves: self.bring_to_deck(base, moves),
        )

    def delete_deck(self, name: str | None = None) -> None:
        name = name or self.name
        node = self.library_tree.node(name)
        if not name or node is None:
            return
        dialog = DeleteDeckDialog(self, name, len(node.versions))
        dialog.delete_confirmed.connect(self.apply_delete)
        dialog.archive_instead.connect(self.apply_archive)
        self.show_dialog(dialog)

    def apply_delete(self, name: str) -> None:
        self.jobs.start(
            "delete",
            "Eliminazione",
            lambda s, p, c: desktop.delete_deck(s, name, name),
            lambda _: self.reload(),
        )

    def export(self, version: int | None = None, file: bool = False, name: str = "") -> None:
        name = name or self.name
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
            lambda _: self.synced(),
        )

    def synced(self) -> None:
        self.reload()
        self.analysis.refresh_edhrec()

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
        self.cancel_button.show()
        self.cancel_button.setEnabled(True)

    def idle(self) -> None:
        self.progress.hide()
        self.cancel_button.setEnabled(False)
        self.cancel_button.hide()
        last = self.library and last_sync(d for _, d in self.library.sync)
        self.message.setText(f"Ultimo sync · {last}" if last else "Pronto")
        if self.closing:
            self.close()

    def error(self, msg: str) -> None:
        box = QMessageBox(QMessageBox.Icon.Warning, "MTGtool", it_error(msg), parent=self)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.open()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.jobs.active:
            self.closing = True
            self.jobs.cancel()
            event.ignore()
        else:
            event.accept()
