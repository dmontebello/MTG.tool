# 02 — Database SQLite

File: `data/mtgtool.sqlite`. Aprire con `PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;`.
Versione schema in `PRAGMA user_version`; migrazioni in `src/mtgtool/db/migrations/NNN_*.sql`
applicate in ordine da `connection.migrate()`.

Prezzi sempre in **centesimi interi** (`INTEGER`). Date ISO 8601 UTC (`TEXT`).
Array come JSON (`TEXT`, validato con `json_valid`).

```sql
-- ===== Carte =====
CREATE TABLE card (
  oracle_id        TEXT PRIMARY KEY,
  name             TEXT NOT NULL,
  name_norm        TEXT NOT NULL,          -- normalizzato (doc 00 §5)
  front_name_norm  TEXT,                   -- faccia frontale per bifronte
  mana_cost        TEXT NOT NULL DEFAULT '',
  cmc              REAL NOT NULL DEFAULT 0,
  type_line        TEXT NOT NULL,
  oracle_text      TEXT NOT NULL DEFAULT '',
  colors           TEXT NOT NULL DEFAULT '[]',
  color_identity   TEXT NOT NULL DEFAULT '[]',
  produced_mana    TEXT NOT NULL DEFAULT '[]',
  keywords         TEXT NOT NULL DEFAULT '[]',
  power            TEXT,
  toughness        TEXT,
  layout           TEXT NOT NULL,
  is_land          INTEGER NOT NULL,
  is_basic         INTEGER NOT NULL,
  is_game_changer  INTEGER NOT NULL DEFAULT 0,
  legal_commander  INTEGER NOT NULL,       -- = (commander_status = 'legal')
  edhrec_rank      INTEGER,
  salt             REAL,
  updated_at       TEXT NOT NULL
);
CREATE INDEX ix_card_name_norm ON card(name_norm);
CREATE INDEX ix_card_front_name_norm ON card(front_name_norm);

CREATE TABLE printing (
  scryfall_id      TEXT PRIMARY KEY,
  oracle_id        TEXT NOT NULL REFERENCES card(oracle_id),
  set_code         TEXT NOT NULL,
  collector_number TEXT NOT NULL,
  lang             TEXT NOT NULL,
  printed_name     TEXT,
  cardmarket_id    INTEGER,
  tcgplayer_id     INTEGER,
  price_eur_cents  INTEGER,
  price_eur_foil_cents INTEGER,
  price_usd_cents  INTEGER
);
CREATE INDEX ix_printing_oracle ON printing(oracle_id);
CREATE INDEX ix_printing_cm ON printing(cardmarket_id);

-- ===== Tag e classificazione =====
CREATE TABLE card_otag (               -- da Scryfall Tagger
  oracle_id TEXT NOT NULL REFERENCES card(oracle_id),
  tag       TEXT NOT NULL,
  PRIMARY KEY (oracle_id, tag)
);
CREATE TABLE card_role (               -- output di classify/roles.py (doc 03)
  oracle_id TEXT NOT NULL REFERENCES card(oracle_id),
  role      TEXT NOT NULL,             -- enum doc 03 §2
  intensity REAL NOT NULL CHECK (intensity BETWEEN 0 AND 1),
  source    TEXT NOT NULL CHECK (source IN ('override','otag','regex')),
  PRIMARY KEY (oracle_id, role)
);
CREATE TABLE card_mechanic (           -- produce/consume (doc 03 §4)
  oracle_id TEXT NOT NULL REFERENCES card(oracle_id),
  mechanic  TEXT NOT NULL,
  direction TEXT NOT NULL CHECK (direction IN ('produce','consume')),
  weight    REAL NOT NULL DEFAULT 1.0,
  PRIMARY KEY (oracle_id, mechanic, direction)
);
CREATE TABLE card_feature (            -- valori numerici estratti (doc 03 §5)
  oracle_id TEXT NOT NULL REFERENCES card(oracle_id),
  feature   TEXT NOT NULL,             -- es. 'drain_amount','mana_produced','tutor_target'
  value     REAL NOT NULL,
  PRIMARY KEY (oracle_id, feature)
);

-- ===== EDHREC =====
CREATE TABLE edhrec_commander (
  commander_slug TEXT PRIMARY KEY,
  commander_oracle_id TEXT REFERENCES card(oracle_id),
  potential_decks INTEGER,
  tag_counts     TEXT NOT NULL DEFAULT '{}',   -- JSON {tema: n}
  fetched_at     TEXT NOT NULL
);
CREATE TABLE edhrec_card (
  commander_slug TEXT NOT NULL REFERENCES edhrec_commander(commander_slug),
  oracle_id      TEXT NOT NULL REFERENCES card(oracle_id),
  list_tag       TEXT NOT NULL,              -- es. 'topcards','highsynergycards','creatures'
  num_decks      INTEGER NOT NULL,
  potential_decks INTEGER NOT NULL,
  inclusion      REAL NOT NULL,
  synergy        REAL NOT NULL,
  lift           REAL,
  trend_zscore   REAL,
  PRIMARY KEY (commander_slug, oracle_id, list_tag)
);
CREATE TABLE edhrec_theme_card (
  commander_slug TEXT NOT NULL,
  theme          TEXT NOT NULL,
  oracle_id      TEXT NOT NULL REFERENCES card(oracle_id),
  inclusion      REAL NOT NULL,
  synergy        REAL NOT NULL,
  PRIMARY KEY (commander_slug, theme, oracle_id)
);

-- ===== Combo (Commander Spellbook) =====
CREATE TABLE combo (
  variant_id   TEXT PRIMARY KEY,
  identity     TEXT NOT NULL,          -- es. 'WB'
  produces     TEXT NOT NULL,          -- JSON array di feature (es. "Infinite lifegain")
  bracket_tag  TEXT,                   -- E C O P S R
  popularity   INTEGER,
  n_cards      INTEGER NOT NULL
);
CREATE TABLE combo_card (
  variant_id TEXT NOT NULL REFERENCES combo(variant_id),
  oracle_id  TEXT NOT NULL REFERENCES card(oracle_id),
  PRIMARY KEY (variant_id, oracle_id)
);
CREATE INDEX ix_combo_card_oracle ON combo_card(oracle_id);

-- ===== Prezzi =====
CREATE TABLE price_quote (
  source      TEXT NOT NULL CHECK (source IN ('cardtrader','cardmarket','scryfall')),
  scryfall_id TEXT NOT NULL REFERENCES printing(scryfall_id),
  oracle_id   TEXT NOT NULL REFERENCES card(oracle_id),
  price_cents INTEGER NOT NULL,
  fetched_at  TEXT NOT NULL,
  PRIMARY KEY (source, scryfall_id)
);
CREATE TABLE card_price (
  oracle_id   TEXT PRIMARY KEY REFERENCES card(oracle_id),
  price_cents INTEGER,
  source      TEXT,
  scryfall_id TEXT,
  updated_at  TEXT NOT NULL
);
CREATE TABLE price_history (            -- snapshot giornaliero per i grafici
  oracle_id TEXT NOT NULL, day TEXT NOT NULL, price_cents INTEGER NOT NULL,
  PRIMARY KEY (oracle_id, day)
);

-- ===== Mazzi e versioni =====
CREATE TABLE deck (
  deck_id     INTEGER PRIMARY KEY AUTOINCREMENT,
  name        TEXT NOT NULL UNIQUE,
  commander_slug TEXT,                  -- primo commander (o coppia) per EDHREC
  created_at  TEXT NOT NULL,
  archived    INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE deck_version (
  deck_id        INTEGER NOT NULL REFERENCES deck(deck_id),
  version        INTEGER NOT NULL,       -- 1,2,3...
  parent_version INTEGER,
  note           TEXT NOT NULL DEFAULT '',
  budget_cents   INTEGER,
  list_hash      TEXT NOT NULL,          -- sha256 della lista canonica (doc 07 §3)
  created_at     TEXT NOT NULL,
  data_snapshot  TEXT NOT NULL,          -- JSON: date di sync usate (riproducibilità)
  PRIMARY KEY (deck_id, version)
);
CREATE TABLE deck_version_card (
  deck_id   INTEGER NOT NULL,
  version   INTEGER NOT NULL,
  oracle_id TEXT NOT NULL REFERENCES card(oracle_id),
  qty       INTEGER NOT NULL CHECK (qty >= 1),
  board     TEXT NOT NULL CHECK (board IN ('commander','main','maybe')),
  locked    INTEGER NOT NULL DEFAULT 0,
  slot      INTEGER NOT NULL,            -- indice stabile per la simulazione (doc 05 §6)
  PRIMARY KEY (deck_id, version, oracle_id, board),
  FOREIGN KEY (deck_id, version) REFERENCES deck_version(deck_id, version)
);
CREATE TABLE deck_version_stats (
  deck_id  INTEGER NOT NULL,
  version  INTEGER NOT NULL,
  stats    TEXT NOT NULL,                -- JSON di Stats + SimStats (doc 04 §11)
  algo_version TEXT NOT NULL,            -- es. "metrics-1.0"
  computed_at TEXT NOT NULL,
  PRIMARY KEY (deck_id, version, algo_version)
);

-- ===== Proposte dell'ottimizzatore (doc 06 §6) =====
CREATE TABLE proposal (
  proposal_id  INTEGER PRIMARY KEY AUTOINCREMENT,
  deck_id      INTEGER NOT NULL REFERENCES deck(deck_id),
  base_version INTEGER NOT NULL,
  budget_cents INTEGER NOT NULL,
  cards        TEXT NOT NULL,            -- JSON [{oracle_id, qty, board, locked, slot}]
  report       TEXT NOT NULL,            -- JSON (diff, delta metriche, vincoli rilassati)
  created_at   TEXT NOT NULL,
  status       TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','accepted','discarded'))
);

-- ===== Obiettivi del mazzo (S04, doc 04 §16): del mazzo, non della versione =====
CREATE TABLE deck_goal (
  deck_id    INTEGER PRIMARY KEY REFERENCES deck(deck_id),
  playstyles TEXT NOT NULL DEFAULT '[]',   -- JSON: chiavi dei tag (config/playstyles.toml)
  goals      TEXT NOT NULL DEFAULT '[]',   -- JSON: [{"metric", "min", "max"}]
  updated_at TEXT NOT NULL
);  -- migrazione 006

-- Migrazione 008 (S08): `ALTER TABLE card ADD COLUMN commander_status TEXT NOT NULL DEFAULT 'legal'`
-- (valori `legal`, `banned`, `not_legal`; `restricted` di Scryfall vale `not_legal`), poi
-- `UPDATE card SET commander_status = 'not_legal' WHERE legal_commander = 0`. Le carte già nel database
-- non risultano «bandite» finché non si aggiornano le carte: il controllo all'avvio lo segnala.
-- (La colonna è solo nella migrazione, come le altre aggiunte dopo lo schema 1.)

-- ===== Temi scelti dall'utente (S07, doc 03 §7.7): del mazzo, non della versione =====
CREATE TABLE deck_theme (
  deck_id  INTEGER NOT NULL REFERENCES deck(deck_id),
  theme    TEXT NOT NULL,                  -- nome del tema EDHREC (chiave di tag_counts)
  position INTEGER NOT NULL,               -- 0 = tema principale
  PRIMARY KEY (deck_id, theme)
);  -- migrazione 007; nessuna riga = tema automatico
-- La colonna `deck.theme_override` (migrazione 002, un solo tema forzato) è ritirata: la 007 ne
-- copia il valore in `deck_theme` (position 0) e poi nessuno la legge o la scrive più.
-- `edhrec_commander.tag_counts` ora è JSON {tema: {"count": n, "slug": "…"}} (il vecchio {tema: n}
-- si legge ancora): lo slug serve a scaricare la pagina di un solo tema (`sync --edhrec … --theme`).

-- ===== Utility =====
CREATE TABLE sync_run (
  run_id INTEGER PRIMARY KEY AUTOINCREMENT,
  source TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT,
  rows INTEGER, status TEXT, message TEXT
);
CREATE TABLE sync_unresolved (
  source TEXT NOT NULL, raw_name TEXT NOT NULL, context TEXT,
  PRIMARY KEY (source, raw_name)
);
CREATE TABLE deck_combo_cache (
  list_hash TEXT PRIMARY KEY, response TEXT NOT NULL, fetched_at TEXT NOT NULL
);
```

Regole:
- Le versioni sono **immutabili**: mai UPDATE su `deck_version_card`; ogni modifica crea una
  nuova versione.
- `deck_version_stats` è una cache: si ricalcola se cambia `algo_version`.

## Estensioni successive (rev. 2026-12-12)

- `003_cardtrader_listings.sql`: tabelle `ct_listing` e `card_price_profile` (doc 12 §3).
- `004_gui_support.sql`: colonne `printing.image_small`, `printing.image_normal`; tabella virtuale
  `card_fts` FTS5 su `name`, `type_line`, `oracle_text` (doc 11 §6).
