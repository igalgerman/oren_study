CREATE TABLE IF NOT EXISTS console_msgs(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, text_he TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft', created_at INTEGER, sent_at INTEGER, issue INTEGER, title TEXT, reply TEXT, replied_at INTEGER, project TEXT, repo TEXT);
CREATE TABLE IF NOT EXISTS console_projects(name TEXT PRIMARY KEY, repo TEXT NOT NULL, at INTEGER);
