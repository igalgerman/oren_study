"""#2475 express cap: 6 express requested -> 3 run, 3 downgraded with a comment; show stopper / express without reason refused; alarm with a fake queue.
Run: python3 tools/runner/test_express_cap.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import time
import express_cap as E

def iss(n, *labels, at=None): return {"number": n, "labels": list(labels), "labeled_at": at if at is not None else n}
NOW = 1_800_000_000; st = lambda: os.path.join(os.environ["RUNNER_RUNS"], "s%s.json" % time.time())

# 6 express requested among 10 running (3 normal + 1 show stopper): 3 stay, the 3 NEWEST are downgraded, each with a comment
running = [iss(i, "express") for i in range(1, 7)] + [iss(7), iss(8), iss(9), iss(10, "showstopper")]
calls = []
drop = E.tick(running, now=NOW, downgrade=lambda n, c: calls.append((n, c)), state=st())
assert drop == [4, 5, 6] and [n for n, _ in calls] == [4, 5, 6], (drop, calls)
assert all("downgraded" in c and "owner is not asked" in c for _, c in calls)
# 30 percent rule: 3 express among 6 running is over 30% (floor(1.8) = 1 allowed)
assert E.plan([iss(i, "express") for i in range(1, 4)] + [iss(4), iss(5), iss(6)]) == [2, 3]
# show stoppers are never downgraded, even with a full queue of them
assert E.plan([iss(i, "showstopper", "express") for i in range(1, 8)]) == []
# a lone express item is kept
assert E.plan([iss(1, "express")]) == []

# a show stopper (or express) without a reason line is refused; with one it passes; other labels are never checked
assert "no reason line" in E.refuse("showstopper", ["body without reason", "a comment"])
assert "no reason line" in E.refuse("express", ["Reason:   "])
assert E.refuse("showstopper", ["x", "Reason: red main blocks every merge"]) == ""
assert E.refuse("express", ["intro\nreason: owner urgent order"]) == ""
assert E.refuse("P1", [""]) == ""

# alarm with a fake queue: over 30% shows no alarm before 2 h, ONE alarm after, none again, cleared when the share falls
q = [iss(1, "express"), iss(2, "express"), iss(3), iss(4)]       # 50%
told, p = [], st()
E.tick(q, now=NOW, alarm=told.append, state=p); assert told == []
E.tick(q, now=NOW + 3600, alarm=told.append, state=p); assert told == []
E.tick(q, now=NOW + 2 * 3600 + 5, alarm=told.append, state=p); assert len(told) == 1, told
assert "#1" in told[0] and "#2" in told[0] and "50%" in told[0], told[0]
E.tick(q, now=NOW + 3 * 3600, alarm=told.append, state=p); assert len(told) == 1
E.tick([iss(1, "express")] + [iss(i) for i in range(2, 9)], now=NOW + 4 * 3600, alarm=told.append, state=p)   # 12%: cleared
E.tick(q, now=NOW + 5 * 3600, alarm=told.append, state=p); E.tick(q, now=NOW + 7 * 3600 + 10, alarm=told.append, state=p); assert len(told) == 2

# daily line: once per day with counts and share
lines, p = [], st()
E.tick(running, now=NOW, daily=lines.append, state=p); E.tick(running, now=NOW + 60, daily=lines.append, state=p)
assert lines == ["express 6, show stoppers 1, share 60% (6/10 running)"], lines
E.tick(running, now=NOW + 86400 + 60, daily=lines.append, state=p); assert len(lines) == 2
print("ok")
