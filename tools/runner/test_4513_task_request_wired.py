"""#4513: an owner task start keeps the exact request (#2755): a blocked request starts NOTHING (no issue, no terminal), nothing is substituted without consent,
requested vs actual is logged (task_requests.jsonl) and shown in the result line. Run: python3 tools/runner/test_4513_task_request_wired.py"""
import os, tempfile, json
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
home = os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="home-test-")
import owner_task as O, task_request as TR

lg = os.path.join(tempfile.mkdtemp(), "o.log")
made, cmds = [], []
def mk(t, b, l): made.append((t, b, l)); return 9101
def sp(c): cmds.append(c); return 0
OWN = "UOWNER"
def rows(): 
    p = os.path.join(home, "audit", "task_requests.jsonl")
    return [json.loads(l) for l in open(p, encoding="utf-8").read().splitlines()] if os.path.exists(p) else []

# 1. a blocked request (a model that is not available) starts nothing, says why, and is logged as requested vs actual
req = TR.make("owner", "gpt-9", "high", "normal", "dummy task")
ok, line = O.start("dummy: add a hello file", "do the dummy", "local", {"via": "chat"}, OWN, mk, sp, logpath=lg, request=req)
assert not ok and made == [] and cmds == [], "a blocked request starts nothing: no issue, no terminal"
assert "REQUESTED model=gpt-9 effort=high urgency=normal" in line and "ACTUAL none" in line and "BLOCKED" in line, line
r = rows(); assert len(r) == 1 and r[0]["actual"] is None and r[0]["requested"]["model"] == "gpt-9" and r[0]["blocked"], r

# 1b. an urgency that is not available is blocked too (never a silent 'normal')
ok, line = O.start("x", "go", "local", {"via": "chat"}, OWN, mk, sp, logpath=lg, request=TR.make("owner", "sonnet", "high", "yesterday", "x"))
assert not ok and made == [] and "urgency" in line, line

# 1c. no consent, no substitute: a substitute without consent still starts nothing; with the owner's consent it starts the substitute and says so
ok, line = O.start("x", "go", "local", {"via": "chat"}, OWN, mk, sp, logpath=lg, request=req, substitute={"model": "sonnet"})
assert not ok and made == [] and cmds == []
ok, line = O.start("x", "go", "local", {"via": "chat"}, OWN, mk, sp, logpath=lg, request=req, substitute={"model": "sonnet"}, consent={"by": "owner"})
assert ok and made and "REQUESTED model=gpt-9" in line and "ACTUAL model=sonnet effort=high urgency=normal consent=owner" in line, line
assert cmds[0][cmds[0].index("claude") + 1:cmds[0].index("claude") + 5] == ["--model", "sonnet", "--effort", "high"], cmds[0]

# 2. an available request starts as asked: the terminal gets the exact model and effort, the result line shows requested == actual
made.clear(); cmds.clear()
ok, line = O.start("dummy", "go", "local", {"via": "chat"}, OWN, mk, sp, logpath=lg, request=TR.make("owner", "opus", "high", "normal", "dummy"))
assert ok and "REQUESTED model=opus effort=high urgency=normal | ACTUAL model=opus effort=high urgency=normal" in line, line
i = cmds[0].index("claude"); assert cmds[0][i:i + 5] == ["claude", "--model", "opus", "--effort", "high"], cmds[0]
assert len(rows()) == 5 and rows()[-1]["actual"]["model"] == "opus"

# 3. no request given: nothing changes (the old start, no log row, the plain claude command)
n = len(rows()); made.clear(); cmds.clear()
ok, line = O.start("dummy", "go", "local", {"via": "chat"}, OWN, mk, sp, logpath=lg)
assert ok and "REQUESTED" not in line and len(rows()) == n and cmds[0][cmds[0].index("claude"):][:5] == ["claude", "--model", "sonnet", "--effort", "medium"], (line, cmds)

# 4. cloud: a blocked request starts nothing either; an accepted one writes the request into the issue body
made.clear()
ok, line = O.start("x", "go", "cloud", {"via": "chat"}, OWN, mk, sp, logpath=lg, request=TR.make("owner", "gpt-9", "high", "normal", "x"))
assert not ok and made == []
ok, line = O.start("x", "go", "cloud", {"via": "chat"}, OWN, mk, sp, logpath=lg, request=TR.make("owner", "sonnet", "high", "normal", "x"))
assert ok and "Requested: model=sonnet effort=high urgency=normal" in made[0][1] and "REQUESTED" in line, (line, made)

# 5. the CLI builds the request only from the owner's own flags (--model/--effort/--urgency)
assert O.request_from_args("", "", "", "task") is None
q = O.request_from_args("opus", "", "", "do it"); assert q == TR.make("owner", "opus", "high", "normal", "do it"), q
print("OK")
