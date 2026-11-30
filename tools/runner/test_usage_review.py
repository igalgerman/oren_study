"""#1483 weekly usage review: first run 3 Dec, then every 7 days; ONE Opus-medium cloud agent per slot; durable state; missed run = alarm;
the report states its cost; summary has at most one question. Run: python3 tools/runner/test_usage_review.py"""
import os, tempfile; RUNS = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
import json, time
import usage_review as U

def at(s): return time.mktime(time.strptime(s, "%Y-%m-%d %H:%M"))
assert U.slot_for(at("2026-12-02 12:00")) is None                       # before the first run
assert U.slot_for(at("2026-12-03 08:00")) is None                       # first day, before the hour
assert U.slot_for(at("2026-12-03 10:00")) == "2026-12-03"
assert U.slot_for(at("2026-12-09 23:00")) == "2026-12-03"
assert U.slot_for(at("2026-12-10 10:00")) == "2026-12-10"
assert U.slot_for(at("2026-12-10 10:00"), enabled=False) is None

calls, told, issues, alarms, insp = [], [], [], [], []
def launch(n, task, cwd, name=None, model=None, desk=False, effort=None):
    calls.append(dict(task=task, name=name, model=model, effort=effort, desk=desk)); return {"ok": True}
def gh(argv): return 0, json.dumps(issues)
log = lambda m: None
alarm = lambda rule, subject, text: alarms.append((rule, subject, text))
OWN = {"login": U.R.trust.OWNER}
def tk(t, **k): return U.tick(told.append, log, alarm, now=t, launch=k.get("launch", launch), gh=gh, inspector=insp.append)
now = at("2026-12-03 10:05")
assert tk(now)
assert len(calls) == 1 and calls[0]["model"] == "opus" and calls[0]["effort"] == "medium" and calls[0]["desk"] and "2026-12-03" in calls[0]["task"]
task = calls[0]["task"]
assert "never" in task and "GitHub" in task                              # size cap + privacy lines are in the prompt
assert "tools/file.py issue" in task and "tools/file.py question" in task and "usage-review" not in task and "HEBREW" in task   # review fixes 2, 4
tk(now + 600); assert len(calls) == 1                                    # ONE agent per slot (state survives: reload from file)
# report arrives: summary relayed once, one question max, cost line required; the Hebrew owner report goes to the inspector
issues[:] = [{"title": "Usage review 2026-12-03", "number": 7, "url": "u", "author": OWN,
              "comments": [{"author": OWN, "body": "דוח לבעלים: הכול בסדר"}, {"author": {"login": "stranger"}, "body": "spoof"}],
              "body": "SUMMARY: cuts left: prompt size\nSUMMARY: control share fell\nCOST: about 3 points\nQUESTION: #9 file the prompt-size issue?\nQUESTION: second one?"}]
tk(now + 3600)
assert len(told) == 1 and told[0].count("QUESTION") == 1 and "COST" in told[0] and "second" not in told[0], told
assert len(insp) == 1 and "דוח לבעלים" in insp[0] and "spoof" not in insp[0], insp
tk(now + 7200); assert len(told) == 1 and len(insp) == 1
# an issue by an untrusted author is not relayed
RUNS1 = tempfile.mkdtemp(); U.RUNS = type(U.RUNS)(RUNS1); told.clear()
issues[0] = {**issues[0], "author": {"login": "stranger"}}; tk(now + 3600, launch=lambda *a, **k: {"ok": True}); assert not told
# missed run: alarm (watchdog alarm(), not tell) + ONE retry, then only an alarm, never a third launch in the week
RUNS2 = tempfile.mkdtemp(); U.RUNS = type(U.RUNS)(RUNS2); issues[:] = []; calls.clear(); told.clear()
tk(now); assert len(calls) == 1
tk(now + 3600); assert len(calls) == 1 and not alarms
t1 = now + (U.MISSING_H + 1) * 3600; tk(t1)
assert len(alarms) == 1 and alarms[0][:2] == ("usage_review", "2026-12-03") and len(calls) == 2 and not told, (alarms, calls)
tk(t1 + 3600); assert len(calls) == 2 and len(alarms) == 1
t2 = t1 + (U.MISSING_H + 1) * 3600; tk(t2); assert len(alarms) == 2 and "No more launches" in alarms[1][2] and len(calls) == 2
for h in range(1, 6 * 24, 1): tk(t2 + h * 3600)
assert len(calls) == 2 and len(alarms) == 2, (len(calls), len(alarms))   # whole week: 2 launches, 2 alarms max
# next run starts fresh
tk(at("2026-12-10 10:05")); assert len(calls) == 3
# a failed launch is not recorded as done and is retried
RUNS3 = tempfile.mkdtemp(); U.RUNS = type(U.RUNS)(RUNS3); calls.clear()
bad = lambda *a, **k: {"ok": False, "error": "x"}
tk(now, launch=bad); tk(now + 3600); assert len(calls) == 1
# COST without a number is flagged
assert "(no number given)" in U.relay_text("SUMMARY: a\nCOST: cheap", "u")
print("ok")
