-- Forced deck theme (`mtgtool deck theme NAME --set THEME`, docs/03 §7.6). NULL = automatic.
ALTER TABLE deck ADD COLUMN theme_override TEXT;
