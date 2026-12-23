"""#3765: owner script sets governor_week_stop = 100 in config.local.toml (backs up first, keeps other keys), --check changes nothing,
unknown flag exits 2, an unexpected file = nothing changed, it names what still stops before 100. Run: python3 tools/test_owner_script_3765.py"""
import importlib.util, json, subprocess, sys, tempfile, tomllib
from pathlib import Path
HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "owner_scripts" / "3765_week_stop_100.py"
spec = importlib.util.spec_from_file_location("owner3765", SCRIPT)
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
LOCAL0 = 'game_checkout = "/g/game"\ngovernor_week_stop = 99\n\n[credit_review]\nenabled = true\n'
def repo(local=LOCAL0):
    t = Path(tempfile.mkdtemp(prefix="t3765-")); (t / "tools" / "runner").mkdir(parents=True)
    if local is not None: (t / S.LOCAL).write_text(local, encoding="utf-8")
    return t
def rd(t): return (t / S.LOCAL).read_text(encoding="utf-8")
bk = Path(tempfile.mkdtemp(prefix="bk3765-"))
t = repo()
assert S.main(check=True, root=t, backup_dir=bk / "c") == 0 and rd(t) == LOCAL0 and not (bk / "c").exists()
assert S.main(root=t, backup_dir=bk / "a") == 0
assert tomllib.loads(rd(t)) == {"game_checkout": "/g/game", "credit_review": {"enabled": True}, "governor_week_stop": 100}
assert (bk / "a" / "config.local.toml").read_text(encoding="utf-8") == LOCAL0
assert S.main(root=t, backup_dir=bk / "b") == 0 and not (bk / "b").exists(), "second run: already done"
t = repo(None); assert S.main(root=t, backup_dir=bk / "n") == 0 and tomllib.loads(rd(t)) == {"governor_week_stop": 100}
for n, bad in enumerate(("[[[bad", "governor_week_stop = 5.5\n", 'governor_week_stop = "97"\n')):
    t = repo(bad); assert S.main(root=t, backup_dir=bk / f"z{n}") == 1 and rd(t) == bad and not (bk / f"z{n}").exists(), bad
t = repo(); r = lambda *f: subprocess.run([sys.executable, str(SCRIPT), *f], cwd=t, capture_output=True, text=True)
subprocess.run(["git", "init", "-q"], cwd=t, check=True)
assert r("--bogus").returncode == 2 and r("--restore").returncode == 2 and rd(t) == LOCAL0
x = r("--check"); assert x.returncode == 0 and "Nothing changed" in x.stdout and rd(t) == LOCAL0, x.stdout + x.stderr
assert "99" in x.stdout and "week_end_free_h" in x.stdout, "must say what still stops before 100"
import sys as _sys; _sys.path.insert(0, str(HERE / "owner_scripts")); from _registry import load as _load_registry   # #5281: one file per script
reg = {e["id"]: e for e in _load_registry(HERE / "owner_scripts" / "registry")}
assert reg["3765"]["file"] == "3765_week_stop_100.py" and reg["3765"]["status"] == "pending", "registered"
assert reg["2251"]["status"] == "done", "2251 superseded: the owner does not run it or --restore"
print("ok #3765 week stop 100 owner script")
