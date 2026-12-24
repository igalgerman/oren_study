"""#5504: a runner pass reaches its start-check limit and leaves ready tasks unread.
(1) pass_choice asks off(n) once per issue and call (off starts `tasklist` on the PC); (2) the pass log says the seconds per kind of read;
(3) 30 ready picks on fakes with the measured read times (scaled 1:100) are all read, or fill the lanes. Run: python3 tools/runner/test_5504_pass_time.py"""
import collections, os, sys, tempfile, time; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R, ghcache, runner_spent as SP
LOG = []; R.log_line = LOG.append
GV = {"lanes": 3, "stop": False, "pace_far": False}
def mk(n): return {"number": n, "labels": ["ready-for-agent", "pack", "game"], "createdAt": f"2026-12-01T00:{n:02d}:00Z", "body": "## Acceptance\n- [ ] x", "title": f"t{n}"}
def run_pass_choice(issues, refuse, off=lambda n: False):
    return R.pass_choice(issues, 0, 3, GV, 0, lambda n: False, where=lambda n: "remote", refuse=refuse, off=off)

# --- 1. off(n) at most once per issue per call
asked = collections.Counter()
def off(n): asked[n] += 1; return False
busy = [{**mk(n), "labels": ["in-progress", "pack", "game"]} for n in (1, 2)]
GV["lanes"] = 5
run_pass_choice(busy + [mk(n) for n in range(3, 13)], lambda n: True, off)      # many selection rounds
assert asked and max(asked.values()) == 1, asked
GV["lanes"] = 3
print("ok off(n) once per issue per call")

# --- 2 + 3. the measured read times, 1:100: PR, session and same-file reads of 2 s each (about 6 s per pick), the limit 150 s
S = 0.02
def read(key):
    return ghcache.memoed(("fake", *key), lambda: (time.sleep(S), (0, ""))[1])
SESSION = set()
def lookup(n):
    with R.read_timed("PR"): read(("pr", n))
def live(n, run=None, now=None):
    read(("session", n)); return n in SESSION
R.resume_lookup = lookup
R.remote.live_session = live
R.remote.branch_dates = lambda n, run=None, git=None: []
R.overlap_probe = lambda n: (read(("files", n)), "")[1]
SP.START_CHECK_S = 1.5
NUMS = list(range(1, 31))

def one_pass():
    R.REFUSED.clear(); R.SKIPPED.clear(); R.TIMED.clear(); LOG.clear()
    issues = [mk(n) for n in NUMS]
    out = []
    def body():
        R.reads_start()
        ahead = R.read_ahead(issues)
        def check(n):
            ahead(n)
            if R.pr_waits(n) or R.fresh_probe(n): R.REFUSED[n] = "stale-session"
            return n in R.REFUSED
        out.extend(run_pass_choice(issues, R.once(R.refuse_safe("start-checks", check))))
        return 0
    R.one_pass(body)
    return [c["number"] for c, _ in out]

SESSION.update(NUMS)
assert one_pass() == []
assert not R.TIMED and sorted(R.REFUSED) == NUMS and set(R.REFUSED.values()) == {"stale-session"}, f"all 30 are read: {R.REFUSED}"
print("ok 30 refused picks are all read in one pass")
R.log_reads()
text = LOG[-1]
assert "pass start-check reads: " in text, text
for kind in ("PR", "branch", "session", "same file", "read ahead"): assert f"{kind} " in text and " s" in text, text
assert float(text.split("PR ")[1].split(" s")[0]) >= 30 * S * 0.9, f"the reads made ahead count in their kind: {text}"
print("ok", text)

SESSION.clear(); SESSION.update(NUMS[:-3])
assert one_pass() == NUMS[-3:], R.REFUSED
print("ok the three lanes are filled by the last three picks")

src = open(R.__file__, encoding="utf-8").read()
body = src[src.index("def run_pass("):src.index("for _m in (remote, ghcache")]
assert "read_ahead(issues)" in body and "ahead(n)" in body and "log_reads()" in body, "run_pass reads ahead and logs where the time went"
print("test_5504_pass_time OK")
