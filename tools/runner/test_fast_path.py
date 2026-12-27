"""#2596 fast path: a fast-path / owner-now task starts while the day limit is used (all lanes busy, pace far ahead), an owner-now task goes
ahead of the queue, a Dot-only text without the owner's verified words does not make an owner-now task, and a failed check reverts the live change.
Run: python3 tools/runner/test_fast_path.py"""
import io
import json
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
from contextlib import redirect_stdout
from unittest.mock import patch

os.environ["OREN_TEST"] = "1"
import fast_path as F
import runner as R

def iss(n, *labels, at="2026-12-06T10:00:00Z"):
    return {"number": n, "labels": ["pack", "ready-for-agent", *labels], "createdAt": at, "body": "## Acceptance\n1. x\n"}

# --- 1+2: day limit used = 0 lanes left (max_parallel 0 / all busy): a fast-path task still starts in its own slot; a normal one waits
busy = [dict(iss(90 + k, "in-progress"), labels=["pack", "in-progress"]) for k in range(3)]
q = busy + [iss(1), iss(2, "fast-path")]
assert [i["number"] for i in R.select(q, 3, 8, 0, 0, None, (), None, None, 0, 1)] == [2], "fast-path starts with every lane busy"
assert [i["number"] for i in R.select(q, 3, 8, 0, 0, None, (), None, None, 0, 0)] == [], "fast_lanes = 0 = off"
assert [i["number"] for i in R.select([iss(1), iss(2, "fast-path")], 0, 8, 0, 0, None, (), None, None, 0, 1)] == [2], "0 lanes (day limit used): only the fast task"
# the fast slot is ONE (fast_lanes): a second fast task waits while the first runs
q2 = busy + [iss(3, "in-progress", "fast-path"), iss(4, "fast-path")]
assert R.select(q2, 3, 8, 0, 0, None, (), None, None, 0, 1) == []
# a game / core task is out of scope: no fast slot
assert R.select(busy + [iss(5, "fast-path", "core")], 3, 8, 0, 0, None, (), None, None, 0, 1) == []
# owner-now is first of the owner orders (#5720: only a show stopper, P0, goes ahead of it)
order = [i["number"] for i in sorted([iss(1, "P0"), iss(2, "express"), iss(3, "owner-now"), iss(4)], key=R.queue_key)]
assert order[:2] == [1, 3], order
# the pace hold / governor stop do not hold a fast task back (fast_path.urgent), the week stop (99) still does
assert F.urgent(["fast-path"]) and F.urgent(["owner-now"]) and not F.urgent(["pack"])

# --- 8: owner path: only the owner's own words count
OWN = "U_OWNER"
chat = {"via": "chat", "quote": "do it now: fix the runner loop"}
assert F.owner_order_ok(chat, OWN) == ""
slack = {"via": "slack", "user": OWN, "quote": "do it now", "thread": "1.1", "order_thread": "1.1"}
assert F.owner_order_ok(slack, OWN) == ""
assert "owner" in F.owner_order_ok(dict(slack, user="U_OTHER"), OWN)                 # someone else
assert "thread" in F.owner_order_ok(dict(slack, thread="2.2"), OWN)                  # not the same thread
dot_ok = {"via": "dot", "from_owner": True, "user": OWN, "quote": "do it now", "thread": "1.1", "order_thread": "1.1"}
assert F.owner_order_ok(dot_ok, OWN) == ""                                          # Dot relays the verified owner with the quote
assert F.owner_order_ok({"via": "dot", "text": "ACK, starting"}, OWN) != ""         # Dot-only text, no owner quote
assert F.owner_order_ok(dict(dot_ok, quote=""), OWN) != ""                          # no quote
assert F.owner_order_ok(dict(dot_ok, user=""), OWN) != ""                           # no verified Slack id
assert F.owner_order_ok(dict(dot_ok, from_owner=False), OWN) != ""                  # Dot's own idea
assert F.owner_order_ok(dict(dot_ok, unsure=True), OWN) != ""                       # Dot unsure: the owner confirms first
assert F.owner_order_ok(dict(dot_ok, unsure=True, confirmed=True), OWN) == ""       # ... and after the confirm it starts
assert F.owner_order_ok({"via": "bot", "quote": "do it now"}, OWN) != ""            # any other bot / agent text
# the labeler: owner-now needs the verified order, fast-path needs a Reason line
assert F.label_refused("owner-now", "Reason: x", None, OWN) != ""
assert F.label_refused("owner-now", "", dot_ok, OWN) == ""
assert F.label_refused("fast-path", "no reason here", None, OWN) != ""
assert F.label_refused("fast-path", "intro\nReason: factory stalled", None, OWN) == ""

# #6031: the label command only counts the issue body if its author is trusted.
def label_from_body(login):
    issue = {"author": {"login": login}, "body": "Reason: factory stalled", "comments": []}

    def fake_gh(*args):
        if args[:2] == ("issue", "view"):
            fields = args[args.index("--json") + 1].split(",")
            return 0, json.dumps({field: issue[field] for field in fields})
        return 0, ""

    output = io.StringIO()
    with patch.object(R, "gh", side_effect=fake_gh) as gh, patch.object(F, "_owner_id", return_value=""), redirect_stdout(output):
        code = F.main(["label", "1", "fast-path", "--kind", "sos"])
    edits = [call.args for call in gh.call_args_list if call.args[:2] == ("issue", "edit")]
    return code, output.getvalue(), edits

code, output, edits = label_from_body("someone-else")
assert code == 2 and "refused: no reason line" in output and not edits, (code, output, edits)
code, output, edits = label_from_body(F.trust.OWNER)
assert code == 0 and edits == [("issue", "edit", "1", "--add-label", "fast-path", "--add-label", "fast-sos")], (code, output, edits)

# --- scope: runner and tooling files only, never the game
assert F.scope_ok(["tools/runner/runner.py", "docs/agents/flow-runner.md"]) == ""
assert "game" in F.scope_ok(["tools/runner/x.py", "oren2/core.html"])
assert "out of scope" in F.scope_ok(["tools/../.claude/settings.json"]) and "out of scope" in F.scope_ok(["docs/agents/../../oren2/core.html"])   # #5924
d = {"author": {"login": F.trust.OWNER}, "body": "no reason", "comments": [{"author": {"login": "someone-else"}, "body": "Reason: x"}, {"author": {"login": F.trust.OWNER}, "body": "hello"}]}
assert F.trusted_texts(d) == ["no reason", "hello"]
assert F.scope_ok([]) != ""
assert "out of scope" in F.scope_ok([".claude/settings.json"]) and "out of scope" in F.scope_ok([".claude/hooks/guard.py"])   # settings and permissions are a hard stop

# --- path name for the log line: sos / warning / owner, from the labels (never a vague 'fast')
assert F.path_of(["fast-path", "fast-sos"]) == "sos" and F.path_of(["fast-path", "fast-warning"]) == "warning" and F.path_of(["owner-now"]) == "owner"
assert F.path_of(["fast-path"]) == "unset"
assert F.kind_label("sos") == "fast-sos" and F.kind_label("warning") == "fast-warning" and F.kind_label("x") == ""

# --- 3: one log line per use: time, why, files, outcome
p = os.path.join(os.environ["RUNNER_RUNS"], "fp.log")
line = F.log_use(2595, "sos", "factory stalled", ["tools/runner/a.py"], "started", path=p, now=1_800_000_000)
rows = open(p, encoding="utf-8").read().splitlines()
assert rows == [line] and len(rows) == 1 and "#2595" in line and "sos" in line and "factory stalled" in line and "tools/runner/a.py" in line and "started" in line and "\n" not in line, line
F.log_use(2595, "sos", "factory stalled", ["tools/runner/a.py"], "merged", path=p, now=1_800_000_100)
assert len(open(p, encoding="utf-8").read().splitlines()) == 2

# --- 5: a failed check (review or CI) reverts the live change, a green one keeps it; each outcome is logged
calls = []
res = F.settle(7, ["abc123", "def456"], "red", revert=lambda shas: calls.append(shas) or True, path=p, why="warning", files=["tools/runner/a.py"])
assert calls == [["def456", "abc123"]] and res == "reverted", (calls, res)             # newest first
assert "reverted" in open(p, encoding="utf-8").read().splitlines()[-1]
calls.clear()
assert F.settle(8, ["abc"], "green", revert=lambda s: calls.append(s), path=p, why="owner", files=["tools/runner/a.py"]) == "merged" and calls == []
assert F.settle(9, ["abc"], "red", revert=lambda s: False, path=p, why="sos", files=[]) == "revert-failed"   # a failed revert is said loudly, not hidden
assert F.revert_cmd(["a", "b"]) == ["git", "revert", "--no-edit", "a", "b"]
# the week stop (99 %) still stops a fast task; a governor stop below it lets it start (hard stops stay)
fq = [iss(2, "owner-now")]
assert R.stop_filter(fq, {"stop": True, "week_pct": 99}) == []
assert [c["number"] for c in R.stop_filter(fq, {"stop": True, "week_pct": 50, "pct": 50})] == [2]
assert R.stop_filter([iss(1)], {"stop": True, "week_pct": 50, "pct": 50}) == []
# one-shot CLI scope check
assert F.main(["scope", "tools/runner/a.py"]) == 0 and F.main(["scope", "oren2/core.html"]) == 2
# --- review round: acceptance 7/8 through the REAL start path (pass_choice), 0 lanes and every lane busy
gv0 = {"lanes": 0, "stop": False, "pct": 10, "week_pct": 10, "limit_hit": False, "pace_far": True}
def fi(n, *labels): return dict(iss(n, *labels), title=f"t{n}", labels=["pack", "ready-for-agent", *labels])
none_locked = lambda n: False
R.FAST_LOCAL = 0
pc = R.pass_choice([fi(1), fi(2, "owner-now")], 0, 0, gv0, 0, none_locked, where=lambda n: "remote", off=lambda n: False)
assert [(c["number"], w) for c, w in pc] == [(2, "remote")], pc        # day limit used, 0 lanes, far ahead of pace: only owner-now starts (cloud: no local worker allowed)
busy3 = [dict(fi(90 + k), labels=["pack", "in-progress"]) for k in range(3)]
pc = R.pass_choice(busy3 + [fi(1), fi(2, "owner-now")], 0, 3, dict(gv0, lanes=3, pace_far=False), 0, none_locked, where=lambda n: "remote", off=lambda n: False)
assert [c["number"] for c, w in pc] == [2], pc                          # every lane busy: owner-now still starts, the normal one waits
# Dot-only text makes no owner-now label (labeler) -> an issue without the label waits like any other
assert F.owner_order_ok({"via": "dot", "text": "ACK"}, OWN) != ""
# --- review round: a local fast worker (config fast_local = 1) even with local_lanes = 0 and a cloud refusal pause (remote lanes 0)
R.FAST_LOCAL = 1
pc = R.pass_choice([fi(1), fi(2, "fast-path")], 0, 0, gv0, 0, none_locked, where=lambda n: "remote", off=lambda n: False)
assert [(c["number"], w) for c, w in pc] == [(2, "local")], pc
assert R.local_start_where("local", 0, fast=True) == ("local", False) and R.local_start_where("local", 0) == ("remote", True)   # process() keeps it local only for a fast task
assert R.local_start_where("local", 0, fast=True, fast_local=0) == ("remote", True)
# a second fast task while one fast worker runs locally: it goes to the cloud (still its own slot is full -> waits in select)
pc = R.pass_choice([dict(fi(3, "fast-path"), labels=["pack", "fast-path", "in-progress"]), fi(2, "owner-now")], 0, 0, gv0, 0, none_locked, where=lambda n: "local", off=lambda n: False)
assert pc == [], pc          # the one fast slot is taken
# PC busy (load watch): no local fast worker, falls back to the cloud
pc = R.pass_choice([fi(2, "fast-path")], 0, 0, gv0, 0, none_locked, where=lambda n: "remote", off=lambda n: False, fast_local_ok=False)
assert [(c["number"], w) for c, w in pc] == [(2, "remote")], pc
R.FAST_LOCAL = 0

# --- review round: settle is really called: process() result -> check -> revert of the live commits (real git repo)
import subprocess
d = tempfile.mkdtemp(prefix="fp-git-")
g = lambda *a: subprocess.run(["git", "-C", d, *a], capture_output=True, text=True, check=True).stdout.strip()
g("init", "-q", "-b", "main"); g("config", "user.email", "t@t"); g("config", "user.name", "t")
open(os.path.join(d, "a.txt"), "w").write("1\n"); g("add", "."); g("commit", "-qm", "base"); g("update-ref", "refs/remotes/origin/main", "HEAD")
open(os.path.join(d, "a.txt"), "w").write("2\n"); g("commit", "-qam", "live fix\n\nFast-path: #77")
open(os.path.join(d, "b.txt"), "w").write("x\n"); g("add", "."); g("commit", "-qm", "other live work\n\nFast-path: #78")
shas = F.live_shas(77, d)
assert len(shas) == 1 and F.live_shas(5, d) == [], shas
p2 = os.path.join(os.environ["RUNNER_RUNS"], "fp2.log")
assert F.finish(77, "BLOCKED: CI red after 2 resolve rounds", ["fast-path", "fast-sos"], d, files=["tools/runner/a.py"], path=p2) == "reverted"
assert open(os.path.join(d, "a.txt")).read() == "1\n" and os.path.exists(os.path.join(d, "b.txt")), "only #77 is reverted"
last = open(p2, encoding="utf-8").read().splitlines()[-1]
assert "#77" in last and "| sos |" in last and "tools/runner/a.py" in last and "reverted" in last, last
assert F.finish(78, "DONE deployed", ["owner-now"], d, files=["tools/runner/b.py"], path=p2) == "merged" and os.path.exists(os.path.join(d, "b.txt"))
assert "| owner |" in open(p2, encoding="utf-8").read().splitlines()[-1]
assert F.finish(79, "PARKED: waiting", ["fast-path"], d, path=p2) == "waiting"      # a parked run is neither merged nor reverted yet
assert F.finish(80, "BLOCKED: x", ["fast-path", "fast-sos"], d, path=p2) == "red (nothing live to revert)"
assert F.finish(81, "x", ["pack"], d, path=p2) is None                                # not a fast task: nothing
print("ok")
