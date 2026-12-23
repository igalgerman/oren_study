# Tests for #5284: each commit is fetched once, main at most once per 60 s, `startup.py state` reads the startable count from the watchdog's snapshot.
# python3 tools/runner/test_5284_state_fetch.py
import json, os, subprocess, sys, tempfile, time
os.environ["OREN_TEST"] = "1"   # guard: set before importing runner modules
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-5284-")
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import runner as R, runner_resume as RR, startup as S

base = Path(tempfile.mkdtemp(prefix="fetch-"))
def G(cwd, *a):
    p = subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True); assert p.returncode == 0, (a, p.stdout, p.stderr); return p.stdout.strip()
G(base, "init", "-q", "-b", "main", "origin"); origin = base / "origin"
for c in ("user.email t@t", "user.name t"): G(origin, "config", *c.split())
def commit(msg, name, text):
    (origin / name).write_text(text, encoding="utf-8", newline="\n"); G(origin, "add", "-A"); G(origin, "commit", "-qm", msg); return G(origin, "rev-parse", "HEAD")
commit("m0", "a.txt", "1\n")
G(origin, "checkout", "-qb", "lane/1"); commit("lane", "b.txt", "2\n")
G(base, "clone", "-q", str(origin), "runner")
HEAD = commit("not yet seen", "b.txt", "3\n")
R.mech_root = lambda: (base / "runner", "")

fetches, real_run = [], R.run
def run(cmd, *a, **kw):
    if cmd[:2] == ["git", "fetch"]: fetches.append(cmd[3:])
    return real_run(cmd, *a, **kw)
R.run = run
clock = [1000.0]
R.time.monotonic = lambda: clock[0]

# 1. main at most once per 60 s; a commit that is here is never fetched again
def ask(): return RR._head_carries("VERDICT: PASS", "2000-01-01T00:00:00Z", HEAD)      # a "no", which is not kept: worked out again at every call
for _ in range(4): assert ask() is False
assert fetches == [["origin", "main", HEAD]], fetches
clock[0] += 59; ask(); assert len(fetches) == 1, fetches
clock[0] += 2; ask(); assert fetches[1:] == [["origin", "main"]], fetches      # 61 s later: main again, the commit not
G(origin, "checkout", "-q", "lane/1"); NEW = commit("a newer head", "b.txt", "4\n")
RR._head_carries("VERDICT: PASS", "2000-01-01T00:00:00Z", NEW)
assert fetches[2:] == [["origin", NEW]], fetches      # a commit that is not here is fetched, main (just fetched) is not
print("ok #5284 main once per 60 s, a commit once")

# 2. the merge step fetches main itself, whatever the 60 s say
G(origin, "checkout", "-q", "main"); MOVED = commit("main moves", "c.txt", "m\n")
fetches.clear()
R.gh = lambda *a, **kw: (0, json.dumps({"headRefOid": NEW}))
R.carry_main_moves(1, "lane/1", str(base / "runner"), HEAD)
assert fetches == [["origin", "main", "lane/1"]] and G(base / "runner", "rev-parse", "origin/main") == MOVED, fetches
print("ok #5284 the merge step sees a fresh main")

# 3. state: the startable count comes from the watchdog's working.json, with its age; no git fetch
R.run = real_run
runs = Path(tempfile.mkdtemp(prefix="state-"))
(runs / "governor.json").write_text(json.dumps({"lanes": 2, "stop": False}), encoding="utf-8")
cache = {"prs": [{"number": 7, "state": "OPEN", "title": "A PR", "body": "Fixes #5", "headRefName": "lane/5", "headRefOid": HEAD, "labels": [], "commits": [],
                  "comments": [{"body": "head abc\nVERDICT: PASS", "createdAt": "2000-01-01T00:00:00Z", "author": {"login": "igalgerman"}}]}],
         "open": [{"number": 5, "title": "x", "body": "", "labels": [{"name": "ready-for-agent"}, {"name": "pack"}]}]}
real_popen = subprocess.Popen
class Popen(real_popen):
    def __init__(self, cmd, *a, **kw):
        assert "fetch" not in cmd, f"state started {cmd}"
        fetched.append(cmd); super().__init__(cmd, *a, **kw)
fetched = []; subprocess.Popen = Popen
fetches.clear(); R.run = run
def state(): return S.live_state(cache, gh=lambda *a: (1, ""), runs=runs)
def snap(age): (runs / "working.json").write_text(json.dumps({"at": time.time() - age, "n": 0, "labels": [], "ready": 3, "ready_nums": [5, 8, 9]}), encoding="utf-8")
snap(40); t = state(); assert "3 startable (watchdog count, 40 s old)" in t, t
snap(900); t = state(); assert "startable unknown (watchdog count 15 min old)" in t, t
(runs / "working.json").unlink(); t = state(); assert "startable unknown (no watchdog count)" in t, t
assert fetches == [], fetches
print("ok #5284 state reads the watchdog's count and fetches nothing")
