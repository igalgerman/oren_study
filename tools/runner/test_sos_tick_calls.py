"""#4172: sos_tick ran 157-240 s over its 120 s budget. Cause: stall_refuse_bulk's probe ran one `git show` per matching branch head for every ready
issue (and again on each repeat call) and rebuilt the in-progress list from all open issues per issue. Now: one date read per sha, the busy list built once.
Run: python3 tools/runner/test_sos_tick_calls.py"""
import os, sys, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R

N = 60
issues = [{"number": n, "labels": [{"name": "ready-for-agent"}], "body": "", "comments": []} for n in range(1, N + 1)]
# every ready issue has two heads that are NOT its own issue branch except lane/<n>; plus a shared sha used by many branches
heads = [(f"lane/{n}", f"sha{n % 5}") for n in range(1, N + 1)]       # only 5 distinct shas for 60 issues
calls = []
def date(sha): calls.append(sha); return "2020-01-01T00:00:00+00:00"
refuse = R.stall_refuse_bulk(issues, {}, heads, date, now=1e10)
for _ in range(2):                                 # the stall alarm asks twice per tick (split + pass_now)
    for n in range(1, N + 1): refuse(n)
assert len(calls) <= 5, f"{len(calls)} date reads for 5 distinct shas (one per sha expected)"
print("ok: one date read per sha:", len(calls))

# busy list is built once, not per issue
reads = [0]
class L(list):
    def __iter__(self): reads[0] += 1; return super().__iter__()
issues2 = L(issues)
refuse2 = R.stall_refuse_bulk(issues2, {}, [], None, now=1e10)
base = reads[0]
for n in range(1, N + 1): refuse2(n)
assert reads[0] - base <= 1, f"issue list scanned {reads[0] - base} times for {N} probes"
print("ok: busy list scanned", reads[0] - base, "time(s)")
