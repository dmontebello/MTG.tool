# T15 — Scheda carta e immagine anche dai risultati di ricerca e da «Idee da EDHREC»

> Agente: Codex. Parte **dopo** il merge di T14. Branch `task-t15-scheda-risultati`. PR «T15: scheda carta dai
> risultati e da Idee da EDHREC». **Non mergiare.** Regole: `AGENTS.md` «Workflow git», `docs/tasks/README.md`.

## Cosa cambia
Nell'area **Mazzo**, la tabella dei risultati (`DeckArea.results`: ricerca carte e «Idee da EDHREC") oggi ha solo
il doppio clic, che aggiunge la carta alle modifiche in sospeso (come il pulsante «Aggiungi selezionata»). Non si
può aprire la scheda della carta e la selezione non scarica l'immagine (lo fanno già l'elenco del Mazzo, i Suggerimenti e la pagina EDHREC).
1. **Tasto destro su una riga** → menu con due voci: «Apri scheda carta» (stessa finestra di dettaglio dell'elenco
   del Mazzo: `analysis.open_detail`) e «Aggiungi al mazzo» (come il pulsante «Aggiungi selezionata»).
2. **Selezione di una riga** → `window.fetcher.request(<nome della carta>)`, come nelle altre tabelle (con le
   immagini spente non scarica niente: lo decide già `ImageFetcher`).
3. **Il doppio clic apre la scheda della carta** (deciso da Davide, 2026-12-17) e non aggiunge più niente. Si
   aggiunge al mazzo solo con il pulsante «Aggiungi selezionata» (già presente) o con la voce del menu. Regola 9:
   nessuna aggiunta senza un comando esplicito dell'utente.

## Passo 0
```powershell
git switch main; git pull --ff-only; git switch -c task-t15-scheda-risultati
git rm -q docs/tasks/T14-italiano-pulsanti-dimensioni.md
git add docs/tasks/T15-scheda-dai-risultati.md docs/CODA.md AGENTS.md
git commit -m "T15: task e documenti dell'architetto"
```

## Passo 1 — `src/mtgtool/gui/deck_area.py` (solo questo file in `src/`)
Nel costruttore, sostituisci `self.results.doubleClicked.connect(lambda _: self.add_selected())` con
`self.results.doubleClicked.connect(lambda _: self.open_result())`, poi aggiungi:
- `self.results.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)` e
  `self.results.customContextMenuRequested.connect(self.results_menu)`.
- `self.results.selectionModel().currentRowChanged.connect(lambda *_: self.result_selected())`.
- Tooltip della tabella (`setToolTip`): «Doppio clic: scheda della carta. Per aggiungerla usa «Aggiungi selezionata» o il tasto destro.»

Nuovi metodi di `DeckArea` (vicino a `add_selected`):
- `selected_name(self) -> str | None`: nome della riga corrente (`str(record[0])` di `self.results.selected()`),
  `None` se nessuna riga.
- `result_selected(self) -> None`: se `selected_name()` non è `None`, `self.main_window.fetcher.request(nome)`.
- `open_result(self) -> None`: se `selected_name()` non è `None`, `open_detail(self.main_window, nome)`
  (`open_detail` è già importato da `mtgtool.gui.analysis`).
- `result_menu(self) -> QMenu`: crea un `QMenu(self)` con, in quest'ordine, «Apri scheda carta» → `open_result` e
  «Aggiungi al mazzo» → `add_selected`; lo restituisce **senza** mostrarlo (serve ai test).
- `results_menu(self, pos: QPoint) -> None`: `index = self.results.indexAt(pos)`; se non valido, ritorna; altrimenti
  `self.results.selectRow(index.row())` e `self.result_menu().exec(self.results.viewport().mapToGlobal(pos))`.

## Passo 2 — test (nuovo file `tests/test_t15.py`, CRLF)
Usa `open_window` e la fixture `desktop_deck` di `tests/test_gui.py` (come `tests/test_t11.py`). Riempi la tabella
con `window.deck_area.results.fill([("Sol Ring", "1,00 €", "", "")])` e seleziona la riga 0
(`window.deck_area.results.selectRow(0)`).
- `test_result_menu_has_open_and_add`: i testi delle azioni di `result_menu()` sono
  `["Apri scheda carta", "Aggiungi al mazzo"]`.
- `test_open_result_opens_the_detail`: con `monkeypatch.setattr("mtgtool.gui.deck_area.open_detail", ...)` che
  registra il nome, `open_result()` lo chiama con `"Sol Ring"`.
- `test_selecting_a_result_requests_its_image`: con `monkeypatch.setattr(window.fetcher, "request", ...)` che
  registra il nome, dopo `selectRow(0)` (o una chiamata a `result_selected()`) è stato chiesto `"Sol Ring"`.
- `test_double_click_opens_the_detail`: con `open_detail` sostituito come nel test precedente, emetti
  `window.deck_area.results.doubleClicked.emit(window.deck_area.results.model().index(0, 0))`: `open_detail` è
  chiamato con `"Sol Ring"` e `window.deck_area.moves` resta vuoto (nessuna carta aggiunta).
Se il test delle tooltip (`tests/test_tooltips.py`) richiede qualcosa per il nuovo menu, scrivilo nella PR e non
cambiare quel test.

## Verifica
```powershell
uv run ruff check src tests tools
$env:PYTHONPATH="src"; uv run mypy src
$env:QT_QPA_PLATFORM="offscreen"; uv run pytest -q -p no:cacheprovider
```
Incolla l'output nella PR. Nessuno screenshot richiesto.
