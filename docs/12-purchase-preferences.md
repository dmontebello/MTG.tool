# 12 — Preferenze d'acquisto e prezzi CardTrader

Rev. 2026-12-12. Sostituisce il punto 3 di doc 01 §5. Obiettivo: il prezzo di una carta è quello
che l'utente pagherebbe davvero, con le **sue** regole (lingue, condizioni, foil, ecc.), salvate in
profili riutilizzabili. Il cambio di profilo ricalcola i prezzi **offline** (nessuna chiamata di rete).

## 1. Profili d'acquisto

File utente `settings.toml` (doc 11 §3), sezione `[[purchase_profile]]`, più profili, uno attivo:

```toml
active_purchase_profile = "Gioco"

[[purchase_profile]]
name = "Gioco"
source = "cardtrader"             # "cardtrader" | "cardmarket": da dove viene il prezzo (S06)
languages = ["it", "en"]          # codici CardTrader (§2). Vuoto = qualsiasi lingua
min_condition = "Slightly Played" # condizione minima accettata (§2, ordine)
foil = "exclude"                  # "exclude" | "allow" | "only"
allow_signed = false
allow_altered = false
allow_graded = false
cardtrader_zero_only = false      # solo venditori con spedizione CardTrader Zero (user.can_sell_via_hub)
seller_countries = []             # ISO-3166 alpha-2 (es. ["IT","DE"]). Vuoto = qualsiasi
exclude_set_types = ["memorabilia", "funny", "token"]   # tipi di set Scryfall da non considerare
price_strategy = "avg_cheapest"   # "min" | "avg_cheapest"
avg_n = 3                         # per avg_cheapest: media delle N inserzioni più economiche valide
min_quantity = 1                  # l'inserzione deve avere almeno questa disponibilità
fallback = "cardmarket"           # "cardmarket" | "none": se nessuna inserzione CardTrader è valida
```

Il profilo predefinito creato al primo avvio è esattamente quello sopra (nome "Gioco").
La GUI (doc 11 §5.12) li modifica; la CLI con `mtgtool prices profile list|show|set|use|create|delete`
(`--source cardtrader|cardmarket`). Un `settings.toml` scritto prima di S06 non ha `source`: si legge come
`"cardtrader"`, senza migrazione manuale.

**Fonte del prezzo (`source`).** `cardtrader`: come descritto in §4 (filtri, strategia, `fallback`).
`cardmarket`: il prezzo è quello Cardmarket (stima di §4, stampe ammesse dal profilo, stesso
`exclude_set_types`) e le inserzioni CardTrader non si guardano; `fallback` non ha effetto. Le terre base
restano `basic`. Cambiare fonte ricalcola i prezzi del profilo offline, come ogni modifica del profilo.

**Modulo della GUI (S06).** Nessun campo di testo libero tranne il nome: lingue, paesi e tipi di set sono
elenchi a spunte (nomi italiani in `gui/choices.py`; l'elenco dei paesi è l'unione dei paesi delle
inserzioni e dei 27 dell'UE, quello dei tipi di set è quello dei `set_type` del database), la condizione è
un menu, foil e fonte sono pulsanti radio, «Strategia» è «Prezzo da usare» (il più basso / media delle N
offerte più economiche), «Fallback» è «Se CardTrader non ha offerte valide, usa il prezzo Cardmarket».

## 2. Valori ammessi (dalla documentazione API CardTrader, verificati 2026-12-12)

- **Condizioni** in ordine dalla migliore alla peggiore:
  `Mint`, `Near Mint`, `Slightly Played`, `Moderately Played`, `Played`, `Heavily Played`, `Poor`.
  Accettata se `rank(condition) ≤ rank(min_condition)`.
- **Lingue** (`properties_hash.mtg_language`): `en, fr, de, it, jp, kr, pt, ru, es, zh-CN, zh-TW, nl, cz, hu, pl`.
- Altri campi del prodotto usati: `properties_hash.mtg_foil`, `signed`, `altered`, `graded`,
  `quantity`, `price.cents`, `price.currency`, `user.can_sell_via_hub`, `user.country_code`,
  `expansion.code`, `blueprint_id`.
- Valuta: se `price.currency != "EUR"` scartare l'inserzione e loggare un warning (l'account dovrebbe essere in EUR).

## 3. Scaricamento delle inserzioni (sync/cardtrader.py)

Si salvano le **inserzioni grezze**, non un prezzo già filtrato: così i profili si applicano offline.

Nuova tabella (migrazione `003_cardtrader_listings.sql`):

```sql
CREATE TABLE ct_listing (
  product_id    INTEGER PRIMARY KEY,
  blueprint_id  INTEGER NOT NULL,
  scryfall_id   TEXT REFERENCES printing(scryfall_id),
  oracle_id     TEXT NOT NULL REFERENCES card(oracle_id),
  price_cents   INTEGER NOT NULL,
  currency      TEXT NOT NULL,
  condition     TEXT NOT NULL,
  language      TEXT NOT NULL,
  foil          INTEGER NOT NULL,
  signed        INTEGER NOT NULL,
  altered       INTEGER NOT NULL,
  graded        INTEGER NOT NULL,
  ct_zero       INTEGER NOT NULL,
  seller_country TEXT,
  quantity      INTEGER NOT NULL,
  set_code      TEXT,
  fetched_at    TEXT NOT NULL
);
CREATE INDEX ix_ct_listing_oracle ON ct_listing(oracle_id);

CREATE TABLE card_price_profile (
  profile     TEXT NOT NULL,
  oracle_id   TEXT NOT NULL REFERENCES card(oracle_id),
  price_cents INTEGER,               -- NULL = nessun prezzo
  source      TEXT NOT NULL,         -- 'cardtrader' | 'cardmarket' | 'basic' | 'none'
  n_listings  INTEGER NOT NULL,      -- inserzioni valide usate
  best_product_id INTEGER,           -- l'inserzione più economica valida (per la GUI)
  computed_at TEXT NOT NULL,
  PRIMARY KEY (profile, oracle_id)
);
```

Strategia di chiamata (rispettare 10 richieste/s sull'endpoint marketplace):
1. Carte "di interesse" = mazzi salvati (tutte le versioni non archiviate) + pool candidati
   dell'ottimizzatore (doc 06 §2) con inclusion ≥ ⟨ct.min_inclusion=0.05⟩.
2. Per ogni carta, tutti i blueprint (stampe) noti; raggruppati per espansione.
3. Se un'espansione ha ≥ ⟨ct.expansion_threshold=5⟩ blueprint di interesse → una chiamata
   `GET /marketplace/products?expansion_id=…`; altrimenti una chiamata per blueprint
   (`?blueprint_id=…`). Timeout 60 s per le chiamate per espansione; su 503 rispettare `Retry-After`.
4. Per ogni blueprint chiamato: DELETE delle sue righe in `ct_listing`, poi INSERT di tutte le inserzioni
   ricevute (nessun filtro qui, a parte la valuta).
5. Cache: le inserzioni hanno TTL ⟨sync.ttl_hours.cardtrader=24⟩; CardTrader stesso aggiorna i dati
   al massimo ogni 24 h.
6. Dopo il download: ricalcolo dei prezzi per **tutti** i profili (§4).

## 4. Calcolo del prezzo per profilo (sync/prices.py → `compute_profile_prices(profile)`)

Per ogni `oracle_id` di interesse:
```
(con source = 'cardmarket' si salta direttamente al prezzo Cardmarket, senza guardare le inserzioni)
valid = inserzioni ct_listing della carta che rispettano TUTTI i filtri del profilo:
        language ∈ languages (se non vuoto); rank(condition) ≤ rank(min_condition);
        foil: exclude → foil=0, only → foil=1, allow → qualsiasi;
        signed/altered/graded consentiti solo se allow_*; ct_zero=1 se cardtrader_zero_only;
        seller_country ∈ seller_countries (se non vuoto); quantity ≥ min_quantity;
        set_type della stampa ∉ exclude_set_types
if valid non vuoto:
    ordina per price_cents crescente
    price = valid[0].price            se price_strategy = "min"
          = media intera dei primi min(avg_n, len(valid)) prezzi   se "avg_cheapest"
    source = 'cardtrader'
elif source = 'cardmarket' or fallback = 'cardmarket' and esiste un prezzo Cardmarket (doc 01 §6) per una stampa ammessa:
    price = minimo tra le stampe ammesse del campo config `prices.cardmarket_field`; source='cardmarket'
elif terra base: price = prices.basic_land_cents; source='basic'
else: price = NULL; source='none'
```
Scrivere in `card_price_profile`. Tutte le metriche, l'ottimizzatore e la GUI leggono il prezzo dal
profilo **attivo** (funzione unica `repo_prices.get_price(oracle_id, profile=None)`); `card_price`
resta come vista di compatibilità uguale al profilo attivo.

## 5. Presentazione

- Accanto a ogni prezzo mostrare la sorgente: `CT` (CardTrader, con n inserzioni), `CM~` (stima
  Cardmarket: non rispetta lingua/condizione), `—` (nessun prezzo).
- Totale mazzo: somma + "di cui stimati Cardmarket: X €" + elenco carte senza prezzo.
- GUI: dettaglio carta con le 5 inserzioni valide più economiche (condizione, lingua, paese, CT Zero, prezzo).
- Il report e l'ottimizzatore indicano il profilo usato: "Prezzi: profilo Gioco (Italiano, Inglese · ≥ SP · no foil · CardTrader)".

## 6. Test (fase F)

- Filtri: un caso per ogni campo del profilo (inserzione esclusa/inclusa).
- `avg_cheapest` con meno di `avg_n` inserzioni valide usa quelle disponibili.
- Cambio profilo senza rete: i prezzi cambiano e nessuna chiamata HTTP parte (respx senza route).
- Fallback Cardmarket marcato `CM~`.
