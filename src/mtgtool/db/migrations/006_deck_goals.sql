-- Goals of a deck (not of a version): playstyle tags and metric bands chosen by the user (docs/04 §16).
CREATE TABLE deck_goal (
  deck_id    INTEGER PRIMARY KEY REFERENCES deck(deck_id),
  playstyles TEXT NOT NULL DEFAULT '[]',   -- JSON list of tag keys
  goals      TEXT NOT NULL DEFAULT '[]',   -- JSON list of {"metric", "min", "max"}
  updated_at TEXT NOT NULL
);
