"""#3361: inspector-slim owner script: --check changes nothing, unknown flag exit 2, backup outside repo, undo restores newest backup,
unexpected file -> nothing changed, other settings untouched, registered owner-only, one to-do item.
Run: python3 tools/test_owner_script_3361.py"""
import importlib.util, io, contextlib, json, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
script = HERE / "owner_scripts" / "3317_inspector_slim.py"
spec = importlib.util.spec_from_file_location("owner3361", script)
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)

def folder(text=None):
    t = Path(tempfile.mkdtemp(prefix="t3361-")); (t / ".claude").mkdir()
    if text is not None: (t / S.SETTINGS).write_text(text, encoding="utf-8")
    return t
def snap(t): return {p.relative_to(t).as_posix(): p.read_bytes() for p in t.rglob("*") if p.is_file()}
def run(**kw):
    b = io.StringIO()
    with contextlib.redirect_stdout(b): rc = S.main(**kw)
    return rc, b.getvalue()
PW, MP = "playwright@claude-plugins-official", "mattpocock-skills@claude-plugins-official"
BASE = json.dumps({"permissions": {"allow": ["Bash(ls:*)"]}, "enabledPlugins": {PW: True, MP: True, "keep@x": True}})

t = folder(BASE); bk = Path(tempfile.mkdtemp(prefix="bk3361-")); before = snap(t)
rc, o = run(check=True, folder=t, backup_dir=bk / "b")
assert rc == 0 and snap(t) == before and not (bk / "b").exists(), "--check changes nothing"
rc, o = run(folder=t, backup_dir=bk / "b"); assert rc == 0, o
d = json.loads((t / S.SETTINGS).read_text(encoding="utf-8"))
assert d["enabledPlugins"] == {PW: False, MP: False, "keep@x": True} and d["permissions"] == {"allow": ["Bash(ls:*)"]}, d
assert "--undo" in o and "python3 " not in o, o
baks = list((bk / "b").iterdir()); assert len(baks) == 1 and baks[0].read_text(encoding="utf-8") == BASE
after = snap(t); rc, o = run(folder=t, backup_dir=bk / "b2"); assert rc == 0 and snap(t) == after and not (bk / "b2").exists() and "Already done" in o
rc, o = run(undo=True, folder=t, backup_dir=bk / "b"); assert rc == 0 and (t / S.SETTINGS).read_text(encoding="utf-8") == BASE, o
rc, o = run(undo=True, folder=t, backup_dir=bk / "none"); assert rc == 1, "no backup: nothing changed"
t = folder(); rc, o = run(folder=t, backup_dir=bk / "n"); assert rc == 0
assert json.loads((t / S.SETTINGS).read_text())["enabledPlugins"] == {PW: False, MP: False}
run(undo=True, folder=t, backup_dir=bk / "n"); assert not (t / S.SETTINGS).exists(), "empty marker: undo deletes the file"
for bad in ("{nope", "[1]", json.dumps({"enabledPlugins": []})):
    t = folder(bad); b = snap(t); rc, o = run(folder=t, backup_dir=bk / "x"); assert rc == 1 and snap(t) == b and not (bk / "x").exists(), bad
for flags in (["--bogus"], ["--check", "--bogus"], ["--check", "--undo"]):
    r = subprocess.run([sys.executable, str(script), *flags], capture_output=True, text=True); assert r.returncode == 2, flags

import sys as _sys; _sys.path.insert(0, str(HERE / "owner_scripts")); from _registry import load as _load_registry   # #5281: one file per script
reg = [x for x in _load_registry(HERE / "owner_scripts" / "registry") if x["id"] == "3317"]
assert len(reg) == 1 and reg[0]["kind"] == "owner-only" and reg[0]["file"] == script.name and reg[0]["status"] == "pending", reg
seed = [x for x in json.loads((HERE / "runner" / "owner_todo_seed.json").read_text(encoding="utf-8")) if x.get("issue") == 3361]
assert len(seed) == 1 and 1 <= len(seed[0]["steps_he"]) <= 3 and "/plugin" in seed[0]["steps_he"][-1] and seed[0]["check"] == "script-done:3317_inspector_slim.py", seed
FULL = "C:/Users/97254/miniforge3/python.exe C:/work/Oren_study/a/tools/owner_run.py --only 3317 --yes"
sys.path.insert(0, str(HERE / "runner")); import owner_todo      # #5315: the seed holds tokens, the card gets the paths of the settings
assert owner_todo.expand_steps(seed[0]["steps_he"])[0].endswith(FULL), "#3361 review: full python and owner_run.py paths, no repo-folder step"
print("ok #3361 inspector-slim owner script")
