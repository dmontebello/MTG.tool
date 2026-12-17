# T16 — Prefetch che non blocca l'app e immagine nel tooltip dei risultati

> Agente: Codex. Regole: `AGENTS.md` («Txx = alla lettera», «Git»). Base: `main` con R07 (`b6dfb75`).
> Branch `task-t16-prefetch-senza-blocchi`. PR «T16: prefetch senza blocchi e immagini nei risultati».
> **Non mergiare, non creare tag.** Il tag `v0.6.0` è sospeso fino a R08.

## Passo 0
```powershell
git switch main; git pull --ff-only; git switch -c task-t16-prefetch-senza-blocchi
git rm -q docs/tasks/R07-release-0.6.0.md
git add docs/tasks/T16-prefetch-senza-blocchi.md docs/CODA.md
git commit -m "T16: task e documenti dell'architetto"
```

## Obiettivo
Prova reale di R07: (1) mentre il prefetch scarica le immagini dei mazzi l'app è ferma (caricare un mazzo ha richiesto
circa 1 minuto); (2) nei risultati di ricerca e in «Idee da EDHREC» dell'area Mazzo il tooltip non mostra mai
l'immagine; (3) `deck_image_files` fa una query per carta a ogni download.
Causa di (1): ogni job tiene il lock globale del database (`services/desktop.py`, `worker_session`) per tutta la sua
durata, e il prefetch è **un solo job** che scarica tutte le immagini e dorme tra l'una e l'altra.

## 1. Prefetch: un job per immagine (`src/mtgtool/gui/image_fetch.py`, classe `ImageFetcher`)
- Nuovi attributi in `__init__`: `self.prefetch_queue: list[str] = []` e `self.prefetch_run = 0`.
- `prefetch()` riscritto:
  1. `self.prefetch_run += 1`; `self.prefetch_queue = []`.
  2. Se `lib is None` o immagini o prefetch spenti: `self.window.jobs.cancel(PREFETCH_KEY)` e `return` (come oggi).
  3. `run = self.prefetch_run`; `first = self.window.name`. Avvia il job `PREFETCH_KEY`, titolo `"Immagini dei mazzi"`,
     `quiet=True`, che restituisce solo `images.prefetch_list(session, first)`; risultato →
     `lambda oids: self.prefetch_start(run, oids)`.
- Nuovo `prefetch_start(self, run: int, oids: list[str]) -> None`: se `run != self.prefetch_run` → `return`;
  altrimenti `self.prefetch_queue = list(oids)` e `self.prefetch_next(run)`.
- Nuovo `prefetch_next(self, run: int) -> None`: se `run != self.prefetch_run` o la coda è vuota → `return`.
  Altrimenti `oid = self.prefetch_queue.pop(0)` e avvia il job `PREFETCH_KEY`, titolo `"Immagini dei mazzi"`,
  `quiet=True`, il cui lavoro è solo `images.fetch_image(session, oid, cancel)` (restituisce `None`); risultato →
  `lambda _value: QTimer.singleShot(gap_ms, lambda: self.prefetch_next(run))`, con
  `gap_ms = self.window.require_library().gui.image_prefetch_gap_ms` (oppure `lib.gui…` letto in `prefetch`).
- Nessun `time.sleep` nel prefetch: la pausa è il `QTimer`, fuori dal lock. Il resto di `ImageFetcher` non cambia.

## 2. Immagine nel tooltip dei risultati (`src/mtgtool/gui/deck_area.py`, classe `DeckArea`)
Stesso schema della pagina EDHREC (`EdhrecPage.set_tips` / `image_ready`).
- Nuovo attributo in `__init__`, accanto a `self.cards_seen`: `self.result_cards: dict[str, Card] = {}`.
- In `show_hits`, dopo `self.results.fill(...)`: `names = [h.name for h in hits]` e job `"result-tips"`, titolo
  `"Testo delle carte"`, `quiet=True`, lavoro `images.cards_with_images(s, names)`, risultato `self.set_result_tips`.
- Nuovo `set_result_tips(self, data: tuple[dict[str, Card], dict[str, Path]]) -> None`:
  `self.result_cards, found = data`; `self.images.update(found)`;
  `self.results.records.tips = {n: self.tip(c) for n, c in self.result_cards.items()}`.
- In `image_ready`, dopo il codice esistente: `if card := self.result_cards.get(name):
  self.results.records.tips[name] = self.tip(card)`.

## 3. `deck_image_files` con una sola query (`src/mtgtool/services/images.py`)
- Estrai da `_printing` la parte d'ordine in `_printing_order(session: Session) -> tuple[str, tuple[str, ...]]`:
  restituisce il testo SQL dopo `ORDER BY` (`(lang = 'en') DESC, <CASE dei set_type>, scryfall_id`) e i parametri
  (`gui.image_set_types`). `_printing` la usa: stesso risultato di oggi.
- `deck_image_files` esegue **una sola** `execute`: le carte dei mazzi non archiviati (stessa condizione di oggi) e,
  per ciascuna, la stampa scelta con `ROW_NUMBER() OVER (PARTITION BY p.oracle_id ORDER BY <_printing_order>)` su
  `printing p` con `p.image_normal IS NOT NULL`, tenendo `n = 1`. Restituisce `{_path(session, scryfall_id), …}`.
  Nessuna chiamata a `image_file` o `_printing` dentro.

## 4. CHANGELOG
In `CHANGELOG.md` aggiungi una riga vuota tra l'ultima voce della 0.6.0 e `## 0.5.1 — 16/12/2026`. Nient'altro.

## 5. Documenti
`docs/11-desktop-app.md` §6: alla fine del paragrafo sul prefetch aggiungi: «Ogni immagine del prefetch è un job a sé:
tra un download e l'altro il database è libero, così le altre operazioni non aspettano la fine del prefetch.»

## 6. Test (in `tests/test_s10.py`, solo questi tre)
- `test_prefetch_uses_one_job_per_image`: come `test_prefetch_downloads_deck_images_quietly` (due carte, prefetch
  attivo), ma prima di `open_window` sostituisci con `monkeypatch.setattr` `mtgtool.gui.image_fetch.images.fetch_image`
  con una funzione che aggiunge l'argomento `session` a una lista `seen` e chiama l'originale. Dopo che entrambe le
  rotte sono state chiamate: `len(seen) == 2` e `seen[0] is not seen[1]` (due job, due sessioni).
- `test_results_tooltip_shows_the_image`: `prepare(desktop_deck, ["Sol Ring"])` con la rotta respx che risponde
  `JPEG`; `open_window`; attesa finché non ci sono job attivi; `window.deck_area.show_hits([editor.Hit("Sol Ring", None,
  None, None)])`; attesa di `"Sol Ring" in window.deck_area.result_cards`; `move(window.deck_area.results,
  window.deck_area.results.model().index(0, 0))`; attesa che la rotta sia chiamata e che
  `"<img" in window.deck_area.results.records.tips["Sol Ring"]`. Nessun errore.
- `test_deck_image_files_uses_one_query`: come l'inizio di `test_trim_respects_keep_and_deck_images` (un mazzo con
  Sol Ring), più una seconda stampa di Sol Ring con `lang="it"`. Conta le istruzioni con
  `session.conn.set_trace_callback` intorno alla sola chiamata: `deck_image_files(session) ==
  {images.image_file(session, oid)}` (la stampa inglese) ed è stata eseguita **1** istruzione.

## Criteri di accettazione
1. Con il prefetch in corso, aprire un altro mazzo non aspetta la fine del prefetch (un job per immagine).
2. Mouse fermo su una carta nei risultati di ricerca: il tooltip mostra l'immagine senza muovere il mouse.
3. `deck_image_files` esegue una query; i test esistenti di S09 ed S10 restano verdi senza modifiche.

## Verifica
I tre comandi di AGENTS.md «Verifica». Nella PR incolla anche l'output di
`pytest -q tests/test_s10.py`.
