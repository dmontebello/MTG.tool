# S07 — EDHREC più ricco: «Più giocate col comandante» e temi scelti dall'utente

> Task per Sonnet (regole comuni in `docs/tasks/S00-README.md`, AGENTS.md regole 1–10).
> Origine: feedback del 2026-12-15, `docs/BACKLOG.md` §4. Base: `main` con T10.
> Branch `feat-edhrec-themes`. PR "S07: EDHREC più giocate e temi scelti". **Non mergiare**: la
> rivede l'architetto.

## Obiettivo
I dati EDHREC del comandante ci sono già (`edhrec_card`, `edhrec_theme_card`,
`edhrec_commander.tag_counts`), ma l'utente li vede solo da «Idee da EDHREC» e il tema del mazzo è
scelto dal tool (oppure forzato a uno solo da CLI). Dopo S07:
1. una pagina **EDHREC** nell'Analisi mostra le carte più giocate con il comandante, con inclusione,
   sinergia, prezzo e «già nel mazzo»; da lì l'utente aggiunge **una carta alla volta** alle modifiche in
   sospeso;
2. l'utente **sceglie uno o più temi** EDHREC del suo comandante (Lifegain, Stax, Angels…). I temi scelti
   guidano il calcolo del tema, i candidati e il vincolo di tema dei Suggerimenti; nessuna scelta =
   automatico come oggi.

Nota sui «290 tag» di EDHREC (edhrec.com/tags/themes): sono tutti i temi del sito. Per un comandante
contano quelli della sua pagina (`tag_counts`, per Liesa 91, ognuno con il numero di mazzi): sono questi
quelli sceglibili, perché solo per loro EDHREC ha una pagina «comandante + tema» con le carte.

## 1. Pagina «EDHREC» (Analisi)
- Nuovo service `services/edhrec.py`:
  `commander_cards(session, deck_name, version) -> list[EdhrecRow]`, una riga per carta (oracle_id) di
  `edhrec_card` del comandante del mazzo. Se una carta compare in più liste (`list_tag`), tieni l'inclusione
  più alta e la sua lista. Campi: nome, `list_tag`, inclusione (0–1), sinergia, `num_decks`,
  `potential_decks`, prezzo del profilo attivo (`card_price_profile`), i due ruoli più forti, `in_deck`.
  Esclusi: carte fuori dall'identità di colore del comandante e non legali in Commander (come
  `edhrec_ideas`). Ordine: inclusione decrescente, poi nome.
- Nuova pagina `DeckPage` «EDHREC» in Analisi (stile delle altre: `Table` con ordinamento T07) e nuovo
  riquadro (Tile) «EDHREC» nella griglia: «Le 5 più giocate che non hai» + pulsante «Apri».
  Colonne: Carta (tooltip `card_tip` di T10), Sezione, Inclusione %, Sinergia (±%), Mazzi
  («1.234 / 5.678»), Prezzo, Ruoli, Nel mazzo (✓ o vuoto).
  Nomi italiani delle sezioni (`list_tag`) in una tabella in `gui/labels.py`: `topcards` «Più giocate»,
  `highsynergycards` «Alta sinergia», `newcards` «Nuove», `highliftcards` «Lift alto», `creatures`
  «Creature», `instants` «Istantanei», `sorceries` «Stregonerie», `utilityartifacts` «Artefatti»,
  `manaartifacts` «Artefatti di mana», `enchantments` «Incantesimi», `planeswalkers` «Planeswalker»,
  `utilitylands` «Terre utili», `lands` «Terre», `battles` «Battaglie»; sconosciuto = come arriva.
- Filtri sopra la tabella: casella «Solo quelle che non ho» (spenta all'apertura), menu «Sezione»
  (Tutte + le sezioni presenti), campo di ricerca per nome.
- Azione: pulsante **«Aggiungi al mazzo»** attivo con una riga selezionata di una carta che non è nel
  mazzo; mette la carta nelle *Modifiche in sospeso* dell'area Mazzo (come «Porta nel mazzo»: stessa
  funzione, nessun salvataggio). Una carta per clic: niente selezione multipla, niente «aggiungi tutte»
  (regola 9; l'eccezione «seleziona tutto» di T10 vale solo per gli elenchi di suggerimenti).
  Doppio clic sulla riga = dettaglio carta (come nella lista del mazzo).
- Senza dati EDHREC per il comandante: la pagina e il riquadro dicono «Nessun dato EDHREC per
  questo comandante» e offrono «Scarica dati EDHREC», che avvia il sync esistente
  (`SyncRequest(edhrec=slug)`): rete solo dentro un sync avviato dall'utente (regola 4 invariata).
- «Idee da EDHREC» nell'area Mazzo resta com'è.

## 2. Temi scelti dall'utente (uno o più)
### Dati
- Migrazione `007_deck_themes.sql`: tabella `deck_theme(deck_id INTEGER NOT NULL REFERENCES
  deck(deck_id), theme TEXT NOT NULL, position INTEGER NOT NULL, PRIMARY KEY (deck_id, theme))`;
  copia in `deck_theme` (position 0) ogni `deck.theme_override` non NULL. La colonna `theme_override`
  resta ma non si usa più (scriverlo in doc 02).
- `repo_decks`: `chosen_themes(conn, deck_id) -> list[str]` (per `position`) e
  `set_chosen_themes(conn, deck_id, themes)`; `theme_override`/`set_theme_override` spariscono, i loro
  chiamanti passano alle nuove.
### Calcolo (classify/theme.py, doc 03 §7)
- `compute_theme(..., chosen: Sequence[str] = ())` sostituisce il parametro `forced`.
  - `chosen` vuoto: **tutto come oggi** (i golden test non cambiano).
  - `chosen` non vuoto: `source = "chosen"`, `primary = chosen[0]`, `secondary = chosen[1:]` nell'ordine
    dell'utente; `scores`/`raw_scores` si calcolano e si mostrano come oggi.
  - Appartenenza: una carta è on-theme se lo è per **almeno uno** dei temi scelti (profilo del tema con
    inclusione ≥ `on_theme_min_inclusion`, oppure la meccanica del tema in `[theme.to_mechanic]`). Il
    profilo di un tema scelto si prende da `edhrec_theme_card` anche se non è tra i candidati automatici
    (`candidate_themes` filtra per `min_decks` e `max_themes`: non deve escludere una scelta dell'utente).
  - `ThemeResult.mechanic` resta quella del principale; aggiungi `mechanics: tuple[str, ...]` con quelle
    di tutti i temi scelti (usata da `is_on_theme` per l'unione).
- Ottimizzatore: candidati (doc 06 §2 punto 3: temi primario e secondari) e vincolo (7) usano il nuovo
  `on_theme`; nessun'altra modifica alla formula.
- Obiettivi: «Proposti dal tema EDHREC» (S04) usa i temi scelti se ci sono.
### Temi senza carte scaricate
- Il sync scarica le pagine dei primi `edhrec.max_themes` = 8 temi. Un tema scelto fuori da quegli 8 non
  ha righe in `edhrec_theme_card`: nel dialogo è segnato «da scaricare».
- Nuova funzione `sync/edhrec.py` `sync_themes(conn, http, cfg, slug, themes, progress) -> int`: scarica
  solo le pagine `commander_url(slug, theme_slug)` dei temi chiesti (stessa cache, TTL e rate limit) e
  sostituisce le loro righe in `edhrec_theme_card` (non tocca le altre). Lo slug del tema viene da
  `tag_counts` (salva anche lo slug: oggi `tag_counts` è `{tema: n}`; diventa
  `{tema: {"count": n, "slug": s}}` con lettura compatibile del formato vecchio, oppure una colonna/tabella
  nuova: scegli la più semplice e scrivila in OPEN_QUESTIONS).
- `SyncRequest` riceve `edhrec_themes: tuple[str, ...]` (con `edhrec=slug`). In GUI: alla conferma del
  dialogo, se ci sono temi «da scaricare» compare la domanda «Scaricare ora le carte di N temi da
  EDHREC?» (Sì = sync, No = salva la scelta comunque; quei temi contano solo per la meccanica finché non
  si scaricano).
### Interfaccia
- Dialogo **«Temi del mazzo»**, aperto dal chip «Tema: …» dell'area Mazzo (diventa cliccabile, con
  tooltip) e dal menu del mazzo nella libreria («Temi del mazzo…»).
  - Elenco a spunte di tutti i temi del comandante: nome, numero di mazzi EDHREC, «da scaricare» se
    serve; ordinato per numero di mazzi; campo di ricerca.
  - All'apertura sono spuntati **solo i temi già scelti dall'utente** (nessuno se è automatico):
    niente pre-selezioni dal calcolo automatico (regola 9).
  - Sotto l'elenco: «Automatico: Lifegain · Lifedrain · Stax» (quello che il tool trova da solo) e la
    riga «Scelti: principale X, poi Y, Z». Il principale è il primo spuntato; «Rendi principale» sul tema
    selezionato lo porta in testa.
  - Pulsanti «Salva temi», «Torna all'automatico» (svuota la scelta), «Annulla». Tooltip ovunque.
- Il chip mostra «Tema: Lifegain · Stax (scelti)» quando la scelta è dell'utente, come oggi altrimenti.
- CLI: `mtgtool deck theme NOME --set A --set B` (ripetibile: sostituisce la scelta), `--clear`,
  `--list` (tutti i temi del comandante con mazzi e «da scaricare»);
  `mtgtool sync --edhrec SLUG --theme A --theme B` scarica le pagine di quei temi.

## Fuori dal task (non farlo)
Pagina con i 290 tag globali di EDHREC; nuove metriche o traguardi per tema; dati di altri comandanti;
traduzione dei motivi dell'ottimizzatore (punto aperto separato in OPEN_QUESTIONS); Moxfield.

## Criteri di accettazione
1. Test service: `commander_cards` per Liesa (fixture) dà una riga per carta, nessuna fuori identità o
   illegale, `in_deck` giusto per una carta della lista e una no, ordinata per inclusione.
2. Test GUI pagina EDHREC: la tabella si riempie col fixture; «Solo quelle che non ho» nasconde le
   righe `in_deck`; «Aggiungi al mazzo» su una riga mette `("+", nome)` in `deck_area.moves` e porta
   all'area Mazzo; nessun salvataggio (le versioni restano 1); il pulsante è disattivo per una carta già
   nel mazzo; la tabella non permette selezione multipla.
3. Test migrazione: un database con `theme_override = 'Stax'` dopo la 007 ha `deck_theme` = ['Stax'].
4. Test `compute_theme`: con `chosen=()` risultato identico a oggi (golden invariati); con
   `chosen=("Stax", "Lifegain")` primary Stax, secondary (Lifegain,), source "chosen", e una carta
   presente solo nel profilo Lifegain è on-theme.
5. Test `sync_themes` con `respx` come in `tests/test_sync.py` (fixture `tests/fixtures/http/edhrec_*.json`): scarica solo i temi chiesti, sostituisce
   solo le loro righe; nessuna chiamata di rete fuori dal sync.
6. Test dialogo «Temi del mazzo»: all'apertura nessuna spunta per un mazzo automatico; spuntare due temi
   e salvare li scrive in ordine; «Torna all'automatico» svuota; un tema senza pagina è segnato «da
   scaricare».
7. `tests/test_tooltips.py` esteso alla pagina EDHREC e al dialogo Temi: nessun widget senza tooltip.
8. Screenshot in `.github/review/s07/`: pagina EDHREC; riquadro EDHREC nell'Analisi; dialogo Temi con
   due temi scelti; chip «(scelti)» nell'area Mazzo.
9. `uv run ruff check src tests tools`, `uv run mypy src`, `uv run pytest -q` puliti; output nella PR.
10. Doc aggiornati: 02 (tabella `deck_theme`, `theme_override` dismessa), 03 §7 (temi scelti,
    unione on-theme), 06 (candidati e vincolo 7 coi temi scelti), 07 (CLI), 11 (pagina e dialogo),
    `docs/guida-utente.md` (come scegliere i temi e cosa cambia nei suggerimenti; pagina EDHREC).
