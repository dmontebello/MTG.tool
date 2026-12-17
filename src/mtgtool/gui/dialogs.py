from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
    QWizard,
    QWizardPage,
)

from mtgtool.gui import choices
from mtgtool.gui.labels import it_error, megabytes
from mtgtool.gui.widgets import button, local_time, spin
from mtgtool.services import decks, desktop, images, prices, settings, sync

if TYPE_CHECKING:
    from mtgtool.gui.main_window import MainWindow


def combo(options: list[str], selected: str, tip: str = "") -> QComboBox:
    box = QComboBox()
    box.setToolTip(tip)
    box.addItems(options)
    box.setCurrentText(selected)
    return box


FROM_LIST = "(indicato nella lista)"


class ImportForm(QWidget):
    def __init__(self, window: MainWindow) -> None:
        super().__init__()
        self.main_window = window
        self.name = QLineEdit()
        self.name.setToolTip("Il nome con cui il mazzo compare nella libreria.")
        self.note = QLineEdit()
        self.note.setToolTip("Una nota che descrive questa versione del mazzo.")
        self.text = QPlainTextEdit()
        self.text.setToolTip("La lista del mazzo, nel formato di esportazione di Moxfield.")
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
        self.commander.setToolTip(
            "Comandante: scegli quale carta è il comandante se la lista non lo dice."
        )
        layout.addRow("Comandante", self.commander)
        self.candidates_timer = QTimer(self)
        self.candidates_timer.setSingleShot(True)
        self.candidates_timer.setInterval(600)
        self.candidates_timer.timeout.connect(self.refresh_candidates)
        self.text.textChanged.connect(self.candidates_timer.start)
        layout.addRow(
            button("Carica file…", self.file, "Legge la lista del mazzo da un file di testo.")
        )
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
        box.addWidget(
            button(
                "Importa",
                lambda: self.form.submit(self.accept),
                "Importa il mazzo come prima versione nella libreria.",
            )
        )
        self.cancel_button = button(
            "Annulla operazione",
            lambda: window.jobs.cancel("import"),
            "Interrompe l'importazione in corso.",
        )
        self.cancel_button.hide()  # only while an operation runs
        window.jobs.status.connect(lambda *_: self.cancel_button.show())
        window.jobs.idle.connect(self.cancel_button.hide)
        box.addWidget(self.cancel_button)


def checklist(
    items: list[tuple[str, str]], checked: set[str], tip: str, height: int = 110
) -> QListWidget:
    """A list of boxes: ``items`` are (code, label); the code is kept in the item."""
    box = QListWidget()
    box.setToolTip(tip)
    box.setFixedHeight(height)
    for code, text in items:
        item = QListWidgetItem(text)
        item.setData(Qt.ItemDataRole.UserRole, code)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Checked if code in checked else Qt.CheckState.Unchecked)
        item.setToolTip(tip)
        box.addItem(item)
    return box


def checked_codes(box: QListWidget) -> set[str]:
    codes = set()
    for i in range(box.count()):
        item = box.item(i)
        if item.checkState() == Qt.CheckState.Checked:
            codes.add(item.data(Qt.ItemDataRole.UserRole))
    return codes


def radio(text: str, tip: str, on: bool = False) -> QRadioButton:
    r = QRadioButton(text)
    r.setToolTip(tip)
    r.setChecked(on)
    return r


def column(*widgets: QWidget) -> QWidget:
    """Widgets one under the other; the column never grows taller than its content (T10: no
    empty band under the lists of the profile form when the dialog is tall)."""
    holder = QWidget()
    holder.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
    lay = QVBoxLayout(holder)
    lay.setContentsMargins(0, 0, 0, 0)
    for w in widgets:
        lay.addWidget(w)
    return holder


def hint(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("muted")
    label.setWordWrap(True)
    label.setToolTip(text)
    return label


class ProfileForm(QWidget):
    """The purchase profile as closed choices (S06): the only free text is the name."""

    def __init__(
        self,
        profile: prices.PurchaseProfile,
        set_types: tuple[str, ...] = (),
        countries: tuple[str, ...] = (),
    ) -> None:
        super().__init__()
        self.base = profile
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMinimumHeight(380)
        outer.addWidget(scroll)
        inner = QWidget()
        stack = QVBoxLayout(inner)
        form = QFormLayout()
        stack.addLayout(form)
        stack.addStretch(1)  # a tall dialog leaves the free room under the form, not between rows
        scroll.setWidget(inner)

        def field(label: str, widget: QWidget, tip: str) -> None:
            caption = QLabel(label)
            caption.setToolTip(tip)
            if not widget.toolTip():
                widget.setToolTip(tip)
            form.addRow(caption, widget)

        self.name = QLineEdit(profile.name)
        field("Nome del profilo", self.name, choices.TIPS["name"])

        self.source_buttons = {
            code: radio(text, choices.TIPS[f"source_{code}"], code == profile.source)
            for code, text in choices.SOURCE_LABELS.items()
        }
        self.source_group = QButtonGroup(self)
        for r in self.source_buttons.values():
            self.source_group.addButton(r)
            r.toggled.connect(self.source_changed)
        field("Fonte del prezzo", column(*self.source_buttons.values()), choices.TIPS["source"])

        self.languages = checklist(
            [(c, n) for c, n in choices.LANGUAGE_NAMES.items()],
            set(profile.languages),
            choices.TIPS["languages"],
        )
        field(
            "Lingue",
            column(self.languages, hint("Nessuna spuntata = qualsiasi lingua")),
            choices.TIPS["languages"],
        )

        self.condition = QComboBox()
        for code, text in choices.CONDITION_LABELS.items():
            self.condition.addItem(text, code)
        self.condition.setCurrentIndex(max(0, self.condition.findData(profile.min_condition)))
        field("Condizione minima accettata", self.condition, choices.TIPS["min_condition"])

        self.foil_buttons = {
            code: radio(text, choices.TIPS[f"foil_{code}"], code == profile.foil)
            for code, text in choices.FOIL_LABELS.items()
        }
        self.foil_group = QButtonGroup(self)
        for r in self.foil_buttons.values():
            self.foil_group.addButton(r)
        field("Foil", column(*self.foil_buttons.values()), choices.TIPS["foil"])

        self.allow_signed = QCheckBox("Accetta carte firmate")
        self.allow_altered = QCheckBox("Accetta carte alterate")
        self.allow_graded = QCheckBox("Accetta carte gradate")
        self.zero_only = QCheckBox("Solo venditori CardTrader Zero")
        for box, value, tip in (
            (self.allow_signed, profile.allow_signed, "allow_signed"),
            (self.allow_altered, profile.allow_altered, "allow_altered"),
            (self.allow_graded, profile.allow_graded, "allow_graded"),
            (self.zero_only, profile.cardtrader_zero_only, "cardtrader_zero_only"),
        ):
            box.setChecked(value)
            box.setToolTip(choices.TIPS[tip])
            form.addRow(box)

        codes = choices.country_codes(countries + profile.seller_countries)
        self.countries = checklist(
            [(c, choices.country_label(c)) for c in codes],
            set(profile.seller_countries),
            choices.TIPS["seller_countries"],
        )
        self.country_search = QLineEdit()
        self.country_search.setPlaceholderText("Cerca un paese…")
        self.country_search.setToolTip(choices.TIPS["country_search"])
        self.country_search.textChanged.connect(self.filter_countries)
        field(
            "Paesi dei venditori",
            column(self.country_search, self.countries, hint("Nessuno spuntato = qualsiasi paese")),
            choices.TIPS["seller_countries"],
        )

        types = choices.set_type_codes(set_types, profile.exclude_set_types)
        self.set_types = checklist(
            [(t, choices.set_type_label(t)) for t in types],
            set(profile.exclude_set_types),
            choices.TIPS["exclude_set_types"],
            height=130,
        )
        field("Escludi questi tipi di set", self.set_types, choices.TIPS["exclude_set_types"])

        self.strategy_min = radio(
            choices.STRATEGY_MIN, choices.TIPS["strategy_min"], profile.price_strategy == "min"
        )
        self.strategy_avg = radio(
            choices.STRATEGY_AVG,
            choices.TIPS["strategy_avg"],
            profile.price_strategy == "avg_cheapest",
        )
        self.strategy_group = QButtonGroup(self)
        for r in (self.strategy_min, self.strategy_avg):
            self.strategy_group.addButton(r)
        self.avg_n = spin(1, 999, profile.avg_n)
        self.avg_n.setToolTip(choices.TIPS["avg_n"])
        self.strategy_avg.toggled.connect(self.avg_n.setEnabled)
        self.avg_n.setEnabled(self.strategy_avg.isChecked())
        average = QWidget()
        line = QHBoxLayout(average)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(self.strategy_avg)
        line.addWidget(self.avg_n)
        tail = QLabel(choices.STRATEGY_AVG_TAIL)
        tail.setToolTip(choices.TIPS["strategy_avg"])
        line.addWidget(tail)
        line.addStretch(1)
        field(
            "Prezzo da usare",
            column(self.strategy_min, average),
            choices.TIPS["strategy"],
        )

        self.min_quantity = spin(1, 999, profile.min_quantity)
        field(
            "Copie minime disponibili nell'offerta", self.min_quantity, choices.TIPS["min_quantity"]
        )
        self.fallback = QCheckBox("Se CardTrader non ha offerte valide, usa il prezzo Cardmarket")
        self.fallback.setChecked(profile.fallback == "cardmarket")
        self.fallback.setToolTip(choices.TIPS["fallback"])
        form.addRow(self.fallback)
        self.source_changed()

    def source(self) -> str:
        return next(c for c, r in self.source_buttons.items() if r.isChecked())

    def source_changed(self) -> None:
        """The fallback is about CardTrader listings: it makes no sense with Cardmarket prices."""
        self.fallback.setEnabled(self.source() == "cardtrader")

    def filter_countries(self, text: str) -> None:
        wanted = text.strip().casefold()
        for i in range(self.countries.count()):
            item = self.countries.item(i)
            item.setHidden(bool(wanted) and wanted not in item.text().casefold())

    def values(self) -> dict[str, Any]:
        """The fields of the profile, typed (for :func:`prices.build_profile`)."""
        base = self.base
        return {
            "name": self.name.text().strip(),
            "source": self.source(),
            "languages": choices.keep_order(base.languages, checked_codes(self.languages)),
            "min_condition": self.condition.currentData(),
            "foil": next(c for c, r in self.foil_buttons.items() if r.isChecked()),
            "allow_signed": self.allow_signed.isChecked(),
            "allow_altered": self.allow_altered.isChecked(),
            "allow_graded": self.allow_graded.isChecked(),
            "cardtrader_zero_only": self.zero_only.isChecked(),
            "seller_countries": choices.keep_order(
                base.seller_countries, checked_codes(self.countries)
            ),
            "exclude_set_types": choices.keep_order(
                base.exclude_set_types, checked_codes(self.set_types)
            ),
            "price_strategy": "avg_cheapest" if self.strategy_avg.isChecked() else "min",
            "avg_n": self.avg_n.value(),
            "min_quantity": self.min_quantity.value(),
            "fallback": "cardmarket" if self.fallback.isChecked() else "none",
        }


def token_state(present: bool) -> str:
    """The CardTrader token line: the token itself is never shown."""
    if present:
        return "Token salvato ✓ (cifrato nel Gestore credenziali di Windows)"
    return "Nessun token salvato"


def images_text(files: int, size: int) -> str:
    """ "Immagini: 312 file, 41,2 MB" (Italian decimal comma)."""
    return f"Immagini: {files} file, {megabytes(size)}"


def deck_images_text(files: int, size: int) -> str:
    return f"Immagini dei tuoi mazzi: {files} file, {megabytes(size)} (tenute sempre)"


def other_images_text(files: int, size: int, limit_mb: int) -> str:
    return f"Altre immagini: {files} file, {megabytes(size)} su {limit_mb} MB"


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
        data.addRow("Dimensione", QLabel(megabytes(lib.size)))
        for source, date in lib.sync:
            data.addRow(source, QLabel(local_time(date)))
        if not lib.sync:
            data.addRow("Ultimo sync", QLabel("Nessuna data registrata"))
        data.addRow(
            button(
                "Aggiorna tutto",
                lambda: window.sync_data(sync.SyncRequest(all=True)),
                "Scarica di nuovo carte, tag, combo e prezzi.",
            )
        )
        self.check_start = QCheckBox(
            "Controlla all'avvio se ci sono carte nuove o cambi di ban "
            "(due ricerche su Scryfall, nessun download)"
        )
        self.check_start.setToolTip(
            "All'avvio fa due piccole ricerche su Scryfall e ti avvisa se ci sono carte nuove "
            "o cambi nella lista dei ban. Non scarica niente senza il tuo clic."
        )
        self.check_start.setChecked(current.sync.check_on_start)
        data.addRow(self.check_start)
        self.limit = QSpinBox()
        self.limit.setRange(50, 5000)
        self.limit.setSuffix(" MB")
        self.limit.setValue(current.images.max_cache_mb)
        self.limit.setToolTip(
            "Spazio per le immagini delle carte che non sono nei tuoi mazzi: oltre il limite "
            "si cancellano le meno usate. Quelle dei tuoi mazzi restano sempre."
        )
        self.prefetch = QCheckBox("Scarica in anticipo le immagini dei tuoi mazzi")
        self.prefetch.setToolTip(
            "In background, una alla volta, scarica le immagini delle carte dei mazzi non "
            "archiviati che ancora mancano (serve la rete)."
        )
        self.prefetch.setChecked(current.images.prefetch_decks)
        self.images_info = QLabel()
        self.deck_images_info = QLabel()

        self.last_split = lib.images

        def show_split(split: tuple[tuple[int, int], tuple[int, int]]) -> None:
            self.last_split = split
            self.deck_images_info.setText(deck_images_text(*split[0]))
            self.images_info.setText(other_images_text(*split[1], self.limit.value()))

        self.show_split = show_split
        show_split(lib.images)  # read when the library was loaded: refreshed just below
        window.jobs.start(
            "images-size",
            "Dimensione immagini",
            lambda s, p, c: images.cache_split(s),
            show_split,
            quiet=True,
        )
        self.limit.valueChanged.connect(lambda _: show_split(self.last_split))
        self.clear_images_button = button(
            "Svuota immagini…",
            self.clear_images,
            "Cancella tutte le immagini delle carte scaricate: si riscaricano quando servono.",
        )
        data.addRow(self.deck_images_info)
        data.addRow(self.images_info, self.clear_images_button)
        data.addRow("Spazio massimo per le altre immagini (MB)", self.limit)
        data.addRow(self.prefetch)
        data.addRow(
            button("Cancella cache…", self.clear, "Cancella i download in cache (si riscaricano).")
        )
        data.addRow(
            button("Backup…", lambda: self.copy(False), "Salva una copia del database in un file."),
            button(
                "Ripristino…",
                lambda: self.copy(True),
                "Sostituisce il database attivo con un backup.",
            ),
        )
        ct = tab("CardTrader")
        self.token = QLineEdit()
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.token.setToolTip("Il token CardTrader: non viene mai mostrato dopo il salvataggio.")
        self.has_token = lib.has_token
        self.token_state = QLabel(token_state(self.has_token))
        self.token_state.setWordWrap(True)
        ct.addRow("Stato", self.token_state)
        ct.addRow("Token", self.token)
        ct.addRow(
            button(
                "Verifica",
                self.verify,
                "Controlla che il token scritto sia accettato da CardTrader.",
            ),
            button(
                "Salva token",
                self.save_token,
                "Salva token: memorizza il token nel Gestore credenziali di Windows, cifrato.",
            ),
        )
        ct.addRow(
            button(
                "Rimuovi token",
                lambda: window.jobs.start(
                    "token",
                    "Rimozione token",
                    lambda s, p, c: settings.forget_secret(settings.DEFAULT_TOKEN_NAME),
                    lambda _: self.token_saved(False),
                ),
                "Cancella il token salvato dal Gestore credenziali di Windows.",
            )
        )
        profiles = tab("Profili d’acquisto")
        self.profiles = {p.name: p for p in current.purchase_profile}
        self.selector = combo(
            list(self.profiles), current.active_purchase_profile, choices.TIPS["profiles"]
        )
        profiles.addRow(self.selector)
        self.profile = self.make_form(self.profiles[self.selector.currentText()])
        profiles.addRow(self.profile)
        self.selector.currentTextChanged.connect(self.change_profile)
        profiles.addRow(
            button(
                "Salva profilo",
                self.save_profile,
                "Salva il profilo e ricalcola i prezzi senza rete (un nome nuovo ne crea uno).",
            ),
            button(
                "Elimina profilo",
                self.delete_profile,
                "Elimina il profilo scelto (non l'ultimo, non quello attivo).",
            ),
        )
        sim = tab("Simulazione")
        self.games = spin(
            lib.gui.min_games,
            lib.gui.max_games,
            current.sim.n_games_default,
            "Quante partite simula il pulsante dell'Analisi.",
        )
        self.batch = spin(
            1,
            lib.gui.max_games,
            current.sim.live_batch,
            "Ogni quante partite si aggiornano i grafici durante la simulazione.",
        )
        self.seed = spin(
            0,
            2147483647,
            current.sim.seed,
            "Lo stesso seed dà gli stessi risultati a ogni simulazione.",
        )
        for label, w in (("Partite", self.games), ("Batch live", self.batch), ("Seed", self.seed)):
            sim.addRow(label, w)
        appearance = tab("Aspetto")
        self.theme = combo(
            ["system", "light", "dark"],
            current.ui.theme,
            "Tema dei colori: come il sistema, chiaro o scuro.",
        )
        self.images = QCheckBox("Scarica immagini su richiesta")
        self.images.setToolTip(
            "Scarica l'immagine di una carta quando la apri o la selezioni, e la mostra al "
            "passaggio del mouse (serve la rete)."
        )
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
                    title, partial(open_path, path), f"Apre la cartella «{title}» in Esplora file."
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
                "Apre il file con i valori numerici personalizzati.",
            )
        )
        layout.addWidget(
            button(
                "Salva impostazioni",
                self.save,
                "Salva le impostazioni di tema, immagini e simulazione.",
            )
        )
        self.feedback = QLabel()
        layout.addWidget(self.feedback)
        self.cancel_button = button(
            "Annulla operazione", window.jobs.cancel, "Interrompe l'operazione in corso."
        )
        self.cancel_button.hide()  # only while an operation runs, like the one of the status bar
        layout.addWidget(self.cancel_button)
        window.jobs.status.connect(self.show_progress)
        window.jobs.idle.connect(self.cancel_button.hide)

    def show_progress(self, msg: str, done: int, total: int) -> None:
        self.feedback.setText(msg)
        self.cancel_button.show()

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

    def make_form(self, profile: prices.PurchaseProfile) -> ProfileForm:
        lib = self.main_window.require_library()
        return ProfileForm(profile, lib.set_types, lib.countries)

    def change_profile(self, name: str) -> None:
        old = self.profile
        self.profile = self.make_form(self.profiles[name])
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
                s, prices.build_profile(base, **values), create=values["name"] != base.name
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

    def clear_images(self) -> None:
        if (
            QMessageBox.question(
                self,
                "Immagini",
                "Cancellare le immagini scaricate? Si riscaricano quando servono.",
            )
            == QMessageBox.StandardButton.Yes
        ):
            self.main_window.jobs.start(
                "images-clear",
                "Pulizia immagini",
                lambda s, p, c: (images.clear_images(s, c), images.cache_split(s))[1],
                self.show_split,
                quiet=True,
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
            self.check_start.isChecked(),
            self.limit.value(),
            self.prefetch.isChecked(),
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
                "Scarica le carte e le combo e le classifica: serve la rete.",
            )
        )
        self.progress = QLabel()
        data.addWidget(self.progress)
        window.jobs.status.connect(self.show_progress)
        data.addWidget(
            button(
                "Annulla download",
                lambda: window.jobs.cancel("sync"),
                "Interrompe il download in corso.",
            )
        )
        self.token = QLineEdit()
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.token.setPlaceholderText("Lascia vuoto per saltare")
        self.token.setToolTip(
            "Il token CardTrader (facoltativo): serve per i prezzi delle offerte reali."
        )
        page("Token CardTrader facoltativo").addWidget(self.token)
        settings_ = window.require_library().settings
        self.base = next(
            p for p in settings_.purchase_profile if p.name == settings_.active_purchase_profile
        )
        lib = window.require_library()
        self.profile = ProfileForm(self.base, lib.set_types, lib.countries)
        page("Profilo d’acquisto").addWidget(self.profile)
        self.form = ImportForm(window)
        page("Importa il primo mazzo o termina per saltare").addWidget(self.form)
        self.committing = False
        for which, text, tip in (
            (QWizard.WizardButton.BackButton, "Indietro", "Torna alla pagina precedente."),
            (QWizard.WizardButton.NextButton, "Avanti", "Va alla pagina successiva."),
            (QWizard.WizardButton.FinishButton, "Fine", "Salva le scelte e chiude il primo avvio."),
            (QWizard.WizardButton.CancelButton, "Annulla", "Chiude il primo avvio senza salvare."),
        ):
            self.setButtonText(which, text)
            wizard_button = self.button(which)
            if wizard_button is not None:
                wizard_button.setToolTip(tip)

    def show_progress(self, msg: str, done: int, total: int) -> None:
        self.progress.setText(msg)

    def accept(self) -> None:
        if self.committing:
            return
        token, values = self.token.text().strip(), self.profile.values()

        def setup(s: Any, p: Any, c: Any) -> None:
            profile = prices.build_profile(self.base, **values)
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
        self.edit.setToolTip("Scrivi il nome esatto del mazzo per poterlo eliminare.")
        self.edit.textChanged.connect(self.check)
        box.addWidget(self.edit)
        line = QHBoxLayout()
        line.addStretch(1)
        self.archive_button = button(
            "Archivia invece", self.archive, "Toglie il mazzo dalla lista senza eliminarlo."
        )
        self.cancel_button = button("Annulla", self.reject, "Chiude la finestra senza fare nulla.")
        self.delete_button = button(
            "Elimina",
            self.delete,
            "Elimina definitivamente il mazzo (attivo solo col nome esatto).",
        )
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
