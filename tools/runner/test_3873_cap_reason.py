"""#3873: NO-START names the factory cap and its held count; labelled-ready and startable are separate counts; refused picks are logged with number and reason.
Run: python3 tools/runner/test_3873_cap_reason.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import runner as R, reason, ready_hold as RH

def it(n, *labels): return {"number": n, "labels": ["ready-for-agent", *labels], "title": f"t{n}", "createdAt": f"2026-12-11T0{n}:00:00Z", "body": "## Acceptance\n- [ ] x\n"}
GV = {"lanes": 1, "stop": False}
R.FACTORY_MAX = 40
issues = [it(1, "infra", "pack", "P2"), it(2, "infra", "pack", "P2")]      # only factory work is ready
hist = {"game": 6, "infra": 4}                             # 4 of 10 new starts are factory: one more passes 40%
# cap-only case: the cap holds every otherwise startable issue
R.stats.read_events = lambda *a, **k: []
R.side_counts = lambda *a, **k: dict(hist)
picks = R.pass_choice(issues, 0, 1, GV, 0, lambda n: False, off=lambda n: False)
assert picks == [] and R.PICK_WHY and R.PICK_WHY[0].startswith("factory cap holds 2"), R.PICK_WHY
assert "#1" in R.PICK_WHY[0] and "#2" in R.PICK_WHY[0], R.PICK_WHY
r = reason.classify(GV, 2, {}, [], "", "", "", False, False, busy=0, picked=[], dropped={}, results=[], step=R.PICK_WHY[0], startable=0)
assert r["code"] == "NO-START" and "factory cap holds 2" in r["text"] and "picked nothing" not in r["text"], r
assert "2 labelled ready, 0 startable" in r["text"], r["text"]
# the startable split counts the cap
sp = RH.split(issues, [], 1, 0, runner=R)
assert sp["startable"] == [] and sp["factory"] == [1, 2], sp
assert RH.text(sp).startswith("0 startable, 2 held") and "#1 factory" in RH.text(sp), RH.text(sp)
# a game issue is not held by the cap
sp = RH.split([it(1, "infra", "pack", "P2"), it(3, "game", "pack", "P2")], [], 1, 0, runner=R)
assert 3 in sp["startable"] and sp["factory"] == [1], sp
# refused picks are logged with the number and the reason
lines = []; R.log_line = lines.append
R.pass_choice([it(5, "game", "pack", "P2")], 0, 1, GV, 0, lambda n: False, off=lambda n: False, refuse=lambda n: True)
assert any("#5" in l and "refused" in l and "start check" in l for l in lines), lines
lines.clear()
R.pass_choice([it(6, "game", "pack", "P2")], 0, 1, GV, 0, lambda n: True, off=lambda n: False)
assert any("#6" in l and "refused" in l and "lock" in l for l in lines), lines
print("ok #3873 cap reason")
