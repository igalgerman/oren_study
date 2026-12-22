"""#5130: (1) a model the owner names on a cloud order reaches the runner: the issue is filed with those model:/effort: labels, not the defaults.
(2) a hand fix round of a blocked task starts on its saved rung, else on the labels. Only the process calls are faked (no GitHub).
Run: python3 tools/runner/test_5130_order_and_rung.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import contextlib, io, json, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
sys.argv.append("--dry-run")
import runner as R, owner_task as O, fast_path as F, file

# ---- 1. a cloud owner order: the labels on the new issue make the runner pick the order ----
labels = []
file.duplicates = file.cached_duplicates = lambda *a, **k: []
def fake_run(cmd, *a, **k):
    cmd = list(map(str, cmd))
    if any(c.endswith("file.py") for c in cmd):
        out = io.StringIO()
        with contextlib.redirect_stdout(out): rc = file.main([*cmd[2:], "--dry-run"])      # the real filer decides the labels
        assert rc == 0, out.getvalue()
        labels[:] = json.loads(out.getvalue().strip().splitlines()[-1])["labels"]
        return 0, "https://github.com/x/y/issues/9100"
    return 0, ""
def fake_gh(*a, **k):
    a = list(a)
    if "--add-label" in a: labels.extend(l for l in a[a.index("--add-label") + 1].split(",") if l not in labels)
    if a[:2] == ["issue", "view"]: return 0, json.dumps({"labels": [{"name": l} for l in labels]})
    return 0, ""
R.run, R.gh = fake_run, fake_gh
F._owner_id = lambda: "UOWNER"
os.environ["HC"] = "hc"
def order(*flags):
    del labels[:]
    with contextlib.redirect_stdout(io.StringIO()) as out:
        rc = O.main(["start", "--where", "cloud", "--quote", "do it", *flags, "do the dummy task"])
    assert rc == 0, out.getvalue()
    return sorted(l for l in labels if l.startswith(("model:", "effort:")))

for model, effort in (("opus", "medium"), ("sonnet", "high"), ("opus", "xhigh")):
    got = order("--model", model, "--effort", effort)
    assert got == [f"effort:{effort}", f"model:{model}"], ("the order replaces the default labels", model, effort, got)
    assert R.label_pick(9100) == (model, effort), ("the runner's pick equals the order", model, effort, R.label_pick(9100))
    assert {"cloud", "owner-now", "owner-worker"} <= set(labels), labels
assert order() == ["effort:medium", "model:sonnet"], "no model named: the filer's defaults stay"

# ---- 2. a hand fix round: the saved rung of a blocked task, else the labels ----
started = []
def start(n, task, cwd, model=None, effort=None): started.append((model, effort)); return {"ok": True, "url": "u"}
R.fix_lock = lambda *a: (lambda: (True, ""), lambda: None, lambda: None)
R.gh = lambda *a, **k: (0, json.dumps({"labels": [{"name": "model:sonnet"}, {"name": "effort:medium"}]}))
def hand_fix(n):
    line = R.cloud_job(n, "fix", "VERDICT: FIX the button does nothing when tapped twice", pr_for=lambda k: (70, f"lane/{k}"), start=start)
    assert line.startswith("started"), line
    return started[-1]

R.write_rung(9201, "opus", "high"); (R.RUNS / "9201" / "rung.blocked").write_text("model")
assert hand_fix(9201) == ("opus", "high"), ("a blocked task: the saved rung", started[-1])
assert (R.RUNS / "9201" / "rung.blocked").exists(), "a hand fix leaves the marker for the next restart"
assert hand_fix(9202) == ("sonnet", "medium"), ("no saved rung: the labels", started[-1])
R.write_rung(9203, "opus", "high")
assert hand_fix(9203) == ("sonnet", "medium"), ("a rung of a run that did not end blocked: the labels", started[-1])
print("ok a named model reaches a cloud order's labels and a hand fix keeps a blocked task's rung (#5130)")
