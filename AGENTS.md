# AGENTS.md — istruzioni per gli agenti di sviluppo (Codex, Claude Sonnet)

Questo repository implementa **MTG.tool**: un tool locale per costruire, analizzare e
ottimizzare mazzi Magic: The Gathering formato Commander.

## Regole operative (obbligatorie)

1. **La specifica è la fonte di verità.** Leggi `docs/00-overview.md`, poi il documento del
   modulo su cui lavori. Non inventare formule, costanti o nomi: sono tutti nei documenti.
   Se qualcosa manca o è ambiguo, NON improvvisare: aggiungi una voce in `docs/OPEN_QUESTIONS.md`
   e implementa il comportamento più semplice indicato come "default" nel documento.
2. **Lavora nell'ordine** di `docs/CODA.md`: prendi solo il task che il prompt di Davide indica (o, se il prompt
   dice «il prossimo», il primo con stato `pronto`). Un branch, un commit per passo e una PR per task (vedi "Workflow git").
3. **Tutte le costanti numeriche** vanno in `config/default.toml`, mai hardcoded nel codice.
   I nomi delle chiavi sono quelli indicati nei documenti (sezioni "Config").
4. **Nessuna AI/LLM a runtime.** Tutto il calcolo è deterministico. La rete serve solo al sync
   (CLI `sync` o "Aggiorna" nella GUI), al controllo all'avvio della GUI se abilitato (due ricerche
   Scryfall, doc 11 §5.17: sapere se ci sono carte nuove o cambi di ban, senza scaricare niente) e,
   se le immagini sono attive, al download di **singole** immagini delle carte quando l'utente le seleziona
   o ci ferma sopra il mouse, più il prefetch delle carte dei mazzi dell'utente (disattivabile); mai download
   in blocco del catalogo. La cache delle immagini ha un limite di spazio (doc 11 §6). Nessun'altra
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
    `Sxx-*.md` seguono anche `docs/tasks/S00-README.md`. La coda del lavoro è `docs/CODA.md`
    (non le issue GitHub): non modificarla, la aggiorna l'architetto.

## Workflow git (obbligatorio, dal 2026-12-16)

- `main` è l'unico branch stabile. **Un branch per task**, sempre dall'ultimo `main`:
  `git switch main; git pull --ff-only; git switch -c <branch indicato nel task>`.
  Se il task non lo indica: `task-<id>-<nome-breve>` (es. `task-t13-verifica-x64`). Mai un branch da un altro branch.
- **Passo 0 di ogni task:** committa i file non committati che il task elenca (task, `docs/CODA.md`, regole) e fai
  `git rm` dei file di task già mergiati se il task lo chiede. Messaggio: `<ID>: task e documenti dell'architetto`.
- Commit: `<ID>: <descrizione>` (es. `R06: versione 0.5.1`). `git add` dei soli file toccati dal task, mai `git add -A`
  se in cartella ci sono file estranei.
- Fine task: `git push -u origin <branch>` e **una PR verso `main`** con: titolo indicato nel task (default
  `<ID>: <titolo del task>`), elenco dei commit, output completo della sezione «Verifica», scelte non coperte dal
  task (anche in `docs/OPEN_QUESTIONS.md`).
- **Non mergiare mai la PR, non creare tag, non cancellare branch remoti.** La PR la rivede l'architetto; merge,
  tag e pulizia li fa Davide.
- Se il task precedente non è ancora mergiato in `main`: fermati e chiedi, senza aprire PR né branch.
- Lavora sempre nella cartella del repo (`C:\GIT\MTG.tool\MTG.tool`), **niente `git worktree`**: i file
  dell'architetto non committati sono lì.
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
| `docs/CODA.md` | Coda dei task (stato, agente, file di specifica) |
| `docs/tasks/` | Specifiche dei task aperti (`README.md`: regole per Codex; `S00-README.md`: regole per Sonnet) |
| `docs/OPEN_QUESTIONS.md` | Dubbi aperti da verificare |
