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

calls, told, issues = [], [], []
def launch(n, task, cwd, name=None, model=None, desk=False, effort=None):
    calls.append(dict(task=task, name=name, model=model, effort=effort, desk=desk)); return {"ok": True}
def gh(argv): return 0, json.dumps(issues)
log = lambda m: None
now = at("2026-12-03 10:05")
assert U.tick(told.append, log, now=now, launch=launch, gh=gh)
assert len(calls) == 1 and calls[0]["model"] == "opus" and calls[0]["effort"] == "medium" and calls[0]["desk"] and "2026-12-03" in calls[0]["task"]
assert "never" in calls[0]["task"] and "GitHub" in calls[0]["task"]       # size cap + privacy lines are in the prompt
U.tick(told.append, log, now=now + 600, launch=launch, gh=gh); assert len(calls) == 1   # ONE agent per slot (state survives: reload from file)
# report arrives: summary relayed once, one question max, cost line required
issues[:] = [{"title": "Usage review 2026-12-03", "number": 7, "url": "u",
              "body": "SUMMARY: cuts left: prompt size\nSUMMARY: control share fell\nCOST: about 3 points\nQUESTION: file the prompt-size issue?\nQUESTION: second one?"}]
U.tick(told.append, log, now=now + 3600, launch=launch, gh=gh)
assert len(told) == 1 and told[0].count("QUESTION") == 1 and "COST" in told[0] and "second" not in told[0], told
U.tick(told.append, log, now=now + 7200, launch=launch, gh=gh); assert len(told) == 1
# missed run: no issue MISSING_H after the slot -> one alarm, and the launch retried once launched_at is old
RUNS2 = tempfile.mkdtemp(); U.RUNS = type(U.RUNS)(RUNS2); issues[:] = []; calls.clear(); told.clear()
U.tick(told.append, log, now=now, launch=launch, gh=gh)
U.tick(told.append, log, now=now + (U.MISSING_H + 1) * 3600, launch=launch, gh=gh)
U.tick(told.append, log, now=now + (U.MISSING_H + 2) * 3600, launch=launch, gh=gh)
assert sum("ALARM" in t for t in told) == 1, told
# a failed launch is not recorded as done and is retried
RUNS3 = tempfile.mkdtemp(); U.RUNS = type(U.RUNS)(RUNS3); calls.clear()
bad = lambda *a, **k: {"ok": False, "error": "x"}
U.tick(told.append, log, now=now, launch=bad, gh=gh); U.tick(told.append, log, now=now + 3600, launch=launch, gh=gh); assert len(calls) == 1
print("ok")
