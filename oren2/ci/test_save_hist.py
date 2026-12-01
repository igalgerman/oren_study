# Earlier versions of saves (cf/migrations/0009_save_hist.sql), on a real SQLite database with the same migrations the deploy applies:
# a changed save keeps its previous text, at most one copy per save per hour, a removed save is kept too, copies older than 14 days go,
# and applying the migrations again changes nothing. Run: python3 oren2/ci/test_save_hist.py
import pathlib, sqlite3, time
MIG = pathlib.Path(__file__).resolve().parents[1] / "cf" / "migrations"
db = sqlite3.connect(":memory:")
def migrate():
    for m in sorted(MIG.glob("*.sql")):
        db.executescript(m.read_text(encoding="utf-8"))
migrate()
names = {r[0] for r in db.execute("SELECT name FROM sqlite_master")}
assert {"save_hist", "save_hist_id", "save_hist_at", "saves_hist_u", "saves_hist_d"} <= names, names
NOW = int(time.time()) * 1000
A, B = "a" * 32, "b" * 32
def put(i, data):   # the worker's own write (make_worker.py dbPut)
    db.execute("INSERT INTO saves(id,data,updated) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data", (i, data, NOW))
def hist(i=None):
    q = "SELECT data FROM save_hist" + (" WHERE id=?" if i else "") + " ORDER BY hid"
    return [r[0] for r in db.execute(q, (i,) if i else ())]
def older(i, ms):   # move the copies of one save back in time
    db.execute("UPDATE save_hist SET at=at-? WHERE id=?", (ms, i))

put(A, "v1"); assert hist() == [], "a new save has no earlier version"
put(A, "v2"); assert hist(A) == ["v1"], hist(A)
put(A, "v3"); assert hist(A) == ["v1"], "a second change within the hour keeps no extra copy"
older(A, 2 * 3600 * 1000)
put(A, "v3"); assert hist(A) == ["v1"], "writing the same text keeps no copy"
put(A, "v4"); assert hist(A) == ["v1", "v3"], hist(A)
db.execute("UPDATE saves SET data='v5' WHERE id=?", (A,)); assert hist(A) == ["v1", "v3"], "plain UPDATE within the hour: no extra copy"
put(B, "b1"); put(B, "b2"); assert hist(B) == ["b1"], "every save has its own hour"
db.execute("DELETE FROM saves WHERE id=?", (B,)); assert hist(B) == ["b1", "b2"], "a removed save keeps its last text"
db.execute("INSERT INTO save_hist(src,id,data,at) VALUES('saves',?,?,?)", ("d" * 32, "gone", int(time.time()) * 1000 - 15 * 86400 * 1000))
put(B, "b3"); db.execute("DELETE FROM saves WHERE id=?", (B,)); assert "gone" not in hist() and hist(B)[-1] == "b3", "removing a save also clears copies older than 14 days"
# copies older than 14 days go when the next copy is kept; younger ones stay
db.execute("INSERT INTO save_hist(src,id,data,at) VALUES('saves',?,?,?)", ("c" * 32, "old", NOW - 15 * 86400 * 1000))
db.execute("INSERT INTO save_hist(src,id,data,at) VALUES('saves',?,?,?)", ("c" * 32, "young", NOW - 13 * 86400 * 1000))
older(A, 2 * 3600 * 1000); put(A, "v6")
assert "old" not in hist() and "young" in hist() and hist(A)[-1] == "v5", hist()
schema = lambda: sorted(db.execute("SELECT type, name, sql FROM sqlite_master").fetchall())
n, s0 = len(hist()), schema(); migrate(); put(A, "v7")
assert schema() == s0 and len(hist()) == n, "applying the migrations again changes nothing"
assert db.execute("SELECT data FROM saves WHERE id=?", (A,)).fetchone()[0] == "v7", "the save itself is written as before"
print("PASS save history")
