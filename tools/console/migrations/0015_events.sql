-- #3736 the console diary: EVERY journal event the PC pushes, append only (one statement per line: D1 splits on newlines).
-- ts = event time (epoch seconds); kind = the chip of the page (prob, merge, work, q, restart, or empty); text = the plain Hebrew sentence (what the search reads); detail = the short detail line (never for question events).
-- The chip (kind) and project filters read through their own (column, ts) index, so a filter reads only the rows it returns (d1_budget.json `events`: 5 index rows written per event).
-- Never UPDATEd; a row can be DELETED only when it is older than 14 days (the daily purge the PC asks for).
CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,ts INTEGER NOT NULL,source TEXT NOT NULL,project TEXT,kind TEXT NOT NULL,event TEXT NOT NULL,severity TEXT NOT NULL,worker TEXT,issue INTEGER,cid TEXT,text TEXT NOT NULL,detail TEXT,icon TEXT);
CREATE INDEX IF NOT EXISTS events_ts ON events(ts);
CREATE INDEX IF NOT EXISTS events_issue ON events(issue,ts);
CREATE INDEX IF NOT EXISTS events_kind_ts ON events(kind,ts);
CREATE INDEX IF NOT EXISTS events_project_ts ON events(project,ts);
CREATE INDEX IF NOT EXISTS events_sev_ts ON events(severity,ts);
CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT,'events is append only'); END;
CREATE TRIGGER IF NOT EXISTS events_keep_14d BEFORE DELETE ON events WHEN OLD.ts > CAST(strftime('%s','now') AS INTEGER) - 14*86400 BEGIN SELECT RAISE(ABORT,'events: only rows older than 14 days can go'); END;
