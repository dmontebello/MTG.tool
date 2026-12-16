# S08 — Dati aggiornati all'avvio e carte bandite

> Task per Sonnet (regole comuni in `docs/tasks/S00-README.md`, AGENTS.md regole 1–10).
> Origine: feedback del 2026-12-15, `docs/BACKLOG.md` §5. Base: `main` con S07.
> Branch `feat-update-check-ban`. PR "S08: dati aggiornati all'avvio e carte bandite". **Non mergiare**:
> la rivede l'architetto.

## Obiettivo
Oggi l'utente scopre che ci sono carte nuove o cambi di ban solo se lancia «Aggiorna dati», e il tool
salva di ogni carta solo «legale in Commander sì/no». Dopo S08:
1. all'avvio della GUI (se l'impostazione è accesa) il tool fa **due piccole ricerche** su Scryfall e,
   se ci sono carte nuove o cambi nella lista dei ban di Commander, lo dice in una barra con «Aggiorna
   carte» e «Più tardi». **Nessun download senza il clic dell'utente.**
2. il database distingue **legale / bandita / non legale**; le carte bandite hanno il tag **Bannata**
   e un mazzo che ne contiene lo dice nel pannello Stato.

## 0. Primo commit: i file dell'architetto
Committa come primo commit del branch, senza modificarli: `docs/tasks/S08-dati-aggiornati-e-ban.md`
(questo file) e `docs/OPEN_QUESTIONS.md` (nota di revisione S07 già aggiunta in fondo).
Messaggio: `S08: task e nota di revisione S07`.

## 1. Regola 4 di AGENTS.md (testo nuovo, da copiare)
Sostituisci la regola 4 con:

```
4. **Nessuna AI/LLM a runtime.** Tutto il calcolo è deterministico. La rete serve solo al sync
   (CLI `sync` o "Aggiorna" nella GUI), al controllo all'avvio della GUI se abilitato (due ricerche
   Scryfall, doc 11 §5.17: sapere se ci sono carte nuove o cambi di ban, senza scaricare niente) e,
   se abilitato, al download su richiesta delle immagini delle carte (doc 11 §6). Nessun'altra
   funzione deve fare richieste HTTP; nessun download parte senza un comando dell'utente.
```

## 2. Stato di legalità (dati)
- Migrazione `008_commander_status.sql`: `ALTER TABLE card ADD COLUMN commander_status TEXT NOT NULL
  DEFAULT 'legal'`; poi `UPDATE card SET commander_status = 'not_legal' WHERE legal_commander = 0`.
  Valori ammessi: `legal`, `banned`, `not_legal` (`restricted` di Scryfall, che in Commander non
  esiste, vale `not_legal`). Le carte già nel database restano senza «bandita» finché l'utente non
  aggiorna le carte: va bene, il controllo all'avvio lo segnala (§3).
- `sync/scryfall.card_row`: `commander_status` dal campo `legalities.commander` (mancante = `not_legal`);
  `legal_commander` resta e vale `commander_status == 'legal'` (tutto il codice che lo usa non cambia).
  Aggiungi la colonna a `CARD_COLUMNS` e a `schema.sql`.
- `domain.models.Card`: campo `commander_status: str` dopo `legal_commander`; `repo_cards` lo legge.
  Proprietà `banned` (`commander_status == 'banned'`).
- `decks/io_text.validate_deck`: per una carta bandita l'errore diventa `"{name}: banned in Commander"`
  (per le altre non legali resta `not legal in Commander`). È ancora un errore: una versione con una
  carta bandita non si salva (come oggi per le non legali). Traduzione in `gui/labels.it_error`:
  «{nome}: bandita in Commander».
- Doc 02: la colonna nuova e la migrazione.

## 3. Controllo all'avvio (rete, solo se abilitato)
### Config e impostazioni
- `config/default.toml`, sezione nuova:
  ```
  [sync.startup_check]
  timeout_s = 5
  search_url = "https://api.scryfall.com/cards/search"
  new_cards_query = "f:commander not:reprint date>={since} date<={today}"
  banned_query = "banned:commander"
  ```
  con la dataclass in `config.py`.
- Impostazione utente `[defaults.sync] check_on_start = true` (`SyncSettings.check_on_start`), con una
  casella nella scheda «Dati» delle Impostazioni «Controlla all'avvio se ci
  sono carte nuove o cambi di ban (due ricerche su Scryfall, nessun download)», con tooltip.
- `tests/conftest.py`: la fixture autouse mette `check_on_start = false` per tutti i test (nessuna
  rete nei test); i test del §3 la riaccendono loro.

### Service
- `HttpError` riceve l'attributo `status: int | None` (il codice HTTP quando c'è): una ricerca Scryfall
  senza risultati risponde 404 e qui vale «zero carte», non un errore.
- `services/updates.py` (nuovo):
  ```
  @dataclass(frozen=True, slots=True)
  class UpdateCheck:
      new_cards: int              # carte nuove legali in Commander dopo l'ultimo sync delle carte
      newly_banned: tuple[str, ...]   # nomi, carte del database che ora sono bandite
      unbanned: tuple[str, ...]       # nomi, carte bandite nel database che non lo sono più
      since: str                  # data dell'ultimo sync carte riuscito (AAAA-MM-GG)
      @property
      def anything(self) -> bool: ...
  def check_updates(session: Session) -> UpdateCheck | None
  ```
  - `since` = data di `finished_at` dell'ultimo `sync_run` con `source='scryfall'` e `status='ok'`.
    Nessun sync riuscito → `None` (ci pensa il Primo avvio).
  - Ricerca 1: `new_cards_query` con `since` e la data di oggi, parametro `unique=cards`; si usa solo
    `total_cards` (una pagina). 404 → 0.
  - Ricerca 2: `banned_query`, `unique=cards`, seguendo `next_page` finché `has_more`; confronto per
    `oracle_id` con le carte locali `commander_status='banned'`. Le carte bandite che non sono nel
    database locale non contano (sono già tra le nuove o escluse).
  - `HttpClient` normale, `ttl_h=0`, `timeout_s` della config. Qualunque `HttpError` o rete assente →
    `None`, scritto nel log a livello info: all'avvio non si mostra mai un errore di rete.
- Per non chiedere a ogni avvio la stessa cosa: `meta` chiave `update_check_dismissed` = impronta
  (`new_cards`, `newly_banned`, `unbanned`, `since`) quando l'utente sceglie «Più tardi»; se il controllo
  successivo dà la stessa impronta, la barra non compare. Funzioni `dismiss(session, check)` e
  `is_dismissed(session, check)` nello stesso modulo.

### Interfaccia (doc 11 §5.17 nuovo)
- `MainWindow.startup`: se `check_on_start`, avvia un job in background (`jobs.start("update-check",
  ...)`) dopo il caricamento della libreria; non blocca nulla e non mostra la barra di avanzamento
  come un sync (messaggio «Controllo dati nuovi…» nella barra di stato va bene).
- Se `check.anything` e non è già stato rimandato: una **barra non modale** sotto la barra in alto
  (`QFrame` objectName `notice`, stile in `gui/theme.py` per tema chiaro e scuro) con il testo, per
  esempio «Su Scryfall ci sono 12 carte nuove e 2 cambi di ban (bandite: Dockside Extortionist,
  Jeweled Lotus).» (al massimo 3 nomi, poi «e altre N»), e i pulsanti:
  - «Aggiorna carte» → `sync_data(SyncRequest(cards=True))`, la barra si chiude;
  - «Più tardi» → `updates.dismiss`, la barra si chiude.
  Tooltip su barra e pulsanti. Il pallino «Aggiorna dati ●» della barra in alto si accende anche lui.
- CLI: `mtgtool sync --check` fa il controllo e stampa il risultato (righe «new cards», «newly banned»,
  «unbanned»); non scarica niente. Doc 07.

## 4. Tag «Bannata» e pannello Stato
- Elenco del mazzo (`gui/deck_list.py`): nella colonna Ruoli, prima dei ruoli, un chip **Bannata** in
  colore di avviso (`chipwarn` o equivalente del delegate dei ruoli), tooltip «Bandita in Commander: la
  versione non si può salvare finché la carta è nel mazzo.».
- `labels.card_tip`: riga «Bandita in Commander» per le carte bandite.
- Pannello Stato (`gui/status_panel.py`), sotto i pilastri: «⚠ 1 carta bandita: Dockside Extortionist»
  (fino a 3 nomi, poi «e altre N»), colore `worse`; niente riga se non ce ne sono. Il dato arriva da
  `stats.DeckReport` o da un service (non query nella GUI).
- La ricerca carte dell'editor, i Suggerimenti e la pagina EDHREC già escludono le carte non legali
  (`legal_commander`): non cambiano.

## 5. Rifiniture da S07 e punto aperto
a. Migliaia con il punto: «8.035 / 13.681» nella colonna Mazzi della pagina EDHREC e «1.771 mazzi» nel
   dialogo Temi (oggi «8,035», «1,771»). Una funzione `thousands(n: int) -> str` in `gui/labels.py`
   usata nei due punti.
b. Fine riga CRLF (come il resto del repository) per `src/mtgtool/cli_deck.py`,
   `src/mtgtool/gui/edhrec_page.py`, `src/mtgtool/db/migrations/007_deck_themes.sql`, `tests/test_t09.py` e
   per ogni file `.py`/`.sql` nuovo o toccato da S08 (i JSON dei fixture restano come sono). Controllo:
   `git ls-files --eol` mostra `w/crlf` per tutti i file `.py` e `.sql` in `src/` e `tests/`.
c. Il riquadro EDHREC e la pagina EDHREC leggono `commander_cards` due volte quando si apre l'Analisi:
   il riquadro usa il risultato della pagina (segnale `loaded`), via il job `edhrec-tile`.
d. Colonna «Perché» dei Suggerimenti: i codici dei ruoli nei motivi dell'ottimizzatore («token_maker:
   stesso ruolo», prefisso «abbinamento indicativo» + codice) si mostrano col nome del ruolo di
   `ROLE_LABELS` («Tokens: stesso ruolo»). Si traduce in `gui/` con una funzione `reason_text` in
   `gui/labels.py`; `optimize/` non cambia (i golden restano uguali). Chiudi il punto aperto in
   OPEN_QUESTIONS con `[x]` e una riga.

## Fuori dal task (non farlo)
Download automatici; controllo periodico mentre l'app è aperta; aggiornamento di prezzi, EDHREC o combo
all'avvio; liste di ban di altri formati; Game Changers (già gestiti); immagini delle carte.

## Criteri di accettazione
1. Test migrazione 008: un database con una carta `legal_commander = 0` dopo la migrazione ha
   `commander_status = 'not_legal'`, le altre `legal`.
2. Test `card_row`: `legalities.commander` = `banned` → `banned` e `legal_commander = 0`; `legal` →
   `legal`/1; `not_legal` e campo mancante → `not_legal`/0.
3. Test `validate_deck`: una carta bandita dà `banned in Commander`; `it_error` la traduce.
4. Test `check_updates` con `respx` (fixture JSON in `tests/fixtures/http/scryfall_search_*.json`):
   carte nuove contate da `total_cards`; 404 = 0 carte; una carta locale bandita da remoto finisce in
   `newly_banned`, una bandita in locale ma non da remoto in `unbanned`; `next_page` seguita; errore di
   rete o timeout → `None`; nessun sync riuscito → `None` e nessuna richiesta.
5. Test GUI: con `check_on_start = false` non parte nessuna richiesta (respx senza rotte, nessuna
   chiamata); con il controllo che trova novità compare la barra, «Più tardi» la chiude e salva
   l'impronta, un secondo avvio con la stessa impronta non la mostra; «Aggiorna carte» chiama
   `sync_data` con `cards=True`.
6. Test GUI: una carta bandita nel mazzo mostra il chip «Bannata» e la riga nel pannello Stato.
7. Test rifiniture: `thousands(13681) == "13.681"`; `reason_text("token_maker: stesso ruolo")` usa il
   nome del ruolo; un'apertura dell'Analisi esegue `commander_cards` una volta sola.
8. `tests/test_tooltips.py` esteso alla barra del controllo e alla casella nuova delle Impostazioni.
9. Screenshot in `.github/review/s08/`: barra del controllo all'avvio; elenco del mazzo con il chip
   Bannata; pannello Stato con la riga delle bandite; pagina EDHREC con le migliaia col punto;
   Suggerimenti con un motivo tradotto.
10. `uv run ruff check src tests tools`, `uv run mypy src`, `uv run pytest -q` puliti; output nella PR,
    insieme all'output di `git ls-files --eol src tests` filtrato sui file `.py`/`.sql` senza `w/crlf`
    (nessuna riga attesa).
11. Doc aggiornati: AGENTS regola 4 (§1), 01 (le due ricerche Scryfall del controllo), 02 (colonna e
    migrazione), 07 (`sync --check`, messaggio di
    errore), 11 (§5.17 controllo all'avvio, chip Bannata, Impostazioni), `docs/guida-utente.md` (cosa fa
    il controllo, come spegnerlo, cosa significa Bannata), `docs/BACKLOG.md` §5 segnato fatto.
