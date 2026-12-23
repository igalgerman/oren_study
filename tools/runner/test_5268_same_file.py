"""#5268: a shared file or title word adds no `Blocked by` line at filing; two issues that name the same file still never run at the same time.
Run: python3 tools/runner/test_5268_same_file.py"""
import os, sys, json, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import runner as R, file as F, lanes
R.log_line = lambda m: None; R.FACTORY_MAX = 100

# --- 1. filing: no line for a shared file or shared title words; a hand-written line is kept
opens = [{"number": 5, "title": "Rocket mission sound louder", "body": "edit oren2/talents.js"}]
class Ok: returncode = 0; stdout = json.dumps(opens); stderr = ""
def filed(title, body):
    calls, saved = [], (F.gh, F.duplicates, F.issue_list)
    class Made: returncode, stdout, stderr = 0, json.dumps({"html_url": "u", "number": 9}), ""
    def gh(args, **kw):
        calls.append(list(args)); return Made() if "-X" in args else Ok()
    F.gh = gh; F.duplicates = lambda *a, **k: []; F.issue_list = lambda *a, **k: ([{**i, "state": "OPEN"} for i in opens], "live")
    try: assert F.main(["issue", "--title", title, "--body", body]) == 0
    finally: F.gh, F.duplicates, F.issue_list = saved
    make = next(c for c in calls if c[:3] == ["api", "-X", "POST"] and c[3].endswith("/issues"))
    return next(x[5:] for x in make if x.startswith("body="))
for title, body in (("Other thing", "change oren2/talents.js\n\n## Acceptance\n- x\nMeasured: #5268"), ("Rocket mission sound louder today", "none\n\n## Acceptance\n- x\nMeasured: #5268")):
    assert "Blocked by" not in filed(title, body), filed(title, body)
assert "Blocked by: #6" in filed("Other thing", "Blocked by: #6\n\nchange oren2/talents.js\n\n## Acceptance\n- x\nMeasured: #5268")

# --- 2. start time: two issues that name the same file never run at the same time
def mk(n, f, *extra): return {"number": n, "labels": ["ready-for-agent", "pack", *extra], "title": f"t{n}", "body": f"edit {f}\n\n## Acceptance\n- x\nMeasured: #5268",
                              "createdAt": f"2026-12-{n:02d}T00:00:00Z", "updatedAt": "2026-12-12T00:00:00Z"}
def picks(issues): return [c["number"] for c, _ in R.pass_choice(issues, 0, 3, {"lanes": 3, "stop": False, "pace_far": False}, 0, lambda n: False, off=lambda n: False)]
a, b, c = mk(1, "tools/x.py"), mk(2, "tools/x.py"), mk(3, "tools/y.py")
assert picks([a, b, c]) == [1, 3], picks([a, b, c])                                   # one pass never picks both
assert picks([mk(1, "tools/x.py", "in-progress"), b, c]) == [3], "a running one"
lanes.queued = lambda runs: [{"number": 1}]                                           # handed to the cloud poller, no in-progress label yet
assert picks([a, b, c]) == [1, 3] or picks([a, b, c]) == [3], picks([a, b, c])
assert 2 not in picks([a, b, c])
lanes.queued = lambda runs: []

# --- the one guard every start passes (process): a fresh start waits, a resume does not
RUNNING = [{"number": 1, "body": a["body"]}]
def fake_gh(*args):
    if args[:2] == ("issue", "list"): return 0, json.dumps(RUNNING)
    if args[:2] == ("issue", "view"): return 0, json.dumps({"body": b["body"]})
    return 0, "[]"
labels = []
R.gh = fake_gh; R.find_pr = lambda n, *x, **k: None; R.set_labels = lambda n, add=(), remove=(): labels.append((n, list(remove)))
R.note_guard_refusal = lambda *x: None; R.note_stack = lambda *x, **k: {}
got = R.start_waits(b)
assert got.startswith("WAITING: ") and "#1" in got and labels == [(2, ["in-progress"])], (got, labels)
R.find_pr = lambda n, *x, **k: 77
assert R.start_waits(b) == "", "an issue that already has its PR resumes"
R.find_pr = lambda n, *x, **k: None; RUNNING.clear()
assert R.start_waits(b) == ""
print("ok")
