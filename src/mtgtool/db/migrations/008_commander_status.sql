-- Commander legality of a card: legal | banned | not_legal (S08, docs/02). `legal_commander` stays and
-- means commander_status = 'legal'.
ALTER TABLE card ADD COLUMN commander_status TEXT NOT NULL DEFAULT 'legal';
UPDATE card SET commander_status = 'not_legal' WHERE legal_commander = 0;
