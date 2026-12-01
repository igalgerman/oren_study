-- Earlier versions of saves: before a save changes or goes away, its previous text is kept in save_hist
-- (at most one copy per save per hour, copies older than 14 days are removed). Safe to apply on every deploy.
CREATE TABLE IF NOT EXISTS save_hist(hid INTEGER PRIMARY KEY AUTOINCREMENT, src TEXT, id TEXT, data TEXT, at INTEGER);
CREATE INDEX IF NOT EXISTS save_hist_id ON save_hist(id, at);
CREATE INDEX IF NOT EXISTS save_hist_at ON save_hist(at);
CREATE TRIGGER IF NOT EXISTS saves_hist_u BEFORE UPDATE ON saves
WHEN OLD.data IS NOT NEW.data AND NOT EXISTS(SELECT 1 FROM save_hist WHERE src='saves' AND id=OLD.id AND at > (CAST(strftime('%s','now') AS INTEGER)-3600)*1000)
BEGIN
  INSERT INTO save_hist(src,id,data,at) VALUES('saves',OLD.id,OLD.data,CAST(strftime('%s','now') AS INTEGER)*1000);
  DELETE FROM save_hist WHERE at < (CAST(strftime('%s','now') AS INTEGER)-1209600)*1000;
END;
CREATE TRIGGER IF NOT EXISTS saves_hist_d BEFORE DELETE ON saves
BEGIN
  INSERT INTO save_hist(src,id,data,at) VALUES('saves',OLD.id,OLD.data,CAST(strftime('%s','now') AS INTEGER)*1000);
  DELETE FROM save_hist WHERE at < (CAST(strftime('%s','now') AS INTEGER)-1209600)*1000;
END;
