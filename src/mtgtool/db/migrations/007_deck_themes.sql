-- Themes chosen by the user for a deck, in order (the first one is the primary): none = automatic.
-- Replaces `deck.theme_override` (one forced theme), which stays in the table but is no longer used.
CREATE TABLE deck_theme (
  deck_id  INTEGER NOT NULL REFERENCES deck(deck_id),
  theme    TEXT NOT NULL,
  position INTEGER NOT NULL,
  PRIMARY KEY (deck_id, theme)
);
INSERT INTO deck_theme(deck_id, theme, position)
  SELECT deck_id, theme_override, 0 FROM deck WHERE theme_override IS NOT NULL AND theme_override != '';
