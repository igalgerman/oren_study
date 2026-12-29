"""#2456: owner script for the Skill Creator build session. Fake home, fake repo, fake claude path, no network.
--check changes nothing; a run backs up an older copy first and writes ONLY two files outside the repo; the repo .claude files are never touched; not installed / no claude / not the repo = nothing changed;
--undo removes the files and restores a backed-up copy; unknown flag = exit 2. Run: python3 tools/test_owner_script_2456.py"""
import importlib.util, json, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
S = HERE / "owner_scripts" / "2456_skill_build_session.py"
spec = importlib.util.spec_from_file_location("owner2456", S); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

def world(installed=True, repo_ok=True):
    t = Path(tempfile.mkdtemp(prefix="t2456-")); home, uh, repo = t / "priv", t / "user", t / "repo"
    (uh / ".claude" / "plugins").mkdir(parents=True); (uh / ".claude" / "plugins" / "installed_plugins.json").write_text(json.dumps({"plugins": {m.PLUGIN: [{}]} if installed else {}}), encoding="utf-8")
    (repo / ".claude").mkdir(parents=True)
    if repo_ok: (repo / ".claude" / "settings.json").write_text('{"x":1}', encoding="utf-8")
    (repo / ".claude" / "settings.local.json").write_text('{"enabledPlugins":{"%s":false}}' % m.PLUGIN, encoding="utf-8")
    return home, uh, repo

def snap(p): return {x.relative_to(p).as_posix(): x.read_bytes() for x in sorted(p.rglob("*")) if x.is_file()}
def run(w, **kw):
    home, uh, repo = w; lines = []
    rc = m.main(home=home, repo=repo, user_home=uh, claude=kw.pop("claude", "C:/fake/claude.exe"), out=lines.append, **kw); return rc, "\n".join(lines)

w = world(); before = snap(w[2]); rc, o = run(w, check=True); assert rc == 0 and "Nothing changed" in o and not w[0].exists() and snap(w[2]) == before, o
rc, o = run(w); assert rc == 0, o
home, uh, repo = w; d = home / "skill-build"
assert json.loads((d / "settings.json").read_text()) == {"enabledPlugins": {m.PLUGIN: True}}
cmdtxt = (d / "start-build-session.cmd").read_text(); assert "--settings" in cmdtxt and "settings.json" in cmdtxt and "claude.exe" in cmdtxt and "cd /d" in cmdtxt
assert snap(repo) == before, "the repo files must not change"
assert "Undo:" in o and m._py.python() + " " in o, o
# #5661: the python and the script of a printed line come from this machine's settings (_py), no fixed Windows path in the script
assert "C:/Users" not in S.read_text(encoding="utf-8")
rc, o = run(w); assert rc == 0 and "Already set up" in o
# an older copy is backed up, then restored by --undo
(d / "settings.json").write_text('{"older": true}', encoding="utf-8")
rc, o = run(w); assert rc == 0 and "Backup:" in o and list((home / "backups" / "2456_skill_build").glob("*/settings.json")), o
rc, o = run(w, undo=True, check=True); assert rc == 0 and "Nothing changed" in o and (d / "settings.json").exists()
rc, o = run(w, undo=True); assert rc == 0 and (d / "settings.json").read_text() == '{"older": true}' and snap(repo) == before, o      # the backed-up older copy is back
d2 = world(); rc, o = run(d2); rc, o = run(d2, undo=True); assert rc == 0 and not (d2[0] / "skill-build").exists(), o      # no older copy: the files are simply gone
rc, o = run(d2, undo=True); assert rc == 0 and "Nothing to undo" in o
# unexpected = nothing changed
for label, w2, kw in (("not installed", world(installed=False), {}), ("no claude", world(), {"claude": ""}), ("not the repo", world(repo_ok=False), {})):
    if label == "no claude":
        import shutil; real = shutil.which; shutil.which = lambda x: None
    rc, o = run(w2, **kw)
    if label == "no claude": shutil.which = real
    assert rc == 1 and "Nothing changed" in o and not w2[0].exists(), (label, o)
r = subprocess.run([sys.executable, "-B", str(S), "--definitely-not-a-flag"], capture_output=True, text=True, timeout=60); assert r.returncode == 2
print("ok #2456 skill build session script")
