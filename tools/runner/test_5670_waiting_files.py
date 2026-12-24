"""#5670: a run that only waits (past review PASS: CI, tester, merge) holds no lane and no files; a fix round takes both back."""
import json, os, sys, tempfile
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.path.insert(0, os.path.dirname(__file__))
import runner as R

body = "edit tools/runner/runner.py"
waiting = {"number": 10, "labels": ["in-progress"], "body": body}
pick = {"number": 11, "labels": ["ready-for-agent"], "body": body}

def gh(*a, **k):
    if a[:2] == ("issue", "list"): return 0, json.dumps([waiting] if "in-progress" in a else [])
    return 0, json.dumps(pick)
R.gh = gh

def held(): return R.pick_clashes([pick], R.files_going([waiting]), lambda n: False)

assert 11 in held() and "#10" in R.overlap_probe(11), "a coding run keeps its files"
R.mark_pass(10, kick=lambda: None)
assert R.off_lane(10), "a waiting run holds no lane"
assert held() == {}, f"a waiting run holds no files: {held()}"
assert R.overlap_probe(11) == "" == R.same_file_wait(11, body), "the start guard agrees"
R.clear_pass(10)
assert 11 in held() and "#10" in R.overlap_probe(11), "a fix round takes the files back"
R.mark_pass(10, kick=lambda: None); R.FREE_AT_PASS = False
assert 11 in held(), "free_lane_at_pass = false: the old counting, files too"
print("ok")
