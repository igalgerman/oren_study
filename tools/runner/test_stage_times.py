"""#2474: the nightly STAGE-TIMES line (median and p90 per stage, last 24 h and 7 days) from a fixture of stage events.
Run: python3 tools/runner/test_stage_times.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-stage-"); os.environ["OREN_TEST"] = "1"
import stage_times as S

NOW = 1_000_000
M = 60
def ev(n, name, t): return {"issue": n, "event": name, "ts": NOW - t * M}
# issue 1 (today): created 100 min ago-start; start 90, worker_done 60, review_pass 50, one fix round 45..40, review_pass 35, merged 20, deployed 10
E = [ev(1, "start", 90), ev(1, "worker_done", 60), ev(1, "review_pass", 50), ev(1, "review_fix", 45), ev(1, "fix_done", 40),
     ev(1, "review_pass", 35), ev(1, "merged", 20), ev(1, "deployed", 10),
     # issue 2 (3 days ago): no fix round
     ev(2, "start", 4000), ev(2, "worker_done", 3960), ev(2, "review_pass", 3950), ev(2, "merged", 3940), ev(2, "deployed", 3930),
     # issue 3: not live yet -> not counted
     ev(3, "start", 30), ev(3, "worker_done", 20)]
CREATED = {1: NOW - 100 * M, 2: NOW - 4100 * M}

d = {n: {k: v for k, v in x.items() if not k.startswith('_')} for n, x in S.durations(E, CREATED).items()}
assert d[1] == {"queued": 600, "running": 1800, "review": 600, "fix": 300, "merge OK": 900, "deploy": 600}, d[1]
assert d[2] == {"queued": 6000, "running": 2400, "review": 600, "merge OK": 600, "deploy": 600}, d[2]
assert 3 not in d

assert S.median([1, 2, 3]) == 2 and S.median([1, 2, 3, 4]) == 2.5 and S.median([]) is None
assert S.p90([1] * 8 + [50, 100]) == 50 and S.p90([5]) == 5 and S.p90([]) is None

got = S.line(E, CREATED, NOW)
assert got.startswith("STAGE-TIMES (min, median/p90, 24 h | 7 d): "), got
assert "queued 10/10 | 55/100" in got, got
assert "fix 5/5 | 5/5" in got, got
assert "running 30/30 | 35/40" in got, got
assert "to live 90/90 | " in got, got
assert "deploy 10/10 | 10/10" in got, got
assert S.line([], {}, NOW) == "STAGE-TIMES: none: no issue went live in 7 days"
# no created time -> the queued stage is just left out of that issue, nothing breaks
assert "queued -" in S.line(E, {}, NOW)
assert S.created_times({"open": [{"number": 4, "createdAt": "1970-01-02T00:00:00Z"}], "closed": [{"number": 5}]}) == {4: 86400}
# the nightly report carries the line
assert "import stage_times" in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "nightly.py"), encoding="utf-8").read()
print("test_stage_times OK")
