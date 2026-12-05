"""#2251: the owner script sets governor_week_stop = 99 in config.local.toml (keeps the other keys, backs up first), --restore sets 97,
--check changes nothing, an unknown flag exits 2, an unexpected file = nothing changed. Run: python3 tools/test_owner_script_2251.py"""
import importlib.util, subprocess, sys, tempfile, tomllib
from pathlib import Path
HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "owner_scripts" / "2251_week_stop.py"
spec = importlib.util.spec_from_file_location("owner2251", SCRIPT)
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
LOCAL0 = 'game_checkout = "/g/game"\n\n[credit_review]\nenabled = true\n'
def repo(local=LOCAL0):
    t = Path(tempfile.mkdtemp(prefix="t2251-")); (t / "tools" / "runner").mkdir(parents=True)
    if local is not None: (t / S.LOCAL).write_text(local, encoding="utf-8")
    return t
def rd(t): return (t / S.LOCAL).read_text(encoding="utf-8")
bk = Path(tempfile.mkdtemp(prefix="bk2251-"))

t = repo()                                        # --check changes nothing (no file, no backup)
assert S.main(check=True, root=t, backup_dir=bk / "c") == 0 and rd(t) == LOCAL0 and not (bk / "c").exists()
assert S.main(root=t, backup_dir=bk / "a") == 0   # real run: 99, other keys kept, backup first
got = tomllib.loads(rd(t)); assert got == {"game_checkout": "/g/game", "credit_review": {"enabled": True}, "governor_week_stop": 99}, got
assert (bk / "a" / "config.local.toml").read_text(encoding="utf-8") == LOCAL0
assert S.main(root=t, backup_dir=bk / "b") == 0 and not (bk / "b").exists(), "second run: already done"
assert S.main(check=True, restore=True, root=t, backup_dir=bk / "d") == 0 and tomllib.loads(rd(t))["governor_week_stop"] == 99 and not (bk / "d").exists()
assert S.main(restore=True, root=t, backup_dir=bk / "r") == 0      # the step back: 97, in place, others kept
got = tomllib.loads(rd(t)); assert got["governor_week_stop"] == 97 and got["game_checkout"] == "/g/game" and got["credit_review"] == {"enabled": True}, got
assert rd(t).count("governor_week_stop") == 1
t = repo(None)                                    # no local file: created with just the key; undo = delete
assert S.main(root=t, backup_dir=bk / "n") == 0 and tomllib.loads(rd(t)) == {"governor_week_stop": 99}
for n, bad in enumerate(("[[[bad", "governor_week_stop = 5.5\n", '[x]\ngovernor_week_stop = 3\n', 'governor_week_stop = "97"\n')):   # unexpected: nothing changes, no backup
    t = repo(bad)
    if bad.startswith("[x]"): assert S.main(root=t, backup_dir=bk / f"z{n}") == 0; continue   # inside a table: a different key, the top-level one is added
    assert S.main(root=t, backup_dir=bk / f"z{n}") == 1 and rd(t) == bad and not (bk / f"z{n}").exists(), bad
assert S.main(root=Path(tempfile.mkdtemp()), backup_dir=bk / "z") in (0, 1)
t = repo(); r = lambda *f: subprocess.run([sys.executable, str(SCRIPT), *f], cwd=t, capture_output=True, text=True)
subprocess.run(["git", "init", "-q"], cwd=t, check=True)
assert r("--bogus").returncode == 2 and r("--check", "--bogus").returncode == 2 and rd(t) == LOCAL0
x = r("--check"); assert x.returncode == 0 and "Nothing changed" in x.stdout and rd(t) == LOCAL0, x.stdout + x.stderr
print("ok #2251 week stop owner script")
