-- #3733 hits on the OLD console routes of the game site (they redirect / answer 410): one row per route kind and hour, the kind only (never a path, a query or a key).
CREATE TABLE IF NOT EXISTS old_console_hits(at INTEGER NOT NULL, kind TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS old_console_hits_at ON old_console_hits(at);
