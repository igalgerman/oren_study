"""#3353: owner script 3321_dot_powers.py (the Dot owner-order switch). Temp folder only, no network. Run: python3 tools/test_owner_script_3321.py"""
import importlib.util, json, os, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "owner_scripts" / "3321_dot_powers.py"
s = importlib.util.spec_from_file_location("o3321", SCRIPT); S = importlib.util.module_from_spec(s); s.loader.exec_module(S)
sys.path.insert(0, str(HERE / "runner")); import dot_do as DO

def run(home, **kw):
    lines = []; rc = S.main(home=home, out=lines.append, **kw); return rc, "\n".join(lines)
def files(h): return sorted(str(p.relative_to(h)) for p in Path(h).rglob("*") if p.is_file())

# --check changes nothing (no file, no backup)
h = tempfile.mkdtemp(); rc, o = run(h, check=True); assert rc == 0 and not files(h) and "OFF" in o and "Nothing changed" in o, o
assert DO.switch(h) == (False, 0), "no file = off (the default)"
# the real run: backup first, then on; the Dot code reads it as on with the cap
rc, o = run(h); assert rc == 0 and "Backup" in o and "Undo" in o, o
assert DO.switch(h) == (True, 3) and len([f for f in files(h) if f.startswith("backups")]) == 1, files(h)
rc, o = run(h); assert rc == 0 and "Already on" in o and len(files(h)) == 2, "idempotent, no second backup"
rc, o = run(h, check=True); assert "Already on" in o
# --undo --check changes nothing; --undo switches off again, with a backup of the on file
before = Path(h, "dot", "relay_owner_order").read_text()
rc, o = run(h, undo=True, check=True); assert rc == 0 and Path(h, "dot", "relay_owner_order").read_text() == before and "would" in o
rc, o = run(h, undo=True, now=2_000_000_000); assert rc == 0 and DO.switch(h) == (False, 0) and "OFF" in o, o
assert len([f for f in files(h) if f.startswith("backups")]) == 2
rc, o = run(h, undo=True); assert rc == 0 and "Already off" in o
rc, o = run(h); assert rc == 0 and DO.switch(h) == (True, 3), "on again after an undo"
# an unexpected file is left alone: any mode, exit 1, nothing changed
for bad in ("not json", "[1]", '{"on": "yes", "daily_cap": 3}', '{"on": true}', '{"on": true, "daily_cap": 3, "x": 1}', '{"on": true, "daily_cap": -1}'):
    h2 = tempfile.mkdtemp(); p = Path(h2, "dot", "relay_owner_order"); p.parent.mkdir(); p.write_text(bad)
    for kw in ({}, {"undo": True}, {"check": True}):
        rc, o = run(h2, **kw); assert rc == 1 and p.read_text() == bad and "Nothing changed" in o and files(h2) == ["dot/relay_owner_order"], (bad, kw, o)
# unknown flag: exit 2 before any change; prints no secret
env = dict(os.environ, OREN_HOME=tempfile.mkdtemp())
p = subprocess.run([sys.executable, str(SCRIPT), "--bogus"], capture_output=True, text=True, env=env, timeout=60); assert p.returncode == 2 and not list(Path(env["OREN_HOME"]).rglob("*"))
p = subprocess.run([sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True, env=env, timeout=60); assert p.returncode == 0 and "Nothing changed" in p.stdout and not list(Path(env["OREN_HOME"]).rglob("*")), p.stdout + p.stderr
# registered, owner-only
reg = json.loads((HERE / "owner_scripts" / "registry.json").read_text())["scripts"] if isinstance(json.loads((HERE / "owner_scripts" / "registry.json").read_text()), dict) else None
e = [x for x in reg if x["file"] == SCRIPT.name]; assert len(e) == 1 and e[0]["kind"] == "owner-only" and e[0].get("reason"), e
print("test_owner_script_3321: OK")
