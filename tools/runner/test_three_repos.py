"""#2011 the three-repos skill: live status by script (steps -> issues), the one startup line, the stalled-move alarm,
the digest and the read-in lines in every role file. Run: python3 tools/runner/test_three_repos.py"""
import os, re, sys, tempfile
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import three_repos as T

ROOT = Path(__file__).resolve().parent.parent.parent
H = 3600; NOW = 1_800_000_000.0

# ---- the steps: T1-T5 are there, in order, each with its issue number ----
keys = [s["key"] for s in T.STEPS]
assert keys.index("T1") < keys.index("T2") < keys.index("T3") < keys.index("T4") < keys.index("T5"), keys
issue_of = {s["key"]: s["issues"] for s in T.STEPS}
assert issue_of["T1"] == [1633] and issue_of["T2"] == [1634] and issue_of["T3"] == [1635] and issue_of["T4"] == [1636] and issue_of["T5"] == [1637], issue_of
assert 796 in issue_of["cutover"] and 797 in issue_of["watch"]

# ---- live status: read from issues (cache dict or gh), never from notes; a failed read says 'unknown' ----
def fake(states):
    """states: {n: (state, [labels], updatedAt-seconds-ago)} -> an issue reader like T.read_issue"""
    def read(n):
        if n not in states: return None
        st, labels, ago = states[n]
        return {"number": n, "state": st, "labels": labels, "ago_min": ago}
    return read
allclosed = {n: ("CLOSED", [], 5000) for s in T.STEPS for n in s["issues"]}
rows = T.status(fake(allclosed))
assert all(r["status"] == "done" for r in rows), rows
st = dict(allclosed); st[1636] = ("OPEN", ["ready-for-agent", "P1", "no-automerge"], 90)
r = {x["key"]: x for x in T.status(fake(st))}
assert r["T4"]["status"] == "ready" and r["T4"]["owner"] is True, r["T4"]   # no-automerge = needs the owner's merge OK
st[1637] = ("OPEN", ["ready-for-agent", "P2"], 90); st[1636] = ("OPEN", ["ready-for-agent", "in-progress"], 10)
r = {x["key"]: x for x in T.status(fake(st))}
assert r["T4"]["status"] == "running" and r["T5"]["status"] == "waits for T4", (r["T4"], r["T5"])   # behind T4, whatever its label
st[1636] = ("CLOSED", [], 10)
assert {x["key"]: x for x in T.status(fake(st))}["T5"]["status"] == "ready"
st[1637] = ("OPEN", ["blocked"], 90)
assert {x["key"]: x for x in T.status(fake(st))}["T5"]["status"] == "blocked"
st[1637] = ("OPEN", ["ready-for-human"], 90)
x = {x["key"]: x for x in T.status(fake(st))}["T5"]; assert x["status"] == "waits for the owner", x
unk = {k: v for k, v in allclosed.items() if k != 1633}
assert {x["key"]: x for x in T.status(fake(unk))}["T1"]["status"] == "unknown"
lines = T.status_lines(T.status(fake(unk)))
assert "T1" in lines and "unknown" in lines and "#1633" in lines and "T5" in lines

# ---- the one startup line ----
one = T.one_line(T.status(fake({**st, 1637: ("OPEN", ["ready-for-agent"], 9)})))
assert "\n" not in one and one.startswith("three repos:") and "T5" in one and "skill three-repos" in one, one
assert "done" in T.one_line(T.status(fake(allclosed))) and "unknown" in T.one_line(T.status(lambda n: None))
import startup
t = startup.live_state(cache={"prs": [], "open": [], "closed": []}, gh=lambda *a: (1, ""), runs=Path(os.environ["RUNNER_RUNS"]))
assert "three repos:" in t, t   # `startup.py state` prints it for every role

# ---- #5284: the cache keeps only the 300 newest closed issues; an older one is not open, so it is closed: no read per issue ----
calls = []
def counting(*a): calls.append(a); return 1, ""
full = {"prs": [], "open": [{"number": 1637, "labels": [{"name": "blocked"}]}], "closed": [], "open_complete": True}
x = {r["key"]: r for r in T.live_rows(full, counting)}
assert calls == [] and x["T4"]["status"] == "done" and x["T5"]["status"] == "blocked", (calls, x)
T.live_rows({**full, "open_complete": False}, counting); assert calls, "an incomplete open list proves nothing: the issue is read"

# ---- the alarm: an open ready move issue that nobody started for 60 min ----
ISS = lambda n, labels, body="": {"number": n, "labels": labels, "body": body}
ready = [ISS(1636, ["ready-for-agent", "P1"])]
seen, out = T.stalled(ready, NOW, {}, open_nums={1636})
assert out == [] and seen == {"1636": NOW}, "first sight only starts the clock"
seen2, out = T.stalled(ready, NOW + 59 * 60, seen, open_nums={1636}); assert out == [], out
seen3, out = T.stalled(ready, NOW + 61 * 60, seen, open_nums={1636}); assert len(out) == 1 and "#1636" in out[0] and "60" in out[0], out
# started (in-progress), blocked, not ready, or waiting for an open Blocked by = no alarm, and the clock resets
for lb, body in ((["ready-for-agent", "in-progress"], ""), (["ready-for-agent", "blocked"], ""), (["P1"], ""),
                 (["ready-for-agent"], "Blocked by: #1634"), (["ready-for-agent", "manual"], "")):
    s, o = T.stalled([ISS(1636, lb, body)], NOW + 5 * H, seen, open_nums={1636, 1634}); assert o == [] and s == {}, (lb, body, s, o)
# a Blocked by that is already closed does not hold it
s, o = T.stalled([ISS(1636, ["ready-for-agent"], "Blocked by: #1634")], NOW + 5 * H, seen, open_nums={1636}); assert len(o) == 1, o
# an issue outside the move never alarms
s, o = T.stalled([ISS(5, ["ready-for-agent"])], NOW + 5 * H, {"5": NOW}, open_nums={5}); assert o == [] and s == {}
assert T.STALL_MIN == 60

# ---- the digest of the owner decisions + the skill file ----
skill = (ROOT / ".claude/skills/three-repos/SKILL.md").read_text(encoding="utf-8")
assert skill.startswith("---\nname: three-repos\n") and "description:" in skill.split("---")[1]
for need in ("infra", "game", "data", "INFRA public", "DATA private", "no freeze", "python3 tools/runner/three_repos.py", "docs/plan-three-repos.md"):
    assert need.lower() in skill.lower(), need
for s in T.STEPS:
    for n in s["issues"]: assert f"#{n}" in skill, f"skill must name #{n} (step {s['key']})"
assert "## Owner decisions" in skill and "## Blocked on the owner" in skill
assert "oren_study" in skill and "sw-factory" in skill and "learn-quest" in skill and "family-vault" in skill
assert len(skill) < 9000, len(skill)
# neutral text: no kid name (the build token is allowed), no play data
assert "{{KID_NAME" not in skill

# ---- every role file names the skill in one line ----
role_files = ["ORCHESTRATOR.md", "docs/roles/EXECUTOR.md", "docs/roles/INSPECTOR_HANDOFF.template.md"]
for f in role_files:
    txt = (ROOT / f).read_text(encoding="utf-8")
    assert len([l for l in txt.splitlines() if ".claude/skills/three-repos" in l]) == 1, f
import recover, runner
assert ".claude/skills/three-repos" in recover.INBOX_PROMPT
assert ".claude/skills/three-repos" in runner.worker_prompt(1, "pack") and ".claude/skills/three-repos" in runner.remote_worker_prompt(1, "pack")
# the start-up caps still hold with the new lines
assert startup.over(ROOT, Path(os.environ["RUNNER_RUNS"])) == [], startup.over(ROOT, Path(os.environ["RUNNER_RUNS"]))
print("test_three_repos OK")
