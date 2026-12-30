-- #6167 the console diary: ONE row per push, its events inside (one statement per line: D1 splits on newlines). The old one-per-event table `events` (0015) stays readable until it is 14 days old.
-- id = the time the row was stored (ms), never below the newest event time inside it: it is the only key, so a push costs 1 row written. body = JSON [[id,ts,source,project,kind,event,severity,worker,issue,cid,text,detail,icon],...].
-- day / dayn = the UTC day of insert and the events stored that day up to this row (the #5998 daily cap). bad = 1 when the row holds a warn+ or incident event: only those rows are in the partial index (+1 row written).
-- Never UPDATEd; a row can be DELETED only when it is older than 14 days.
CREATE TABLE IF NOT EXISTS event_packs(id INTEGER PRIMARY KEY,day INTEGER NOT NULL,dayn INTEGER NOT NULL,bad INTEGER NOT NULL,body TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS event_packs_bad ON event_packs(id) WHERE bad=1;
CREATE TRIGGER IF NOT EXISTS event_packs_no_update BEFORE UPDATE ON event_packs BEGIN SELECT RAISE(ABORT,'events is append only'); END;
CREATE TRIGGER IF NOT EXISTS event_packs_keep_14d BEFORE DELETE ON event_packs WHEN OLD.id > (CAST(strftime('%s','now') AS INTEGER) - 14*86400)*1000 BEGIN SELECT RAISE(ABORT,'events: only rows older than 14 days can go'); END;
