-- #6257 Which devices use the family save: one row per device (dev = its random id, 'server' = the server copy, 'ua:<hash>' = a page from before this
-- table), ok = 1 once a connected device has uploaded. The family devices switch is refused while a device used lately has ok = 0 (owner script 2785).
-- The worker also creates the table. meta fam_use_at = since when the site has been noting devices.
CREATE TABLE IF NOT EXISTS famuse(dev TEXT PRIMARY KEY, kind TEXT, ua TEXT, ok INTEGER, seen INTEGER);
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
INSERT OR IGNORE INTO meta(k,v) VALUES('fam_use_at', CAST(strftime('%s','now') AS INTEGER)*1000);
