# T04 — Una versione salvata ha sempre esattamente 100 carte

> Codice già provato dall'architetto sopra T01 e T02: pytest, mypy e ruff puliti.

Branch: `fix-deck-size-100` (da `main` aggiornato, DOPO il merge di T03). PR: "T04: sempre 100 carte".

## Regola (per contesto)
Ogni versione salvata di un mazzo ha **esattamente 100 carte** (comandante incluso, maybeboard
esclusa). Anteprime e suggerimenti possono mostrare liste con un numero diverso, ma **non si possono
salvare**. Unica eccezione: `tools/calibrate.py`, che lavora su una copia temporanea del DB.

## Passo 1 — `src/mtgtool/services/decks.py`, nuova funzione
Subito sopra `def import_deck(` aggiungi:
```python
def deck_size_error(cfg: Config, cards: Sequence[DeckCard]) -> str | None:
    """A saved version must have exactly n_cards + 1 cards (commander included), maybe excluded."""
    expected = cfg.metrics.n_cards + 1
    total = sum(c.qty for c in cards if c.board != "maybe")
    if total == expected:
        return None
    return (
        f"a deck version must have exactly {expected} cards (commander included): "
        f"this list has {total}"
    )
```

## Passo 2 — `src/mtgtool/services/decks.py`, `import_deck` e `save_version`
1. Nella firma di `import_deck` aggiungi come ULTIMO parametro (dopo `commanders`):
   `    check_size: bool = True,`
2. In `import_deck`, subito dopo
```python
    if not result.ok:
        return ImportOutcome(errors, tuple(result.warnings), False)
```
   aggiungi:
```python
    size_error = deck_size_error(session.cfg, result.cards) if check_size else None
    if size_error:
        return ImportOutcome((*errors, size_error), tuple(result.warnings), False)
```
3. In `save_version` (NESSUN parametro nuovo), nello stesso punto aggiungi:
```python
    size_error = deck_size_error(session.cfg, result.cards)
    if size_error:
        return ImportOutcome((*errors, size_error), tuple(result.warnings), False)
```

## Passo 3 — `src/mtgtool/services/decks.py`, `save_edit`
Subito dopo la docstring di `save_edit` aggiungi:
```python
    size_error = deck_size_error(session.cfg, plan.new_cards)
    if size_error:
        raise ServiceError(size_error)
```

## Passo 4 — `src/mtgtool/cli_deck.py`: togli `--allow-invalid`
1. In `import_cmd` cancella il parametro:
```python
    allow_invalid: Annotated[
        bool, typer.Option("--allow-invalid", help="Save incomplete lists (work in progress).")
    ] = False,
```
2. In `save_cmd` e nel comando `edit` cancella la riga
   `    allow_invalid: Annotated[bool, typer.Option("--allow-invalid")] = False,`
3. In tutto il file sostituisci `allow_invalid=allow_invalid` con `allow_invalid=False`
   (sono 4 punti: import, save, e due chiamate nel comando edit).

## Passo 5 — `tools/calibrate.py`
Nella chiamata `decks_service.import_deck(...)` dentro la funzione che importa una riga del CSV,
sostituisci gli argomenti con:
```python
        session,
        row.internal_name,
        text,
        "calibration",
        allow_invalid=True,
        on_note=lambda _: None,
        check_size=False,  # temporary DB copy; up to 2 unknown cards may have been dropped
```

## Passo 6 — GUI, `src/mtgtool/gui/market.py`, metodo `show_pick`
Subito dopo la riga
`        text = f"Selezionati: {len(picks)} · Δ prezzo {cents / 100:+.2f} €"`
aggiungi:
```python
        size = [e for e in plan.errors if e.startswith("deck has ")]
        if size:
            text += (
                f" · ATTENZIONE: {size[0]} — in Modifica aggiungi o togli carte"
                " fino ad averne esattamente 100 prima di salvare"
            )
```

## Passo 7 — Test, nuovo file `tests/test_deck_size.py`
```python
from pathlib import Path

import pytest

from mtgtool.config import Config
from mtgtool.domain.models import DeckCard
from mtgtool.services import decks
from mtgtool.services.errors import ServiceError
from mtgtool.services.session import Session


def test_saving_a_list_that_is_not_100_cards_is_refused(liesa: Session) -> None:
    plan = decks.prepare_edit(
        liesa, "liesa", ["Mortify"], [], 1, preview=True, allow_invalid=False, simulate=False
    )
    with pytest.raises(ServiceError, match="exactly 100 cards"):
        decks.save_edit(liesa, plan, "101 cards")


def test_deck_size_error(cfg: Config) -> None:
    cards = [DeckCard("a", 99, "main"), DeckCard("c", 1, "commander"), DeckCard("m", 3, "maybe")]
    assert decks.deck_size_error(cfg, cards) is None
    assert decks.deck_size_error(cfg, cards[:1]) is not None


def test_cli_has_no_allow_invalid() -> None:
    source = (Path(__file__).parents[1] / "src/mtgtool/cli_deck.py").read_text(encoding="utf-8")
    assert "--allow-invalid" not in source
```

## Passo 8 — Documentazione
1. `docs/07-decks-io-cli.md`: in fondo alla sezione "## 1. Import testo" aggiungi:
```
Rev. 2026-12-14 (T04): ogni versione salvata ha esattamente 100 carte (comandante incluso,
maybeboard esclusa). `--allow-invalid` è stato rimosso da `deck import`, `deck save` e `deck edit`.
Anteprime e suggerimenti possono mostrare liste diverse da 100, ma non si salvano.
```
2. `docs/guida-utente.md`, sezione "## 6. Modificare il mazzo": sostituisci la riga
```
4. **Salva versione** (`Ctrl+S`) chiede una nota (obbligatoria). La versione precedente resta salvata.
```
   con
```
4. **Salva versione** (`Ctrl+S`) funziona solo se il mazzo ha **esattamente 100 carte** e chiede una
   nota (obbligatoria). La versione precedente resta salvata.
```

## Verifica
```
uv run ruff check src tests tools
uv run mypy src
uv run pytest -q
```
