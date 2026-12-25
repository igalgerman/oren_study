-- #5728 the key store: console-site keys an agent stored through POST /api/console/key-store. sealed = AES-GCM with the site secret CONSOLE_STORE_SEAL, never a readable value
CREATE TABLE IF NOT EXISTS site_keys(name TEXT PRIMARY KEY, sealed TEXT NOT NULL, at INTEGER NOT NULL);
