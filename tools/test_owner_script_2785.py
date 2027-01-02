"""#2785: owner script for the family devices switch (meta fam_enforce / fam_enforce_at). #6257: refused until every device in use is connected. The database is a real SQLite, no network, no token.
Run: python3 tools/test_owner_script_2785.py"""
import importlib.util, json, os, re, sqlite3, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "owner_scripts" / "2785_fam_switch.py"
s = importlib.util.spec_from_file_location("o2785", SCRIPT); S = importlib.util.module_from_spec(s); s.loader.exec_module(S)

ROOT = HERE.parent
MIGRATIONS = sorted((ROOT / "oren2" / "cf" / "migrations").glob("*.sql"))   # game-tree-ok: empty with no game tree, then the test is skipped
if not MIGRATIONS: print("skip: no game tree"); sys.exit(0)
NOW = 1_800_000_000          # seconds
DAY = 86_400_000             # ms
MS = NOW * 1000

class Fake:
    """the D1 database as the script sees it, on a real SQLite with the deploy's migrations (a wrong statement fails as it would there); records every statement.
    devs = connected parent devices, use = {device id: (ok, days since last use[, kind])}, watched = days since the site notes devices"""
    def __init__(self, meta=None, devs=0, fail=False, use=None, watched=30):
        self.fail, self.sql = fail, []
        self.c = sqlite3.connect(":memory:", isolation_level=None); self.c.row_factory = sqlite3.Row
        for f in MIGRATIONS: self.c.executescript(f.read_text(encoding="utf-8"))
        self.c.execute("DELETE FROM meta")
        for k, v in (meta or {}).items(): self.c.execute("INSERT INTO meta(k,v) VALUES(?,?)", (k, v))
        if watched is not None: self.c.execute("INSERT INTO meta(k,v) VALUES('fam_use_at',?)", (str(MS - watched * DAY),))
        for i in range(devs): self.c.execute("INSERT INTO famdev(dev,label,paired,seen) VALUES(?,?,1,1)", ("d%d" % i, "phone"))
        for dev, u in (use or {}).items(): self.c.execute("INSERT INTO famuse(dev,kind,ua,ok,seen) VALUES(?,?,'x',?,?)", (dev, u[2] if len(u) > 2 else "tablet", u[0], MS - int(u[1] * DAY)))
    def __call__(self, sql, params=()):
        self.sql.append((sql, list(params)))
        if self.fail: return None
        return [dict(r) for r in self.c.execute(sql, params).fetchall()]
    @property
    def meta(self): return {r["k"]: r["v"] for r in self.c.execute("SELECT k,v FROM meta WHERE k IN ('fam_enforce','fam_enforce_at')")}
    def writes(self): return [q for q in self.sql if not q[0].startswith("SELECT")]
    def save(self, table): r = self.c.execute("SELECT data FROM %s WHERE id=?" % table, (S.FAM,)).fetchone(); return r and r["data"]

def run(db, home, **kw):
    kw.setdefault("now", NOW); lines = []; rc = S.main(db=db, home=home, out=lines.append, **kw); return rc, "\n".join(lines)

# --check changes nothing, says state + devices
h = Path(tempfile.mkdtemp()); db = Fake({"fam_enforce": "0"}, devs=2)
rc, o = run(db, h, check=True); assert rc == 0 and not db.writes() and not list(h.rglob("*")) and "Nothing changed" in o, o
assert "switch is OFF" in o and "connected parent devices: 2" in o, o
rc, o = run(Fake({"fam_enforce": "1", "fam_enforce_at": "5"}, devs=1), h, check=True); assert "switch is ON" in o
rc, o = run(Fake(devs=0), h, check=True); assert rc == 0 and "connected parent devices: 0" in o and "would refuse" in o, o
# refused while no device is connected: nothing written, no backup
db = Fake({}, devs=0); rc, o = run(db, h); assert rc == 1 and not db.writes() and not list(h.rglob("*")) and "Nothing changed" in o, o
# turn on: backup first (previous values), then write
db = Fake({"fam_enforce": "0"}, devs=1); rc, o = run(db, h)
assert rc == 0 and db.meta["fam_enforce"] == "1" and db.meta["fam_enforce_at"] == "1800000000000", db.meta
bk = list(h.rglob("*.json")); assert len(bk) == 1 and json.loads(bk[0].read_text())["before"] == {"fam_enforce": "0", "fam_enforce_at": None}
assert str(bk[0]) in o and "--off" in o and "famsave" in o and "error" in o and o.index("Backup") < o.index("Done"), o
# already on: nothing written, fam_enforce_at kept on a later switch-on
db = Fake({"fam_enforce": "1", "fam_enforce_at": "7"}, devs=1); rc, o = run(db, h); assert rc == 0 and not db.writes() and "lready" in o
db = Fake({"fam_enforce": "0", "fam_enforce_at": "7"}, devs=1); run(db, h); assert db.meta["fam_enforce_at"] == "7" and db.meta["fam_enforce"] == "1"
# --off: switch off, fam_enforce_at stays, works even with 0 devices
db = Fake({"fam_enforce": "1", "fam_enforce_at": "7"}, devs=0); rc, o = run(db, h, off=True)
assert rc == 0 and db.meta == {"fam_enforce": "0", "fam_enforce_at": "7"} and "famsave" in o, o
db = Fake({"fam_enforce": "1"}, devs=0); rc, o = run(db, h, off=True, check=True); assert rc == 0 and not db.writes() and "Nothing changed" in o
db = Fake({"fam_enforce": "0"}, devs=0); rc, o = run(db, h, off=True); assert rc == 0 and not db.writes() and "lready" in o
# a read error: nothing changes; reported as enforced
db = Fake(fail=True); rc, o = run(db, h, check=True); assert rc == 1 and "counts as enforced" in o and "Nothing changed" in o, o
db = Fake(fail=True); rc, o = run(db, h); assert rc == 1 and not db.writes()
# no secrets / data: only counts and flags are ever selected
for q in (Fake({"fam_enforce": "1"}, devs=3),):
    run(q, h, check=True); assert all(("famdev" not in x[0]) or x[0].startswith("SELECT COUNT") for x in q.sql) and not any("famsave" in x[0] or "saves" in x[0] for x in q.sql)
# #6257 every device in use must be connected first
h2 = Path(tempfile.mkdtemp())
db = Fake({}, devs=1, use={"aaaa1111": (1, 0), "bbbb2222": (0, 2, "phone")}); rc, o = run(db, h2)
assert rc == 1 and not db.writes() and not list(h2.rglob("*")) and "bbbb2222" in o and "phone" in o and "aaaa1111" not in o and "Nothing changed" in o, o
rc, o = run(db, h2, check=True); assert rc == 0 and "would refuse" in o and "bbbb2222" in o and not db.writes(), o
db = Fake({}, devs=1, use={"server": (0, 0, "")}); rc, o = run(db, h2); assert rc == 1 and "setup.py pair" in o and not db.writes(), o
# a device not used for 14 days is not "in use"
db = Fake({}, devs=1, use={"old00001": (0, 15)}); rc, o = run(db, h2); assert rc == 0 and db.meta["fam_enforce"] == "1", o
db = Fake({}, devs=1, use={"old00001": (0, 13)}); rc, o = run(db, h2); assert rc == 1, o
# the site must have watched long enough to know the devices
for w in (None, 0, 6):
    db = Fake({}, devs=1, use={"aaaa1111": (1, 0)}, watched=w); rc, o = run(db, h2); assert rc == 1 and not db.writes() and "7 days" in o, (w, o)
assert run(Fake({}, devs=1, watched=7), h2)[0] == 0
# the server copy's own connection is no parent device
db = Fake({}, devs=0); db.c.execute("INSERT INTO famdev(dev,label,paired,seen) VALUES('s','server',1,1)"); rc, o = run(db, h2); assert rc == 1 and not db.writes(), o
# --forget: a device that is not the family's (or gone) is dropped from the list; only that one
db = Fake({}, devs=1, use={"bbbb2222": (0, 1), "cccc3333": (0, 1)})
rc, o = run(db, h2, forget="bbbb2222", check=True); assert rc == 0 and not db.writes() and "Nothing changed" in o, o
rc, o = run(db, h2, forget="bbbb2222"); assert rc == 0 and [r["dev"] for r in db.c.execute("SELECT dev FROM famuse")] == ["cccc3333"] and "fam_enforce" not in db.meta, o
rc, o = run(db, h2, forget="nosuch00"); assert rc == 1 and "Nothing changed" in o, o
# the whole row is backed up BEFORE the delete, with one undo command that puts the same row back
def famuse(db): return [dict(r) for r in db.c.execute("SELECT * FROM famuse ORDER BY dev")]
class Seen(Fake):
    """notes the forget backups that exist at the moment of the DELETE"""
    def __call__(self, sql, params=()):
        if sql.startswith("DELETE FROM famuse"): self.at_delete = [json.loads(f.read_text())["famuse"] for f in self.home.rglob("forget-*.json")]
        return super().__call__(sql, params)
for dev in ("bbbb2222", "ua:abc123"):
    h3 = Path(tempfile.mkdtemp()); db = Seen({}, devs=1, use={dev: (0, 1, "phone"), "cccc3333": (0, 1)}); db.home = h3
    before = famuse(db); row = [r for r in before if r["dev"] == dev][0]
    assert set(S.COLS) == set(row)
    rc, o = run(db, h3, forget=dev); bk = list(h3.rglob("forget-*.json"))
    assert rc == 0 and len(bk) == 1 and db.at_delete == [row] and str(bk[0]) in o and '--restore "%s"' % bk[0].as_posix() in o, o
    n = len(db.writes()); rc, o = run(db, h3, restore=str(bk[0]), check=True); assert rc == 0 and len(db.writes()) == n and "Nothing changed" in o and len(famuse(db)) == 1, o
    rc, o = run(db, h3, restore=str(bk[0])); assert rc == 0 and famuse(db) == before, o
    rc, o = run(db, h3, restore=str(bk[0])); assert rc == 0 and famuse(db) == before and "Already" in o, o
    db.c.execute("UPDATE famuse SET ok=1 WHERE dev=?", (dev,)); newer = famuse(db)
    rc, o = run(db, h3, restore=str(bk[0])); assert rc == 1 and famuse(db) == newer and "Nothing changed" in o, o
rc, o = run(db, h3, restore=str(h3 / "none.json")); assert rc == 1 and "Nothing changed" in o, o
# a backup that cannot be written: the row stays
bad = Path(tempfile.mkdtemp()) / "file"; bad.write_text("x")   # a file where the private folder should be
db = Fake({}, devs=1, use={"bbbb2222": (0, 1)}); before = famuse(db)
rc, o = run(db, bad, forget="bbbb2222"); assert rc == 1 and famuse(db) == before and not db.writes() and "Nothing changed" in o, o
# #6257 no play lost at the first switch-on: a save that is only in the old table goes to the family table BEFORE the switch; nothing of it is printed
db = Fake({}, devs=1, use={"aaaa1111": (1, 0)})
db.c.execute("INSERT INTO saves(id,data,updated) VALUES(?,'{\"new\":1}',2)", (S.FAM,)); db.c.execute("INSERT INTO famsave(id,data,updated) VALUES(?,'{\"old\":1}',1)", (S.FAM,))
rc, o = run(db, h2); assert rc == 0 and db.save("famsave") == '{"new":1}' == db.save("saves") and "new" not in o, o
q = [x[0] for x in db.writes()]; assert q[0].startswith("INSERT INTO save_hist") and q[1].startswith("INSERT INTO famsave"), q
# the family row that was replaced is kept in the history, also when an entry from a minute ago makes the history trigger skip
def hist(db): return [r["data"] for r in db.c.execute("SELECT data FROM save_hist WHERE src='famsave' AND id=? ORDER BY hid", (S.FAM,))]
assert hist(db) == ['{"old":1}'] and "old" not in o
db2 = Fake({}, devs=1)
db2.c.execute("INSERT INTO saves(id,data,updated) VALUES(?,'{\"new\":1}',2)", (S.FAM,)); db2.c.execute("INSERT INTO famsave(id,data,updated) VALUES(?,'{\"old\":1}',1)", (S.FAM,))
db2.c.execute("INSERT INTO save_hist(src,id,data,at) VALUES('famsave',?,'{\"older\":1}',(CAST(strftime('%s','now') AS INTEGER)-60)*1000)", (S.FAM,))
assert run(db2, h2)[0] == 0 and hist(db2) == ['{"older":1}', '{"old":1}'] and db2.save("famsave") == '{"new":1}'
db2 = Fake({}, devs=1)   # the two saves are the same: nothing is added
for t in ("saves", "famsave"): db2.c.execute("INSERT INTO %s(id,data,updated) VALUES(?,'{}',1)" % t, (S.FAM,))
assert run(db2, h2)[0] == 0 and hist(db2) == []
# undo, then on again: the family table is the save by then and the old table never replaces it
db.c.execute("UPDATE famsave SET data='{\"later\":1}'"); assert run(db, h2, off=True)[0] == 0 and db.meta["fam_enforce"] == "0"
rc, o = run(db, h2); assert rc == 0 and db.meta["fam_enforce"] == "1" and db.save("famsave") == '{"later":1}', o
# no save content is ever read back
assert not [x for x in db.sql if x[0].startswith("SELECT") and ("save" in x[0].split("FROM")[0] or "data" in x[0])]
# #6257 an empty or blank value is a mistake, never "no flag": nothing changes, exit not 0
for kw in ({"forget": ""}, {"forget": "  "}, {"restore": ""}, {"restore": " "}):
    db = Fake({"fam_enforce": "0"}, devs=1); rc, o = run(db, h2, **kw); assert rc == 2 and not db.sql and db.meta["fam_enforce"] == "0" and "Nothing changed" in o, (kw, o)
# --forget-unconnected: refused with no connected device; one backup of every unconnected row, the connected one and the server stay, then the switch goes on; --restore puts all back
U = {"aaaa1111": (1, 0), "bbbb2222": (0, 1), "cccc3333": (0, 30), "server": (0, 1)}
h3 = Path(tempfile.mkdtemp()); db = Fake({}, devs=0, use=U); before = famuse(db)
rc, o = run(db, h3, forget_all=True); assert rc == 1 and famuse(db) == before and not db.writes() and not list(h3.rglob("*")), o
db = Fake({}, devs=1, use=U); rc, o = run(db, h3, forget_all=True, check=True); assert rc == 0 and famuse(db) == before and not db.writes() and "bbbb2222" in o and not list(h3.rglob("*")), o
rc, o = run(db, h3, forget_all=True); bk = list(h3.rglob("forget-all-*.json"))
assert rc == 0 and [r["dev"] for r in famuse(db)] == ["aaaa1111", "server"] and len(bk) == 1 and str(bk[0]) in o and not db.meta, o
rc, o = run(db, h3, restore=str(bk[0]), check=True); assert rc == 0 and len(famuse(db)) == 2, o
rc, o = run(db, h3, restore=str(bk[0])); assert rc == 0 and famuse(db) == before, o
# flags
env = {**os.environ, "OREN_HOME": tempfile.mkdtemp(), "CLOUDFLARE_API_TOKEN": ""}
for f in (["--forget", ""], ["--forget="], ["--restore", ""], ["--restore="]):   # #6257 as typed
    r = subprocess.run([sys.executable, str(SCRIPT), *f], capture_output=True, text=True, env=env); assert r.returncode == 2 and "Nothing changed" in r.stdout, (f, r)
r = subprocess.run([sys.executable, str(SCRIPT), "--nope"], capture_output=True, text=True, env=env); assert r.returncode == 2, r
r = subprocess.run([sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True, env=env, cwd=env["OREN_HOME"]); assert r.returncode == 1 and "Nothing changed" in r.stdout and not list(Path(env["OREN_HOME"]).rglob("*")), r
# registry + seed: retired (#3540), no card asks for it any more
seed = [x for x in json.loads((HERE / "runner" / "owner_todo_seed.json").read_text()) if x.get("issue") == 2785]
assert not seed
print("ok #2785 family switch owner script")
