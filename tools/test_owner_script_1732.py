"""#1732: the playwright-off owner script: --check changes nothing, unknown flag exit 2, backup + undo, idempotent, other settings untouched,
unexpected file -> nothing changed, a playwright plugin named in the user settings is switched off too.
Run: python3 tools/test_owner_script_1732.py"""
import importlib.util, json, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("owner1732", HERE / "owner_scripts" / "1732_playwright_off.py")
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)

def root(text=None):
    t = Path(tempfile.mkdtemp(prefix="t1732-")); (t / ".claude").mkdir()
    if text is not None: (t / S.SETTINGS).write_text(text, encoding="utf-8")
    return t
def snap(t): return {p.relative_to(t).as_posix(): p.read_bytes() for p in t.rglob("*") if p.is_file()}
def home(plugins=None):
    h = Path(tempfile.mkdtemp(prefix="h1732-")); (h / ".claude").mkdir()
    if plugins is not None: (h / ".claude" / "settings.json").write_text(json.dumps({"enabledPlugins": plugins}), encoding="utf-8")
    return h
BASE = json.dumps({"permissions": {"allow": ["Bash(ls:*)"]}, "enabledPlugins": {"mattpocock-skills@claude-plugins-official": True}})

assert S.user_playwright_plugins(home()) == [S.DEFAULT_PLUGIN], "no user file: the default name"
assert S.user_playwright_plugins(home({"playwright@other": True, "x@y": True})) == sorted([S.DEFAULT_PLUGIN, "playwright@other"]), "user plugin found, others ignored"

t = root(BASE); bk = Path(tempfile.mkdtemp(prefix="bk1732-")); h = home({"playwright@other": True}); before = snap(t)
assert S.main(check=True, root=t, backup_dir=bk / "b", home=h) == 0 and snap(t) == before and not (bk / "b").exists(), "--check changes nothing"
assert S.main(root=t, backup_dir=bk / "b", home=h) == 0
d = json.loads((t / S.SETTINGS).read_text(encoding="utf-8"))
assert d["enabledPlugins"][S.DEFAULT_PLUGIN] is False and d["enabledPlugins"]["playwright@other"] is False
assert d["enabledPlugins"]["mattpocock-skills@claude-plugins-official"] is True and d["permissions"] == {"allow": ["Bash(ls:*)"]}, "rest untouched"
baks = list((bk / "b").iterdir()); assert len(baks) == 1 and baks[0].read_text(encoding="utf-8") == BASE, "backup holds the old file"
after = snap(t); assert S.main(root=t, backup_dir=bk / "b2", home=h) == 0 and snap(t) == after and not (bk / "b2").exists(), "second run: nothing, no backup"
t = root(); assert S.main(root=t, backup_dir=bk / "n", home=home()) == 0 and json.loads((t / S.SETTINGS).read_text())["enabledPlugins"] == {S.DEFAULT_PLUGIN: False}
for bad in ("{nope", "[1]", json.dumps({"enabledPlugins": []})):
    t = root(bad); b = snap(t); assert S.main(root=t, backup_dir=bk / "x", home=home()) == 1 and snap(t) == b and not (bk / "x").exists(), bad

script = HERE / "owner_scripts" / "1732_playwright_off.py"
for flags in (["--bogus"], ["--check", "--bogus"]):
    r = subprocess.run([sys.executable, str(script), *flags], capture_output=True, text=True); assert r.returncode == 2, flags
print("ok #1732 playwright-off owner script")

# #2533: next-step lines print the configured python path (never bare python3); the owner to-do item exists (<=3 steps, done check in the last step)
import io, contextlib
t = root(BASE); b = io.StringIO()
with contextlib.redirect_stdout(b): S.main(check=True, root=t, home=home())
assert "miniforge3" in b.getvalue() and "python3 " not in b.getvalue(), b.getvalue()
seed = json.loads((HERE / "runner" / "owner_todo_seed.json").read_text(encoding="utf-8"))
it = [x for x in seed if x.get("issue") == 2533]; assert len(it) == 1 and 1 <= len(it[0]["steps_he"]) <= 3 and "I4" in it[0]["steps_he"][-1], it
t = root(BASE); bk2 = Path(tempfile.mkdtemp(prefix="bk2533-")); b = io.StringIO()
with contextlib.redirect_stdout(b): assert S.main(root=t, backup_dir=bk2, home=home()) == 0
o = b.getvalue(); bak = list(bk2.iterdir())[0]
assert "{bak}" not in o and "{f}" not in o and str(bak) in o and str(t / S.SETTINGS) in o and "Undo: restore" in o, o
print("ok #2533 next-step python + to-do item")
