"""#2596 fast path: a fast-path / owner-now task starts while the day limit is used (all lanes busy, pace far ahead), an owner-now task goes
ahead of the queue, a Dot-only text without the owner's verified words does not make an owner-now task, and a failed check reverts the live change.
Run: python3 tools/runner/test_fast_path.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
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
# owner-now goes ahead of the whole queue (also ahead of P0 / express)
order = [i["number"] for i in sorted([iss(1, "P0"), iss(2, "express"), iss(3, "owner-now"), iss(4)], key=R.queue_key)]
assert order[0] == 3, order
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

# --- scope: runner and tooling files only, never the game
assert F.scope_ok(["tools/runner/runner.py", "docs/agents/flow-runner.md"]) == ""
assert "game" in F.scope_ok(["tools/runner/x.py", "oren2/core.html"])
assert F.scope_ok([]) != ""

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
print("ok")
