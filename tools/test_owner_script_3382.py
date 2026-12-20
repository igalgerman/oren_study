"""#3382: owner script that clears dead state files in the runner's .runs folder, with a zip backup. A temp .runs + temp home, no real files.
Run: python3 tools/test_owner_script_3382.py"""
import importlib.util, os, subprocess, sys, tempfile, time, zipfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "owner_scripts" / "3382_clear_dead_runs.py"
s = importlib.util.spec_from_file_location("o3382", SCRIPT); S = importlib.util.module_from_spec(s); s.loader.exec_module(S)
DAY = 86400; NOW = 1_800_000_000

def mk(runs, name, age_days, body="secret-content"):
    p = runs / name; p.write_text(body, encoding="utf-8"); t = NOW - age_days * DAY; os.utime(p, (t, t)); return p
def setup():
    runs = Path(tempfile.mkdtemp()); home = Path(tempfile.mkdtemp())
    dead = ["qwin_fails.json", "telegram_state.json", "pc_alarm.json", "remote_refused.cleared-1.json", "pregen.log", "integrate-12.log", "dashboard.html",
            "credit_job_old.json", "gh_limited.1.tmp", "queue.json.bak"]
    for n in dead: mk(runs, n, 10)
    live = ["remote_refused.json", "gh_budget.json", "pass.lock", "usage_sessions.jsonl"]
    for n in live: mk(runs, n, 10)
    return runs, home, dead, live
def run(runs, home, **kw):
    lines = []; rc = S.main(runs=runs, home=home, now=NOW, out=lines.append, alive=lambda pid: False, **kw); return rc, "\n".join(lines)
def names(runs): return sorted(p.name for p in runs.iterdir())

runs, home, dead, live = setup(); before = names(runs)
# --check: lists each dead file with age and size, never content, changes nothing (no file removed, no zip)
rc, o = run(runs, home, check=True)
assert rc == 0 and names(runs) == before and not list(home.rglob("*")), o
assert all(n in o for n in dead) and not any(n in o for n in live) and "10.0 d" in o and "secret-content" not in o, o
# real run: zip first, then remove only the dead files
rc, o = run(runs, home)
zips = list(home.rglob("*.zip")); assert rc == 0 and len(zips) == 1 and names(runs) == sorted(live), (o, names(runs))
assert sorted(zipfile.ZipFile(zips[0]).namelist()) == sorted(dead) and "secret-content" not in o and "--restore" in o, o
# --check afterwards: the list is empty (the done check)
rc, o = run(runs, home, check=True); assert rc == 0 and "No dead files" in o, o
# --restore puts everything back, never overwrites an existing file
mk(runs, "dashboard.html", 0, "newer")
rc, o = run(runs, home, restore=zips[0]); assert rc == 0 and sorted(names(runs)) == sorted(live + dead), o
assert (runs / "dashboard.html").read_text() == "newer", "restore overwrote a file"
# refuses while the watchdog holds its lock (live pid): nothing changes
runs, home, dead, live = setup(); (runs / "watchdog.lock").write_text("4242\nwatchdog loop\n1")
lines = []; rc = S.main(runs=runs, home=home, now=NOW, out=lines.append, alive=lambda pid: pid == 4242)
assert rc == 1 and "watchdog" in "\n".join(lines) and all((runs / n).exists() for n in dead) and not list(home.rglob("*.zip"))
# a stale lock (dead pid) does not block
rc, o = run(runs, home, check=True); assert rc == 0, o
# refuses when any listed file changed in the last 3 days
mk(runs, "pregen.log", 1); before = names(runs)
rc, o = run(runs, home); assert rc == 1 and "changed in the last 3 days" in o and names(runs) == before and not list(home.rglob("*.zip")), o
rc, o = run(runs, home, check=True); assert rc == 1, o
# restore refuses a zip entry that would leave the folder
bad = home / "bad.zip"
with zipfile.ZipFile(bad, "w") as z: z.writestr("../evil.txt", "x")
rc, o = run(runs, home, restore=bad); assert rc == 1 and not (runs.parent / "evil.txt").exists(), o
# an unknown flag exits 2 before any change
r = subprocess.run([sys.executable, str(SCRIPT), "--bogus"], capture_output=True, text=True); assert r.returncode == 2, r
print("ok #3382")
