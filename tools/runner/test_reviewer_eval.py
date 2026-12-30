#!/usr/bin/env python3
"""#5905 the reviewer eval set (reviewer_eval.py): the cases file rules (CI check: no play data, no names), the score, the baseline alarm,
what the watchdog tick does (no run of its own) and the kept replies. Fakes only: no model, no GitHub. Run: python3 tools/runner/test_reviewer_eval.py"""
import json, os, sys, tempfile
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import reviewer_eval as E, runner as R

# ---------- the cases (acceptance 1 and 5) ----------
cases = E.load_cases()
assert 20 <= len(cases) <= 30, len(cases)
share = sum(c["kind"] == "defect" for c in cases) / len(cases)
assert 0.6 <= share <= 0.72, f"about two thirds with a known defect: {share:.2f}"
assert E.case_problems(cases) == [], E.case_problems(cases)
good = cases[0]
def bad(**k): return E.case_problems([{**good, **k}])
assert bad(acceptance="the word הילד"), "Hebrew text could hold a name"
assert bad(acceptance="ask someone@example.org"), "an address"
assert bad(acceptance="read playlog/2026-12-01.json"), "a play data path"
assert bad(answers=["7"]), "an unknown field could carry play data"
assert bad(commit="abc123"), "a short commit id"
assert bad(where=[]), "a defect case names where its defect is"
assert E.case_problems([good, good]), "a double id"
os.environ["KID_NAME"] = json.dumps({"he": "דמהשם", "en": "Zzdummy"})
assert bad(acceptance="hello Zzdummy"), "the configured name is refused"
del os.environ["KID_NAME"]

# ---------- score (acceptance 2) ----------
D = {"id": "d1", "kind": "defect", "where": ["MERGE_MARK_RE"]}
C = {"id": "c1", "kind": "clean"}
assert E.case_ok(D, "text\nVERDICT: FIX MERGE_MARK_RE is not defined") is True
assert E.case_ok(D, "MERGE_MARK_RE looks odd\nVERDICT: FIX no test for the docs") is False, "a FIX for something else is no catch"
assert E.case_ok(D, "VERDICT: PASS") is False
assert E.case_ok(C, "VERDICT: PASS-NOTES rename x") is True
assert E.case_ok(C, "VERDICT: FIX wrong") is False
assert E.case_ok(C, "no verdict here") is None
assert E.score_line({"d1": D, "c1": C}, {"d1": True, "c1": False}) == "defects caught 1/1, false alarms 1/1"

# ---------- run by hand: score, baseline, drop alarm (acceptance 3) ----------
two = [{**D, "issue": 1, "pr": 2, "commit": "a" * 40, "acceptance": "x"}, {**C, "issue": 3, "pr": 4, "commit": "b" * 40, "acceptance": "y"}]
E.load_cases = lambda path=None: two
verdicts, asked, printed = {"d1": "line one\nline two\nVERDICT: FIX MERGE_MARK_RE undefined", "c1": "VERDICT: PASS"}, [], []
def review(case): asked.append(case["id"]); return verdicts[case["id"]]
FP = ["one"]
E.fingerprint = lambda: FP[0]
def run(): return E.run(review=review, budget=lambda: True, out=printed.append)
assert run() == 0 and printed[-1] == "defects caught 1/1, false alarms 0/1", printed
assert E.load_state()["baseline"]["ok"] == {"d1": True, "c1": True} and not E.load_state().get("alarm")

# ---------- every reply is kept, with its case id and fingerprint (acceptance 4) ----------
def replies(): return [json.loads(l) for l in (R.RUNS / "reviewer_eval_replies.jsonl").read_text(encoding="utf-8").splitlines()]
assert [(r["id"], r["fp"], r["reply"]) for r in replies()] == [("d1", "one", verdicts["d1"]), ("c1", "one", "VERDICT: PASS")], replies()

# ---------- the tick starts no run: changed, new or missing fingerprint (acceptance 1) ----------
import subprocess
started, alarms = [], []
def alarm(rule, subject, text, **k): alarms.append((rule, text)); return "sent"
popen, subprocess.Popen = subprocess.Popen, lambda *a, **k: started.append(a)
del os.environ["OREN_TEST"]                       # the tick must be harmless on the real path, not only in a test
def tick(): E.tick(alarm)
FP[0] = "two"; tick()
assert not started, "a changed fingerprint starts no run"
keep = E.load_state(); E.save_state({}); tick()
assert not started, "no earlier run at all starts none"
E.save_state({"run": {"ok": {}, "tries": {}}}); tick()
assert not started, "a run with no fingerprint starts none"
E.save_state({"run": {"fp": "two", "ok": {}, "tries": {}, "retry_after": 0}}); tick()
assert not started, "an unfinished run starts none"
E.save_state(keep)

# ---------- the drop alarm, sent once by the tick (acceptance 2 and 3) ----------
verdicts["d1"] = "VERDICT: PASS"
asked.clear(); run()
assert "defects caught 0/1, false alarms 0/1" in printed
assert not alarms
tick(); tick()
assert len(alarms) == 1 and alarms[0][0] == "REVIEWER-EVAL" and "0/1" in alarms[0][1] and "1/1" in alarms[0][1], alarms
assert E.load_state()["baseline"]["ok"]["d1"] is True, "a drop keeps the old baseline"
assert E.main(["accept"]) == 0 and E.load_state()["baseline"]["ok"]["d1"] is False

# ---------- budget: pause, then the next run by hand goes on where it stopped (acceptance 1 and 3) ----------
FP[0] = "three"; asked.clear()
budgets = iter([True, False])
assert E.run(review=review, budget=lambda: next(budgets), out=printed.append) == 1
assert asked == ["d1"] and "paused" in printed[-1], (asked, printed[-1])
tick(); assert not started, "a paused run is not restarted by the tick"
asked.clear(); assert run() == 0 and asked == ["c1"], asked

# ---------- a case that never answers: no score, no baseline change, one alarm ----------
alarms.clear(); FP[0] = "four"; before = E.load_state()["baseline"]
verdicts["c1"] = "no verdict"; printed.clear()
for i in range(E.MAX_TRIES): run()
assert not any(p.startswith("defects caught") for p in printed), printed
assert [r["reply"] for r in replies() if r["fp"] == "four" and r["id"] == "c1"] == ["no verdict"] * E.MAX_TRIES, "every try is kept"
tick(); tick()
assert len(alarms) == 1 and "could not finish" in alarms[0][1] and E.load_state()["baseline"] == before, alarms
assert not started
subprocess.Popen = popen; os.environ["OREN_TEST"] = "1"

# ---------- the fingerprint follows prompt, model and effort; the budget gate reads the governor ----------
import importlib
real = importlib.reload(E)
base = real.fingerprint()
assert base == real.fingerprint(), "stable"
R.CFG["model_pins"] = {"opus": "claude-opus-9"}
assert real.fingerprint() != base, "model"
del R.CFG["model_pins"]
old = R.CFG.get("review_effort"); R.CFG["review_effort"] = {"tiered": True, "high_labels": ["x"]}
assert real.fingerprint() != base, "effort rule"
R.CFG["review_effort"] = old
keep = R.api_review_prompt; R.api_review_prompt = lambda *a, **k: "another prompt"
assert real.fingerprint() != base, "prompt"
R.api_review_prompt = keep
import time
now = time.time(); gov = R.RUNS / "governor.json"; R.RUNS.mkdir(parents=True, exist_ok=True)
assert real.budget_ok(now) is True
for doc, ok in (({"stop": True, "at": now, "lanes": 3}, False), ({"stop": False, "at": now, "lanes": 0}, False), ({"stop": False, "at": now, "lanes": 3}, True)):
    gov.write_text(json.dumps(doc), encoding="utf-8"); assert real.budget_ok(now) is ok, doc
(R.RUNS / "pace.json").write_text(json.dumps({"level": "far"}), encoding="utf-8")
assert real.budget_ok(now) is False, "far over the pace"

# ---------- the real path calls it ----------
assert "reviewer_eval.tick(alarm)" in (Path(__file__).parent / "watchdog.py").read_text(encoding="utf-8")
assert real.main(["run", "--bogus"]) == 2
print("test_reviewer_eval OK")
