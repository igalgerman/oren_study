CREATE TABLE IF NOT EXISTS todos(key TEXT PRIMARY KEY, project TEXT NOT NULL, repo TEXT NOT NULL, issue INTEGER, kind TEXT NOT NULL, title_he TEXT NOT NULL, steps_he TEXT, "check" TEXT, status TEXT NOT NULL DEFAULT 'open', created_at INTEGER, done_at INTEGER, done_by TEXT, tap_at INTEGER, missing TEXT);
UPDATE questions SET project='infra' WHERE project IS NULL;
UPDATE notices SET project='infra' WHERE project IS NULL;
