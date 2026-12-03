"""#1837: the owner script moves the owner's config.toml edits to config.local.toml: backup first, changes nothing when unexpected,
verifies the merge, --check changes nothing; and the runner then reads the local value (end to end, temp repo).
Run: python3 tools/test_owner_script_1837.py"""
import importlib.util, subprocess, sys, tempfile, tomllib
from pathlib import Path
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("owner1837", HERE / "owner_scripts" / "1837_config_local.py")
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
sys.path.insert(0, str(HERE / "runner")); import localcfg

BASE = '# c\nmodel = "sonnet"\nremote_lanes = 6\n[credit_review]\nenabled = false   # owner switch\nautoreload_off_confirmed = false\nmax_turns = 60\n'
def g(cwd, *a): return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout
def repo(work_text):
    t = Path(tempfile.mkdtemp(prefix="t1837-")); (t / "tools" / "runner").mkdir(parents=True)
    g(t, "init", "-q", "-b", "main"); g(t, "config", "user.email", "t@example.invalid"); g(t, "config", "user.name", "t")
    (t / S.CFG).write_text(BASE, encoding="utf-8"); g(t, "add", "."); g(t, "commit", "-q", "-m", "i")
    (t / S.CFG).write_text(work_text, encoding="utf-8"); return t
EDIT = BASE.replace("enabled = false", "enabled = true").replace("autoreload_off_confirmed = false", "autoreload_off_confirmed = true")

# --check changes nothing and names the values
t = repo(EDIT); bk = Path(tempfile.mkdtemp(prefix="bk1837-")) / "b"
assert S.main(check=True, root=t, backup_dir=bk) == 0 and (t / S.CFG).read_text(encoding="utf-8") == EDIT and not (t / S.LOCAL).exists() and not bk.exists()
# real run: backup, local file, clean config.toml, same merged config
assert S.main(root=t, backup_dir=bk) == 0
assert (bk / "config.toml").read_text(encoding="utf-8") == EDIT, "backup has the owner's edited file"
assert g(t, "status", "--porcelain").strip() == "?? tools/runner/config.local.toml", g(t, "status", "--porcelain")
assert tomllib.loads((t / S.CFG).read_text(encoding="utf-8")) == tomllib.loads(BASE)
assert localcfg.load(t / "tools" / "runner") == tomllib.loads(EDIT), "the runner's view equals the owner's old config"
assert S.main(root=t, backup_dir=bk.parent / "bk2") == 0 and not (bk.parent / "bk2").exists(), "second run: already done, no backup"
# unexpected: a new key, a new table, an existing local file -> nothing changed
for bad in (EDIT + "new_key = 1\n", BASE.replace('remote_lanes = 6\n', "")):
    t = repo(bad); assert S.main(root=t, backup_dir=bk.parent / "x") == 1 and (t / S.CFG).read_text(encoding="utf-8") == bad and not (t / S.LOCAL).exists() and not (bk.parent / "x").exists(), bad
t = repo(EDIT); (t / S.LOCAL).write_text("a = 1\n", encoding="utf-8")
assert S.main(root=t, backup_dir=bk.parent / "x") == 1 and (t / S.CFG).read_text(encoding="utf-8") == EDIT and (t / S.LOCAL).read_text(encoding="utf-8") == "a = 1\n"
# a top-level value and a string with quotes survive the round trip
t = repo(BASE.replace('model = "sonnet"', 'model = "opus \\"x\\""').replace("remote_lanes = 6", "remote_lanes = 3"))
assert S.main(root=t, backup_dir=bk.parent / "x") == 0 and localcfg.load(t / "tools" / "runner")["model"] == 'opus "x"' and localcfg.load(t / "tools" / "runner")["remote_lanes"] == 3

# #1837 review: the PC checkout is BEHIND (no script in its tree). The owner fetches a copy OUTSIDE the repo (the to-do steps) and runs it
# in the repo folder: it fixes THAT checkout (git rev-parse in the current folder, not the copy's location), and main then fast-forwards.
import os, json, shutil
w = Path(tempfile.mkdtemp(prefix="t1837ff-")); origin = w / "origin.git"; pc = w / "pc"
g(w, "init", "-q", "--bare", "-b", "main", str(origin)); g(w, "clone", "-q", str(origin), str(pc))
g(pc, "config", "user.email", "t@example.invalid"); g(pc, "config", "user.name", "t"); (pc / "tools" / "runner").mkdir(parents=True)
(pc / S.CFG).write_text(BASE, encoding="utf-8"); g(pc, "add", "."); g(pc, "commit", "-q", "-m", "i"); g(pc, "push", "-q", "origin", "main")
up = w / "up"; g(w, "clone", "-q", str(origin), str(up)); g(up, "config", "user.email", "t@example.invalid"); g(up, "config", "user.name", "t")
(up / "tools" / "owner_scripts").mkdir(parents=True); shutil.copy(HERE / "owner_scripts" / "1837_config_local.py", up / "tools" / "owner_scripts" / "1837_config_local.py")
(up / ".gitignore").write_text("tools/runner/config.local.toml\n"); g(up, "add", "."); g(up, "commit", "-q", "-m", "script"); g(up, "push", "-q", "origin", "main")
(pc / S.CFG).write_text(EDIT, encoding="utf-8")                                                    # the owner's edit: the PC cannot fast-forward
g(pc, "fetch", "-q", "origin")
assert not (pc / "tools" / "owner_scripts").exists(), "the behind checkout has no script"
copy = w / "1837.py"; copy.write_bytes(subprocess.run(["git", "show", "origin/main:tools/owner_scripts/1837_config_local.py"], cwd=pc, capture_output=True, check=True).stdout)
env = {**os.environ, "OREN_HOME": str(w / "home")}
def own(*a, cwd): return subprocess.run([sys.executable, str(copy), *a], cwd=cwd, capture_output=True, text=True, env=env)
r = own("--check", cwd=pc)
assert r.returncode == 0 and f"Checkout: {pc}" in r.stdout and "moves: credit_review" in r.stdout and (pc / S.CFG).read_text(encoding="utf-8") == EDIT, r.stdout + r.stderr
r = own(cwd=w)                                                                                     # not inside a repo: nothing changed, says so
assert r.returncode == 1 and "not inside the repo" in r.stdout and not (w / "home").exists(), r.stdout
r = own("--bogus", cwd=pc); assert r.returncode == 2 and (pc / S.CFG).read_text(encoding="utf-8") == EDIT, "unknown flag: exit 2, nothing changed"
r = own(cwd=pc / "tools")                                                                          # a subfolder of the repo works too
assert r.returncode == 0 and "Done." in r.stdout, r.stdout + r.stderr
assert localcfg.load(pc / "tools" / "runner") == tomllib.loads(EDIT)
assert subprocess.run(["git", "merge", "--ff-only", "origin/main"], cwd=pc, capture_output=True).returncode == 0, "main fast-forwards after the move"
assert (pc / "tools" / "owner_scripts" / "1837_config_local.py").is_file() and g(pc, "status", "--porcelain").strip() == ""
r = own(cwd=pc); assert r.returncode == 0 and "Already done" in r.stdout and f"Checkout: {pc}" in r.stdout, r.stdout
print("test_owner_script_1837: ok")
