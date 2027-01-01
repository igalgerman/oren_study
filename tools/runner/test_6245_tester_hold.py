"""#6245: from 27 Dec 02:00 Israel no tester session starts on a Cloudflare preview; the reviewed PR waits at the test step (not blocked, failed or passed) with
one line on the PR, and the hold ends by itself once tester.py on main points at the local preview (PR 6173). Run: python3 tools/runner/test_6245_tester_hold.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import calendar, json, sys, time
from pathlib import Path
sys.argv.append("--dry-run")
import runner as R, tester as T, codex_auto as A, codex_task as CT, hygiene_flags as HF

START = calendar.timegm((2026, 12, 27, 0, 0, 0))      # 27 Dec 02:00 in Israel (UTC+2)
CLOUD, LOCAL = "https://pr-5.oren-game.pages.dev", "http://localhost:8788"      # before / after PR 6173
H1, H2 = "a" * 40, "b" * 40
site, clock = [CLOUD], [START + 60]
T.preview_url = lambda pr: site[0]
time.time = lambda: clock[0]

# 1. the rule: only a Cloudflare preview, only from the start time, and the switch turns it off
assert "6173" in T.hold(5, START) and "\n" not in T.hold(5, START)
assert T.hold(5, START - 1) == ""
site[0] = LOCAL; assert T.hold(5, START + 9e6) == ""; site[0] = CLOUD
os.environ["HYGIENE_TESTER_HOLD"] = "off"; assert T.hold(5, START) == ""; del os.environ["HYGIENE_TESTER_HOLD"]

# 2. the runner's test step: no session, a wait; the gate gives no merge / fix / blocked answer
started, labels, stats, posts, gh_rc = [], [], [], [], [0]
R.head_oid_live = lambda pr: H1
R.pending_answer = lambda n: False
R.set_labels = lambda n, add=(), remove=(): labels.append((list(add), list(remove)))
R.stat = lambda n, lane, ev, **k: stats.append((ev, k.get("why")))
R.log_to = R.log_line = lambda *a, **k: None
def gh(*a, **k):
    if a[:2] == ("pr", "comment"): posts.append((a[2], a[a.index("--body") + 1])); return gh_rc[0], ""
    if a[:2] == ("pr", "view"): return 0, json.dumps({"files": [{"path": "oren2/talents.js"}], "state": "OPEN", "headRefOid": H1, "comments": []})
    return 0, ""
R.gh = gh
def start(n, text, cwd, **k): started.append((n, text)); return {"ok": True, "url": "u"}
DONE = lambda: {"state": "done", "line": "TEST: PASS", "body": "TEST: PASS"}
def step(): return T.gate("TEST: T2\nVERDICT: PASS", lambda lv: R.remote_tester(7, 5, lv, start, DONE, lambda s: None, time.time, 60, 30))
def held():
    try: return step() and None
    except R.TesterHeld as e: return e
acts = []; HF.acted = lambda name, key=None, **k: acts.append((name, key))
err = held()
assert acts == [("tester-hold", 5)], ("the monthly rule trial counts the hold (#5907)", acts)
assert err and not isinstance(err, R.Blocked) and started == [], (err, started)
got = R.tester_wait(7, "pack", err, None)
assert got.startswith("WAITING:"), got
assert stats == [("waiting", "tester hold")] and labels == [(["ready-for-agent"], ["in-progress"])], (stats, labels)
src = open(R.__file__, encoding="utf-8").read()
assert src.index("    except (TesterHeld, PrHeld) as e") <src.index("    except Exception as e:                      # any crash")

# 3. one line on the PR, once: not again on a second hold of the same PR
assert len(posts) == 1 and posts[0][0] == "5" and "6173" in posts[0][1] and "\n" not in posts[0][1] and not T.RESULT.search(posts[0][1]), posts
R.tester_wait(7, "pack", held(), None); assert len(posts) == 1, posts
import d1_meter_tick as M; real = M.cf_tests_resume_at; M.cf_tests_resume_at = lambda **k: START + 9e6
acts.clear(); assert "#6247" in str(held()) and acts == [], ("the 80 percent stop is not this rule's act", acts)
M.cf_tests_resume_at = real

# 4. while held: no run and no lane slot, also when GitHub cannot be read
INFO = {"pr": 5, "sha": H1, "mergeable": "MERGEABLE", "verdict": "VERDICT: PASS", "test": ""}
C = [{"number": 7, "labels": ["ready-for-agent"]}]
look = lambda n: dict(INFO)
assert R._held_file(7)
for l in (look, lambda n: None): assert R.open_pr_resumes(C, l) == [] and R.pr_waits(7, lookup=l) is True

# 5. PR 6173 on main: the next pass takes it up at the test step, and the tester gets the local address
site[0] = LOCAL
assert R.pr_waits(7, lookup=look) is False and R.open_pr_resumes(C, look) == C and R.take_resume(7) == "merge"
assert step()[0] == "merge" and len(started) == 1 and LOCAL in started[0][1] and "pages.dev" not in started[0][1], started
site[0] = CLOUD

# 6. other work on the PR is not held: a new head, a conflict, a FIX, a TEST line
for new, want in (({"sha": H2, "verdict": ""}, "review"), ({"mergeable": "CONFLICTING"}, "resolve"), ({"verdict": "VERDICT: FIX x"}, "fix"), ({"test": "TEST: FAIL y"}, "fix"), ({"test": "TEST: PASS"}, "merge")):
    R.tester_wait(7, "pack", held(), None)
    assert R.open_pr_resumes(C, lambda n: {**INFO, **new}) == C and R.take_resume(7) == want, new

# 7. a comment that failed is posted by a later pass, once
posts.clear(); gh_rc[0] = 1
R._resume_file(7, "tester_told").unlink(); R.tester_wait(7, "pack", held(), None)
gh_rc[0] = 0; R.pr_waits(7, lookup=look); R.pr_waits(7, lookup=look); assert len(posts) == 2, posts

# 8. a Codex PR starts its tester on another path: the same hold and line, and a shared claim once the hold ended
claims = Path(R.RUNS) / "tester_claims"
env = CT.Env(); env.runs = Path(tempfile.mkdtemp(prefix="codex-hold-")); said = []; env.say = said.append
CT.Env = lambda: env
CT.record_approval(env, 8, "words", "m1", "high")
R.resume_lookup = lambda n: {**INFO, "review": "VERDICT: PASS\nTEST: T2"}
R.remote.start = start
posts.clear(); started.clear()
A.one_pass(); A.one_pass()
assert started == [] and len(posts) == 1 and not list(claims.rglob("*.json")), (started, posts)
assert said and all("waits" in s and "failed" not in s for s in said), said
site[0] = LOCAL; A.one_pass()
assert len(started) == 1 and LOCAL in started[0][1] and list(claims.rglob("*.json")), started
A.one_pass()
assert len(started) == 1, started
print("ok test_6245_tester_hold")
