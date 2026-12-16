# S09 — Immagini delle carte nei tooltip, più rifiniture dalla 0.4.0

> Task per Sonnet (regole comuni in `docs/tasks/S00-README.md`, AGENTS.md regole 1–10).
> Origine: `docs/BACKLOG.md` §7 (immagini) e i punti aperti della prova 0.4.0 in `docs/OPEN_QUESTIONS.md` (R04).
> Base: `main` con la 0.4.0. Branch `feat-card-images`. PR "S09: immagini delle carte e rifiniture".
> **Non mergiare**: la rivede l'architetto.

## Obiettivo
Oggi l'immagine di una carta si vede solo nella finestra Dettaglio (doppio clic), scaricata in quel momento
da `services/card_detail.py`. Dopo S09:
1. passando il mouse sul **nome di una carta** (elenco del Mazzo, Suggerimenti «Esce»/«Entra», pagina EDHREC)
   il tooltip mostra **l'immagine della carta** sopra il testo, se è già in cache;
2. **selezionare una carta** (clic su una riga) la scarica in background, se mancante, così al passaggio del
   mouse c'è già; il Dettaglio usa la stessa cache;
3. nelle Impostazioni si vede quanto occupa la cache delle immagini e la si può svuotare.
Nessuna immagine si scarica se `images.enabled` è spento, e mai senza un gesto dell'utente (apertura del
Dettaglio o selezione di una carta): niente download in blocco, niente download al solo passaggio del mouse.
La regola 4 di AGENTS.md lo permette già («download su richiesta delle immagini», doc 11 §6).

## 0. Primo commit: i file dell'architetto
Committa senza modificarli `docs/tasks/S09-immagini-carte.md` (questo file) e `docs/OPEN_QUESTIONS.md`
(nota di revisione R04 già in fondo). Messaggio: `S09: task e nota di revisione R04`.

## 1. Service unico per le immagini (`services/images.py`, nuovo)
Sposta qui la logica oggi dentro `card_detail.detail` (che la richiama, senza cambiare comportamento):
```
def image_file(session, oracle_id) -> Path | None
    # percorso in cache della stampa scelta (data_dir/images/<scryfall_id>_normal.jpg), anche se non esiste
def cached_images(session, oracle_ids) -> dict[str, Path]
    # solo le carte con il file già presente: nessuna rete, veloce (per i tooltip)
def fetch_image(session, oracle_id, cancel) -> ImageResult   # ImageResult(path: Path | None, error: str)
    # rete solo se images.enabled e il file manca; stesse protezioni di oggi
def cache_size(session) -> tuple[int, int]   # (numero di file, byte)
def clear_images(session, cancel) -> int     # cancella solo i *.jpg di data_dir/images, ne restituisce il numero
```
- Scelta della stampa (oggi `ORDER BY scryfall_id`, cioè a caso): preferisci `lang = 'en'`, poi `set_type` in
  `config [gui] image_set_types` (nuova chiave, default `["core", "expansion", "commander", "masters",
  "draft_innovation"]`), poi `scryfall_id`. Sempre con `image_normal` non nullo.
- Protezioni da tenere: solo `https://cards.scryfall.io/...`, `User-Agent` e `Accept: image/jpeg`, pausa del rate
  limit, `cancel.check()` prima di scrivere, scrittura atomica (file temporaneo + `replace`) per non lasciare
  JPEG a metà se l'app si chiude.
- Errori di rete: `ImageResult(None, messaggio)`, mai eccezioni verso la GUI.

## 2. Tooltip con l'immagine (`gui/labels.card_tip`)
- `card_tip(card, image: Path | None = None)`: con `image` il tooltip inizia con
  `<img src="<file URL>" width="<gui.tooltip_image_width>">` (nuova chiave in `[gui]`, default `244`, metà della
  larghezza della `normal`), poi il testo come oggi. Senza `image` identico a oggi (i test di T10 non cambiano).
- Dove i tooltip si preparano già in un job (`card-tips` dei Suggerimenti, `edhrec-tips` della pagina EDHREC,
  righe del Mazzo con `CardRow.tip`), aggiungi `cached_images` nello stesso job e passa il percorso a `card_tip`.

## 3. Scaricare alla selezione
- Elenco del Mazzo, tabella dei Suggerimenti (colonne Esce/Entra: la carta della cella cliccata), pagina EDHREC:
  quando cambia la carta selezionata e `images.enabled` è acceso, dopo **300 ms** di selezione ferma (nuova chiave `[gui] image_fetch_delay_ms = 300`)
  (`QTimer` single-shot, così scorrere con le frecce non scarica ogni riga) parte il job `image-fetch` con
  `fetch_image`. Un nuovo job con la stessa chiave sostituisce quello in attesa.
- A download finito si aggiorna solo il tooltip di quella carta (senza ricaricare la tabella).
- Il job non mostra la barra di avanzamento né «Annulla» nella barra di stato (è piccolo): messaggio breve
  «Immagine: <nome>» va bene. Un errore di rete non apre finestre: resta il tooltip senza immagine.

## 4. Impostazioni
- La casella «Scarica immagini su richiesta» resta dov'è; il tooltip diventa: «Scarica l'immagine di una carta
  quando la apri o la selezioni, e la mostra al passaggio del mouse (serve la rete).»
- Scheda Dati, accanto a «Cancella cache…»: riga «Immagini: 312 file, 41,2 MB» e pulsante «Svuota immagini…»
  con conferma («Cancellare le immagini scaricate? Si riscaricano quando servono.»). «Cancella cache…» continua a
  non toccare le immagini (sono in un'altra cartella).

## 5. Rifiniture dalla prova 0.4.0
a. `mtgtool card`: al posto di «commander legal: yes/no» scrive «commander: legal», «commander: banned» o
   «commander: not legal» (da `commander_status`). Doc 07.
b. Pagina EDHREC: la colonna «Sezione» è larga quanto la sezione più lunga presente («Artefatti di mana» intero).
c. Suggerimenti, riga dei vincoli: «combo mantenute» e «perse» mostrano al massimo 2 combo, poi «e altre N»;
   l'elenco completo va nel tooltip della riga. Con zero combo resta «nessuna».
d. Barra del controllo all'avvio: se nel database **non c'è nessuna** carta `banned` (database aggiornato dalla
   0.3.0 e mai risincronizzato), il testo diventa «I tuoi dati non segnano ancora le carte bandite: aggiorna le
   carte per vederle.» invece dell'elenco di 81 «cambi di ban». Stessi pulsanti.
e. `docs/OPEN_QUESTIONS.md`: nella riga chiusa del punto «Perché» togli la frase rimasta «Da tradurre con i nomi
   dei ruoli in un task successivo.».
f. Fine riga CRLF per ogni file `.py`/`.sql` nuovo o toccato (controllo come in S08).

## Fuori dal task (non farlo)
Download di tutte le immagini di un mazzo; immagini nelle celle delle tabelle; scelta della stampa da parte
dell'utente; immagini nei report CLI; ritocchi a `optimize/`.

## Criteri di accettazione
1. Test `services/images` con `respx` su `cards.scryfall.io`: file in cache = nessuna richiesta; `images.enabled`
   spento = nessuna richiesta e `None`; URL non Scryfall rifiutato; errore HTTP → `ImageResult(None, msg)` e nessun
   file; la stampa scelta è inglese e di un `set_type` della lista quando esiste; `clear_images` cancella solo i
   `.jpg` della cartella immagini.
2. Test `card_tip`: senza immagine identico a prima; con immagine contiene un solo `<img` con la larghezza della
   config, prima del nome.
3. Test GUI: selezionare una riga del Mazzo con immagini accese avvia **un** job `image-fetch` dopo 300 ms (con
   `qtbot.wait`); tre selezioni rapide avviano un solo download (l'ultima carta); con immagini spente nessun job e
   nessuna richiesta.
4. Test GUI: dopo il download il tooltip del nome contiene `<img`.
5. Test Impostazioni: la riga mostra numero e dimensione della cache; «Svuota immagini…» con conferma la azzera.
6. Test rifiniture: output di `mtgtool card` per una carta bandita; testo della barra con database senza bandite;
   riga combo con 5 combo = 2 nomi + «e altre 3» e tooltip completo.
7. `tests/test_tooltips.py` esteso: nessun widget nuovo senza tooltip.
8. Screenshot in `.github/review/s09/`: tooltip con immagine nel Mazzo; tooltip con immagine nei Suggerimenti;
   Impostazioni › Dati con la riga della cache; pagina EDHREC con «Artefatti di mana» intero; riga combo accorciata.
   (Le immagini negli screenshot possono venire da un JPEG di prova nei fixture: niente rete nei test.)
9. `uv run ruff check src tests tools`, `uv run mypy src`, `uv run pytest -q` puliti; output nella PR.
10. Doc aggiornati: 11 §6 e §5.11 (cache, selezione, tooltip, Impostazioni), 07 (`card`), `docs/guida-utente.md`
    (come si vedono le immagini, come spegnerle, come svuotare la cache), `docs/BACKLOG.md` §7 immagini segnate fatte.
