-- Raw CardTrader listings and per-profile prices (docs/12 §3).
-- printing.set_type: needed by the profile filter `exclude_set_types` (filled by `sync --cards`).
ALTER TABLE printing ADD COLUMN set_type TEXT;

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
CREATE INDEX ix_ct_listing_blueprint ON ct_listing(blueprint_id);

CREATE TABLE card_price_profile (
  profile     TEXT NOT NULL,
  oracle_id   TEXT NOT NULL REFERENCES card(oracle_id),
  price_cents INTEGER,               -- NULL = no price
  source      TEXT NOT NULL,         -- 'cardtrader' | 'cardmarket' | 'basic' | 'none'
  n_listings  INTEGER NOT NULL,      -- valid listings used
  best_product_id INTEGER,           -- cheapest valid listing (for the GUI)
  computed_at TEXT NOT NULL,
  PRIMARY KEY (profile, oracle_id)
);

-- Active profile for the compatibility view (the user's choice lives in settings.toml; the
-- application keeps this row in step with it).
CREATE TABLE price_state (
  id     INTEGER PRIMARY KEY CHECK (id = 1),
  active TEXT NOT NULL
);
INSERT INTO price_state(id, active) VALUES (1, 'Gioco');

-- `card_price` stays readable as a view over the active profile (docs/12 §4).
DROP TABLE card_price;
CREATE VIEW card_price AS
  SELECT p.oracle_id AS oracle_id, p.price_cents AS price_cents, p.source AS source,
         NULL AS scryfall_id, p.computed_at AS updated_at
  FROM card_price_profile p JOIN price_state s ON s.active = p.profile;
