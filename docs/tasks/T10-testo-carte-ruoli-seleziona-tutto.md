# T10 — Testo delle carte al passaggio del mouse, ruoli in inglese, «seleziona tutto», rifiniture di S06

> Codice già provato dall'architetto su `main` (`e16ccf4`, con S06): ruff, mypy e pytest puliti
> (216 test, Linux, `QT_QPA_PLATFORM=offscreen`). Esegui alla lettera (AGENTS.md regola 10).
> Riferimento: `docs/BACKLOG.md` §2 e la revisione di S06 in `docs/OPEN_QUESTIONS.md`.

Branch: `feat-hover-roles` (da `main` aggiornato). PR: "T10: testo carte, ruoli in inglese, seleziona tutto".
**Non mergiare la PR**: la revisione dell'architetto viene prima del merge.

## Cosa cambia
1. Passando il mouse sul nome di una carta (lista del mazzo; colonne *Esce* ed *Entra* dei
   Suggerimenti) compare costo, tipo e testo Oracle inglese della carta.
2. I ruoli hanno i nomi inglesi di EDHREC/Scryfall (Draw, Removal, Board wipe, Mana rock…); il
   tooltip sui ruoli dà il significato in italiano. Anche il filtro ruoli della ricerca carte e la
   scheda «Ruoli» del dettaglio carta mostrano i nomi, non i codici (`RAMP_ROCK`).
3. Suggerimenti: una casella nell'intestazione della prima colonna seleziona o deseleziona tutti i
   suggerimenti visibili. Mai spuntata all'apertura, agisce solo al clic dell'utente (regola 9
   riscritta in AGENTS.md, decisione di Davide del 2026-12-15).
4. Rifiniture di S06: niente fasce vuote sotto gli elenchi Lingue e Paesi del modulo profilo; il
   riepilogo del profilo usa i nomi delle lingue («Italiano, Inglese · ≥ SP · …»); i file passati a
   fine riga LF tornano CRLF come il resto del repository.

## Passo 0 — Commit dei documenti dell'architetto
```powershell
git switch main; git pull --ff-only; git switch -c feat-hover-roles
git add docs/tasks/T10-testo-carte-ruoli-seleziona-tutto.md docs/OPEN_QUESTIONS.md
git commit -m "T10 (task) e revisione di S06"
```

## Passo 1 — `src/mtgtool/gui/labels.py`
Sostituisci tutto dall'inizio del file fino alla riga `    return ROLE_LABELS.get(role, role)`
compresa (cioè docstring, `import re`, `ROLE_LABELS` e `role_label`) con:
```python
"""Names of the card roles (docs/03 §2), card tooltips and Italian validation messages for the
interface.

The roles keep the English names players use on EDHREC and Scryfall (Draw, Ramp, Removal…); the
tooltip gives the Italian meaning (T10).
"""

import re
from html import escape

from mtgtool.domain.models import Card

ROLE_LABELS = {
    "LAND": "Land",
    "RAMP_ROCK": "Mana rock",
    "RAMP_DORK": "Mana dork",
    "RAMP_LAND": "Land ramp",
    "RAMP_RITUAL": "Ritual",
    "FAST_MANA": "Fast mana",
    "COST_REDUCER": "Cost reducer",
    "DRAW": "Draw",
    "TUTOR": "Tutor",
    "REMOVAL": "Removal",
    "BOARD_WIPE": "Board wipe",
    "COUNTER": "Counterspell",
    "PROTECTION": "Protection",
    "RECURSION": "Recursion",
    "GRAVEYARD_HATE": "Graveyard hate",
    "LIFEGAIN": "Lifegain",
    "DRAIN": "Drain",
    "SAC_OUTLET": "Sac outlet",
    "TOKEN_MAKER": "Tokens",
    "FINISHER": "Finisher",
    "STAX": "Stax",
    "MASS_LAND_DENIAL": "Land destruction",
    "EXTRA_TURN": "Extra turn",
}

# What each role means, in Italian: the tooltip of the role names
ROLE_MEANINGS = {
    "LAND": "terra",
    "RAMP_ROCK": "artefatto che produce mana",
    "RAMP_DORK": "creatura che produce mana",
    "RAMP_LAND": "cerca o mette in gioco terre in più",
    "RAMP_RITUAL": "mana in più per un turno solo",
    "FAST_MANA": "mana in più a costo 0-1",
    "COST_REDUCER": "riduce il costo delle altre magie",
    "DRAW": "pesca carte",
    "TUTOR": "cerca una carta nel grimorio",
    "REMOVAL": "rimuove un permanente avversario",
    "BOARD_WIPE": "spazza via molti permanenti",
    "COUNTER": "contromagia",
    "PROTECTION": "protegge le tue carte",
    "RECURSION": "riprende carte dal cimitero",
    "GRAVEYARD_HATE": "colpisce i cimiteri",
    "LIFEGAIN": "guadagno di punti vita",
    "DRAIN": "fa perdere vita agli avversari",
    "SAC_OUTLET": "sacrifica permanenti a piacere",
    "TOKEN_MAKER": "crea pedine",
    "FINISHER": "chiude la partita",
    "STAX": "rallenta gli avversari",
    "MASS_LAND_DENIAL": "distrugge molte terre",
    "EXTRA_TURN": "turni aggiuntivi",
}
_BY_LABEL = {label: role for role, label in ROLE_LABELS.items()}


def role_label(role: str) -> str:
    return ROLE_LABELS.get(role, role)


def roles_tip(text: str) -> str:
    """Tooltip of a " · "-joined list of role names: each name with its Italian meaning."""
    lines = []
    for label in (x for x in text.split(" · ") if x):
        meaning = ROLE_MEANINGS.get(_BY_LABEL.get(label, ""), "")
        lines.append(f"{label}: {meaning}" if meaning else label)
    return "\n".join(lines)


def card_tip(card: Card) -> str:
    """Tooltip of a card name: name and cost, type, English Oracle text (rich text, so it wraps)."""
    head = f"<b>{escape(card.name)}</b>"
    if card.mana_cost:
        head += f" {escape(card.mana_cost)}"
    parts = [head, f"<i>{escape(card.type_line)}</i>"]
    if card.oracle_text:
        parts.append(escape(card.oracle_text).replace("\n", "<br>"))
    return "<qt>" + "<br>".join(parts) + "</qt>"
```
Il resto del file (da `# The CLI keeps the English messages` in giù) non cambia.

## Passo 2 — `src/mtgtool/gui/deck_list.py`
1. Dopo `from mtgtool.gui.analysis import RoleChips` aggiungi:
```python
from mtgtool.gui.labels import roles_tip
```
2. In `CardRow` sostituisci il commento di `roles` e aggiungi il campo `tip` dopo `removable`:
```python
    roles: str  # " · "-joined role names (the two strongest)
```
```python
    removable: bool
    tip: str = ""  # tooltip of the name: cost, type and Oracle text (labels.card_tip)
```
3. In `DeckListModel.data` sostituisci
```python
        if role == Qt.ItemDataRole.ToolTipRole and column in (NAME, ROLES, PRICE):
            return cell_text(card, column)
```
con
```python
        if role == Qt.ItemDataRole.ToolTipRole and column == NAME:
            return card.tip or card.name
        if role == Qt.ItemDataRole.ToolTipRole and column == ROLES:
            return roles_tip(card.roles)
        if role == Qt.ItemDataRole.ToolTipRole and column == PRICE:
            return cell_text(card, column)
```

## Passo 3 — `src/mtgtool/gui/deck_area.py`
1. Import: `from mtgtool.gui.labels import ROLE_LABELS, it_error, role_label` diventa
```python
from mtgtool.gui.labels import ROLE_LABELS, card_tip, it_error, role_label
```
2. Il filtro ruoli: sostituisci `        self.role.addItems(["Tutti i ruoli", *editor.role_names()])` con
```python
        self.role.addItem("Tutti i ruoli", "")
        for code in editor.role_names():
            self.role.addItem(role_label(code), code)
```
3. In `search`, la riga `            self.role.currentText() if self.role.currentIndex() else "",` diventa
```python
            str(self.role.currentData() or ""),
```
4. In `card_row`, l'ultimo argomento di `CardRow(...)` è `e.board != "commander",`: aggiungi dopo di
   lui la riga
```python
            card_tip(e.card),
```

## Passo 4 — `src/mtgtool/gui/analysis.py`
1. Dopo `from mtgtool.gui.charts import Chart` aggiungi `from mtgtool.gui.labels import role_label`.
2. Subito prima di `def open_detail(` aggiungi:
```python
def roles_row(row: Any) -> tuple[str, object, object]:
    """A row of the "Ruoli" tab: the role by its name, not its code."""
    return (role_label(str(row[0])), row[1], row[2])


```
3. In `show_detail` la riga della scheda Ruoli diventa:
```python
        ("Ruoli", ("Ruolo", "Intensità", "Sorgente"), [roles_row(r) for r in sheet.roles]),
```

## Passo 5 — `src/mtgtool/services/cards.py`
1. Dopo `import sqlite3` aggiungi `from collections.abc import Iterable`.
2. Subito prima di `def card_sheet(` aggiungi:
```python
def cards_by_name(session: Session, names: Iterable[str]) -> dict[str, Card]:
    """The cards named in ``names`` (unknown names are left out): for the card tooltips."""
    found = {}
    for name in dict.fromkeys(names):
        card = repo_cards.find_card(session.conn, name)
        if card is not None:
            found[name] = card
    return found


```

## Passo 6 — `src/mtgtool/gui/suggestions_area.py`
1. Docstring del modulo: il secondo paragrafo diventa
```python
The tool suggests, the user chooses (AGENTS.md rule 9): the table opens with NOTHING ticked; the
box in the header ticks or unticks every visible suggestion only when the user clicks it; nothing is
saved here: "Porta nel mazzo →" only puts the chosen changes in the pending changes of the Mazzo
area, where the user saves them explicitly.
```
2. Import: `from mtgtool.gui.labels import it_error` diventa le due righe
```python
from mtgtool.domain.models import Card
from mtgtool.gui.labels import card_tip, it_error
```
   e `from mtgtool.services import compute, decks, goals, optimize` diventa
   `from mtgtool.services import cards, compute, decks, goals, optimize`.
3. Docstring di `SuggestionTable`:
```python
    """Suggestions with a choice box each. NOTHING is checked when it is filled; the box in the
    header ticks or unticks all the visible ones, only when the user clicks it (AGENTS.md
    rule 9)."""
```
4. In `SuggestionTable.__init__`, subito PRIMA di `        self.setSortingEnabled(True)` aggiungi:
```python
        # sorted by "#" at first: the arrow is not drawn under the "select all" box of column 0
        self.horizontalHeader().setSortIndicator(1, Qt.SortOrder.AscendingOrder)
```
5. Sostituisci
```python
        self.itemChanged.connect(self.changed)

    def changed(self, item: QTableWidgetItem) -> None:
        if item.column() == 0:
            self.picked.emit()
```
con
```python
        self.itemChanged.connect(self.changed)
        self.all_box = QCheckBox(header)  # "seleziona / deseleziona tutto", over the first column
        self.all_box.setToolTip(
            "Seleziona o deseleziona tutti i suggerimenti visibili (all'apertura nessuno è scelto)."
        )
        self.all_box.clicked.connect(self.toggle_all)
        header.sectionResized.connect(lambda *_: self.place_all_box())
        header.geometriesChanged.connect(self.place_all_box)

    def changed(self, item: QTableWidgetItem) -> None:
        if item.column() == 0:
            self.sync_all_box()
            self.picked.emit()

    def visible_boxes(self) -> list[QTableWidgetItem]:
        return [
            box
            for r in range(self.rowCount())
            if not self.isRowHidden(r) and (box := self.item(r, 0)) is not None
        ]

    def sync_all_box(self) -> None:
        """The header box shows whether none, some or all the visible suggestions are ticked."""
        boxes = self.visible_boxes()
        ticked = sum(b.checkState() == Qt.CheckState.Checked for b in boxes)
        if boxes and ticked == len(boxes):
            state = Qt.CheckState.Checked
        elif ticked:
            state = Qt.CheckState.PartiallyChecked
        else:
            state = Qt.CheckState.Unchecked
        self.all_box.setCheckState(state)

    def toggle_all(self) -> None:
        """Tick every visible suggestion, or untick them all if they are all ticked already."""
        boxes = self.visible_boxes()
        tick = not boxes or any(b.checkState() != Qt.CheckState.Checked for b in boxes)
        self.blockSignals(True)
        for box in boxes:
            box.setCheckState(Qt.CheckState.Checked if tick else Qt.CheckState.Unchecked)
        self.blockSignals(False)
        self.sync_all_box()
        self.viewport().update()
        self.picked.emit()

    def place_all_box(self) -> None:
        header = self.horizontalHeader()
        size = self.all_box.sizeHint()
        free = max(0, header.sectionSize(0) - size.width())
        left = header.sectionViewportPosition(0) + free // 2
        self.all_box.setGeometry(left, (header.height() - size.height()) // 2, *size.toTuple())

    def set_card_tips(self, found: dict[str, Card]) -> None:
        """Card text (cost, type, Oracle text) in the tooltips of "Esce" and "Entra"."""
        for r in range(self.rowCount()):
            for c in NAME_COLUMNS:
                item = self.item(r, c)
                card = found.get(item.data(Qt.ItemDataRole.UserRole)) if item else None
                if item is not None and card is not None:
                    item.setToolTip(card_tip(card))
```
6. In `fill`: dopo `            leaving.setToolTip(leaving.text())` aggiungi
   `            leaving.setData(Qt.ItemDataRole.UserRole, s.out_name)`; dopo
   `            entering.setToolTip(entering.text())` aggiungi
   `            entering.setData(Qt.ItemDataRole.UserRole, s.in_name)`.
7. Sempre in `fill`, tra `        self.blockSignals(False)` e `        self.picked.emit()` (le ultime righe)
   aggiungi:
```python
        self.all_box.setCheckState(Qt.CheckState.Unchecked)  # never ticked when it opens
        self.place_all_box()
```
8. In `show_kind`, dopo il ciclo `for` aggiungi (fuori dal ciclo) `        self.sync_all_box()`.
9. In `SuggestionsArea.show_set`, dopo `        self.table.fill(shown.suggestions)` aggiungi:
```python
        names = [n for s in shown.suggestions for n in (s.out_name, s.in_name) if n]
        self.main_window.jobs.start(
            "card-tips",
            "Testo delle carte",
            lambda s, p, c: cards.cards_by_name(s, names),
            self.table.set_card_tips,
        )
```

## Passo 7 — Nomi delle lingue in un solo posto
1. `src/mtgtool/prices/profile.py`: subito prima di `FOIL_MODES = ("exclude", "allow", "only")` aggiungi
```python
# CardTrader language code -> Italian name (profile form, summaries), in the order of the form
LANGUAGE_NAMES = {
    "en": "Inglese",
    "it": "Italiano",
    "fr": "Francese",
    "de": "Tedesco",
    "es": "Spagnolo",
    "pt": "Portoghese",
    "jp": "Giapponese",
    "kr": "Coreano",
    "ru": "Russo",
    "zh-CN": "Cinese semplificato",
    "zh-TW": "Cinese tradizionale",
    "nl": "Olandese",
    "cz": "Ceco",
    "hu": "Ungherese",
    "pl": "Polacco",
}
```
   e in `describe` sostituisci la docstring e la prima voce di `parts`:
```python
    """Short text for reports: ``Italiano, Inglese · ≥ SP · no foil · CardTrader`` (docs/12 §5)."""
```
```python
        ", ".join(LANGUAGE_NAMES.get(c, c) for c in profile.languages)
        if profile.languages
        else "qualsiasi lingua",
```
2. `src/mtgtool/gui/choices.py`: cancella il commento `# CardTrader language code -> Italian name, in
   the order of the form` e tutto il dizionario `LANGUAGE_NAMES` che lo segue, e al loro posto metti:
```python
from mtgtool.prices.profile import LANGUAGE_NAMES as LANGUAGE_NAMES  # one table, also for summaries
```
   (il `as` serve a mypy: `dialogs.py` usa `choices.LANGUAGE_NAMES`).

## Passo 8 — `src/mtgtool/gui/dialogs.py`, modulo del profilo senza fasce vuote
1. Negli import di `PySide6.QtWidgets` aggiungi `QSizePolicy,` dopo `QScrollArea,`.
2. `def column(*widgets: QWidget) -> QWidget:` diventa:
```python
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
```
3. In `ProfileForm.__init__` sostituisci `        form = QFormLayout(inner)` con
```python
        stack = QVBoxLayout(inner)
        form = QFormLayout()
        stack.addLayout(form)
        stack.addStretch(1)  # a tall dialog leaves the free room under the form, not between rows
```

## Passo 9 — Test esistenti che nominano i ruoli in italiano
- `tests/test_gui.py`: `assert any(g.label == "Terra" for g in model.groups)` → `"Land"`.
- `tests/test_decklist.py`, in `test_role_groups_use_the_strongest_role`: `("Rocce di mana", ["Rock"]),`
  → `("Mana rock", ["Rock"]),` e `("Pescate", ["Both"]),` → `("Draw", ["Both"]),`.

## Passo 10 — Test, nuovo file `tests/test_t10.py`
```python
"""T10: card text on hover, English role names, "select / deselect all" in Suggerimenti, profile
form without empty bands, language names in the profile summary."""

from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTabWidget
from pytestqt.qtbot import QtBot
from tests.test_gui import desktop_deck, open_window  # noqa: F401  (desktop_deck: fixture)

from mtgtool.config import Config
from mtgtool.domain.models import Card, Role
from mtgtool.gui.deck_list import NAME, ROLES
from mtgtool.gui.dialogs import Settings
from mtgtool.gui.labels import ROLE_LABELS, ROLE_MEANINGS, card_tip, role_label, roles_tip
from mtgtool.prices.profile import describe
from mtgtool.services import cards
from mtgtool.services.session import Session

CARD = Card(
    "x", "Odd <Card>", "{1}{W}", 2.0, "Creature — Cleric", "Lifelink\nWhen this enters, draw.",
    ("W",), ("W",), (), (), "1", "1", False, False, False, True, None, None,
)  # fmt: skip


def test_roles_have_english_names_and_italian_meanings() -> None:
    assert set(ROLE_LABELS) == {str(r) for r in Role} == set(ROLE_MEANINGS)
    assert role_label("DRAW") == "Draw" and role_label("BOARD_WIPE") == "Board wipe"
    assert role_label("UNKNOWN") == "UNKNOWN"
    assert roles_tip("Draw · Removal") == (
        "Draw: pesca carte\nRemoval: rimuove un permanente avversario"
    )


def test_card_tip_is_escaped_rich_text() -> None:
    tip = card_tip(CARD)
    assert tip.startswith("<qt>") and "<b>Odd &lt;Card&gt;</b> {1}{W}" in tip
    assert "<i>Creature — Cleric</i>" in tip and "Lifelink<br>When this enters, draw." in tip
    assert "<br><br>" not in card_tip(replace(CARD, oracle_text=""))


def test_cards_by_name(session: Session) -> None:
    found = cards.cards_by_name(session, ["Sol Ring", "sol ring", "No Such Card", "Sol Ring"])
    assert set(found) == {"Sol Ring", "sol ring"} and found["Sol Ring"].type_line == "Artifact"


def test_profile_summary_uses_language_names(cfg: Config) -> None:
    gioco = cfg.defaults.purchase_profile[0]
    assert describe(gioco).startswith("Italiano, Inglese · ≥ SP · no foil")
    assert describe(replace(gioco, languages=("xx",))).startswith("xx ·")


@pytest.mark.usefixtures("desktop_deck")
def test_deck_list_tooltips_and_role_filter(qtbot: QtBot) -> None:
    window, errors = open_window(qtbot)
    deck = window.deck_area
    model = deck.cards.cards
    qtbot.waitUntil(lambda: model.groups != [] and not window.jobs.active, timeout=20000)
    group = model.index(1, 0)  # first group after the commander
    name_tip = model.index(0, NAME, group).data(Qt.ItemDataRole.ToolTipRole)
    card = model.card_at(model.index(0, NAME, group))
    assert card is not None and name_tip == card.tip and "<i>" in name_tip
    roles = model.index(0, ROLES, group)
    assert ":" in roles.data(Qt.ItemDataRole.ToolTipRole)  # "Draw: pesca carte"
    assert deck.role.itemText(0) == "Tutti i ruoli" and deck.role.itemData(0) == ""
    draw = deck.role.findData("DRAW")
    assert deck.role.itemText(draw) == "Draw"
    assert not errors
    window.close()


@pytest.mark.usefixtures("desktop_deck")
def test_suggestions_select_all_only_on_click(qtbot: QtBot) -> None:
    window, errors = open_window(qtbot)
    window.set_area(2)
    area = window.suggestions
    table = area.table
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    area.budget.setValue(150)
    area.start()
    qtbot.waitUntil(lambda: table.rowCount() > 0 and not window.jobs.active, timeout=60000)
    rows = table.rowCount()
    assert table.numbers() == [] and table.all_box.checkState() == Qt.CheckState.Unchecked
    assert table.all_box.toolTip() and table.all_box.isVisible()
    table.all_box.click()  # the user's choice: every suggestion
    assert len(table.numbers()) == rows and table.all_box.checkState() == Qt.CheckState.Checked
    assert area.bring_button.isEnabled()
    item = table.item(0, 0)
    item.setCheckState(Qt.CheckState.Unchecked)
    assert table.all_box.checkState() == Qt.CheckState.PartiallyChecked
    table.all_box.click()  # some ticked: ticks the rest
    assert len(table.numbers()) == rows
    table.all_box.click()  # all ticked: unticks them all
    assert table.numbers() == [] and table.all_box.checkState() == Qt.CheckState.Unchecked
    table.all_box.click()
    table.fill(area.shown.suggestions)  # type: ignore[union-attr]  # a new fill: nothing ticked
    assert table.numbers() == [] and table.all_box.checkState() == Qt.CheckState.Unchecked
    # card text (cost, type, Oracle text) in the tooltips of "Esce" / "Entra"
    area.show_set(area.shown)  # type: ignore[arg-type]
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=20000)
    named = [
        table.item(r, c)
        for r in range(table.rowCount())
        for c in (3, 4)
        if table.item(r, c).data(Qt.ItemDataRole.UserRole)
    ]
    assert named and all(item.toolTip().startswith("<qt>") for item in named)
    qtbot.waitUntil(lambda: not window.jobs.active, timeout=30000)
    assert not errors
    window.close()


@pytest.mark.usefixtures("desktop_deck")
def test_profile_form_has_no_empty_band(qtbot: QtBot) -> None:
    window, errors = open_window(qtbot)
    dialog = Settings(window)
    qtbot.addWidget(dialog)
    dialog.resize(640, 1300)  # taller than the form: the free room must stay under it
    dialog.show()
    tabs = dialog.findChild(QTabWidget)
    assert tabs is not None
    tabs.setCurrentIndex(2)
    qtbot.wait(50)
    for checklist in (dialog.profile.languages, dialog.profile.countries):
        holder = checklist.parentWidget()
        assert holder is not None
        content = sum(
            w.height() for w in holder.findChildren(type(holder)) if w.parentWidget() is holder
        )
        spacing = holder.layout().spacing() * (holder.layout().count() - 1)
        assert holder.height() <= content + spacing + 2, (holder.height(), content)
    dialog.close()
    assert not errors
    window.close()
```

## Passo 11 — Documenti
1. `AGENTS.md`, regola 9: le due righe finali
```
   Vietati: "applica tutto", "accetta proposta", selezioni pre-spuntate, "seleziona tutti", salvataggi
   automatici.
```
   diventano
```
   Vietati: "applica tutto", "accetta proposta", selezioni pre-spuntate e salvataggi automatici.
   Ammessa (2026-12-15): la casella «seleziona / deseleziona tutto» nell'intestazione di un elenco di
   suggerimenti, mai spuntata all'apertura, che agisce solo quando l'utente la clicca.
```
2. `docs/11-desktop-app.md` (§5.9, rev. 2026-12-13): `pre-spuntata, nessun "seleziona tutti", nessun "applica".**`
   diventa
```
pre-spuntata, nessun "applica".** La casella nell'intestazione della prima colonna seleziona o
deseleziona tutti i suggerimenti visibili, solo quando l'utente la clicca (T10).
```
3. `docs/guida-utente.md`:
   - §6 punto 1: la riga `   più usate che non hai).` diventa
```
   più usate che non hai). Passa il mouse sul nome di una carta per leggerne costo, tipo e testo
   (in inglese, come su Scryfall); sui ruoli per il loro significato. I ruoli hanno i nomi inglesi
   usati da EDHREC e Scryfall: *Draw* = pesca carte, *Removal* = rimozione, *Board wipe* = spazza il
   campo, *Ramp*, *Tutor*, *Finisher*…
```
   - Suggerimenti, punto 4: la riga `   delta della tua selezione.` diventa
```
   delta della tua selezione. La casella nell'intestazione della prima colonna li spunta tutti (o li
   toglie tutti) con un clic, se preferisci partire da lì. Passa il mouse su una carta di *Esce* o
   *Entra* per leggerne costo, tipo e testo.
```
4. `docs/12-purchase-preferences.md`: l'esempio `(it, en · ≥ SP · no foil)` diventa
   `(Italiano, Inglese · ≥ SP · no foil · CardTrader)`.

## Passo 12 — Fine riga CRLF
S06 ha salvato alcuni file con fine riga LF (tutto il resto del repository è CRLF): su GitHub il diff
mostrava l'intero file cambiato. Dopo i passi precedenti, dalla radice del repository:
```powershell
$utf8 = New-Object System.Text.UTF8Encoding $false
foreach ($f in "src/mtgtool/gui/choices.py", "src/mtgtool/gui/dialogs.py", "src/mtgtool/gui/topbar.py",
               "src/mtgtool/services/prices.py", "tests/test_t10.py",
               "docs/tasks/S06-profili-e-spiegazioni.md") {
    $t = [IO.File]::ReadAllText((Resolve-Path $f)) -replace "`r?`n", "`r`n"
    [IO.File]::WriteAllText((Resolve-Path $f), $t, $utf8)
}
git diff --ignore-cr-at-eol --stat
```
L'ultimo comando deve elencare solo i file dei passi 1–11 (niente `topbar.py`, `services/prices.py`,
`S06-…`: per loro cambia solo il fine riga).

## Passo 13 — Screenshot
`.github/review/t10/`: (1) area Suggerimenti dopo una ricerca, con la casella nell'intestazione e un
suggerimento spuntato; (2) Impostazioni › Profili d'acquisto con la finestra alta 1300 px (nessuna fascia
vuota sotto Lingue e Paesi); (3) area Mazzo raggruppata per ruolo (nomi inglesi). Bastano `grab()` in uno
script usa-e-getta, non committarlo.

## Verifica
```
uv run ruff check src tests tools
uv run mypy src
uv run pytest -q
```
Commit: `T10: testo carte, ruoli in inglese, seleziona tutto`. Push e PR con l'output della verifica.
Non mergiare: la revisione dell'architetto viene prima del merge.
