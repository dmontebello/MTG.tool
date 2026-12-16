# 01 — Sorgenti dati e sincronizzazione

Comando: `mtgtool sync [--all | --cards | --tags | --edhrec <commander> | --combos | --prices]`.
È l'UNICO comando che usa la rete. Ogni risposta grezza è salvata in `data/cache/` prima
del parsing, così il parsing è rieseguibile offline (`mtgtool sync --reparse`).

Le voci marcate **[VERIFY]** vanno verificate alla prima implementazione con una chiamata reale;
se il formato differisce, aggiornare il parser e annotare in `docs/OPEN_QUESTIONS.md`.

## 0. Client HTTP comune (sync/http.py)

- `httpx.Client(timeout=30, follow_redirects=True, http2=False)`.
- Header sempre presenti: `User-Agent: MTGtool/0.1 (+https://github.com/dmontebello/MTG.tool)`,
  `Accept: application/json`.
- Rate limiter per host (token bucket), valori in config `[sync.rate_limit]`:
  `api.scryfall.com = 8/s`, `json.edhrec.com = 2/s`, `backend.commanderspellbook.com = 2/s`,
  `api.cardtrader.com = 1/s` (endpoint marketplace) e `15/s` per gli altri.
- Retry: 3 tentativi, backoff esponenziale 1s, 2s, 4s su 429/5xx; su 429 rispettare `Retry-After`.
- Cache su disco: `data/cache/<host>/<sha1(url+body)>.json` + `.meta.json` con `fetched_at`, `etag`.
  TTL per sorgente in config `[sync.ttl_hours]`: scryfall_bulk 24, tags 168, edhrec 168,
  spellbook 168, cardtrader 24, cardmarket 24. Se la cache è valida, non chiamare la rete.
- Funzione: `get_json(url, *, params=None, ttl_h) -> Any` e `post_json(url, body, ttl_h) -> Any`.

## 1. Scryfall — dati carte (sync/scryfall.py)

1. `GET https://api.scryfall.com/bulk-data` → lista; prendere l'elemento con `type == "oracle_cards"`
   e quello con `type == "default_cards"`; scaricare `download_uri` (file JSON grande, streaming
   su disco, poi parsing con `json.load` in streaming per oggetto oppure caricamento completo:
   oracle_cards ≈ 160 MB, default_cards ≈ 500 MB → usare `ijson` (≥ 3.3) per lo streaming).
2. Da **oracle_cards** popolare `card` (una riga per oracle_id). Mappatura campi:

| Colonna | Campo Scryfall | Note |
|---|---|---|
| oracle_id | `oracle_id` | per carte reversibili usare `card_faces[0].oracle_id` se manca |
| name | `name` | |
| mana_cost | `mana_cost` o `card_faces[0].mana_cost` | |
| cmc | `cmc` | |
| type_line | `type_line` | |
| oracle_text | `oracle_text` o join `card_faces[*].oracle_text` con `"\n//\n"` | |
| colors | `colors` o unione `card_faces[*].colors` | JSON array |
| color_identity | `color_identity` | |
| produced_mana | `produced_mana` (può mancare → `[]`) | |
| keywords | `keywords` | |
| power/toughness | `power`/`toughness` (faccia 0 se mancano) | |
| legal_commander | `legalities.commander == "legal"` | = `commander_status == 'legal'` |
| commander_status | `legalities.commander`: `legal`, `banned`; ogni altro valore o campo mancante (anche `restricted`) = `not_legal` | S08, migrazione 008 |
| is_game_changer | `game_changer` (bool) **[VERIFY]** | se assente → usare lista in `config/game_changers.txt` |
| edhrec_rank | `edhrec_rank` | |
| layout | `layout` | |

   Escludere: `layout in {"token","double_faced_token","emblem","art_series","planar","scheme","vanguard"}`
   e `set_type == "memorabilia"`.
3. Da **default_cards** popolare `printing` (una riga per stampa): `scryfall_id`, `oracle_id`,
   `set_code`, `collector_number`, `lang`, `cardmarket_id`, `tcgplayer_id`,
   `price_eur = prices.eur`, `price_eur_foil = prices.eur_foil`, `price_usd = prices.usd`.
   Salvare anche `printed_name` quando `lang == "it"` se si scarica `all_cards` (opzionale, M6).

### 1.bis Controllo all'avvio (services/updates.py, S08)
Non è un sync: all'avvio della GUI, se `defaults.sync.check_on_start` è acceso, due ricerche su
`https://api.scryfall.com/cards/search` (`[sync.startup_check]` in `config/default.toml`, timeout 5 s,
nessun retry, `ttl_h=0`): (1) `f:commander not:reprint date>={since} date<={today}`, `unique=cards`, si
legge solo `total_cards` della prima pagina (404 = 0 carte); (2) `banned:commander`, `unique=cards`,
seguendo `next_page`, confrontata per `oracle_id` con le carte del database. `since` è la data
dell'ultimo sync carte riuscito (nessun sync = nessun controllo). Si salva solo l'impronta «Più tardi»
in `meta`. Un errore di rete non si mostra mai. La stessa cosa da terminale: `mtgtool sync --check`.

## 2. Scryfall Tagger — tag funzionali (sync/scryfall_tags.py)

I tag "otag" NON sono nel bulk. Per ogni tag in `config/default.toml [tags] otags = [...]`:

```
GET https://api.scryfall.com/cards/search?q=otag:<tag> game:paper legal:commander&unique=cards
```

Paginazione: seguire `next_page` finché `has_more == true`. Per ogni carta restituita inserire
`(oracle_id, tag)` in `card_otag`. Se la ricerca risponde 404 (tag inesistente) loggare warning
e continuare.

Lista iniziale dei tag (**[VERIFY]** i nomi esatti su tagger.scryfall.com; correggere la lista in
config, non il codice):

```
removal, creature-removal, artifact-removal, enchantment-removal, board-wipe, sweeper,
counterspell, ramp, mana-rock, mana-dork, land-ramp, ritual, cost-reducer,
card-advantage, draw, cantrip, tutor, recursion, reanimation,
lifegain, drain, life-loss, sacrifice-outlet, death-trigger, token-generator,
protection, hexproof-granter, indestructible-granter, extra-turn, mass-land-denial,
stax, tax, graveyard-hate, fast-mana, wincon, burn
```

## 3. EDHREC — dati per commander (sync/edhrec.py)

Slug del commander: nome in minuscolo, rimuovere tutto ciò che non è `[a-z0-9 -]`, spazi → `-`,
trattini multipli → singolo. Es. `"Liesa, Shroud of Dusk"` → `liesa-shroud-of-dusk`.
Partner: `"A // B"` non si applica; per coppie usare `slug(A) + "-" + slug(B)` in ordine
alfabetico **[VERIFY]**.

1. `GET https://json.edhrec.com/pages/commanders/<slug>.json` (formato verificato).
   - `container.json_dict.cardlists[]`: ogni lista ha `header`, `tag` e `cardviews[]`.
   - ogni cardview: `name`, `sanitized`, `num_decks`, `potential_decks`, `synergy`, `lift`,
     `trend_zscore`.
   - `inclusion = num_decks / potential_decks` (se `potential_decks == 0` → 0).
   - `tag_counts`: dict `{tema: numero_mazzi}` (oppure lista di oggetti; gestire entrambi).
   - `panels.taglinks[]`: link ai temi con `slug` del tema **[VERIFY]**.
   Inserire in `edhrec_commander` (riga di testata) e `edhrec_card` (una riga per carta e lista).
2. Temi: per i primi `config.edhrec.max_themes` (default 8) temi per `tag_counts` decrescente:
   `GET https://json.edhrec.com/pages/commanders/<slug>/<theme-slug>.json` **[VERIFY]**,
   stesso formato; inserire in `edhrec_theme_card(commander_slug, theme, oracle_id, inclusion, synergy)`.
3. Salt per carta: `GET https://json.edhrec.com/pages/top/salt.json` **[VERIFY]**; se non
   disponibile, lasciare `salt = NULL` (il salt non entra nel power level).
4. Mappatura nome → oracle_id con l'indice `name_norm`; carte non risolte in `sync_unresolved`.

## 4. Commander Spellbook — combo e bracket (sync/spellbook.py)

Due modalità:

a) **Bulk offline (preferita)**: dump JSON delle varianti di combo
   (`https://json.commanderspellbook.com/variants.json` **[VERIFY]**). Per ogni variante salvare:
   `variant_id`, lista carte (`uses[].card.name`), `produces[].feature.name`,
   `identity`, `bracket_tag` (E/C/O/P/S/R se presente), `popularity`.
   Tabelle `combo`, `combo_card`. Il riconoscimento delle combo nel mazzo diventa una query
   locale: combo i cui pezzi sono TUTTI nel mazzo (o mancano di 1 → "near combo").
b) **Fallback online** (solo durante `sync --combos-deck <deck>`):
   `POST https://backend.commanderspellbook.com/find-my-combos` con body
   `{"commanders":[{"card":"<name>"}], "main":[{"card":"<name>","quantity":1}, ...]}` **[VERIFY]**;
   e `POST https://backend.commanderspellbook.com/estimate-bracket` stesso body.
   Il risultato si salva in `deck_combo_cache` legato all'hash della lista.

## 5. CardTrader — prezzi di mercato (sync/cardtrader.py)

Token personale in variabile d'ambiente `CARDTRADER_TOKEN` (mai in config/git).
Base URL `https://api.cardtrader.com/api/v2`, header `Authorization: Bearer <token>`.

1. `GET /expansions` → espansioni di Magic (`game_id == 1`).
2. Per le espansioni che contengono carte dei mazzi salvati (non tutte!):
   `GET /blueprints/export?expansion_id=<id>` → blueprint (`id`, `name`, `scryfall_id` se presente
   **[VERIFY]**, altrimenti join per nome+set).
3. **Superato da doc 12 (rev. 2026-12-12)**: si scaricano le inserzioni grezze in `ct_listing` e il prezzo si
   calcola per profilo d'acquisto. Testo originale per storico:
   Prezzi: `GET /marketplace/products?blueprint_id=<id>` (rate 1/s). Dalla lista prendere
   il prezzo minimo con filtri config `[prices.cardtrader]`: `condition_min = "Slightly Played"`,
   `languages = ["en","it"]`, `exclude_foil = true`. Salvare `price_eur` (centesimi interi) in
   `price_quote(source="cardtrader", oracle_id, scryfall_id, price_cents, fetched_at)`.
4. Limitare le chiamate: solo carte presenti in mazzi salvati + candidati dell'ottimizzatore
   (doc 06 §2) con `edhrec inclusion ≥ 0.05`. Massimo `config.prices.cardtrader_max_calls` (default 1500) per sync.

## 6. Cardmarket — price guide (sync/cardmarket.py)

File pubblico giornaliero **[VERIFY URL]**:
`https://downloads.s3.cardmarket.com/productCatalog/priceGuide/price_guide_1.json`
(1 = Magic). Campi attesi per prodotto: `idProduct`, `avg`, `low`, `trend`, `avg1`, `avg7`, `avg30`.
Join con `printing.cardmarket_id = idProduct`. Salvare in `price_quote(source="cardmarket")`
usando il campo `config.prices.cardmarket_field` (default `"trend"`).
Se l'URL non risponde: fallback su `printing.price_eur` di Scryfall (sorgente `"scryfall"`).

## 7. Consolidamento prezzo (sync/prices.py)

Per ogni `oracle_id`, prezzo di riferimento = minimo tra le stampe di
`price(source)` seguendo la priorità `config.prices.source_priority = ["cardtrader","cardmarket","scryfall"]`:
si usa la prima sorgente che ha almeno un prezzo per quell'oracle_id. Risultato in
`card_price(oracle_id, price_cents, source, scryfall_id, updated_at)`.
Terre base: prezzo fisso `config.prices.basic_land_cents = 10`.
Carte senza prezzo: `price_cents = NULL`, l'ottimizzatore le tratta come
`config.prices.missing_price_cents = 99999` (di fatto escluse).

## 8. Ordine di `sync --all`

`scryfall bulk → classificazione regex (doc 03) → scryfall tags → edhrec (commander dei mazzi
salvati) → spellbook bulk → cardmarket → cardtrader (carte rilevanti) → consolidamento prezzi`.
Stampare un riepilogo: righe inserite per tabella, carte non risolte, durata.
