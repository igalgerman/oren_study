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
    dead = ["qwin_fails.json", "telegram_state.json", "pc_alarm.1.json", "remote_refused.cleared-1.json", "integrate-12.log",
            "credit_job_old.json", "gh_limited.1.tmp", "queue.json.bak", "pregen.2.log", "dashboard-old.html"]
    for n in dead: mk(runs, n, 10)
    live = ["remote_refused.json", "gh_budget.json", "pass.lock", "usage_sessions.jsonl"] + sorted(S.LIVE)   # credit_jobs.json etc. must survive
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
mk(runs, "dashboard-old.html", 0, "newer")
rc, o = run(runs, home, restore=zips[0]); assert rc == 0 and sorted(names(runs)) == sorted(live + dead), o
assert (runs / "dashboard-old.html").read_text() == "newer", "restore overwrote a file"
# refuses while the watchdog holds its lock (live pid): nothing changes
runs, home, dead, live = setup(); (runs / "watchdog.lock").write_text("4242\nwatchdog loop\n1")
lines = []; rc = S.main(runs=runs, home=home, now=NOW, out=lines.append, alive=lambda pid: pid == 4242)
assert rc == 1 and "watchdog" in "\n".join(lines) and all((runs / n).exists() for n in dead) and not list(home.rglob("*.zip"))
# a stale lock (dead pid) does not block
rc, o = run(runs, home, check=True); assert rc == 0, o
# refuses when any listed file changed in the last 3 days
mk(runs, "pregen.2.log", 1); before = names(runs)
rc, o = run(runs, home); assert rc == 1 and "changed in the last 3 days" in o and names(runs) == before and not list(home.rglob("*.zip")), o
rc, o = run(runs, home, check=True); assert rc == 1, o
# restore refuses a zip entry that would leave the folder
bad = home / "bad.zip"
with zipfile.ZipFile(bad, "w") as z: z.writestr("../evil.txt", "x")
rc, o = run(runs, home, restore=bad); assert rc == 1 and not (runs.parent / "evil.txt").exists(), o
# a fresh LIVE file (pregen.log, dashboard.html written today) never makes the run refuse and is never removed
runs, home, dead, live = setup(); mk(runs, "pregen.log", 0); mk(runs, "dashboard.html", 0); mk(runs, "credit_jobs.json", 0)
rc, o = run(runs, home); assert rc == 0 and names(runs) == sorted(live), (o, names(runs))
# every .runs name the live runner code writes that a dead pattern matches is in LIVE (a new live writer fails here)
import fnmatch, re
def runs_names(src):
    """.runs file names a source writes: `RUNS / "x"`, `RUNS / f"x_{n}.log"` and `RUNS.joinpath("x")` (#4954); an f-string part {..} becomes 0."""
    found = re.findall(r'(?:RUNS|runs)\)?(?:\s*/\s*|\.joinpath\(\s*)f?"([^"]+)"', src)
    return {re.sub(r"\{[^}]*\}", "0", n) for n in found}
# #4954 note 2: the drift check also sees f-string names and Path.joinpath(...)
assert runs_names('p = RUNS / f"pregen_{n}.log"') == {"pregen_0.log"}, runs_names('p = RUNS / f"pregen_{n}.log"')
assert runs_names('p = RUNS.joinpath("telegram.json")') == {"telegram.json"}
assert runs_names('p = (runs).joinpath(f"qwin_fails{i}.json")') == {"qwin_fails0.json"}
written = set()
for f in list((HERE / "runner").glob("*.py")) + list(HERE.glob("*.py")):
    if f.name.startswith("test_"): continue
    written |= runs_names(f.read_text(encoding="utf-8"))
assert len(written) > 50, len(written)
hit = {n for n in written if any(fnmatch.fnmatch(n, g) for g in S.PATTERNS)}
assert hit <= S.LIVE and "credit_jobs.json" in hit, hit - S.LIVE
# #4954 note 1: the zip check holds under `python -O` (an assert would be dropped there): a bad zip removes nothing
probe = """import importlib.util, os, sys, zipfile, tempfile
from pathlib import Path
s = importlib.util.spec_from_file_location("o", sys.argv[1]); S = importlib.util.module_from_spec(s); s.loader.exec_module(S)
runs = Path(tempfile.mkdtemp()); home = Path(tempfile.mkdtemp()); p = runs / "telegram.json"; p.write_text("x"); os.utime(p, (9 * 10**8, 9 * 10**8))
zipfile.ZipFile.testzip = lambda self: "telegram.json"
rc = S.main(runs=runs, home=home, now=10**9, out=print, alive=lambda pid: False)
print("RC", rc, "LEFT", p.exists(), "ZIPS", len(list(home.rglob("*.zip"))))"""
r = subprocess.run([sys.executable, "-O", "-c", probe, str(SCRIPT)], capture_output=True, text=True)
assert "RC 1 LEFT True ZIPS 0" in r.stdout and "backup failed" in r.stdout, (r.stdout, r.stderr)
# #4954 note 3: --restore into a missing .runs folder creates it (no traceback)
runs, home, dead, live = setup(); run(runs, home); zp = list(home.rglob("*.zip"))[0]
gone = runs.parent / ("missing-runs-" + runs.name)
rc, o = run(gone, home, restore=zp); assert rc == 0 and sorted(p.name for p in gone.iterdir()) == sorted(dead), o
# #4954 note 4: the owner to-do card has no hard-coded python path: its step is ONE_COMMAND (owner_run.one_command -> _py.cmd, #2431)
import json
card = [x for x in json.loads((HERE / "runner" / "owner_todo_seed.json").read_text(encoding="utf-8")) if x.get("issue") == 3382][0]
assert "ONE_COMMAND:3382" in card["steps_he"] and not any("python" in x for x in card["steps_he"]), card["steps_he"]
# an unknown flag exits 2 before any change
r = subprocess.run([sys.executable, str(SCRIPT), "--bogus"], capture_output=True, text=True); assert r.returncode == 2, r
print("ok #3382")
