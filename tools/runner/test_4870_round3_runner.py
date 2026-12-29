"""#4870 round 3: low-priority review findings on runner.py (follow-up list). Fake clock, no sleeping, no GitHub.
Run: python3 tools/runner/test_4870_round3_runner.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-4870r3-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import runner as R

src = (Path(__file__).parent / "runner.py").read_text(encoding="utf-8")
body = lambda fn: src.split(f"def {fn}(", 1)[1].split("\ndef ", 1)[0]
BYP = f"RESULT: DONE https://github.com/o/r/pull/9 ({R.remote.BY_PR})"

# fp:0d53276e: a RESULT comment with SKILLS-USED but no TOKENS line that comes during the grace is returned (the skills row is written from it)
clock = [0]
sl = lambda s: clock.__setitem__(0, clock[0] + s); ck = lambda: clock[0]
skills_only = ["SKILLS-USED: tdd, pr\nRESULT: DONE https://github.com/o/r/pull/9"]
got = R.token_grace({"state": "done", "line": BYP, "comments": []}, lambda: {"comments": skills_only}, sl, ck, grace_s=300)
assert got["comments"] == skills_only, got

# fp:ac553f77: a quiet-PR end whose grace brings a TOKENS comment with no SKILLS-USED line is real "used nothing" evidence: the row is written
seen = []; orig = (R.note_skills, R.note_tokens, R._tools_issue)
R.note_skills = lambda task, bodies, session, new_pr=None: seen.append(list(bodies))
R.note_tokens = lambda *a, **k: None; R._tools_issue = lambda n: False
polls = [0]
def st():
    polls[0] += 1
    if polls[0] == 1: return {"state": "done", "line": BYP, "pr": {"number": 9}, "comments": []}
    return {"state": "done", "line": BYP, "pr": {"number": 9}, "comments": ["RESULT: DONE https://github.com/o/r/pull/9\nTOKENS: input=1 output=1 cache_read=1"]}
clock[0] = 0
R.remote_worker(8, "pack", False, lambda n, t, cwd: {"ok": True, "url": "u"}, st, sl, ck, 10**6, 30, has_draft=lambda: None, pr_open=lambda: None)
assert len(seen) == 1 and "TOKENS:" in seen[0][0], seen
seen.clear(); clock[0] = 0
R.remote_worker(8, "pack", False, lambda n, t, cwd: {"ok": True, "url": "u"}, lambda: {"state": "done", "line": BYP, "pr": {"number": 9}, "comments": []}, sl, ck, 10**6, 30,
                has_draft=lambda: None, pr_open=lambda: None)
assert seen == [], "a quiet-PR end with no comment at all still records no row"
R.note_skills, R.note_tokens, R._tools_issue = orig

# fp:6f4244af: the fix-first decision is logged once per decision, not on every start pass while the fix round waits
logged = []; orig_log = R.log_line; R.log_line = logged.append
R.log_fix_first(["fix first: #5 before #10"]); R.log_fix_first(["fix first: #5 before #10"])
assert len(logged) == 1, logged
R.log_fix_first(["fix first: #5 before #11"]); assert len(logged) == 2, logged       # a new (waiter, pick) pair is said again
R.log_fix_first([]); R.log_fix_first(["fix first: #5 before #11"]); assert len(logged) == 3, logged   # after the wait ended, a new wait is said again
R.log_line = orig_log
assert "log_fix_first(lines" in (Path(__file__).parent / "runner_gov_pass.py").read_text(encoding="utf-8").split("def pass_choice(", 1)[1].split("\ndef ", 1)[0], "pass_choice must log the fix-first lines through log_fix_first"

# fp:af237bd1: the count-only flag is restored to its previous value, not reset to False
orig = (R.gate, R.untrusted_not_ready, R.pass_now)
R.gate = lambda x: (x, None); R.untrusted_not_ready = lambda x: x; R.pass_now = lambda issues, refuse=None: []
R._COUNT_ONLY.v = True
assert R.stall_ready([]) == 0 and R._COUNT_ONLY.v is True, "stall_ready must restore an outer count-only pass"
R._pass_now_cached([], None); assert R._COUNT_ONLY.v is True, "_pass_now_cached must restore an outer count-only pass"
R._COUNT_ONLY.v = False; R.stall_ready([]); assert R._COUNT_ONLY.v is False
R.gate, R.untrusted_not_ready, R.pass_now = orig

# fp:14799bac: a narrow cloud fix round respects fix_fresh_session = false (the owner's override): no fresh brief = the saved session is resumed
fx = body("process_locked").split("fresh=", 1)[1].split(", info=fix_info", 1)[0]
assert fx.rstrip().endswith("if fix_fresh_on() else None") and "narrow_brief(" in fx and fx.startswith("(("), fx      # the key holds for both briefs

# fp:81cdae4b: a lane wait that ended (Ended) ran no resolve round: no resolve_done line
pl = body("process_locked")
seg = pl.split("def resolve(files):", 1)[1].split("def resolve_round(", 1)[0]
assert "r0 = rounds[0]" in seg and "rounds[0] != r0 and stat(n, lane, \"resolve_done\"" in seg, seg

# fp:960519d4: the cap is applied in one place (token_grace), not also in TOKEN_GRACE_S
assert "TOKEN_GRACE_CAP_S" not in src.split("TOKEN_GRACE_S =", 1)[1].split("\n", 1)[0]

# fp:10b548b0: term_adapter is imported with the other modules at the top
assert "\nimport term_adapter" not in src.split("from runner_rungs import", 1)[1], "import term_adapter belongs at the top"
print("ok #4870 round 3 runner")
