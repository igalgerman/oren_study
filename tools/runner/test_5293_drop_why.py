"""#5293: a pass that starts nothing records why for EACH dropped pick (pass.json 'dropped' + one log line), no free local or cloud slot (assign_where) included.
Run: python3 tools/runner/test_5293_drop_why.py"""
import os, tempfile, json; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import runner as R; R.FACTORY_MAX = 100

def it(n, *labels): return {"number": n, "labels": ["ready-for-agent", *labels], "title": f"t{n}", "createdAt": f"2026-12-11T0{n}:00:00Z",
                            "updatedAt": "2026-12-11T00:00:00Z", "body": "## Acceptance\n- [ ] x\n", "author": {"login": "igalgerman"}}
GV = {"lanes": 2, "stop": False, "why": "ok"}
def choose(issues, gv=GV, local=0, remote=2, **kw):
    return R.pass_choice(issues, local, remote, gv, 0, lambda n: False, off=lambda n: False, **kw)

# assign_where names every pick it leaves without a slot; a pick that got one is not named
d = {}
got = R.assign_where([it(1), it(2), it(3)], 1, 3, 1, 4, dropped=d)
assert [i["number"] for i, _ in got] == [1] and sorted(d) == [2, 3] and all("no free local or cloud slot" in w for w in d.values()), (got, d)

# pass_choice: the slot step drops every pick -> each one is recorded and the step is named
_select = R.select
R.select = lambda issues, *a, **k: [i for i in issues]      # select() offers more than the lanes hold
try:
    assert choose([it(1), it(2)], local=0, remote=0) == []
    assert sorted(R.PICK_DROPPED) == [1, 2] and all("no free local or cloud slot" in w for w in R.PICK_DROPPED.values()), R.PICK_DROPPED
    assert R.PICK_WHY and R.PICK_WHY[0].startswith("assign_where:"), R.PICK_WHY
    # one pick gets the slot, the other is still recorded
    assert len(choose([it(1), it(2)], local=0, remote=1)) == 1 and list(R.PICK_DROPPED) == [2], R.PICK_DROPPED
finally: R.select = _select
# the filters after select() name each pick too
assert choose([it(1), it(2)], {**GV, "week_pct": 100}) == []
assert sorted(R.PICK_DROPPED) == [1, 2] and all(w.startswith("stop_filter:") for w in R.PICK_DROPPED.values()), R.PICK_DROPPED

# the real pass: one pick refused by the start checks, the other left without a slot -> both reasons saved and logged
R.DRY = False
R.gh = lambda *a, **k: (0, json.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in (it(1), it(2))])) if a[:2] == ("issue", "list") else (0, "[]")
for name in ("set_labels", "ensure_labels", "write_queue", "notify_pass", "tell_orchestrator", "spawn_lanes", "core_limit_pass"): setattr(R, name, lambda *a, **k: None)
R.migrate_human = lambda: []; R.governor_pass = lambda *a, **k: dict(GV); R.remote_busy = lambda b: 0; R.gate = lambda i: (i, [])
R.resume_lookup = lambda n: None
R.drop_over = lambda c, state=None: c; R.dedupe_open_prs = lambda: []; R.run = lambda *a, **k: (0, "[]"); R.held_refuse = lambda *a, **k: (lambda n: False)
R.select = lambda issues, *a, **k: [i for i in issues]
R.pass_now = lambda issues, gv=None, refuse=None: choose(issues, gv, remote=0, refuse=lambda n: n == 1)
lines = []; R.log_line = lines.append
assert R.run_pass() == 0
saved = json.loads((Path(os.environ["RUNNER_RUNS"]) / "pass.json").read_text(encoding="utf-8"))["dropped"]
assert "start check" in saved.get("1", "") and "no free local or cloud slot" in saved.get("2", ""), saved
log = [l for l in lines if "dropped picks:" in l]
assert len(log) == 1 and "#1 " in log[0] and "#2 " in log[0] and "no free local or cloud slot" in log[0], lines
print("ok #5293 every dropped pick records why")
