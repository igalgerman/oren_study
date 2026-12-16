-- #4443 "later" kept on the server, once for every device (a question, merge card or to-do step moved to later; until = ms, a due time returns it by itself)
CREATE TABLE IF NOT EXISTS con_later(repo TEXT NOT NULL, key TEXT NOT NULL, until INTEGER NOT NULL, PRIMARY KEY(repo,key));
