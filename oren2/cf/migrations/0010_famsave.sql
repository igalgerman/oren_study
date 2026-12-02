-- Family devices (#1614): the family save in its own table, the connected devices and the connection tries (the worker also creates
-- the tables). Earlier versions of the family save are kept in save_hist (src famsave) the same way as for saves (0009).
CREATE TABLE IF NOT EXISTS famsave(id TEXT PRIMARY KEY, data TEXT, updated INTEGER);
CREATE TABLE IF NOT EXISTS famdev(dev TEXT PRIMARY KEY, label TEXT, paired INTEGER, seen INTEGER);
CREATE TABLE IF NOT EXISTS famtry(k TEXT, at INTEGER);
CREATE INDEX IF NOT EXISTS famtry_at ON famtry(at, k);
CREATE TABLE IF NOT EXISTS save_hist(hid INTEGER PRIMARY KEY AUTOINCREMENT, src TEXT, id TEXT, data TEXT, at INTEGER);
CREATE TRIGGER IF NOT EXISTS famsave_hist_u BEFORE UPDATE ON famsave
WHEN OLD.data IS NOT NEW.data AND NOT EXISTS(SELECT 1 FROM save_hist WHERE src='famsave' AND id=OLD.id AND at > (CAST(strftime('%s','now') AS INTEGER)-3600)*1000)
BEGIN
  INSERT INTO save_hist(src,id,data,at) VALUES('famsave',OLD.id,OLD.data,CAST(strftime('%s','now') AS INTEGER)*1000);
  DELETE FROM save_hist WHERE at < (CAST(strftime('%s','now') AS INTEGER)-1209600)*1000;
END;
CREATE TRIGGER IF NOT EXISTS famsave_hist_d BEFORE DELETE ON famsave
BEGIN
  INSERT INTO save_hist(src,id,data,at) VALUES('famsave',OLD.id,OLD.data,CAST(strftime('%s','now') AS INTEGER)*1000);
  DELETE FROM save_hist WHERE at < (CAST(strftime('%s','now') AS INTEGER)-1209600)*1000;
END;
