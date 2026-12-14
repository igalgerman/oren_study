"""#2785: owner script for the family devices switch (meta fam_enforce / fam_enforce_at). Fake Cloudflare (a dict "database"), no network, no token.
Run: python3 tools/test_owner_script_2785.py"""
import importlib.util, json, os, re, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "owner_scripts" / "2785_fam_switch.py"
s = importlib.util.spec_from_file_location("o2785", SCRIPT); S = importlib.util.module_from_spec(s); s.loader.exec_module(S)

class Fake:
    """a fake D1: meta dict + devices count; records every statement"""
    def __init__(self, meta=None, devs=0, fail=False): self.meta, self.devs, self.fail, self.sql = dict(meta or {}), devs, fail, []
    def __call__(self, sql, params=()):
        self.sql.append((sql, list(params)))
        if self.fail: return None
        if sql.startswith("SELECT v FROM meta"): return [{"v": self.meta[params[0]]}] if params[0] in self.meta else []
        if sql.startswith("SELECT COUNT"): return [{"n": self.devs}]
        if sql.startswith("INSERT INTO meta"): self.meta[params[0]] = params[1]; return []
        raise AssertionError(sql)
    def writes(self): return [q for q in self.sql if not q[0].startswith("SELECT")]

def run(db, home, **kw):
    lines = []; rc = S.main(db=db, home=home, out=lines.append, **kw); return rc, "\n".join(lines)

# --check changes nothing, says state + devices
h = Path(tempfile.mkdtemp()); db = Fake({"fam_enforce": "0"}, devs=2)
rc, o = run(db, h, check=True); assert rc == 0 and not db.writes() and not list(h.rglob("*")) and "Nothing changed" in o, o
assert "switch is OFF" in o and "connected parent devices: 2" in o, o
rc, o = run(Fake({"fam_enforce": "1", "fam_enforce_at": "5"}, devs=1), h, check=True); assert "switch is ON" in o
rc, o = run(Fake(devs=0), h, check=True); assert rc == 0 and "connected parent devices: 0" in o and "would refuse" in o, o
# refused while no device is connected: nothing written, no backup
db = Fake({}, devs=0); rc, o = run(db, h); assert rc == 1 and not db.writes() and not list(h.rglob("*")) and "Nothing changed" in o, o
# turn on: backup first (previous values), then write
db = Fake({"fam_enforce": "0"}, devs=1); rc, o = run(db, h, now=1_800_000_000)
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
    run(q, h, check=True); assert all(("famdev" not in x[0]) or x[0].startswith("SELECT COUNT") for x in q.sql) and not any("famsave" in x[0] for x in q.sql)
# flags
env = {**os.environ, "OREN_HOME": tempfile.mkdtemp(), "CLOUDFLARE_API_TOKEN": ""}
r = subprocess.run([sys.executable, str(SCRIPT), "--nope"], capture_output=True, text=True, env=env); assert r.returncode == 2, r
r = subprocess.run([sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True, env=env, cwd=env["OREN_HOME"]); assert r.returncode == 1 and "Nothing changed" in r.stdout and not list(Path(env["OREN_HOME"]).rglob("*")), r
# registry + seed card
reg = [x for x in json.loads((HERE / "owner_scripts" / "registry.json").read_text())["scripts"] if x["id"] == "2785"]
assert len(reg) == 1 and reg[0]["file"] == SCRIPT.name and reg[0]["kind"] == "owner-only" and reg[0]["reason"] and reg[0]["status"] in ("pending", "done", "blocked", "retired")
seed = [x for x in json.loads((HERE / "runner" / "owner_todo_seed.json").read_text()) if x.get("issue") == 2785][0]
assert seed["project"] and 1 <= len(seed["steps_he"]) <= 3 and seed["check"] and all(re.search(r"[א-ת]", t) for t in seed["steps_he"])
assert not any("python3 " in t for t in seed["steps_he"]), "#2431"
print("ok #2785 family switch owner script")
