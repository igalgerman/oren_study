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
import ast, fnmatch, json, re
def written_names(text):
    """#4954: the .runs names a source writes: RUNS / "x", RUNS / f"x", single quotes, and .joinpath("x")."""
    return set(re.findall(r"""(?:RUNS|runs)\)?\s*/\s*f?["']([^"'{]+)["']""", text)) | set(re.findall(r"""(?:RUNS|runs)\)?\.joinpath\(\s*f?["']([^"'{]+)["']""", text))
assert written_names('RUNS / f"a{n}.json"') == set() and written_names("runs / 'b.bak'") == {"b.bak"} and written_names('RUNS.joinpath("c.bak")') == {"c.bak"} and written_names('(RUNS) / "d.tmp"') == {"d.tmp"}, "drift regex"
written = set()
for f in list((HERE / "runner").glob("*.py")) + list(HERE.glob("*.py")):
    if f.name.startswith("test_"): continue
    written |= written_names(f.read_text(encoding="utf-8"))
assert len(written) > 50, len(written)
hit = {n for n in written if any(fnmatch.fnmatch(n, g) for g in S.PATTERNS)}
assert hit <= S.LIVE and "credit_jobs.json" in hit, hit - S.LIVE
# #4954 note 1: no assert statement in the script (python -O drops them)
assert not [n for n in ast.walk(ast.parse(SCRIPT.read_text(encoding="utf-8"))) if isinstance(n, ast.Assert)], "assert in script"
# #4954 note 3: --restore into a missing .runs folder: a clear message, exit 1, no traceback
rc, o = run(Path(tempfile.mkdtemp()) / "nope", home, restore=zips[0]); assert rc == 1 and "No .runs folder" in o, (rc, o)
# #4954 note 4: the owner to-do card has no hard-coded python path (the one command comes from ONE_COMMAND:3382)
seed = json.loads((HERE / "runner" / "owner_todo_seed.json").read_text(encoding="utf-8"))
card = [c for c in seed if c.get("slug") == "clear-dead-runs-3382"][0]
assert "ONE_COMMAND:3382" in card["steps_he"] and not any("python" in x.lower() for x in card["steps_he"]), card["steps_he"]
# an unknown flag exits 2 before any change
r = subprocess.run([sys.executable, str(SCRIPT), "--bogus"], capture_output=True, text=True); assert r.returncode == 2, r
print("ok #3382")
