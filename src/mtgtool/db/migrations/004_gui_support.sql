-- Card images (URLs from the Scryfall bulk) and full-text card search (docs/11 §6).
ALTER TABLE printing ADD COLUMN image_small TEXT;
ALTER TABLE printing ADD COLUMN image_normal TEXT;

-- Standalone FTS5 table, rebuilt at the end of every `sync --cards` (prefix search, accent-blind).
CREATE VIRTUAL TABLE card_fts USING fts5(
  name, type_line, oracle_text, oracle_id UNINDEXED,
  tokenize = 'unicode61 remove_diacritics 2', prefix = '2 3 4'
);
INSERT INTO card_fts(name, type_line, oracle_text, oracle_id)
  SELECT name, type_line, oracle_text, oracle_id FROM card;
