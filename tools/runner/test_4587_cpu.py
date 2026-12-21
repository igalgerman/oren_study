"""#4587 fix round 2: topics_tick (main watchdog loop) spent 12-43 s of pure Python per pass in eta.speed: cycle_time scanned the WHOLE
event list once per merged issue (to find that issue's start lane), twice (core + pack). The loop thread holds the GIL meanwhile, so every
other step running at that time (answers_tick, conflicts_tick, the tail groups) slowed down too.
Proof here: speed() walks the event list a fixed number of times, however many issues merged (it walked it 2 x merged-issues times),
and gives the same numbers. Run: python3 tools/runner/test_4587_cpu.py"""
import sys, os, tempfile; from pathlib import Path
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import eta as E

class Counted(list):
    """an event list that counts how often it is walked from the start"""
    walks = 0
    def __iter__(self):
        Counted.walks += 1
        return super().__iter__()

H = 3600; NOW = 1000 * H
def build(merged):
    ev, issues = Counted(), {}
    for n in range(1, merged + 1):
        start = NOW - (merged - n) * 60 - 4 * H
        lane = "core" if n % 3 == 0 else "pack"
        cyc = 3 * H if lane == "core" else 2 * H
        ev += [{"ts": start, "issue": n, "event": "start", "lane": lane}, {"ts": start + 5, "issue": n, "event": "note"},
               {"ts": start + cyc, "issue": n, "event": "merged", "lane": lane}]
        issues[n] = {"number": n, "state": "closed", "labels": []}
    return ev, issues

# 1. the walks do not grow with the number of merged issues
for merged in (30, 300):
    ev, issues = build(merged)
    Counted.walks = 0
    r = E.speed(issues, ev, NOW)
    assert Counted.walks <= 6, f"{merged} merged issues: the event list was walked {Counted.walks} times (one walk per merged issue = the slow topics_tick)"
    assert r["cycle"] == {"core": 3 * H, "pack": 2 * H}, r                       # known cycles of the fixture (lane from the start event)

# 2. same answers as before on the eta fixture: lane from the start event; no lane -> the issue's own label; unknown issue -> pack; a restarted issue uses its LATEST start
ev = [{"ts": 0, "issue": 1, "event": "start", "lane": "core"}, {"ts": 3 * H, "issue": 1, "event": "merged"},
      {"ts": 0, "issue": 2, "event": "start"}, {"ts": 5 * H, "issue": 2, "event": "merged"},
      {"ts": 0, "issue": 3, "event": "start"}, {"ts": 7 * H, "issue": 3, "event": "merged"},
      {"ts": 0, "issue": 4, "event": "start", "lane": "pack"}, {"ts": H, "issue": 4, "event": "start", "lane": "core"}, {"ts": 2 * H, "issue": 4, "event": "merged"}]
issues = {2: {"number": 2, "state": "closed", "labels": ["core"]}}
assert E.cycle_time(ev, issues, "core", NOW) == 3 * H, E.cycle_time(ev, issues, "core", NOW)   # median of #1 (3 h), #2 (5 h, core label), #4 (1 h, its latest start is core)
assert E.cycle_time(ev, issues, "pack", NOW) == 7 * H, E.cycle_time(ev, issues, "pack", NOW)   # #3: no lane, unknown issue -> pack
assert E.speed(issues, ev, NOW)["cycle"] == {"core": 3 * H, "pack": 7 * H}
print("test_4587_cpu: eta OK")

# ---------- 3. ghcache.answer parses the shared cache file ONCE while it is unchanged ----------
# Every gh call of every step goes through ghcache.answer(), and it re-read and re-parsed the whole gh_cache.json (all open and closed issues
# with bodies, several MB) on each call: hundreds of json.loads per loop, each holding the GIL the other watchdog threads need.
import json, time as _t, ghcache as G
REPO = G.REPO
cache = {"ts": _t.time(), "open": [{"number": i, "title": f"t{i}", "state": "OPEN", "labels": [], "body": "x" * 200} for i in range(1, 400)],
         "open_complete": True, "closed": [], "closed_total": 0, "prs": [], "prs_complete": True, "open_prs": 0}
G._save(cache)
reads = {"n": 0}
_P = type(G.CACHE)
class CountedPath(_P):
    def read_text(self, *a, **k):
        reads["n"] += 1
        return super().read_text(*a, **k)
G.CACHE = CountedPath(str(G.CACHE))
cmd = ["gh", "issue", "view", "7", "--json", "number,title"]
for _ in range(50):
    rc, out = G.answer(cmd)
    assert rc == 0 and json.loads(out) == {"number": 7, "title": "t7"}, out
assert reads["n"] <= 1, f"50 cached reads parsed the cache file {reads['n']} times (once per gh call = the slow loop)"
assert G.answer(["gh", "issue", "list", "--state", "open", "--limit", "3", "--json", "number"]) == (0, json.dumps([{"number": 399}, {"number": 398}, {"number": 397}]))
assert reads["n"] <= 1, reads

# a refresh (a new file) is seen at once: never an old parse after the file changed
G._save({**cache, "open": [{**cache["open"][6], "title": "renamed"}] + cache["open"][7:], "ts": _t.time()})
assert json.loads(G.answer(cmd)[1])["title"] == "renamed"
# the file is gone: no answer (as before), and the old parse is not used
G.CACHE.unlink()
assert G.answer(cmd) is None
# load() still hands each caller its own copy (callers may change it)
G._save(cache); a = G.load(); a["open"].clear(); assert len(G.load()["open"]) == len(cache["open"])
print("test_4587_cpu: ghcache OK")
