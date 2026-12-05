"""#2055: the skill-trim owner script: --check changes nothing, backup + undo, idempotent, an unexpected file -> nothing changed,
kept skills (factory, mp-*) are never hidden, an existing owner override is kept. Run: python3 tools/test_owner_script_2055.py"""
import importlib.util, json, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("owner2055", HERE / "owner_scripts" / "2055_trim_skills.py")
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)

for k in ("batch", "three-repos", "owner-round", "mp-tdd", "mp-pr", "mp-code-review", "mp-triage"): assert k in S.KEEP and k not in S.HIDE, k
hdr = S.__doc__
for k in S.KEEP: assert k in hdr, f"kept skill {k} must be in the header"

def snap(t): return {p.relative_to(t).as_posix(): p.read_bytes() for p in t.rglob("*") if p.is_file()}
t = Path(tempfile.mkdtemp(prefix="t2055-")); f = t / "settings.json"; bk = Path(tempfile.mkdtemp(prefix="bk2055-")) / "b"
BASE = json.dumps({"theme": "dark", "skillOverrides": {"dataviz": "name-only"}}); f.write_text(BASE, encoding="utf-8"); before = snap(t)
assert S.main(check=True, settings=f, backup_dir=bk) == 0 and snap(t) == before and not bk.exists(), "--check changes nothing"
assert S.main(settings=f, backup_dir=bk) == 0
d = json.loads(f.read_text(encoding="utf-8")); assert d["theme"] == "dark" and d["skillOverrides"]["dataviz"] == "name-only", "owner override kept"
assert all(d["skillOverrides"][s] == "off" for s in S.HIDE if s != "dataviz") and not set(d["skillOverrides"]) & set(S.KEEP)
baks = list(bk.iterdir()); assert len(baks) == 1 and baks[0].read_text(encoding="utf-8") == BASE, "backup is the old file"
assert S.main(settings=f, backup_dir=bk) == 0 and len(list(bk.iterdir())) == 1, "idempotent, no second backup"
for bad in ("{not json", "[]", json.dumps({"skillOverrides": []})):
    f.write_text(bad, encoding="utf-8"); b4 = snap(t)
    assert S.main(settings=f, backup_dir=bk) == 1 and snap(t) == b4, bad
n = t / "new" / "settings.json"; assert S.main(settings=n, backup_dir=bk) == 0 and n.exists()
r = subprocess.run([sys.executable, str(HERE / "owner_scripts" / "2055_trim_skills.py"), "--nope"], capture_output=True, text=True); assert r.returncode == 2
print("ok #2055 trim skills owner script")
