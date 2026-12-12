-- #3732 sign in with Google (owner only): a session is stored only as the hash of its cookie; con_login counts login tries per caller (a hash, never the address) for the rate limit.
CREATE TABLE IF NOT EXISTS con_sessions(hash TEXT PRIMARY KEY, at INTEGER NOT NULL, exp INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS con_login(at INTEGER NOT NULL, ip TEXT);
