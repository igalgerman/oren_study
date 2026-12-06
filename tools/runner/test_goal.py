"""#2601 goal.py: the owner sets ONE goal in a plain sentence; the orchestrator splits it into child issues (role + Acceptance) linked to it;
progress N of M in startup.py state and the panel; stalled alarm after 60 min without a child moving; closes only when the done test passes.
Run: python3 tools/runner/test_goal.py"""
import os, sys, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import calendar, time
import goal as G

NOW = calendar.timegm((2026, 12, 6, 12, 0, 0))
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))

# 1. a goal = one parent issue: the owner's own words, a done test, the orchestrator as its owner
n = G.new_issue("the kid can play three missions in a row without a crash", "python3 tools/runner/test_goal.py")
assert n["title"].startswith("Goal: the kid can play three missions") and "goal" in n["labels"] and "manual" in n["labels"], n   # manual: the runner never starts it, the orchestrator works it
assert "the kid can play three missions in a row without a crash" in n["body"] and "python3 tools/runner/test_goal.py" in n["body"] and "orchestrator" in n["body"], n["body"]
p = G.parse({"number": 50, "body": n["body"]})
assert (p["text"], p["done_test"], p["owner"], p["children"]) == ("the kid can play three missions in a row without a crash", "python3 tools/runner/test_goal.py", "orchestrator", []), p
try: G.new_issue("   ", "x"); raise AssertionError("empty goal accepted")
except ValueError: pass
assert "Done test" in G.new_issue("a goal without a test", "")["body"], "no done test given: the body says all children done"

# 2. the split: each child has Acceptance, a role, a link to the goal; the goal lists its children
kids = G.split_plan(50, [
    {"title": "Fix the crash in mission 3", "role": "worker", "acceptance": ["mission 3 no longer crashes", "a test proves it"]},
    {"title": "Check the live site loads", "role": "executor", "acceptance": ["the page answers 200"]},
    {"title": "Ask Dot for the kid's mood this week", "role": "inspector", "acceptance": ["Dot's answer is in a comment"], "lane": "core"}])
assert [k["role"] for k in kids] == ["worker", "executor", "inspector"]
w, e, i = kids
assert "Goal: #50" in w["body"] and "Role: worker" in w["body"] and "## Acceptance\n1. mission 3 no longer crashes\n2. a test proves it" in w["body"], w["body"]
assert w["labels"] == ["ready-for-agent", "pack"], w["labels"]                      # code -> a worker lane
assert e["labels"] == ["manual"] and i["labels"] == ["manual"] and "Role: executor" in e["body"] and "Role: inspector" in i["body"], (e, i)   # non-code: no runner lane
for bad in ({"title": "t", "role": "worker", "acceptance": []}, {"title": "t", "role": "kid", "acceptance": ["a"]}, {"title": "", "role": "worker", "acceptance": ["a"]}):
    try: G.split_plan(50, [bad]); raise AssertionError(f"accepted {bad}")
    except ValueError: pass
b2 = G.with_children(n["body"], [61, 62, 63]); assert G.parse({"number": 50, "body": b2})["children"] == [61, 62, 63]
b3 = G.with_children(b2, [61, 62, 63, 64]); assert G.parse({"number": 50, "body": b3})["children"] == [61, 62, 63, 64] and b3.count("Children:") == 1, "re-split replaces the line"
assert G.parse({"number": 50, "body": b3})["text"] == p["text"]

# 3. progress N of M, last move, the panel line
def goal_issue(body, created=NOW - 3 * 3600): return {"number": 50, "title": "Goal: x", "body": body, "createdAt": iso(created), "updatedAt": iso(created), "labels": [{"name": "goal"}, {"name": "manual"}], "comments": []}
def op(n, upd): return {"number": n, "labels": [], "updatedAt": iso(upd), "createdAt": iso(upd - 9999), "body": f"Goal: #50", "comments": []}
def cl(n, t): return {"number": n, "closedAt": iso(t)}
cache = {"open": [goal_issue(b2), op(62, NOW - 20 * 60), op(63, NOW - 30 * 60)], "closed": [cl(61, NOW - 10 * 60)], "prs": []}
s = G.status(cache["open"][0], cache, NOW)
assert (s["done"], s["total"], s["last"]) == (1, 3, NOW - 10 * 60), s
assert s["line"] == "Goal #50: 1 of 3 children done, last move 10 min ago", s["line"]
assert not s["stalled"]
assert G.status(goal_issue(n["body"]), {"open": [], "closed": []}, NOW)["line"].startswith("Goal #50: not split yet"), "no children: needs the split"

# 4. the watchdog tick: stalled alarm once, re-armed by a move; progress in the state file lines
sent, st = [], {}
def alarm(num, text): sent.append((num, text))
cache["closed"] = [cl(61, NOW - 61 * 60)]; cache["open"] = [goal_issue(b2), op(62, NOW - 70 * 60), op(63, NOW - 90 * 60)]
out = G.tick(cache, NOW, st, alarm, lambda t: sent.append(("owner", t)), lambda n: sent.append(("close", n)), lambda c: True)
assert len(sent) == 1 and sent[0][0] == 50 and "no child moved for 61 min" in sent[0][1] and "#62" in sent[0][1], sent
G.tick(cache, NOW + 600, st, alarm, lambda t: None, lambda n: None, lambda c: True); assert len(sent) == 1, "the alarm fires once per last move"
cache["open"][1] = op(62, NOW + 700)
G.tick(cache, NOW + 3 * 3600, st, alarm, lambda t: None, lambda n: None, lambda c: True); assert len(sent) == 2, "a move re-arms it"
assert st["lines"] and st["lines"][0].startswith("Goal #50: 1 of 3"), st
assert G.lines(st) == st["lines"] and G.console_text(st) == " | ".join(st["lines"])
sent.clear(); fresh = {}
G.tick({**cache, "closed": [cl(61, NOW - 5 * 60)], "open": [goal_issue(b2), op(62, NOW - 5 * 60), op(63, NOW - 5 * 60)]}, NOW, fresh, alarm, lambda t: None, lambda n: None, lambda c: True)
assert not sent, "a recent move: no alarm"
sent.clear(); G.tick({"open": [goal_issue(n["body"], NOW - 2 * 3600)], "closed": []}, NOW, {}, alarm, lambda t: None, lambda n: None, lambda c: True)
assert len(sent) == 1 and "Not split" in sent[0][1], sent                                  # an unsplit goal also alarms the orchestrator

# 5. closing: all children done AND the done test passes; the owner is told ONE plain message; once
done_body = G.with_children(n["body"], [61, 62])
dc = {"open": [goal_issue(done_body)], "closed": [cl(61, NOW - 600), cl(62, NOW - 300)]}
sent.clear(); ran = []; st = {}
def run_test(c): ran.append(c); return False
G.tick(dc, NOW, st, alarm, lambda t: sent.append(("owner", t)), lambda n: sent.append(("close", n)), run_test)
assert ran == ["python3 tools/runner/test_goal.py"] and [x[0] for x in sent] == [50] and "done test fails" in sent[0][1], (ran, sent)   # the test fails: stays open, ONE alarm to the orchestrator, the owner is not told
G.tick(dc, NOW + 300, st, alarm, lambda t: sent.append(("owner", t)), lambda n: sent.append(("close", n)), run_test); assert len(ran) == 1 and len(sent) == 1, "a failed test is not run again for 30 min, no second alarm"
sent.clear()
G.tick(dc, NOW + 1900, st, alarm, lambda t: sent.append(("owner", t)), lambda n: sent.append(("close", n)), lambda c: True)
assert [x[0] for x in sent] == ["close", "owner"] and "Goal #50 is done" in sent[1][1] and "2 children" in sent[1][1], sent
G.tick(dc, NOW + 600, st, alarm, lambda t: sent.append(("owner", t)), lambda n: sent.append(("close", n)), lambda c: True); assert len(sent) == 2, "told once"
# half done: never closes, even with a passing test
sent.clear(); G.tick({"open": [goal_issue(done_body), op(62, NOW)], "closed": [cl(61, NOW)]}, NOW, {}, alarm, lambda t: sent.append(("owner", t)), lambda n: sent.append(("close", n)), lambda c: True)
assert not sent
# a done test without a command: all children done is the test
pb = G.new_issue("plain goal", "")["body"]; pb = G.with_children(pb, [61]); sent.clear()
G.tick({"open": [goal_issue(pb)], "closed": [cl(61, NOW - 60)]}, NOW, {}, alarm, lambda t: sent.append(("owner", t)), lambda n: sent.append(("close", n)), lambda c: 1 / 0)
assert [x[0] for x in sent] == ["close", "owner"], sent
# a callback that raises leaves the step armed: the close is done, the owner message is retried next tick (never closed twice, never lost)
st = {}; closes = []
def boom(t): raise OSError("send failed")
G.tick(dc, NOW, st, alarm, boom, closes.append, lambda c: True); assert closes == [50] and not st["goals"]["50"].get("told"), st
sent.clear(); G.tick(dc, NOW + 60, st, alarm, lambda t: sent.append(("owner", t)), closes.append, lambda c: True); assert closes == [50] and [x[0] for x in sent] == ["owner"], (closes, sent)

# 7. the watchdog's callbacks: R.gh returns (rc, out) and owner_push.send returns 0, neither raises; a failure must leave the step armed (review round 1, points 1)
closes, told, rc, ok = [], [], [1], [0]
close, tell = G.callbacks(lambda *a: (rc[0], ""), lambda t: told.append(t) or ok[0])
st = {}
G.tick(dc, NOW, st, alarm, tell, close, lambda c: True)
assert not st["goals"]["50"].get("close_done") and not told, "a failed close (rc 1) is not 'done' and the owner is not told"
rc[0] = 0; G.tick(dc, NOW + 60, st, alarm, tell, close, lambda c: True)
assert st["goals"]["50"]["close_done"] and len(told) == 1 and not st["goals"]["50"].get("told"), "closed now; the unsent message (send returned 0) stays armed"
ok[0] = 1; G.tick(dc, NOW + 120, st, alarm, tell, close, lambda c: True); assert len(told) == 2 and st["goals"]["50"]["told"]
G.tick(dc, NOW + 180, st, alarm, tell, close, lambda c: True); assert len(told) == 2, "told once"

# 8. a child seen closed stays done when the cache forgets it (it keeps only the last 300 closed issues)
st = {}; full = {"open": [goal_issue(b2), op(62, NOW - 20 * 60), op(63, NOW - 30 * 60)], "closed": [cl(61, NOW - 10 * 60)]}
G.tick(full, NOW, st, alarm, lambda t: None, lambda n: None, lambda c: True)
gone = {"open": full["open"], "closed": []}; sent.clear()
o = G.tick(gone, NOW + 600, st, alarm, lambda t: None, lambda n: None, lambda c: True)[0]
assert (o["done"], o["total"], o["last"]) == (1, 3, NOW - 10 * 60) and o["line"].startswith("Goal #50: 1 of 3"), o
assert not sent, "no false stall"
allgone = {"open": [goal_issue(done_body)], "closed": [cl(61, NOW - 600)]}; st = {}; sent.clear()
G.tick(allgone, NOW, st, alarm, lambda t: None, lambda n: None, lambda c: True)                       # 62 seen closed here only
G.tick({"open": [goal_issue(done_body)], "closed": []}, NOW + 60, st, alarm, lambda t: sent.append(("owner", t)), lambda n: sent.append(("close", n)), lambda c: True)
assert not sent, "62 was never seen closed: still open"
st = {"goals": {"50": {"closed_at": {"61": NOW - 600, "62": NOW - 300}}}}
G.tick({"open": [goal_issue(done_body)], "closed": []}, NOW, st, alarm, lambda t: sent.append(("owner", t)), lambda n: sent.append(("close", n)), lambda c: True)
assert [x[0] for x in sent] == ["close", "owner"], "both children left the cache: the goal still closes"

# 9. the done test runs with the interpreter of the watchdog and a timeout under its 120 s step limit
import inspect; assert G.TEST_TIMEOUT_S < 120 and inspect.signature(G.run_test).parameters["timeout"].default == G.TEST_TIMEOUT_S
seen_cmd = []
real = G.subprocess.run; G.subprocess.run = lambda cmd, **kw: seen_cmd.append((cmd, kw)) or type("P", (), {"returncode": 0})()
try: assert G.run_test("python3 tools/runner/test_goal.py") and seen_cmd[0][0][0] == sys.executable and seen_cmd[0][1]["timeout"] < 120, seen_cmd
finally: G.subprocess.run = real

# the command in a done test is never a shell: only python3 tools/ or node oren2/ scripts, no shell characters
for ok in ("python3 tools/runner/test_goal.py", "python3 tools/test_projects.py", "node oren2/tests/again.test.js"): assert G.runnable(ok), ok
for bad in ("python3 tools/owner_scripts/2240_drop_write_key.py", "python3 tools/owner_scripts/test_x.py", "python3 tools/file.py issue --title=x", "node oren2/cf/tools/pregen.js", "node oren2/cf/tools/voicecheck.js",
            "python3 tools/runner/test_goal.py --extra", "python3 tools/runner/goal.py new x", "node oren2/tests/../cf/tools/pregen.js", "python3 tools/runner/mission.py",
            "rm -rf /", "python3 tools/x.py; rm -rf /", "python3 tools/x.py | sh", "python3 -c 'import os'", "the kid is happy", "python3 tools/x.py `id`", "python3 tools/$(id).py"): assert not G.runnable(bad), bad
assert G.run_test("python3 tools/runner/does_not_exist.py") is False
# a done test that is a sentence (not runnable) is never run: all children done is the test
sentence = G.with_children(G.new_issue("g", "the kid says it is fun")["body"], [61]); sent.clear(); ran.clear()
G.tick({"open": [goal_issue(sentence)], "closed": [cl(61, NOW - 60)]}, NOW, {}, alarm, lambda t: sent.append(("owner", t)), lambda n: sent.append(("close", n)), lambda c: ran.append(c) or True)
assert not ran and [x[0] for x in sent] == ["close", "owner"], (ran, sent)

# 6. wiring: startup.py state and the console panel show the goal lines
import startup as S, console_now as CN
runs = __import__("pathlib").Path(TMP)
G.save_state({"lines": ["Goal #50: 1 of 3 children done, last move 10 min ago"]}, str(runs / "goals.json"))
txt = S.live_state({"prs": [], "open": [], "closed": []}, gh=lambda *a: (1, ""), runs=runs)
assert "goal: Goal #50: 1 of 3 children done" in txt, txt
assert "Goal #50: 1 of 3" in CN.mission_text(), CN.mission_text()
print("ok #2601 goal: create, split, progress, stalled alarm, close")
