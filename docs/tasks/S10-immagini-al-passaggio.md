# S10 — Immagine della carta già al passaggio del mouse, con la cache sotto controllo

> Agente: Sonnet (Claude Code). Regole: `AGENTS.md` (regole 1–10, «Workflow git»), `docs/tasks/S00-README.md`.
> Parte dopo il merge di T15. Branch `task-s10-immagini-hover`. PR «S10: immagini al passaggio del mouse».
> **Non mergiare.** Decisione di Davide (2026-12-17): l'immagine deve comparire già al passaggio del mouse, veloce,
> ma senza riempire il disco.

## Passo 0
```powershell
git switch main; git pull --ff-only; git switch -c task-s10-immagini-hover
git rm -q docs/tasks/T15-scheda-dai-risultati.md
git add docs/tasks/S10-immagini-al-passaggio.md docs/CODA.md docs/HANDOFF-ARCHITETTO.md
git commit -m "S10: task e documenti dell'architetto"
```

## Obiettivo
Oggi (S09) l'immagine si scarica solo quando una carta resta **selezionata** per 300 ms; al passaggio del mouse il
tooltip mostra l'immagine solo se è già in cache. Dopo S10:
1. il mouse che **si ferma** su una carta ne scarica l'immagine (una sola), e il tooltip la mostra appena arriva,
   senza dover muovere il mouse;
2. le carte dei **tuoi mazzi** (tutti i mazzi non archiviati, versione corrente) hanno sempre l'immagine in
   cartella: si scaricano in anticipo (prefetch, disattivabile) e non vengono mai cancellate dalla rotazione;
3. le immagini delle **altre carte** (ricerca, suggerimenti, EDHREC) ruotano in una cache con un limite scelto
   dall'utente (default 300 MB ≈ 3.000 carte): oltre il limite si cancellano le meno usate. Decisione di Davide
   (2026-12-17): «le immagini dei propri mazzi restano in cartella, le altre ruotano a dimensione impostabile»;
4. scorrere col mouse su una lista lunga non scarica ogni riga.

Ordini di grandezza (per le scelte qui sotto): immagine `normal` di Scryfall ≈ 70–110 KB; tutto il database
(≈ 35.000 carte) sarebbe ≈ 3,5 GB, mai scaricato in blocco; un mazzo intero ≈ 9 MB, dieci mazzi ≈ 60–90 MB
(molte carte in comune). Una sola cartella e un solo file per carta: «dei tuoi mazzi» o «altra» si decide al
momento della potatura in base ai mazzi attuali, quindi una carta che esce da un mazzo diventa «altra» senza
spostare file.

## 1. Regola 4 di AGENTS.md (da aggiornare nella PR)
Sostituisci la frase sulle immagini con: «…e, se le immagini sono attive, il download di **singole** immagini delle
carte quando l'utente le seleziona o ci ferma sopra il mouse, più il prefetch delle carte dei mazzi
dell'utente (disattivabile); mai download in blocco del catalogo. La cache delle immagini ha un limite di spazio (doc 11 §6).»
Aggiorna allo stesso modo la docstring di `gui/image_fetch.py` e doc 11 §6.

## 2. Config e impostazioni
`config/default.toml`:
- `[gui] image_hover_delay_ms = 250` — il mouse fermo su una carta per questo tempo avvia il download.
- `[gui] image_downloads_per_minute = 60` — tetto ai download da selezione + passaggio (non al prefetch).
- `[gui] image_prefetch_gap_ms = 150` — pausa tra due download del prefetch.
- `[defaults.images]`: `max_cache_mb = 300` (solo le «altre» carte), `prefetch_decks = true`.
Impostazioni utente (sezione `images`, stessa struttura di `enabled`): `max_cache_mb` (int, 50–5000) e
`prefetch_decks` (bool). In **Impostazioni › Dati** la riga «Immagini» diventa due righe (con `megabytes` di T14):
«Immagini dei tuoi mazzi: N file, X MB (tenute sempre)» e «Altre immagini: N file, X MB su Y MB»; sotto, spinbox
«Spazio massimo per le altre immagini (MB)» e casella «Scarica in anticipo le immagini dei tuoi mazzi», entrambe con
tooltip, salvate con «Salva impostazioni». «Svuota immagini…» cancella tutto come oggi (i mazzi si riscaricano col
prefetch). Aggiorna `images_text`/i test di T11 e T14 se cambia il testo, spiegandolo nella PR. Con le immagini spente (`enabled = false`) nulla di questo scarica.

## 3. Servizi (`services/images.py`) — niente Qt qui
- `deck_image_files(session) -> set[Path]`: i file immagine (esistenti o no) delle carte di tutti i mazzi **non
  archiviati**, versione corrente (stessa scelta della stampa di `_printing`). Nessuna rete.
- `trim_cache(session, max_bytes: int, keep: Collection[Path] = ()) -> int`: considera solo i `.jpg` **non** in
  `deck_image_files(session)` e non in `keep` («altre»); se la loro somma supera `max_bytes`, elimina i più vecchi
  per `mtime` finché non scende sotto il **90 %** del limite (isteresi, per non potare a ogni download); restituisce
  quanti ne ha eliminati. Solo `*.jpg` della cartella immagini, mai altro. Le immagini dei mazzi non contano nel
  limite e non si cancellano mai qui.
- `cache_split(session) -> tuple[tuple[int, int], tuple[int, int]]`: `(file, byte)` dei mazzi e delle altre, per la
  finestra Impostazioni.
- `touch(path)`: aggiorna `mtime` (LRU). `fetch_image` lo chiama quando trova il file già in cache.
- `fetch_image` dopo ogni download riuscito chiama `trim_cache` con il limite delle impostazioni e `keep` = il file
  appena scaricato.
- `missing_images(session, oracle_ids) -> list[str]`: gli `oracle_id` senza file in cache (nessuna rete).
- Test unitari (`tests/test_s10.py`): potatura per mtime con isteresi; `keep` rispettato; file non `.jpg` intatti;
  limite non superato dopo N download simulati (rete finta come in `tests/test_s09.py`).

## 4. `ImageFetcher` (`gui/image_fetch.py`)
Un solo oggetto per finestra, già esistente. Aggiungi:
- `hover(name: str)`: come `request` ma con `gui.image_hover_delay_ms`; un nuovo `hover`/`request` sostituisce quello
  in attesa (latest wins). Il download **già partito** non si annulla (≤ 110 KB): finisce e va in cache.
- **Coda di uno**: al massimo un download da selezione/passaggio alla volta; se ne arriva un altro mentre uno è in
  corso, resta in attesa solo l'ultimo. Usa una chiave di job diversa dal prefetch (`image-fetch` vs
  `image-prefetch`): oggi `Jobs.start` con la stessa chiave annulla il job precedente, non deve succedere tra i due.
- **Tetto al minuto**: finestra mobile di 60 s su `gui.image_downloads_per_minute`; oltre il tetto la richiesta si
  ignora (nessun errore, nessun messaggio). Contano solo i download veri, non i file già in cache.
- **Prefetch dei mazzi**: `prefetch()` scarica in un job `quiet` le immagini mancanti delle carte di tutti i mazzi
  non archiviati (`missing_images` sugli `oracle_id` dei mazzi), **prima quelle del mazzo aperto**, una alla volta
  con `gui.image_prefetch_gap_ms` di pausa, annullabile (`CancelToken`). Parte, se `prefetch_decks` e `enabled` sono
  veri: all'avvio dopo il caricamento della libreria, all'import di un mazzo e al salvataggio di una versione.
  Un nuovo avvio annulla quello in corso e riparte (le carte già scaricate non si richiedono). Non conta nel tetto
  al minuto; non tocca il limite delle «altre» (le immagini dei mazzi non ne fanno parte).
- Emissione `fetched(name, path)` invariata (le tabelle aggiornano già i tooltip con `image_ready`).

## 5. Passaggio del mouse nelle tabelle
Nuova classe in `gui/image_fetch.py`: `HoverImages(QObject)`, filtro eventi installato sulla `viewport()` di una
vista, con una funzione `name_at(index: QModelIndex) -> str | None` fornita dalla vista (il nome della carta della
cella, `None` se la cella non è una carta).
- Attiva `setMouseTracking(True)` sulla viewport. A ogni `MouseMove` su una cella con carta diversa dalla precedente:
  `fetcher.hover(nome)`. Uscita dalla viewport (`Leave`): nessuna richiesta nuova.
- Quando arriva `fetcher.fetched(nome, …)` e il mouse è **ancora** sulla stessa carta (controlla con `QCursor.pos()`
  → `indexAt`), mostra di nuovo il tooltip con `QToolTip.showText(QCursor.pos(), index.data(ToolTipRole), viewport)`.
  Fallo con `QTimer.singleShot(0, …)`, così prima le tabelle hanno aggiornato il loro testo in `image_ready`.
- Installalo su: elenco del Mazzo (`DeckTree`, colonna nome), Suggerimenti (colonne con il nome della carta che
  entra o esce), pagina EDHREC (colonna carta), risultati e «Idee da EDHREC» dell'area Mazzo (colonna 0). Se una di
  queste viste non ha un modo pulito per sapere il nome dalla cella, aggiungi un metodo alla vista, non query nella GUI.

## 6. Criteri di accettazione
1. Immagini attive, carta mai vista: mouse fermo sul nome → l'immagine compare nel tooltip entro ~1 s senza muovere
   il mouse (rete normale).
2. Mouse trascinato velocemente su 30 righe senza fermarsi: al massimo 1 download (l'ultima riga, se ci si ferma).
3. Più di `image_downloads_per_minute` carte nuove in un minuto: le eccedenti non si scaricano (test con orologio
   finto, senza dormire).
4. Con prefetch attivo, all'avvio le immagini mancanti dei mazzi non archiviati arrivano in background, una alla
   volta, prima il mazzo aperto, senza testo nella barra di stato; i mazzi archiviati non si scaricano.
5. Le «altre» immagini non superano mai `max_cache_mb`; le immagini dei mazzi non vengono mai cancellate dalla
   potatura, nemmeno se da sole superano il limite (test di `trim_cache` + integrazione con download finti).
5b. Una carta tolta da un mazzo diventa «altra» e può essere potata; archiviare un mazzo fa lo stesso per le sue carte.
6. Immagini disattivate: zero richieste HTTP (passaggio, selezione e prefetch).
7. Nessuna richiesta verso host diversi da `cards.scryfall.io` (invariato da S09).
8. `ruff`, `mypy src`, `pytest` verdi; screenshot offscreen di Impostazioni › Dati con i due nuovi comandi in
   `.github/review/s10/`.

## 7. Documenti
doc 11 §6 (passaggio del mouse, prefetch dei mazzi, immagini dei mazzi tenute, rotazione delle altre, tetto al minuto), `docs/guida-utente.md` (sezione
immagini: cosa scarica e come limitarlo), `CHANGELOG.md` sezione «Non rilasciato» in cima con le voci S10.
Scelte non coperte: in `docs/OPEN_QUESTIONS.md` e nella PR.

## Verifica
```powershell
uv run ruff check src tests tools
$env:PYTHONPATH="src"; uv run mypy src
$env:QT_QPA_PLATFORM="offscreen"; uv run pytest -q -p no:cacheprovider
```
