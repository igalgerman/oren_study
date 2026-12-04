"""#2067: the owner script moves the one `game_checkout` edit of config.toml into the EXISTING config.local.toml (kept, appended to),
restores config.toml, --check changes nothing, an unknown flag exits 2, anything else = nothing changed; the mirror still reads game_checkout;
and the main checkout then fast-forwards (CODE OLD clears). Run: python3 tools/test_owner_script_2067.py"""
import importlib.util, subprocess, sys, tempfile, tomllib
from pathlib import Path
HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "owner_scripts" / "2067_game_checkout_key.py"
spec = importlib.util.spec_from_file_location("owner2067", SCRIPT)
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
sys.path.insert(0, str(HERE / "runner")); import localcfg

BASE = '# c\nremote_lanes = 6\n[credit_review]\nenabled = false\n'
EDIT = BASE.replace("remote_lanes", 'game_checkout = "/g/game"\nremote_lanes')
LOCAL0 = 'model = "opus"\n\n[credit_review]\nenabled = true\n'
def g(cwd, *a): return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout
def repo(work, local=LOCAL0):
    t = Path(tempfile.mkdtemp(prefix="t2067-")); (t / "tools" / "runner").mkdir(parents=True)
    g(t, "init", "-q", "-b", "main"); g(t, "config", "user.email", "t@example.invalid"); g(t, "config", "user.name", "t")
    (t / S.CFG).write_text(BASE, encoding="utf-8"); g(t, "add", "."); g(t, "commit", "-q", "-m", "i")
    (t / S.CFG).write_text(work, encoding="utf-8")
    if local is not None: (t / S.LOCAL).write_text(local, encoding="utf-8")
    return t
bk = Path(tempfile.mkdtemp(prefix="bk2067-")) / "b"

# --check changes nothing (no file, no backup)
t = repo(EDIT)
assert S.main(check=True, root=t, backup_dir=bk) == 0 and (t / S.CFG).read_text(encoding="utf-8") == EDIT and (t / S.LOCAL).read_text(encoding="utf-8") == LOCAL0 and not bk.exists()
# real run: existing local file kept and appended to, both backed up, config.toml clean, mirror still reads game_checkout
assert S.main(root=t, backup_dir=bk) == 0
assert (bk / "config.toml").read_text(encoding="utf-8") == EDIT and (bk / "config.local.toml").read_text(encoding="utf-8") == LOCAL0
assert g(t, "status", "--porcelain").strip() == "?? tools/runner/config.local.toml"
got = tomllib.loads((t / S.LOCAL).read_text(encoding="utf-8")); assert got["model"] == "opus" and got["credit_review"] == {"enabled": True} and got["game_checkout"] == "/g/game", got
cfgv = localcfg.load(t / "tools" / "runner")
assert cfgv["game_checkout"] == "/g/game" and cfgv["model"] == "opus" and cfgv["remote_lanes"] == 6, cfgv
assert S.main(root=t, backup_dir=bk.parent / "bk2") == 0 and not (bk.parent / "bk2").exists(), "second run: already done"
# the key already in the local file with the same value: only config.toml is restored
t = repo(EDIT, 'game_checkout = "/g/game"\n'); assert S.main(root=t, backup_dir=bk.parent / "b3") == 0 and g(t, "diff", "--stat").strip() == ""
# nothing changed: another edit, a different local value, an unparsable local file
for work, local in ((EDIT + "x = 1\n", LOCAL0), (EDIT.replace("= 6", "= 7"), LOCAL0), (EDIT, 'game_checkout = "/other"\n'), (EDIT, "[[[bad")):
    t = repo(work, local); n = bk.parent / "none"
    assert S.main(root=t, backup_dir=n) == 1 and (t / S.CFG).read_text(encoding="utf-8") == work and (t / S.LOCAL).read_text(encoding="utf-8") == local and not n.exists(), (work, local)
# no local file yet: it is created, nothing else
t = repo(EDIT, None); assert S.main(root=t, backup_dir=bk.parent / "b4") == 0 and tomllib.loads((t / S.LOCAL).read_text(encoding="utf-8")) == {"game_checkout": "/g/game"}

# as a command: unknown flag exits 2 and changes nothing; --check exits 0
t = repo(EDIT)
r = subprocess.run([sys.executable, str(SCRIPT), "--bogus"], cwd=t, capture_output=True, text=True)
assert r.returncode == 2 and (t / S.CFG).read_text(encoding="utf-8") == EDIT and (t / S.LOCAL).read_text(encoding="utf-8") == LOCAL0
r = subprocess.run([sys.executable, str(SCRIPT), "--check"], cwd=t, capture_output=True, text=True)
assert r.returncode == 0 and "Nothing changed" in r.stdout and (t / S.CFG).read_text(encoding="utf-8") == EDIT, r.stdout + r.stderr
src = SCRIPT.read_text(encoding="utf-8"); assert "Undo" in src and "--check" in src

# the PC checkout is behind and carries the edit: after the script main fast-forwards
import os, shutil
w = Path(tempfile.mkdtemp(prefix="t2067ff-")); origin = w / "origin.git"; pc = w / "pc"
g(w, "init", "-q", "--bare", "-b", "main", str(origin)); g(w, "clone", "-q", str(origin), str(pc))
for d in (pc,): g(d, "config", "user.email", "t@example.invalid"); g(d, "config", "user.name", "t")
(pc / "tools" / "runner").mkdir(parents=True); (pc / S.CFG).write_text(BASE, encoding="utf-8")
g(pc, "add", "."); g(pc, "commit", "-q", "-m", "i"); g(pc, "push", "-q", "origin", "main")
up = w / "up"; g(w, "clone", "-q", str(origin), str(up)); g(up, "config", "user.email", "t@example.invalid"); g(up, "config", "user.name", "t")
(up / "f.txt").write_text("x"); g(up, "add", "."); g(up, "commit", "-q", "-m", "n"); g(up, "push", "-q", "origin", "main")
(pc / S.CFG).write_text(EDIT, encoding="utf-8"); (pc / S.LOCAL).write_text(LOCAL0, encoding="utf-8"); g(pc, "fetch", "-q", "origin")
r = subprocess.run([sys.executable, str(SCRIPT)], cwd=pc, capture_output=True, text=True, env={**os.environ, "OREN_HOME": str(w / "home")})
assert r.returncode == 0 and "Done." in r.stdout, r.stdout + r.stderr
assert subprocess.run(["git", "merge", "--ff-only", "origin/main"], cwd=pc, capture_output=True).returncode == 0 and (pc / "f.txt").is_file()
assert localcfg.load(pc / "tools" / "runner")["game_checkout"] == "/g/game"
print("test_owner_script_2067: ok")
