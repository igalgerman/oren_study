-- #2761 the shared journal API: entries ADDED through /api/console/journal. Append only: the two triggers refuse UPDATE and DELETE (one statement per line: D1 splits on newlines).
CREATE TABLE IF NOT EXISTS journal_adds(id INTEGER PRIMARY KEY AUTOINCREMENT,at INTEGER NOT NULL,source TEXT NOT NULL,kind TEXT NOT NULL,text TEXT NOT NULL,task INTEGER,corrects INTEGER);
CREATE INDEX IF NOT EXISTS journal_adds_at ON journal_adds(at);
CREATE TRIGGER IF NOT EXISTS journal_adds_no_update BEFORE UPDATE ON journal_adds BEGIN SELECT RAISE(ABORT,'journal_adds is append only'); END;
CREATE TRIGGER IF NOT EXISTS journal_adds_no_delete BEFORE DELETE ON journal_adds BEGIN SELECT RAISE(ABORT,'journal_adds is append only'); END;
