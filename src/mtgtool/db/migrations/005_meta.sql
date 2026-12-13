-- Key/value metadata; 'classify_fingerprint' = hash of the rules used by the last classification.
CREATE TABLE meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
