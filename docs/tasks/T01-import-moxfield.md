# T01 — Import da Moxfield: carte a due facce e scelta del comandante

> Codice già provato dall'architetto su una copia di `main` del 2026-12-14: con questi passi
> pytest (112 test), mypy e ruff sono puliti.

Branch: `fix-import-moxfield` (da `main` aggiornato). PR: "T01: import Moxfield (due facce, comandante)".

## Problema (per contesto, non serve ragionarci)
- Moxfield esporta le carte a due facce con una barra sola: `1 Unholy Annex / Ritual Chamber`.
  Il DB usa `Unholy Annex // Ritual Chamber` → la carta non viene trovata.
- L'export di Moxfield mette il comandante in fondo (anche senza riga vuota prima). Oggi il
  comandante si riconosce solo con la sezione `Commander`, con `*CMDR*` o nel primo blocco.

## Passo 1 — `src/mtgtool/db/repo_cards.py`
Sostituisci la funzione `find_card` con queste due funzioni:

```python
def name_variants(name: str) -> list[str]:
    """Names to try for a deck-list line: as written, then Moxfield's ``A / B`` as ``A // B``
    and its front face ``A``."""
    variants = [name]
    if " // " not in name and " / " in name:
        variants.append(name.replace(" / ", " // "))
        variants.append(name.split(" / ", 1)[0])
    return variants


def find_card(conn: sqlite3.Connection, name: str) -> Card | None:
    """Exact ``name_norm`` match, then ``front_name_norm`` (docs/07 §1.4), for every variant."""
    for variant in name_variants(name):
        norm = normalize_name(variant)
        row = conn.execute("SELECT * FROM card WHERE name_norm = ?", (norm,)).fetchone()
        if row is None:
            row = conn.execute(
                "SELECT * FROM card WHERE front_name_norm = ?", (norm,)
            ).fetchone()
        if row is not None:
            return card_from_row(row)
    return None
```

## Passo 2 — `src/mtgtool/decks/io_text.py`, funzione `parse_text`
Sostituisci il blocco che va da `guessed = False` fino alla riga `return ParseOutput(...)` inclusa con:

```python
    guessed = False
    guessed_block = -1
    if not explicit_commander and raw and all(r[3] == "main" for r in raw):
        blocks = sorted({r[7] for r in raw})
        if len(blocks) >= 2:
            first = [r for r in raw if r[7] == blocks[0]]
            last = [r for r in raw if r[7] == blocks[-1]]
            if len(first) <= 2:
                guessed, guessed_block = True, blocks[0]
            elif len(last) <= 2:
                guessed, guessed_block = True, blocks[-1]
    lines = tuple(
        ParsedLine(ln, qty, name, "commander" if guessed and blk == guessed_block else brd, st, num)
        for ln, qty, name, brd, st, num, _c, blk in raw
    )
    return ParseOutput(lines, tuple(errors), guessed)
```

## Passo 3 — `src/mtgtool/decks/io_text.py`, nuova funzione
Aggiungi subito sopra `def validate_deck`:

```python
def can_be_commander(card: Card) -> bool:
    """Legendary creature, Background, or a card that says it can be your commander."""
    type_line = card.type_line
    return (
        ("Legendary" in type_line and "Creature" in type_line)
        or ("Legendary" in type_line and "Background" in type_line)
        or "can be your commander" in card.oracle_text.lower()
    )
```

## Passo 4 — `src/mtgtool/decks/io_text.py`, messaggio d'errore
In `validate_deck` sostituisci la riga
`errors.append("no commander found (use a Commander section or *CMDR*)")` con:
```python
        errors.append(
            "no commander found: choose it in the 'Comandante' field (GUI)"
            " or with --commander (CLI)"
        )
```

## Passo 5 — `src/mtgtool/decks/io_text.py`, funzione `import_text`
1. In cima al file aggiungi `from dataclasses import replace` (accanto all'import di `dataclass`).
2. Cambia la firma in:
```python
def import_text(
    conn: sqlite3.Connection,
    text: str,
    cfg: Config,
    *,
    allow_invalid: bool = False,
    commanders: Sequence[str] = (),
) -> ImportResult:
```
3. Sostituisci le righe
```python
    if parsed.commander_guessed:
        warnings.append("no commander marked: the first block of the list was used as commander")
```
con
```python
    if parsed.commander_guessed and not commanders:
        warnings.append(
            "no commander marked: a block of 1-2 cards at the start or end was used as commander"
        )
```
4. Subito DOPO il ciclo `for line in parsed.lines:` (quello che riempie `resolved` e `unresolved`)
   e PRIMA di `if unresolved or parsed.errors:` inserisci:
```python
    if commanders:
        wanted: dict[str, Card] = {}
        for cmd_name in commanders:
            cmd_card = repo_cards.find_card(conn, cmd_name)
            if cmd_card is None:
                unresolved.append(f"commander: unknown card {cmd_name!r}")
            else:
                wanted[cmd_card.oracle_id] = cmd_card
        present: set[str] = set()
        overridden: list[tuple[Card, ParsedLine]] = []
        for card, line in resolved:
            if card.oracle_id in wanted:
                overridden.append((card, replace(line, board="commander")))
                present.add(card.oracle_id)
            elif line.board == "commander":
                overridden.append((card, replace(line, board="main")))
            else:
                overridden.append((card, line))
        for oracle_id, cmd_card in wanted.items():
            if oracle_id not in present:
                overridden.append(
                    (cmd_card, ParsedLine(0, 1, cmd_card.name, "commander", None, None))
                )
        resolved = overridden
```

## Passo 6 — `src/mtgtool/services/decks.py`
1. In `import_deck` E in `save_version` la riga della firma
   `    session: Session, name: str, text: str, note: str, *, allow_invalid: bool, on_note: Note`
   diventa:
```python
    session: Session,
    name: str,
    text: str,
    note: str,
    *,
    allow_invalid: bool,
    on_note: Note,
    commanders: Sequence[str] = (),
```
2. In entrambe le funzioni la chiamata
   `io_text.import_text(session.conn, text, session.cfg, allow_invalid=allow_invalid)` diventa:
```python
    result = io_text.import_text(
        session.conn, text, session.cfg, allow_invalid=allow_invalid, commanders=commanders
    )
```
3. Aggiungi in fondo al file:
```python
def commander_candidates(session: Session, text: str) -> tuple[str, ...]:
    """Cards of a pasted list that could be its commander (for the import form)."""
    names: dict[str, str] = {}
    for line in io_text.parse_text(text).lines:
        card = repo_cards.find_card(session.conn, line.name)
        if card is not None and io_text.can_be_commander(card):
            names[card.oracle_id] = card.name
    return tuple(sorted(names.values(), key=str.casefold))
```
4. Cambia la riga `from mtgtool.db import repo_decks, repo_prices` in
   `from mtgtool.db import repo_cards, repo_decks, repo_prices` (`Sequence` è già importato).

## Passo 7 — CLI, `src/mtgtool/cli_deck.py`, comando `import`
1. Aggiungi questo parametro a `import_cmd`, subito dopo `allow_invalid`:
```python
    commander: Annotated[
        list[str] | None,
        typer.Option(
            "--commander",
            help="Commander name (repeat for partners); overrides the list.",
        ),
    ] = None,
```
2. Nella chiamata a `decks_service.import_deck(...)` di `import_cmd` (NON in altri comandi)
   aggiungi l'argomento `commanders=tuple(commander or ()),` dopo `on_note=_dim,`.

## Passo 8 — GUI, `src/mtgtool/gui/dialogs.py`, classe `ImportForm`
1. Aggiungi `QTimer` all'import `from PySide6.QtCore import QUrl` → `from PySide6.QtCore import QTimer, QUrl`.
2. Sopra `class ImportForm` aggiungi la costante:
```python
FROM_LIST = "(indicato nella lista)"
```
3. In `ImportForm.__init__`, subito DOPO `layout.addRow("Lista Moxfield", self.text)` aggiungi:
```python
        self.commander = QComboBox()
        self.commander.addItem(FROM_LIST)
        layout.addRow("Comandante", self.commander)
        self.candidates_timer = QTimer(self)
        self.candidates_timer.setSingleShot(True)
        self.candidates_timer.setInterval(600)
        self.candidates_timer.timeout.connect(self.refresh_candidates)
        self.text.textChanged.connect(self.candidates_timer.start)
```
4. Aggiungi questi due metodi alla classe `ImportForm` (dopo `file`):
```python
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
```
5. In `submit`, subito dopo il controllo `if not name or not text.strip(): ...return`, aggiungi:
```python
        chosen = self.commander.currentText()
        commanders = () if chosen == FROM_LIST else (chosen,)
```
   e sostituisci la chiamata `decks.import_deck(...)` dentro `self.main_window.jobs.start(...)` con:
```python
            lambda s, p, c: decks.import_deck(
                s,
                name,
                text,
                note,
                allow_invalid=False,
                on_note=lambda m: p("import", 0, 0, m),
                commanders=commanders,
            ),
```
6. Sostituisci la riga `self.text.setPlaceholderText(...)` con:
```python
        self.text.setPlaceholderText(
            "Incolla qui l'export di Moxfield.\n"
            "Se il comandante non è indicato, sceglilo nel campo Comandante."
        )
```

NON pre-selezionare nessun comandante: il valore iniziale resta sempre `FROM_LIST` (regola 9).

## Passo 9 — Test, `tests/test_decks.py`
In cima, cambia `from mtgtool.db.repo_cards import find_card` in
`from mtgtool.db.repo_cards import find_card, name_variants`. Poi aggiungi in fondo al file:
```python
def test_name_variants_moxfield_dfc() -> None:
    assert name_variants("Unholy Annex / Ritual Chamber") == [
        "Unholy Annex / Ritual Chamber",
        "Unholy Annex // Ritual Chamber",
        "Unholy Annex",
    ]
    assert name_variants("Sol Ring") == ["Sol Ring"]
    assert name_variants("Fire // Ice") == ["Fire // Ice"]


def _main_only() -> str:
    return DECK.read_text(encoding="utf-8").split("\n\n", 1)[1]


def test_commander_in_last_block(session: Session) -> None:
    text = _main_only() + "\n\n1 Liesa, Shroud of Dusk\n"
    result = io_text.import_text(session.conn, text, session.cfg)
    assert result.ok, result.errors
    assert result.commander_names == ("Liesa, Shroud of Dusk",)


def test_commander_last_line_needs_choice(session: Session) -> None:
    text = _main_only().rstrip("\n") + "\n1 Liesa, Shroud of Dusk\n"
    assert not io_text.import_text(session.conn, text, session.cfg).ok
    chosen = io_text.import_text(
        session.conn, text, session.cfg, commanders=("Liesa, Shroud of Dusk",)
    )
    assert chosen.ok, chosen.errors
    assert chosen.commander_names == ("Liesa, Shroud of Dusk",)


def test_commander_candidates(session: Session) -> None:
    text = _main_only() + "\n1 Liesa, Shroud of Dusk\n"
    names = decks.commander_candidates(session, text)
    assert "Liesa, Shroud of Dusk" in names
    assert "Sol Ring" not in names
```

## Passo 10 — Documentazione
In `docs/07-decks-io-cli.md`, alla fine della sezione "## 1. Import testo", aggiungi:
```
Rev. 2026-12-14 (T01): `Nome A / Nome B` (export Moxfield) vale come `Nome A // Nome B`, poi come
faccia frontale. Comandante: sezione `Commander`, `*CMDR*`, blocco di 1-2 carte all'inizio o alla
fine, oppure scelto esplicitamente (`--commander` in CLI, campo "Comandante" nella GUI; mai
pre-selezionato).
```

## Verifica
```
uv run ruff check src tests
uv run mypy src
uv run pytest -q
```
Prova manuale (incolla l'output nella PR): importa una lista con il comandante come ultima riga e
`1 Unholy Annex / Ritual Chamber` usando
`uv run mtgtool deck import prova-t01 lista.txt --commander "Liesa, Shroud of Dusk" --note "T01"`,
poi `uv run mtgtool deck history prova-t01`, poi archivia o elimina il mazzo di prova.
