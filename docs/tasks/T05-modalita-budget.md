# T05 — Tre modi di intendere il budget, e "sostituisci questa carta"

> Codice già provato dall'architetto sopra T01, T02 e T04: pytest, mypy e ruff puliti.

Branch: `feat-budget-modes` (da `main` aggiornato, DOPO il merge di T04). PR: "T05: modalità di budget".

## Contesto (non serve ragionarci)
Oggi `--budget 50` significa "il mazzo intero deve costare ≤ 50 €". L'utente spesso intende altro:
- **spend** — "ho 50 € da spendere: cosa compro per migliorare il mazzo?" (contano solo le carte nuove);
- **net** — "quello che tolgo lo rivendo": carte nuove − carte tolte ≤ budget;
- **replace** — "Esper Sentinel vale 50 €: cosa metto al suo posto con quei soldi?"
  = `--budget-mode net --budget 0 --replace "Esper Sentinel"`.
`net` equivale a `total` con budget = prezzo attuale del mazzo + budget: si implementa così.

## Passo 1 — `src/mtgtool/optimize/model.py`
1. Subito dopo la riga `CHANGES_STEP = 10` aggiungi:
```python
BUDGET_MODES = ("total", "spend", "net")  # docs/06 §1 (T05)
```
2. Nella dataclass `Settings`, dopo il campo `lands`, aggiungi:
```python
    budget_mode: str = "total"  # "total" | "spend" | "net" (docs/06 §1, T05)
    replace_ids: frozenset[str] = frozenset()  # oracle_ids the user wants out (x_c = 0, T05)
```
3. Sostituisci
```python
    if not cost_only:  # the minimum-cost estimate must not be capped by the budget itself
        model.add_row(cost_terms, hi=settings.budget_cents - pool.commander_price_cents)  # (2)
```
   con
```python
    if not cost_only and settings.budget_mode == "spend":  # (2') only what you buy (T05)
        spend_terms = {x[c.oracle_id]: float(c.price_cents) for c in cands if not c.in_base}
        for b in pool.basics:
            extra = model.add_var(f"extra_{b.color}", 0, MAX_BASIC_COPIES, integer=True)
            model.add_row({extra: 1.0, y[b.color]: -1.0}, lo=-float(b.in_base))
            spend_terms[extra] = float(b.price_cents)
        model.add_row(spend_terms, hi=float(settings.budget_cents))
    elif not cost_only:  # the minimum-cost estimate must not be capped by the budget itself
        model.add_row(cost_terms, hi=settings.budget_cents - pool.commander_price_cents)  # (2)
```
4. Nel ciclo `for c in cands:  # (3)`, dopo le due righe del `locked`, aggiungi:
```python
        if c.oracle_id in settings.replace_ids:  # T05: the user wants this card out
            model.add_row({x[c.oracle_id]: 1.0}, hi=0.0)
```

## Passo 2 — `src/mtgtool/optimize/local_search.py`
1. Nella classe `Evaluator`, subito PRIMA di `def feasible(`, aggiungi:
```python
    def spend(self, sel: Selection) -> int:
        """What the user has to buy: cards not in V0 plus basic copies beyond V0's (T05)."""
        new = sum(self.by_id[o].price_cents for o in sel.cards if o not in self.base_ids)
        extra = sum(
            b.price_cents * max(0, sel.basics.get(b.color, 0) - b.in_base)
            for b in self.pool.basics
        )
        return new + extra

    def budget_used(self, sel: Selection, settings: Settings) -> int:
        return self.spend(sel) if settings.budget_mode == "spend" else self.cost(sel)
```
2. In `feasible` sostituisci
```python
        if self.cost(sel) > settings.budget_cents:  # (2)
            return False
```
   con
```python
        if self.budget_used(sel, settings) > settings.budget_cents:  # (2)
            return False
        if settings.replace_ids & set(sel.cards):  # T05
            return False
```
3. In `local_search` sostituisci
   `        residual = settings.budget_cents - evaluator.cost(best)` con
   `        residual = settings.budget_cents - evaluator.budget_used(best, settings)`.
4. Nella list comprehension `pool_ins = [...]` sostituisci la riga
   `            if c.oracle_id not in best.cards and c.price_cents <= residual + priciest` con:
```python
            if c.oracle_id not in best.cards
            and c.oracle_id not in settings.replace_ids
            and c.price_cents <= residual + priciest
```

## Passo 3 — `src/mtgtool/optimize/run.py`
1. `from dataclasses import asdict, dataclass` → `from dataclasses import asdict, dataclass, replace`.
2. Subito dopo la riga `    base_cost = base.report.base.price_total_cents` aggiungi:
```python
    if settings.budget_mode == "net":  # T05: what you take out pays for what you put in
        settings = replace(
            settings, budget_cents=base_cost + settings.budget_cents, budget_mode="total"
        )
    pool_budget = (
        base_cost + settings.budget_cents
        if settings.budget_mode == "spend"
        else settings.budget_cents
    )
```
3. Nella condizione della scorciatoia "zero changes" (quella che termina con
   `and base_cost <= settings.budget_cents`) aggiungi come ultima riga `        and not settings.replace_ids`.
4. Nella chiamata `build_pool(...)` sostituisci l'argomento `settings.budget_cents,` con `pool_budget,`.
5. Sostituisci `        spent = evaluator.cost(result.selection)` con
   `        spent = evaluator.budget_used(result.selection, settings)`.
6. Sostituisci `        avg_cents=settings.budget_cents // cfg.metrics.n_cards,` con
   `        avg_cents=pool_budget // cfg.metrics.n_cards,`.

## Passo 4 — `src/mtgtool/services/optimize.py`
1. Import: `from mtgtool.optimize.model import OptimizerError, Settings` →
   `from mtgtool.optimize.model import BUDGET_MODES, OptimizerError, Settings`;
   aggiungi `from mtgtool.services.cards import find_card` subito prima di
   `from mtgtool.services.decks import ...`.
2. Nella firma di `optimize`, dopo `lands: int | None = None,` aggiungi:
```python
    budget_mode: str = "total",
    replace: Sequence[str] = (),
```
3. Subito dopo `    deck = load_deck(session, name, from_version)` aggiungi:
```python
    if budget_mode not in BUDGET_MODES:
        raise ServiceError(f"budget mode must be one of {', '.join(BUDGET_MODES)}")
    in_deck = {e.card.oracle_id: e for e in deck.entries if e.board == "main"}
    replace_ids: set[str] = set()
    for card_name in replace:
        card = find_card(session, card_name)
        entry = in_deck.get(card.oracle_id)
        if entry is None:
            raise ServiceError(f"{card.name} is not in the main deck: it cannot be replaced")
        if entry.locked:
            raise ServiceError(f"{card.name} is locked: unlock it before replacing it")
        replace_ids.add(card.oracle_id)
```
4. Nella costruzione `Settings(...)`, dopo `lands=lands,` aggiungi:
```python
        budget_mode=budget_mode,
        replace_ids=frozenset(replace_ids),
```

## Passo 5 — CLI, `src/mtgtool/cli_optimize.py`, comando `run`
1. Nel parametro `budget` cambia l'help in `help="EUR (see --budget-mode)."`.
2. Dopo il parametro `lands` aggiungi:
```python
        budget_mode: Annotated[
            str,
            typer.Option(
                "--budget-mode",
                help="total: whole deck <= budget; spend: cards to buy <= budget; "
                "net: cards to buy - cards taken out <= budget.",
            ),
        ] = "total",
        replace: Annotated[
            list[str] | None,
            typer.Option("--replace", help="A card of the deck you want out (repeatable)."),
        ] = None,
```
3. Nella chiamata `optimize_service.optimize(...)`, dopo `lands=lands,` aggiungi:
```python
            budget_mode=budget_mode,
            replace=tuple(replace or ()),
```

## Passo 6 — GUI, `src/mtgtool/gui/market.py`
1. Nell'import da `PySide6.QtWidgets` aggiungi `QLineEdit,` dopo `QLabel,`.
2. Subito prima di `class Optimize(DeckPage):` aggiungi:
```python
BUDGET_MODE_LABELS = (
    ("Costo totale del mazzo", "total"),
    ("Spesa per le carte nuove", "spend"),
    ("Spesa netta (conta il valore delle carte tolte)", "net"),
)


```
3. In `Optimize.__init__`, subito dopo `self.breaks = QCheckBox("Consenti di rompere combo")`:
```python
        self.mode = QComboBox()
        for label, key in BUDGET_MODE_LABELS:
            self.mode.addItem(label, key)
        self.replace = QLineEdit()
        self.replace.setPlaceholderText("Carte del mazzo da sostituire, separate da ;")
```
4. Subito PRIMA di `self.box.addLayout(row(self.theme, self.breaks, self.start_button))`:
```python
        self.box.addLayout(row(QLabel("Tipo di budget"), self.mode, self.replace))
```
5. In `start`, nel dizionario `options`, dopo `"allow_break_combo": self.breaks.isChecked(),`:
```python
            "budget_mode": self.mode.currentData(),
            "replace": tuple(n.strip() for n in self.replace.text().split(";") if n.strip()),
```

## Passo 7 — Test, nuovo file `tests/test_budget_modes.py`
```python
from dataclasses import replace

import pytest

from mtgtool.db import repo_prices
from mtgtool.services import decks, optimize
from mtgtool.services.errors import ServiceError
from mtgtool.services.session import Session


def _fast(session: Session) -> None:
    session.cfg = replace(session.cfg, opt=replace(session.cfg.opt, ls_max_iter=2))


def _ids(session: Session, version: int | None = None) -> set[str]:
    deck = decks.load_deck(session, "liesa", version)
    return {e.card.oracle_id for e in deck.entries if e.board == "main"}


def _price(session: Session, ids: set[str]) -> int:
    prices = repo_prices.reference_prices(session.conn, session.cfg, list(ids))
    return sum(p or 0 for p in prices.values())


def test_spend_mode_buys_at_most_the_budget(liesa: Session) -> None:
    _fast(liesa)
    base = _ids(liesa)
    result = optimize.optimize(liesa, "liesa", 5, max_changes=20, budget_mode="spend").result
    new_ids = {c.oracle_id for c in result.cards if c.board == "main"} - base
    assert _price(liesa, new_ids) <= 500
    assert sum(c.qty for c in result.cards if c.board != "maybe") == 100


def test_net_mode_with_replace_takes_the_card_out(liesa: Session) -> None:
    _fast(liesa)
    sol_ring = next(e for e in decks.load_deck(liesa, "liesa").entries if e.card.name == "Sol Ring")
    result = optimize.optimize(
        liesa, "liesa", 0, max_changes=20, budget_mode="net", replace=("Sol Ring",)
    ).result
    assert sol_ring.card.oracle_id not in {c.oracle_id for c in result.cards}
    assert result.spent_cents <= result.base_cost_cents
    assert sum(c.qty for c in result.cards if c.board != "maybe") == 100


def test_replace_must_be_in_the_deck(liesa: Session) -> None:
    with pytest.raises(ServiceError, match="not in the main deck"):
        optimize.optimize(liesa, "liesa", 0, budget_mode="net", replace=("Counterspell",))


def test_unknown_budget_mode(liesa: Session) -> None:
    with pytest.raises(ServiceError, match="budget mode"):
        optimize.optimize(liesa, "liesa", 0, budget_mode="free")
```

## Passo 8 — Documentazione
1. `docs/06-optimizer.md`: in fondo alla sezione "## 1. Input" aggiungi:
```
Rev. 2026-12-14 (T05) — modalità di budget (`--budget-mode`, GUI "Tipo di budget"):
- `total` (predefinita): costo dell'intero mazzo ≤ B (vincolo (2) come sopra);
- `spend`: Σ prezzo delle carte non in V0 + copie di base oltre quelle di V0 ≤ B (vincolo (2'));
- `net`: (carte nuove − carte tolte) ≤ B, implementato come `total` con B' = prezzo(V0) + B.
`--replace CARTA` (ripetibile): x_c = 0 per quelle carte di V0 (non rilassabile; vietato su carte
bloccate). Esempio "cosa metto al posto di Esper Sentinel con il suo valore":
`optimize liesa --budget-mode net --budget 0 --replace "Esper Sentinel"`.
```
2. `docs/guida-utente.md`, sezione "## 7. Suggerimenti budget": subito dopo il punto 1 della lista
   numerata aggiungi questo paragrafo (prima del punto 2):
```
   **Tipo di budget** — scegli cosa significa la cifra:
   - *Costo totale del mazzo*: l'intero mazzo deve costare al massimo quella cifra
     (es. "voglio una versione da 150 €");
   - *Spesa per le carte nuove*: quanto sei disposto a spendere per migliorarlo
     (es. "ho 50 €, cosa compro?");
   - *Spesa netta*: come la precedente, ma il valore delle carte che togli compensa quelle che compri.

   **Carte da sostituire** — scrivi una o più carte del mazzo (separate da `;`) che vuoi togliere.
   Esempio: "Esper Sentinel vale 50 €, cosa metto al suo posto con quei soldi?" → Tipo di budget
   *Spesa netta*, budget 0, carte da sostituire `Esper Sentinel`.
```
3. `docs/guida-utente.md`, sempre §7, nel blocco "Da terminale" aggiungi come seconda riga:
```
mtgtool optimize liesa --budget-mode net --budget 0 --replace "Esper Sentinel"
```

## Verifica
```
uv run ruff check src tests tools
uv run mypy src
uv run pytest -q
```
Prova manuale (output nella PR): `uv run mtgtool optimize liesa --budget-mode spend --budget 50`
e `uv run mtgtool optimize liesa --budget-mode net --budget 0 --replace "Esper Sentinel"`.
