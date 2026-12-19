# 00 — Overview e architettura

Per l’evoluzione dell’algoritmo di suggerimento si veda il [modello matematico di riferimento](../motore-deckbuilder/algoritmo/src/mdPaper.md). Il [§17.2](../motore-deckbuilder/algoritmo/src/mdPaper.md#motore-attuale) distingue il comportamento attuale dalle ipotesi di sviluppo. Le specifiche operative restano nei documenti 03–06 e nelle issue approvate.

## 1. Obiettivo

Tool locale per mazzi Commander che:

1. importa una lista testuale (formato Moxfield) e la esporta nello stesso formato;
2. calcola statistiche deterministiche: curva, terre/fonti, castabilità, tutor, drain,
   sinergia, 4 pilastri (Consistency, Efficiency, Interaction, Win), power level 0–10,
   bracket stimato, motivazioni (driver) di ogni punteggio;
3. simula le partite in solitario (Monte Carlo goldfish) per misurare "come gira";
4. mostra l'effetto di ogni modifica (delta rispetto alla versione precedente);
5. ricostruisce il mazzo con un budget in € mantenendo tema e ruoli;
6. salva i mazzi in locale con versioning e note.

Vincoli: calcolo 100% offline e deterministico; la rete si usa solo nel comando `sync`.

## 2. Stack (versioni minime)

| Componente | Scelta | Versione |
|---|---|---|
| Linguaggio | Python | 3.12.x |
| Package manager | uv | ≥ 0.5 |
| CLI | typer | ≥ 0.12 |
| HTTP (solo sync) | httpx | ≥ 0.27 |
| Modelli/validazione | pydantic | ≥ 2.7 |
| DB | sqlite3 (stdlib), modalità WAL | SQLite ≥ 3.40 |
| Numerica | numpy | ≥ 2.0 |
| Ottimizzazione | ortools (CP-SAT) | ≥ 9.10 |
| Config | tomllib (stdlib) | — |
| Output tabellare CLI | rich | ≥ 13 |
| Test | pytest, hypothesis | pytest ≥ 8 |
| Lint/type | ruff, mypy | ruff ≥ 0.5, mypy ≥ 1.10 |
| Web UI (milestone M7) | fastapi + jinja2 + htmx | fastapi ≥ 0.111 |

`pyproject.toml`: nome pacchetto `mtgtool`, entry point `mtgtool = "mtgtool.cli:app"`.

### 2.1 Piattaforma

Rev. 2026-12-12: **app desktop nativa Windows (x64 e ARM64) con installer MSI**, in due versioni che
condividono il motore: CLI `mtgtool.exe` e GUI `MTGtool.exe` (PySide6). Ottimizzatore con HiGHS.
Vedi doc 11 (architettura, GUI, MSI) e doc 12 (preferenze d'acquisto CardTrader). WSL (doc 10) è superato.
Linux e macOS: solo sviluppo, nativo.

## 3. Layout del repository

```
MTG.tool/
  AGENTS.md  CLAUDE.md  README.md  pyproject.toml
  install/                  # install.ps1, provision.sh, mtgtool.cmd (doc 10)
  config/
    default.toml            # tutte le costanti (vedi sezioni "Config")
    roles_rules.toml        # regole regex per ruoli e meccaniche (doc 03)
    overrides.toml          # correzioni manuali per carta (doc 03 §6)
  data/                     # creato a runtime, in .gitignore
    mtgtool.sqlite
    cache/                  # file grezzi scaricati (json/gz)
  src/mtgtool/
    __init__.py
    cli.py                  # typer app (doc 07)
    config.py               # caricamento config/default.toml -> dataclass Config
    db/
      schema.sql            # DDL (doc 02)
      connection.py         # open_db(), migrazioni
      repo_cards.py         # query carte
      repo_decks.py         # query mazzi/versioni
    sync/
      http.py               # client httpx con rate limit + cache su disco
      scryfall.py
      scryfall_tags.py
      edhrec.py
      spellbook.py
      cardtrader.py
      cardmarket.py
      prices.py             # consolidamento prezzo per oracle_id
    domain/
      models.py             # Card, DeckCard, Deck, DeckVersion, Stats, Driver
      parsing.py            # mana cost -> pips
    classify/
      roles.py              # ruoli + intensità (doc 03)
      mechanics.py          # produce/consume (doc 03)
      theme.py              # tema del mazzo (doc 03)
    metrics/
      curve.py  lands.py  castability.py  tutors.py
      drain.py  synergy.py  pillars.py  power.py
      bracket.py  marginal.py  report.py
    sim/
      goldfish.py           # doc 05
    optimize/
      candidates.py  model.py  local_search.py   # doc 06
    decks/
      io_text.py            # import/export Moxfield (doc 07)
      versioning.py  diff.py
    web/                    # M7
  tests/
    fixtures/               # mini-database di carte in JSON (doc 08)
    ...
  tools/
    calibrate.py            # taratura pesi vs Commandersalt (doc 04 §12)
```

## 4. Flusso dati

```
[sync (online)] → data/cache/*.json → SQLite (cards, tags, edhrec, combos, prices)
        ↓
[classify] carta → ruoli(intensità), meccaniche(produce/consume)  → tabelle card_role, card_mechanic
        ↓
[deck import] testo → DeckVersion (lista oracle_id + quantità + commander)
        ↓
[metrics] DeckVersion + DB → Stats (deterministico, < 300 ms)
[sim]     DeckVersion + DB → SimStats (Monte Carlo, seed fisso, < 5 s con N=5000)
        ↓
[report] Stats + SimStats + Driver → tabella CLI / JSON / web
[diff]   Stats(v_new) − Stats(v_old) → delta con direzione
[optimize] DeckVersion + budget → nuova DeckVersion proposta + report delta
```

## 5. Identità delle carte

- Chiave logica: `oracle_id` (Scryfall). Tutte le statistiche lavorano per `oracle_id`.
- Le stampe (`scryfall_id`) servono solo per i prezzi.
- Nome canonico: `name` di Scryfall (inglese). Per carte bifronte: nome completo
  `"Front // Back"`; il parser accetta anche solo il nome della faccia frontale.
- Lookup del nome: case-insensitive, normalizzazione Unicode NFKD, rimozione accenti,
  apostrofi tipografici → `'`. Indice `name_norm` in DB.

## 6. Modello di dominio (src/mtgtool/domain/models.py)

```python
@dataclass(frozen=True, slots=True)
class Card:
    oracle_id: str
    name: str
    mana_cost: str            # es. "{2}{W}{B}"
    cmc: float
    type_line: str
    oracle_text: str          # facce unite con "\n//\n"
    colors: tuple[str, ...]
    color_identity: tuple[str, ...]
    produced_mana: tuple[str, ...]   # sottoinsieme di W U B R G C
    keywords: tuple[str, ...]
    power: str | None
    toughness: str | None
    is_land: bool
    is_basic: bool
    is_game_changer: bool
    legal_commander: bool
    edhrec_rank: int | None
    salt: float | None        # 0..4 da EDHREC (se disponibile)

@dataclass(frozen=True, slots=True)
class DeckCard:
    oracle_id: str
    qty: int                  # 1, oppure >1 solo per base o "any number"
    board: Literal["commander", "main", "maybe"]
    locked: bool = False      # l'ottimizzatore non può toglierla

@dataclass(frozen=True, slots=True)
class DeckVersion:
    deck_id: int
    version: int
    cards: tuple[DeckCard, ...]
    note: str
    created_at: str           # ISO 8601 UTC
    parent_version: int | None
    budget_eur: float | None
```

`Stats`, `SimStats`, `Driver` sono definiti in doc 04 §11.
