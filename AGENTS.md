# AGENTS.md — regole per il dev (Codex, Claude Sonnet)

MTG.tool: tool locale per costruire, analizzare e ottimizzare mazzi Magic Commander (CLI + GUI PySide6 + MSI).
Esegui **solo il task che Davide indica** (`docs/tasks/<ID>-*.md`; «il prossimo» = primo `pronto` in `docs/CODA.md`).
Leggi il task e i soli doc che cita. La specifica è la fonte di verità: non inventare formule, costanti o nomi.

## Prodotto (non negoziabile)
1. **Il tool suggerisce e valuta, non costruisce.** Nessuna funzione crea o salva una versione di un mazzo se non per
   un comando esplicito dell'utente su carte scelte da lui (import, modifica manuale, ripristino). Vietati «applica
   tutto», selezioni pre-spuntate, salvataggi automatici. Ammessa solo la casella «seleziona tutto» in un elenco di
   suggerimenti, mai spuntata all'apertura.
2. Ogni versione salvata ha **100 carte**.
3. **Nessuna AI/LLM a runtime**, calcolo deterministico. Rete solo per: sync (CLI `sync`, «Aggiorna»), controllo
   all'avvio se attivo (doc 11 §5.17), singole immagini su selezione o mouse fermo e prefetch dei mazzi se attivi
   (doc 11 §6). Mai download in blocco del catalogo; nessun'altra richiesta HTTP.
4. **Costanti numeriche in `config/default.toml`**, con i nomi dei doc; mai nel codice.
5. **La GUI chiama solo `services/`** (doc 11 §2): se manca un dato, aggiungi una funzione in `services/` con il suo test.

## Codice
Python 3.12, type hints ovunque, dataclass `frozen=True, slots=True` per il dominio, niente globali mutabili, funzioni
pure in `metrics/`, seed fissi. Identificatori e commenti in inglese; documentazione e testi dell'interfaccia in
italiano (frasi brevi, niente sigle non spiegate).

## Task
- **`Txx` = alla lettera.** Passi nell'ordine; file, nomi, firme, stringhe e test esattamente come scritti (nessuno in
  più, nessuno in meno). Non rinominare, non riorganizzare, non «migliorare» altro. Se un passo non si può eseguire
  come scritto: **fermati** e scrivilo nella PR.
- **`Sxx` = con scelte.** Obiettivi e criteri del task; dove il task tace scegli la soluzione più semplice e scrivila
  nella PR. Non allargare il task. GUI: vincono le tavole in `docs/ui-tavole/` (prima il README); riusa i widget
  esistenti (`Table`, `Chart`, `workers`); ogni comando nuovo ha un `toolTip()` (una frase) e la finestra nuova va in
  `tests/test_tooltips.py`; screenshot offscreen delle aree toccate in `.github/review/<id>/`.
- **`Rxx` = release**, come il task indica.
- Non modificare `docs/` oltre a quanto chiede il task. `docs/OPEN_QUESTIONS.md` solo per un dubbio che serve una
  decisione di Davide; le scelte che hai fatto vanno nella PR.

## Verifica (obbligatoria in ogni task)
```powershell
uv run ruff check src tests tools
$env:PYTHONPATH="src"; uv run mypy src
$env:QT_QPA_PLATFORM="offscreen"; uv run pytest -q -p no:cacheprovider
```
Se `uv` non è nel PATH: `.venv\Scripts\ruff.exe`, `.venv\Scripts\mypy.exe`, `.venv\Scripts\python.exe -m pytest`.

## Git
- Lavora in `C:\GIT\MTG.tool\MTG.tool`, niente `git worktree`. Branch dal `main` aggiornato, col nome del task
  (default `task-<id>-<nome-breve>`): `git switch main; git pull --ff-only; git switch -c <branch>`.
- Se il task precedente non è mergiato in `main`: fermati e chiedi.
- **Passo 0**: i comandi del task (`git rm` dei task chiusi, commit `<ID>: task e documenti dell'architetto`).
- Commit `<ID>: <descrizione>`; `git add` dei soli file toccati (mai `-A`). Mai committare `data/`, `.venv/`,
  `*.sqlite`, segreti o token.
- Fine: `git push -u origin <branch>` e una PR verso `main` (titolo del task) con elenco dei commit, output completo
  della Verifica e scelte non coperte dal task.
- **Mai mergiare, creare tag o cancellare branch remoti**: lo fa Davide dopo la review dell'architetto.

## Mappa dei documenti
| File | Contenuto |
|---|---|
| `docs/00-overview.md` | Architettura, stack, layout del repo, flusso dati |
| `docs/01-data-sources.md` | Endpoint esterni, formati, rate limit, sync |
| `docs/02-database.md` | Schema SQLite (DDL) |
| `docs/03-classification.md` | Ruoli, meccaniche, tema |
| `docs/04-metrics.md` | Formule: castabilità, pilastri, drain, sinergia, power, Δ, obiettivi, taratura |
| `docs/05-simulation.md` | Simulazione Monte Carlo |
| `docs/06-optimizer.md` | Suggerimenti a budget (HiGHS + ricerca locale) |
| `docs/07-decks-io-cli.md` | Import/export, versioni, diff, CLI |
| `docs/08-testing.md` | Strategia di test, fixture, casi obbligatori |
| `docs/11-desktop-app.md` | App desktop: services/CLI/GUI, schermate, percorsi, immagini, MSI |
| `docs/12-purchase-preferences.md` | Profili d'acquisto e prezzi CardTrader |
| `docs/ui-tavole/` | Tavole UI di riferimento |
| `docs/CODA.md` | Coda dei task (la aggiorna l'architetto) |
| `docs/tasks/` | Task aperti |
| `docs/OPEN_QUESTIONS.md` | Dubbi aperti che chiedono una decisione |
| `.claude/skills/architetto/SKILL.md` | Ruolo dell'architetto (`/architetto`), non per il dev |
