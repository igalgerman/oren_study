"""#6883: owner script that makes a phone a parent's device by the number it shows. The database is a real SQLite with the game's tables, no network, no token.
Run: python3 tools/test_owner_script_6883.py"""
import importlib.util, sqlite3, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; SCRIPT = HERE / "owner_scripts" / "6883_parent_phone.py"
s = importlib.util.spec_from_file_location("o6883", SCRIPT); S = importlib.util.module_from_spec(s); s.loader.exec_module(S)
# The tables as the game repo (learn-quest) creates them: copied from oren2/cf/migrations/0010_famsave.sql and 0022_devask.sql there; change them together.
TABLES = """
CREATE TABLE IF NOT EXISTS famdev(dev TEXT PRIMARY KEY, label TEXT, paired INTEGER, seen INTEGER);
CREATE TABLE IF NOT EXISTS famask(id TEXT PRIMARY KEY, k TEXT, num INTEGER, kind TEXT, cc TEXT, who TEXT, at INTEGER, st TEXT, dev TEXT, pushed INTEGER);
CREATE TABLE IF NOT EXISTS famadm(dev TEXT PRIMARY KEY, at INTEGER, ep TEXT);
"""
NOW = 1_800_000_000; MS = NOW * 1000; DEV, OTHER = "d" * 32, "e" * 32

class World:
    """the site: database, Pages secrets, deploys. The phone fetches its answer as soon as it is there (fetch=False: it never does)."""
    def __init__(self, names=(), asks=((47, 10, DEV),), fetch=True, fail="", status=200):
        self.names, self.fetch, self.fail, self.status, self.sql, self.deploys, self.sent, self.said = set(names), fetch, fail, status, [], 0, [], []
        self.c = sqlite3.connect(":memory:", isolation_level=None); self.c.row_factory = sqlite3.Row
        self.c.executescript(TABLES)
        for num, age, dev in asks: self.c.execute("INSERT INTO famask(id,k,num,kind,cc,who,at,st,dev) VALUES(?,'k',?,'phone','IL','w',?,'new',?)", ("id%d" % num, num, MS - age * 1000, dev))
    def db(self, q, p=()):
        self.sql.append(q)
        if self.fail and self.fail in q: return None
        r = [dict(x) for x in self.c.execute(q, p).fetchall()]
        if self.fetch: self.c.execute("INSERT OR IGNORE INTO famdev(dev,label,paired,seen) SELECT dev,kind,1,1 FROM famask WHERE st='ok'")
        return r
    def call(self, m, p, b=None):
        if m == "PATCH": self.sent.append(b); self.names |= set(b["deployment_configs"]["production"]["env_vars"])
        return self.status, {"result": {"deployment_configs": {"production": {"env_vars": {n: {} for n in self.names}}}}}
    def dispatch(self): self.deploys += 1; return 204, None
    def run(self, *answers, **kw):
        a = list(answers); lines = []
        with tempfile.TemporaryDirectory() as h:
            rc = S.main(db=self.db, call=self.call, dispatch=self.dispatch, live=lambda: 200 if S.NAME in self.names and (self.deploys or not self.sent) else 503,
                        ask=lambda q: (self.said.append(q), a.pop(0) if a else "")[1], home=h, tok="t", now=lambda: NOW, wait=0, tries=2, out=lines.append, **kw)
        return rc, "\n".join(map(str, lines))
    def n(self, q): return self.c.execute(q).fetchone()[0]
    def writes(self): return [q for q in self.sql if not q.startswith("SELECT") and q != S.PROBE]
PAR = "SELECT count(*) FROM famadm a JOIN famdev d ON d.dev=a.dev"

w = World(); rc, t = w.run("47", "y"); val = w.sent[0]["deployment_configs"]["production"]["env_vars"]["FAMILY_SIGN"]
assert rc == 0 and w.deploys == 1 and val["type"] == "secret_text" and len(val["value"]) >= 48 and val["value"] not in t and w.n(PAR) == 1 and "--undo " + DEV in t, t
assert "phone (IL), number 47" in w.said[-1], w.said
w = World(names=["FAMILY_SIGN"]); rc, t = w.run("47", "y"); assert rc == 0 and not w.sent and not w.deploys, "an existing secret is never replaced: " + t
w = World(names=["FAMILY_SIGN"], asks=((47, 10, DEV), (52, 20, OTHER))); w.run("47", "y"); assert w.n("SELECT count(*) FROM famdev WHERE dev='%s'" % OTHER) == 0 and w.n("SELECT count(*) FROM famask WHERE st='new'") == 1, "only the number that was typed"
for name, kw, ans in (("no", {}, ("47", "n")), ("just Enter", {}, ("47", "")), ("another number", {}, ("48",)), ("not a number", {}, ("47 or 1=1", "x")), ("too old", {"asks": ((47, 301, DEV),)}, ("47",))):
    w = World(names=["FAMILY_SIGN"], **kw); rc, t = w.run(*ans); assert rc == 1 and not w.writes() and w.n(PAR) == 0, (name, t)
for kw in ({}, {"names": ["FAMILY_SIGN"]}):
    w = World(**kw); rc, t = w.run(check=True); assert rc == 0 and not w.writes() and not w.sent and not w.deploys and not w.said and "Nothing changed" in t, t
w = World(names=["FAMILY_SIGN"], fail="UPDATE famask"); rc, t = w.run("47", "y"); assert rc == 2 and "write failed" in t and "--undo " + DEV in t and "five minutes" not in t, t
w.fail = ""; assert w.run(undo=DEV)[0] == 0 and w.n("SELECT count(*) FROM famadm") == 0, "the printed undo takes the mark away"
def late(was):   # the five minutes pass between the two questions
    w = World(names=["FAMILY_SIGN"])
    if was: w.c.execute("INSERT INTO famadm(dev,at) VALUES(?,1)", (DEV,))
    say = iter(("47", "y"))
    def ask(q):
        a = next(say)
        if a == "y": w.c.execute("UPDATE famask SET at=0")
        return a
    lines = []; rc = S.main(db=w.db, call=w.call, dispatch=w.dispatch, live=lambda: 200, ask=ask, tok="t", now=lambda: NOW, wait=0, tries=2, out=lines.append)
    return rc, "\n".join(lines), w.n("SELECT count(*) FROM famadm")
rc, t, n = late(False); assert rc == 1 and "five minutes" in t and n == 0, t
rc, t, n = late(True); assert rc == 1 and n == 1, "a mark from before this run stays: " + t
def eof(q):
    if "number on the phone" in q: return "47"
    raise EOFError
w = World(names=["FAMILY_SIGN"]); assert S.main(db=w.db, call=w.call, dispatch=w.dispatch, live=lambda: 200, ask=eof, tok="t", now=lambda: NOW, wait=0, tries=2, out=lambda s: None) == 1 and not w.writes(), "end of input = stopped"
w = World(fail="famask"); rc, t = w.run("47", "y"); assert rc == 1 and not w.sent, "the feature is not on the site: no secret is set: " + t
w = World(); w.c.execute("INSERT INTO famadm(dev,at) VALUES(?,1)", (OTHER,)); w.db(S.PROBE); assert w.n("SELECT count(*) FROM famadm") == 1, "the permission try fits no row"
for chk in (True, False): w = World(fail=S.PROBE); rc, t = w.run("47", "y", check=chk); assert rc == 1 and not w.sent and not w.writes() and "D1 > Edit" in t, t
w = World(status=403); rc, t = w.run("47", "y"); assert rc == 1 and not w.writes(), t
w = World(names=["FAMILY_SIGN"], fetch=False); rc, t = w.run("47", "y"); assert rc == 2 and "keep the page open" in t, t
n = len(w.writes()); assert w.run(undo=DEV, check=True)[0] == 0 and len(w.writes()) == n, "the dry run of the undo"
rc, t = w.run(undo=DEV); w.fetch = True; w.db("SELECT 1"); assert rc == 0 and w.n(PAR) == 0 and w.n("SELECT count(*) FROM famdev") == 0, "the undo before the phone fetched its answer: no device afterwards: " + t
assert w.run(undo=DEV)[0] == 1, "nothing left to undo"
w = World(names=["FAMILY_SIGN"]); w.run("47", "y"); assert w.run(undo=DEV, check=True)[0] == 0 and w.n(PAR) == 1 and w.run(undo=DEV)[0] == 0 and w.n("SELECT count(*) FROM famdev") + w.n("SELECT count(*) FROM famadm") == 0 and w.n("SELECT count(*) FROM famask WHERE st='ok'") == 0
for bad in ("", "x", DEV.upper()): assert World().run(undo=bad)[0] == 2, bad
# the real deploy start goes through the shared helper (_deploy_dispatch.py names the repo); no GitHub login = stopped before the secret is set
from unittest import mock
w = World(); starts = []
def started(http, **kw): starts.append(kw); return w.dispatch0()
w.dispatch0, w.dispatch = w.dispatch, None
with mock.patch.object(S._deploy_dispatch, "gh_token", lambda: "t"), mock.patch.object(S._deploy_dispatch, "dispatch_deploy", started): rc, t = w.run("47", "y")
assert rc == 0 and starts == [{}] and w.deploys == 1, (starts, t)
w = World(); w.dispatch = None
with mock.patch.object(S._deploy_dispatch, "gh_token", lambda: ""): rc, t = w.run("47", "y")
assert rc == 1 and not w.sent and not w.writes() and "gh auth login" in t, t
a = S.parse(["--check", "--undo", DEV]); assert a.check and a.undo == DEV
r = subprocess.run([sys.executable, str(SCRIPT), "--yes"], capture_output=True, text=True); assert r.returncode == 2, r
print("ok")
