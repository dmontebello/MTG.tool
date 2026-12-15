from __future__ import annotations

from dataclasses import fields
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
    QWizard,
    QWizardPage,
)

from mtgtool.gui.labels import it_error
from mtgtool.gui.widgets import button, local_time, spin
from mtgtool.services import decks, desktop, prices, settings, sync

if TYPE_CHECKING:
    from mtgtool.gui.main_window import MainWindow


def combo(options: list[str], selected: str) -> QComboBox:
    box = QComboBox()
    box.addItems(options)
    box.setCurrentText(selected)
    return box


FROM_LIST = "(indicato nella lista)"


class ImportForm(QWidget):
    def __init__(self, window: MainWindow) -> None:
        super().__init__()
        self.main_window = window
        self.name = QLineEdit()
        self.note = QLineEdit()
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText(
            "Incolla qui l'export di Moxfield.\n"
            "Se il comandante non è indicato, sceglilo nel campo Comandante."
        )
        layout = QFormLayout(self)
        layout.addRow("Nome del mazzo", self.name)
        layout.addRow("Nota della versione", self.note)
        layout.addRow("Lista Moxfield", self.text)
        self.commander = QComboBox()
        self.commander.addItem(FROM_LIST)
        layout.addRow("Comandante", self.commander)
        self.candidates_timer = QTimer(self)
        self.candidates_timer.setSingleShot(True)
        self.candidates_timer.setInterval(600)
        self.candidates_timer.timeout.connect(self.refresh_candidates)
        self.text.textChanged.connect(self.candidates_timer.start)
        layout.addRow(button("Carica file…", self.file))
        self.error = QLabel()
        self.error.setWordWrap(True)
        layout.addRow(self.error)

    def file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Lista Moxfield", "", "Liste (*.txt);;Tutti (*)"
        )
        if path:
            self.main_window.jobs.start(
                "file",
                "Lettura lista",
                lambda s, p, c: Path(path).read_text(encoding="utf-8-sig"),
                self.text.setPlainText,
            )

    def refresh_candidates(self) -> None:
        text = self.text.toPlainText()
        if not text.strip():
            return
        self.main_window.jobs.start(
            "candidates",
            "Ricerca comandanti",
            lambda s, p, c: decks.commander_candidates(s, text),
            self.set_candidates,
        )

    def set_candidates(self, names: tuple[str, ...]) -> None:
        current = self.commander.currentText()
        self.commander.clear()
        self.commander.addItem(FROM_LIST)
        self.commander.addItems(list(names))
        if current in names:
            self.commander.setCurrentText(current)

    def submit(self, done: Any) -> None:
        name, note, text = (
            self.name.text().strip(),
            self.note.text().strip(),
            self.text.toPlainText(),
        )
        if not name or not text.strip():
            self.error.setText("Inserisci il nome del mazzo e la lista.")
            return
        chosen = self.commander.currentText()
        commanders = () if chosen == FROM_LIST else (chosen,)

        def imported(outcome: decks.ImportOutcome) -> None:
            if outcome.failure or not outcome.ok:
                self.error.setText(
                    outcome.failure or "\n".join(it_error(m) for m in outcome.errors)
                )
            else:
                self.main_window.reload(name)
                done()

        self.main_window.jobs.start(
            "import",
            "Importazione mazzo",
            lambda s, p, c: decks.import_deck(
                s,
                name,
                text,
                note,
                allow_invalid=False,
                on_note=lambda m: p("import", 0, 0, m),
                commanders=commanders,
            ),
            imported,
        )


class ImportDialog(QDialog):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.setWindowTitle("Importa mazzo")
        self.resize(540, 460)
        box = QVBoxLayout(self)
        self.form = ImportForm(window)
        box.addWidget(self.form)
        box.addWidget(button("Importa", lambda: self.form.submit(self.accept)))
        box.addWidget(button("Annulla operazione", lambda: window.jobs.cancel("import")))


class ProfileForm(QWidget):
    labels = (
        "Nome",
        "Lingue",
        "Condizione minima",
        "Foil",
        "Firmate",
        "Alterate",
        "Gradate",
        "Solo CT Zero",
        "Paesi venditori",
        "Set esclusi",
        "Strategia",
        "Numero prezzi",
        "Quantità minima",
        "Fallback",
    )

    def __init__(self, profile: prices.PurchaseProfile) -> None:
        super().__init__()
        self.form = QFormLayout(self)
        self.inputs: dict[str, QCheckBox | QLineEdit | QSpinBox] = {}
        for label, field in zip(self.labels, fields(profile), strict=True):
            value = getattr(profile, field.name)
            widget: QCheckBox | QLineEdit | QSpinBox
            if isinstance(value, bool):
                widget = QCheckBox()
                widget.setChecked(value)
            elif isinstance(value, int):
                widget = spin(1, 999, value)
            else:
                widget = QLineEdit(", ".join(value) if isinstance(value, tuple) else value)
            self.inputs[field.name] = widget
            self.form.addRow(label, widget)

    def values(self) -> dict[str, Any]:
        return {
            k: w.isChecked()
            if isinstance(w, QCheckBox)
            else w.text()
            if isinstance(w, QLineEdit)
            else w.value()
            for k, w in self.inputs.items()
        }


def token_state(present: bool) -> str:
    """The CardTrader token line: the token itself is never shown."""
    if present:
        return "Token salvato ✓ (cifrato nel Gestore credenziali di Windows)"
    return "Nessun token salvato"


class Settings(QDialog):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.main_window = window
        lib = window.require_library()
        current = lib.settings
        self.setWindowTitle("Impostazioni")
        self.resize(610, 630)
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        def tab(name: str) -> QFormLayout:
            page = QWidget()
            form = QFormLayout(page)
            self.tabs.addTab(page, name)
            return form

        data = tab("Dati")
        data.addRow("Cartella", QLabel(str(lib.directory)))
        data.addRow("Dimensione", QLabel(f"{lib.size / 1024**2:,.1f} MiB"))
        for source, date in lib.sync:
            data.addRow(source, QLabel(local_time(date)))
        if not lib.sync:
            data.addRow("Ultimo sync", QLabel("Nessuna data registrata"))
        data.addRow(button("Aggiorna tutto", lambda: window.sync_data(sync.SyncRequest(all=True))))
        data.addRow(button("Cancella cache…", self.clear))
        data.addRow(
            button("Backup…", lambda: self.copy(False)),
            button("Ripristino…", lambda: self.copy(True)),
        )
        ct = tab("CardTrader")
        self.token = QLineEdit()
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.has_token = lib.has_token
        self.token_state = QLabel(token_state(self.has_token))
        self.token_state.setWordWrap(True)
        ct.addRow("Stato", self.token_state)
        ct.addRow("Token", self.token)
        ct.addRow(button("Verifica", self.verify), button("Salva token", self.save_token))
        ct.addRow(
            button(
                "Rimuovi token",
                lambda: window.jobs.start(
                    "token",
                    "Rimozione token",
                    lambda s, p, c: settings.forget_secret(settings.DEFAULT_TOKEN_NAME),
                    lambda _: self.token_saved(False),
                ),
            )
        )
        profiles = tab("Profili d’acquisto")
        self.profiles = {p.name: p for p in current.purchase_profile}
        self.selector = combo(list(self.profiles), current.active_purchase_profile)
        profiles.addRow(self.selector)
        self.profile = ProfileForm(self.profiles[self.selector.currentText()])
        profiles.addRow(self.profile)
        self.selector.currentTextChanged.connect(self.change_profile)
        profiles.addRow(
            button("Salva profilo", self.save_profile),
            button("Elimina profilo", self.delete_profile),
        )
        sim = tab("Simulazione")
        self.games = spin(lib.gui.min_games, lib.gui.max_games, current.sim.n_games_default)
        self.batch = spin(1, lib.gui.max_games, current.sim.live_batch)
        self.seed = spin(0, 2147483647, current.sim.seed)
        for label, w in (("Partite", self.games), ("Batch live", self.batch), ("Seed", self.seed)):
            sim.addRow(label, w)
        appearance = tab("Aspetto")
        self.theme = combo(["system", "light", "dark"], current.ui.theme)
        self.images = QCheckBox("Scarica immagini su richiesta")
        self.images.setChecked(current.images.enabled)
        appearance.addRow("Tema", self.theme)
        appearance.addRow(self.images)
        advanced = tab("Avanzate")

        def open_path(path: Path) -> bool:
            return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

        for title, path in (
            ("Cartella dati", lib.directory),
            ("Log", lib.directory / "logs"),
        ):
            advanced.addRow(
                button(
                    title,
                    partial(open_path, path),
                )
            )
        advanced.addRow(
            button(
                "Apri config.override.toml",
                lambda: window.jobs.start(
                    "override",
                    "Apertura configurazione",
                    lambda s, p, c: desktop.override_path(),
                    open_path,
                ),
            )
        )
        layout.addWidget(button("Salva impostazioni", self.save))
        self.feedback = QLabel()
        layout.addWidget(self.feedback)
        layout.addWidget(button("Annulla operazione", window.jobs.cancel))
        window.jobs.status.connect(self.show_progress)

    def show_progress(self, msg: str, done: int, total: int) -> None:
        self.feedback.setText(msg)

    def verify(self) -> None:
        value = self.token.text()
        self.main_window.jobs.start(
            "token",
            "Verifica CardTrader",
            lambda s, p, c: desktop.verify_token(s, value),
            self.feedback.setText,
        )

    def save_token(self) -> None:
        value = self.token.text().strip()
        if not value:
            return
        if (
            self.has_token
            and QMessageBox.question(
                self,
                "Token CardTrader",
                "C'è già un token salvato. Vuoi sostituirlo con quello nuovo?",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.main_window.jobs.start(
            "token",
            "Salvataggio token",
            lambda s, p, c: settings.store_secret(settings.DEFAULT_TOKEN_NAME, value),
            lambda _: self.token_saved(True),
        )

    def token_saved(self, present: bool) -> None:
        self.token.clear()
        self.has_token = present
        self.token_state.setText(token_state(present))

    def change_profile(self, name: str) -> None:
        old = self.profile
        self.profile = ProfileForm(self.profiles[name])
        parent = old.parentWidget()
        assert parent is not None
        layout = parent.layout()
        assert layout is not None
        layout.replaceWidget(old, self.profile)
        old.deleteLater()

    def save_profile(self) -> None:
        base = self.profiles[self.selector.currentText()]
        values = self.profile.values()
        self.main_window.jobs.start(
            "profiles",
            "Calcolo prezzi profilo",
            lambda s, p, c: prices.save_profile(
                s, prices.apply_changes(base, **values), create=values["name"] != base.name
            ),
            self.saved,
        )

    def delete_profile(self) -> None:
        name = self.selector.currentText()
        self.main_window.jobs.start(
            "profiles",
            "Eliminazione profilo",
            lambda s, p, c: prices.delete_profile(s, name),
            self.saved,
        )

    def clear(self) -> None:
        if (
            QMessageBox.question(self, "Cache", "Cancellare i download in cache?")
            == QMessageBox.StandardButton.Yes
        ):
            self.main_window.jobs.start(
                "cache", "Pulizia cache", lambda s, p, c: desktop.clear_cache(s, c), self.saved
            )

    def copy(self, restore: bool) -> None:
        choose = QFileDialog.getOpenFileName if restore else QFileDialog.getSaveFileName
        path, _ = choose(self, "Database", "", "Database (*.sqlite)")
        if path and (
            not restore
            or QMessageBox.question(
                self, "Ripristino", "Sostituire il database attivo con il backup?"
            )
            == QMessageBox.StandardButton.Yes
        ):
            self.main_window.jobs.start(
                "backup",
                "Copia database",
                lambda s, p, c: desktop.database_copy(s, path, restore, p, c),
                self.saved,
            )

    def save(self) -> None:
        args = (
            self.theme.currentText(),
            self.images.isChecked(),
            self.games.value(),
            self.batch.value(),
            self.seed.value(),
        )
        self.main_window.jobs.start(
            "settings",
            "Salvataggio impostazioni",
            lambda s, p, c: desktop.preferences(s, *args),
            self.saved,
        )

    def saved(self, _: Any) -> None:
        self.accept()
        self.main_window.analysis.use_sim_settings(self.games.value(), self.seed.value())
        self.main_window.reload()


class FirstRun(QWizard):
    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self.main_window = window
        self.setWindowTitle("Primo avvio")
        self.resize(600, 560)

        def page(title: str) -> QVBoxLayout:
            p = QWizardPage()
            p.setTitle(title)
            self.addPage(p)
            return QVBoxLayout(p)

        page("Benvenuto in MTGtool").addWidget(
            QLabel("Prepara il catalogo locale e importa il tuo primo mazzo Commander.")
        )
        data = page("Scarica i dati")
        data.addWidget(
            QLabel("Carte e tag Scryfall, classificazione e combo Spellbook · circa 1 GB")
        )
        data.addWidget(
            button(
                "Scarica e classifica",
                lambda: window.sync_data(sync.SyncRequest(cards=True, tags=True, combos=True)),
            )
        )
        self.progress = QLabel()
        data.addWidget(self.progress)
        window.jobs.status.connect(self.show_progress)
        data.addWidget(button("Annulla download", lambda: window.jobs.cancel("sync")))
        self.token = QLineEdit()
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.token.setPlaceholderText("Lascia vuoto per saltare")
        page("Token CardTrader facoltativo").addWidget(self.token)
        settings_ = window.require_library().settings
        self.base = next(
            p for p in settings_.purchase_profile if p.name == settings_.active_purchase_profile
        )
        self.profile = ProfileForm(self.base)
        page("Profilo d’acquisto").addWidget(self.profile)
        self.form = ImportForm(window)
        page("Importa il primo mazzo o termina per saltare").addWidget(self.form)
        self.committing = False

    def show_progress(self, msg: str, done: int, total: int) -> None:
        self.progress.setText(msg)

    def accept(self) -> None:
        if self.committing:
            return
        token, values = self.token.text().strip(), self.profile.values()

        def setup(s: Any, p: Any, c: Any) -> None:
            profile = prices.apply_changes(self.base, **values)
            if profile != self.base:
                prices.save_profile(s, profile, create=profile.name != self.base.name)
                prices.use_profile(s, profile.name)
            if token:
                settings.store_secret(settings.DEFAULT_TOKEN_NAME, token)
            desktop.complete_setup(s)

        def finish() -> None:
            self.main_window.jobs.start("setup", "Salvataggio preferenze", setup, self.completed)

        if self.form.text.toPlainText().strip() or self.form.name.text().strip():
            self.form.submit(finish)
        else:
            finish()

    def completed(self, _: Any) -> None:
        self.committing = True
        super().accept()
        self.main_window.reload()


class DeleteDeckDialog(QDialog):
    """ "Eliminare «X»?": the deck is deleted only if the user writes its name (tavola 4)."""

    delete_confirmed = Signal(str)
    archive_instead = Signal(str)

    def __init__(self, window: QWidget, name: str, versions: int) -> None:
        super().__init__(window)
        self.name = name
        self.setWindowTitle("Elimina mazzo")
        self.setMinimumWidth(420)
        box = QVBoxLayout(self)
        title = QLabel(f"Eliminare «{name}»?")
        title.setStyleSheet("font-size: 17px; font-weight: 600")
        box.addWidget(title)
        many = f"{versions} versione" if versions == 1 else f"{versions} versioni"
        warning = QLabel(
            f"Verranno eliminate definitivamente <b>{many}</b> con le loro note, statistiche e "
            "suggerimenti salvati. Non si può annullare."
        )
        warning.setTextFormat(Qt.TextFormat.RichText)
        warning.setWordWrap(True)
        box.addWidget(warning)
        hint = QLabel(
            "Se vuoi solo toglierlo dalla lista, usa «Archivia»: lo ritrovi in Archiviati."
        )
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        box.addWidget(hint)
        box.addWidget(QLabel("Per confermare scrivi il nome del mazzo"))
        self.edit = QLineEdit()
        self.edit.textChanged.connect(self.check)
        box.addWidget(self.edit)
        line = QHBoxLayout()
        line.addStretch(1)
        self.archive_button = button("Archivia invece", self.archive)
        self.cancel_button = button("Annulla", self.reject)
        self.delete_button = button("Elimina", self.delete)
        self.delete_button.setStyleSheet(
            "QPushButton { background: #C8642E; color: #FFF7F0; font-weight: 600; }"
            "QPushButton:disabled { background: #5a4a42; color: #b9aaa2; }"
        )
        for b in (self.archive_button, self.cancel_button, self.delete_button):
            b.setAutoDefault(False)
            line.addWidget(b)
        # Enter deletes only once the name is written (it is disabled before): it never archives
        self.delete_button.setDefault(True)
        box.addLayout(line)
        self.check()

    def check(self) -> None:
        """ "Elimina" works only when the written name is exactly the deck's name."""
        self.delete_button.setEnabled(self.edit.text() == self.name)

    def delete(self) -> None:
        if self.edit.text() == self.name:
            self.delete_confirmed.emit(self.name)
            self.accept()

    def archive(self) -> None:
        self.archive_instead.emit(self.name)
        self.accept()
