"""#2547: run_all_night.py with a fake scripts folder: check table, stop on failed check, one y/n, order, stop at first failure, undo reverses all.
Run: python3 tools/test_run_all_night.py"""
import json, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / "owner_scripts")); import run_all_night as R

def setup(fail_check=None, fail_apply=None):
    t = Path(tempfile.mkdtemp(prefix="t2547-")); sd = t / "scripts"; sd.mkdir(); root = t / "repo"; (root / "tools/runner").mkdir(parents=True); home = t / "home"; home.mkdir()
    (root / "CLAUDE.md").write_text("orig\n", encoding="utf-8")
    for n in ("1", "2", "3"):
        (sd / f"{n}_x.py").write_text(
            "import sys,os\nfrom pathlib import Path\n"
            f"if '--check' in sys.argv: sys.exit({1 if fail_check == n else 0})\n"
            f"Path('CLAUDE.md').write_text('changed by {n}\\n'); Path('tools/runner/config.local.toml').write_text('x')\n"
            f"print('Done. Undo: copy back'); open(os.environ['OREN_HOME']+'/log','a').write('{n}');sys.exit({1 if fail_apply == n else 0})\n", encoding="utf-8")
    return t, sd, root, home

def go(t, sd, root, home, answer="y", check=False):
    asked = []; ran = []
    def run(p, flags, cwd, env=None):
        ran.append((p.name, tuple(flags))); return R.run_script(p, flags, cwd, env)
    rc = R.main(check=check, root=root, scripts_dir=sd, order=["1", "2", "3"], home=home, backup_root=t / "bak", ask=lambda q: asked.append(q) or answer, run=run)
    return rc, asked, ran

# all ok: checks first (table), ONE question, apply in order, one backup folder
t, sd, root, home = setup(); rc, asked, ran = go(t, sd, root, home)
assert rc == 0 and len(asked) == 1, (rc, asked)
assert ran == [("1_x.py", ("--check",)), ("2_x.py", ("--check",)), ("3_x.py", ("--check",)), ("1_x.py", ()), ("2_x.py", ()), ("3_x.py", ())], ran
folders = list((t / "bak").glob("night-*")); assert len(folders) == 1
assert (folders[0] / "scripts" / "log").read_text() == "123"          # order + all script backups go in the one folder
assert (root / "CLAUDE.md").read_text() == "changed by 3\n" and (root / "tools/runner/config.local.toml").exists()
# one undo reverses all
assert R.undo(folders[0]) == 0
assert (root / "CLAUDE.md").read_text() == "orig\n" and not (root / "tools/runner/config.local.toml").exists()
assert R.undo(t) == 1

# failed check: stop, no question, nothing changed
t, sd, root, home = setup(fail_check="2"); rc, asked, ran = go(t, sd, root, home)
assert rc == 1 and asked == [] and all(f == ("--check",) for _, f in ran) and (root / "CLAUDE.md").read_text() == "orig\n" and not (t / "bak").exists()
# answer n: nothing changed
t, sd, root, home = setup(); rc, asked, ran = go(t, sd, root, home, answer="n")
assert rc == 1 and len(asked) == 1 and (root / "CLAUDE.md").read_text() == "orig\n" and not (t / "bak").exists()
# --check: no question, no backup
t, sd, root, home = setup(); rc, asked, ran = go(t, sd, root, home, check=True)
assert rc == 0 and asked == [] and not (t / "bak").exists() and (root / "CLAUDE.md").read_text() == "orig\n"
# stop at first failure: 3 never runs, applied list in the manifest, undo still works
t, sd, root, home = setup(fail_apply="2"); rc, asked, ran = go(t, sd, root, home)
assert rc == 2 and ("3_x.py", ()) not in ran
f = next((t / "bak").glob("night-*")); assert json.loads((f / "manifest.json").read_text())["applied"] == ["1_x.py"]
R.undo(f); assert (root / "CLAUDE.md").read_text() == "orig\n"
# real list: every script of ORDER exists, none of the left-out ones is in it
for n in R.ORDER: assert R.find(R.HERE, n), n
assert not set(R.ORDER) & {"2240", "2415", "2091", "1881", "2456", "2251"}
assert R.ORDER == ["2422", "2425", "2055", "1732", "1890", "1837", "2067", "1858"]
print("ok #2547 run_all_night")
