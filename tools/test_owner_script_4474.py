"""#4474: owner script that lists the stored earlier versions of the family save and brings one back. A TEST family in an in-memory SQLite with the deploy's migrations
(never the real save), no network, no token. Run: python3 tools/test_owner_script_4474.py"""
import importlib.util, json, os, re, sqlite3, subprocess, sys, tempfile
from contextlib import closing
from pathlib import Path
HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "owner_scripts" / "4474_restore_famsave.py"
s = importlib.util.spec_from_file_location("o4474", SCRIPT); S = importlib.util.module_from_spec(s); s.loader.exec_module(S)
MIG = HERE.parent / "oren2" / "cf" / "migrations"   # game-tree-ok: the deploy migrations the script runs against; skipped below when the game tree is not in this checkout
if not MIG.is_dir(): print("skip #4474 owner script test: no game tree here"); sys.exit(0)
FAM = S.FAM; DAY = 86400000
# The migration triggers prune history against SQLite's clock.
with closing(sqlite3.connect(":memory:")) as clock_db:
    NOW = clock_db.execute("SELECT CAST(strftime('%s', 'now') AS INTEGER)").fetchone()[0] * 1000

class Db:
    """a fake D1 over a real SQLite with the migrations; records every statement; fail=True answers None to everything"""
    def __init__(self, fail=False, enforce=None):
        self.c = sqlite3.connect(":memory:"); self.c.row_factory = sqlite3.Row; self.sql = []; self.fail = fail
        for f in sorted(MIG.glob("*.sql")): self.c.executescript(f.read_text(encoding="utf-8"))
        self.c.execute("INSERT INTO famsave(id,data,updated) VALUES(?,?,1)", (FAM, json.dumps({"v": 4, "gems": 10})))
        for i, g in enumerate((20, 30, 40)): self.c.execute("INSERT INTO save_hist(src,id,data,at) VALUES('famsave',?,?,?)", (FAM, json.dumps({"v": 4, "gems": g}), NOW - (3 - i) * DAY))
        self.c.execute("INSERT INTO save_hist(src,id,data,at) VALUES('saves',?,?,?)", (FAM, json.dumps({"v": 4, "gems": 99}), NOW - DAY))   # not offered
        if enforce is not None: self.c.execute("INSERT INTO meta(k,v) VALUES('fam_enforce',?)", (enforce,))
        self.c.commit()
    def __call__(self, sql, params=()):
        self.sql.append(sql)
        if self.fail: return None
        cur = self.c.execute(sql, list(params)); self.c.commit(); return [dict(r) for r in cur.fetchall()] if cur.description else []
    def writes(self): return [q for q in self.sql if not q.lstrip().upper().startswith("SELECT")]
    def fam(self): return json.loads(self.c.execute("SELECT data FROM famsave WHERE id=?", (FAM,)).fetchone()[0])
    def hist(self): return [json.loads(r[0]) for r in self.c.execute("SELECT data FROM save_hist WHERE src='famsave' AND id=? ORDER BY hid", (FAM,))]

def run(db, home, **kw):
    lines = []; rc = S.main(db=db, home=home, out=lines.append, now=NOW / 1000 + 5, **kw); return rc, "\n".join(lines)

h = Path(tempfile.mkdtemp()); db = Db()
# list: three versions of the family save, dates and numbers only; nothing written; no save content printed
rc, o = run(db, h); assert rc == 0 and not db.writes() and "Stored earlier versions of the family save: 3" in o and "--restore" in o, o
assert not re.search(r"gems|\"v\"", o) and len(re.findall(r"^  \d+  \d{4}-\d\d-\d\d \d\d:\d\d$", o, re.M)) == 3, o
hid_old = db("SELECT hid FROM save_hist WHERE src='famsave' ORDER BY at LIMIT 1")[0]["hid"]
# --check with a number: reads only, changes nothing, says what it would do
rc, o = run(db, h, check=True, restore=hid_old); assert rc == 0 and not db.writes() and not list(h.rglob("*")) and "would keep the current save" in o and "Nothing changed" in o, o
# refusals change nothing (no write at all, no backup note)
for bad in (999, db("SELECT hid FROM save_hist WHERE src='saves'")[0]["hid"]):
    rc, o = run(db, h, restore=bad); assert rc == 1 and not db.writes() and not list(h.rglob("*")) and "Nothing changed" in o, o
db.c.execute("INSERT INTO save_hist(src,id,data,at) VALUES('famsave',?,?,?)", (FAM, "{not json", NOW - 4 * DAY)); db.c.commit()
rc, o = run(db, h, restore=db("SELECT hid FROM save_hist WHERE data='{not json'")[0]["hid"]); assert rc == 1 and not db.writes() and "cannot be read" in o, o
db.c.execute("DELETE FROM save_hist WHERE data='{not json'"); db.c.commit()
rf = Db(fail=True); rc, o = run(rf, h, restore=1); assert rc == 1 and not rf.writes() and "Nothing changed" in o, o
rc, o = run(Db(fail=True), h); assert rc == 1 and "Nothing changed" in o
# the real run: the current save is kept first (a new history entry), then the chosen version is the family save with a restore stamp
rc, o = run(db, h, restore=hid_old); fam = db.fam()
assert rc == 0 and fam["gems"] == 20 and fam["rst"] >= NOW // 1000 * 1000 and {"gems": 10, "v": 4} in db.hist(), (o, fam)
assert o.index("Backup note") < o.index("Done") and "Undo:" in o and "--restore" in o.split("Undo:")[1], o
bk = list(h.rglob("*.json")); assert len(bk) == 1 and "gems" not in bk[0].read_text() and json.loads(bk[0].read_text())["kept_current_as"], bk
assert db.c.execute("SELECT data FROM saves WHERE id=?", (FAM,)).fetchone() is not None, "the switch is off: saves follows"
# undo with the printed number: the save from before is back, with a newer stamp, and the one in between is kept too
kept = int(re.search(r"--restore (\d+)", o.split("Undo:")[1]).group(1)); rc, o2 = run(db, h, restore=kept)
assert rc == 0 and db.fam()["gems"] == 10 and db.fam()["rst"] > fam["rst"] and {"gems": 20, "v": 4, "rst": fam["rst"]} in db.hist(), (o2, db.fam())
# the switch on: only famsave is written
d2 = Db(enforce="1"); rc, o = run(d2, h, restore=d2("SELECT hid FROM save_hist WHERE src='famsave' ORDER BY at LIMIT 1")[0]["hid"])
assert rc == 0 and d2.fam()["gems"] == 20 and not any("INTO saves" in q for q in d2.sql), o
# only versions of the family save and ids are ever selected: never the contents of a listing
d3 = Db(); run(d3, h); assert not any("data" in q.split("FROM")[0] for q in d3.sql if q.startswith("SELECT")), d3.sql
# flags: unknown stops with 2, a plain run without a token changes nothing
env = {**os.environ, "OREN_HOME": tempfile.mkdtemp(), "CLOUDFLARE_API_TOKEN": "", "OREN_ENV": os.devnull}
r = subprocess.run([sys.executable, str(SCRIPT), "--nope"], capture_output=True, text=True, env=env); assert r.returncode == 2, r
r = subprocess.run([sys.executable, str(SCRIPT), "--check", "--restore", "1"], capture_output=True, text=True, env=env, cwd=env["OREN_HOME"]); assert r.returncode == 1 and "Nothing changed" in r.stdout and not list(Path(env["OREN_HOME"]).rglob("*")), r
# #4492 --list together with --restore stops with 2 before any change
r = subprocess.run([sys.executable, str(SCRIPT), "--list", "--restore", "1"], capture_output=True, text=True, env=env, cwd=env["OREN_HOME"]); assert r.returncode == 2, r
# #4492 the kept copy cannot be read back: no "no undo" line, the output says the kept copy was not found
class NoKept(Db):
    def __call__(self, sql, params=()):
        if "SELECT hid FROM save_hist" in sql and "AND at=?" in sql: return []
        return super().__call__(sql, params)
nk = NoKept(); rc, o = run(nk, h, restore=nk("SELECT hid FROM save_hist WHERE src='famsave' ORDER BY at LIMIT 1")[0]["hid"])
assert "none (there was no current save)" not in o and "could not be read back" in o and "--list" in o, o
# registry
import sys as _sys; _sys.path.insert(0, str(HERE / "owner_scripts")); from _registry import load as _load_registry   # #5281: one file per script
reg = [x for x in _load_registry(HERE / "owner_scripts" / "registry") if x["id"] == "4474"]
assert len(reg) == 1 and reg[0]["file"] == SCRIPT.name and reg[0]["kind"] == "owner-only" and reg[0]["reason"] and reg[0]["status"] == "standing"
print("ok #4474 restore of the family save owner script")
