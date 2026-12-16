# AGENTS.md — istruzioni per gli agenti di sviluppo (Codex, Claude Sonnet)

Questo repository implementa **MTG.tool**: un tool locale per costruire, analizzare e
ottimizzare mazzi Magic: The Gathering formato Commander.

## Regole operative (obbligatorie)

1. **La specifica è la fonte di verità.** Leggi `docs/00-overview.md`, poi il documento del
   modulo su cui lavori. Non inventare formule, costanti o nomi: sono tutti nei documenti.
   Se qualcosa manca o è ambiguo, NON improvvisare: aggiungi una voce in `docs/OPEN_QUESTIONS.md`
   e implementa il comportamento più semplice indicato come "default" nel documento.
2. **Lavora nell'ordine** di `docs/09-roadmap.md` (fasi A→E, H, U, F, P, O, G2, S, …). Un commit per task, una PR per fase (vedi "Workflow git").
3. **Tutte le costanti numeriche** vanno in `config/default.toml`, mai hardcoded nel codice.
   I nomi delle chiavi sono quelli indicati nei documenti (sezioni "Config").
4. **Nessuna AI/LLM a runtime.** Tutto il calcolo è deterministico. La rete serve solo al sync
   (CLI `sync` o "Aggiorna" nella GUI), al controllo all'avvio della GUI se abilitato (due ricerche
   Scryfall, doc 11 §5.17: sapere se ci sono carte nuove o cambi di ban, senza scaricare niente) e,
   se abilitato, al download su richiesta delle immagini delle carte (doc 11 §6). Nessun'altra
   funzione deve fare richieste HTTP; nessun download parte senza un comando dell'utente.
5. **Test**: modalità fast track. Fino alla fase F della roadmap basta che il comando del task
   giri su dati reali e che `uv run ruff check` sia pulito; NON scrivere test per ora. Dalla
   fase F in poi: tutti i casi di `docs/08-testing.md`, `uv run pytest` e `uv run mypy src`
   obbligatori. Scrivi comunque codice testabile: funzioni pure, seed fissi, niente costanti hardcoded.
6. **Stile**: Python 3.12, type hints ovunque, dataclass `frozen=True, slots=True` per i
   modelli di dominio, niente variabili globali mutabili, funzioni pure nei moduli `metrics/`.
7. Commenti e identificatori in inglese; documentazione in italiano.
8. Non modificare i file in `docs/` salvo richiesta esplicita, eccetto `OPEN_QUESTIONS.md`.
9. **Il tool suggerisce e valuta, non costruisce** (principio di prodotto, 2026-12-13). Il mazzo lo fa
   l'utente: nessuna funzione (CLI, GUI, services) crea o salva una versione di un mazzo se non per un
   comando esplicito dell'utente su modifiche che ha scelto lui, carta per carta (import della sua lista,
   modifica manuale, ripristino di una versione). Ottimizzatore, `deck suggest`, suggerimenti EDHREC e
   ogni funzione futura producono **suggerimenti con la loro valutazione**, mai modifiche applicate.
   Vietati: "applica tutto", "accetta proposta", selezioni pre-spuntate e salvataggi automatici.
   Ammessa (2026-12-15): la casella «seleziona / deseleziona tutto» nell'intestazione di un elenco di
   suggerimenti, mai spuntata all'apertura, che agisce solo quando l'utente la clicca.
10. **Task in `docs/tasks/`** (dal 2026-12-14): quando il prompt indica un file `docs/tasks/Txx-*.md`,
    eseguilo **alla lettera** secondo `docs/tasks/README.md`. Non progettare, non estendere, non
    rifattorizzare: se un passo non torna, fermati e scrivilo in `OPEN_QUESTIONS.md`.
    Dal 2026-12-16 i task danno la **specifica** (file, firme, comportamento, test richiesti), di
    norma non il codice: scrivi tu il codice minimo che la rispetta, con i test elencati. I task
    `Sxx-*.md` seguono anche `docs/tasks/S00-README.md`. Le issue GitHub sono la coda del lavoro:
    se il task cita un'issue, la PR contiene `Closes #N`.

## Workflow git (obbligatorio)

- `main` è l'unico branch stabile: contiene sempre tutto il lavoro già approvato.
- **Un branch per fase** della roadmap, creato SEMPRE dall'ultimo `main`:
  `git switch main && git pull --ff-only && git switch -c phase-<lettera>-<nome>` (es. `phase-c-edhrec-power`).
  Hotfix fuori fase: `fix-<nome>`, sempre da `main`.
- **Vietato** creare un branch a partire da un altro branch di lavoro (niente catene di PR).
- Dentro il branch: un commit per task, messaggio `<Task>: <descrizione>` (es. `C3: internal and EDHREC synergy`).
- A fine fase: `git push -u origin <branch>` e **una sola PR** verso `main`, titolo `Fase <X>: <nome>`,
  descrizione con l'elenco dei task e l'output delle verifiche richieste.
- La fase successiva parte solo dopo il merge della PR (merge commit), poi:
  `git switch main && git pull --ff-only && git branch -d <branch> && git push origin --delete <branch>`.
- Se l'utente chiede di partire prima del merge: chiedere conferma, mai impilare branch di propria iniziativa.
- Mai committare `data/`, `.venv/`, file `*.sqlite`, segreti (`secrets.env`, token).

## Mappa dei documenti

| File | Contenuto |
|---|---|
| `docs/00-overview.md` | Architettura, stack, layout del repo, flusso dati |
| `docs/01-data-sources.md` | Endpoint esterni, formati, rate limit, sync |
| `docs/02-database.md` | Schema SQLite completo (DDL) |
| `docs/03-classification.md` | Ruoli, meccaniche, tema del mazzo |
| `docs/04-metrics.md` | Formule: castabilità, pilastri, drain, sinergia, power level, Δ marginale |
| `docs/05-simulation.md` | Simulazione Monte Carlo (goldfish) |
| `docs/06-optimizer.md` | Ricostruzione a budget (CP-SAT + ricerca locale) |
| `docs/07-decks-io-cli.md` | Import/export, versioning, diff, comandi CLI |
| `docs/08-testing.md` | Strategia di test, fixture, casi obbligatori |
| `docs/09-roadmap.md` | Ordine di sviluppo (fasi A→G) |
| `docs/10-install.md` | SUPERATO — storico dell'installazione WSL2 |
| `docs/11-desktop-app.md` | App desktop: architettura services/CLI/GUI, schermate PySide6, percorsi Windows, solver HiGHS, MSI |
| `docs/12-purchase-preferences.md` | Profili d'acquisto e prezzi CardTrader per profilo |
| `docs/OPEN_QUESTIONS.md` | Dubbi aperti da verificare |
