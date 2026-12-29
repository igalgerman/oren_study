"""#2475 express cap: 6 express requested -> 3 run, 3 downgraded with a comment; show stopper / express without reason refused; alarm with a fake queue.
Run: python3 tools/runner/test_express_cap.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import time
import express_cap as E

def iss(n, *labels, at=None): return {"number": n, "labels": list(labels), "labeled_at": at if at is not None else n}
NOW = 1_800_000_000; st = lambda: os.path.join(os.environ["RUNNER_RUNS"], "s%s.json" % time.time())

# #6440: X = config express_lanes (3), no percent rule. 6 express requested among 10 running: 3 stay, the 3 NEWEST are downgraded, each with a comment
running = [iss(i, "express") for i in range(1, 7)] + [iss(7), iss(8), iss(9), iss(10, "showstopper")]
calls = []
drop = E.tick(running, now=NOW, downgrade=lambda n, c: calls.append((n, c)), state=st())
assert E.cap_n() == 3 and drop == [4, 5, 6] and [n for n, _ in calls] == [4, 5, 6], (drop, calls)
assert all("downgraded" in c and "owner is not asked" in c and "At most 3" in c for _, c in calls)
# inside X nothing is downgraded, however small the queue
assert E.plan([iss(i, "express") for i in range(1, 4)] + [iss(4), iss(5), iss(6)]) == []
# show stoppers are never downgraded, even with a full queue of them
assert E.plan([iss(i, "showstopper", "express") for i in range(1, 8)]) == []

# a show stopper (or express) without a reason line is refused; with one it passes; other labels are never checked
assert "no reason line" in E.refuse("showstopper", ["body without reason", "a comment"])
assert "no reason line" in E.refuse("express", ["Reason:   "])
assert E.refuse("showstopper", ["x", "Reason: red main blocks every merge"]) == ""
assert E.refuse("express", ["intro\nreason: owner urgent order"]) == ""
assert E.refuse("P1", [""]) == ""

# alarm with a fake queue: more than X express shows no alarm before 2 h, ONE alarm after, none again, cleared when the count falls
q = [iss(1, "express"), iss(2, "express"), iss(3, "express"), iss(4, "express")]
told, p = [], st()
E.tick(q, now=NOW, alarm=told.append, state=p); assert told == []
E.tick(q, now=NOW + 3600, alarm=told.append, state=p); assert told == []
E.tick(q, now=NOW + 2 * 3600 + 5, alarm=told.append, state=p); assert len(told) == 1, told
assert "#1" in told[0] and "#4" in told[0] and "3 express lanes" in told[0], told[0]
E.tick(q, now=NOW + 3 * 3600, alarm=told.append, state=p); assert len(told) == 1
E.tick(q[:3], now=NOW + 4 * 3600, alarm=told.append, state=p)   # X running (100 percent of the queue): cleared
E.tick(q, now=NOW + 5 * 3600, alarm=told.append, state=p); E.tick(q, now=NOW + 7 * 3600 + 10, alarm=told.append, state=p); assert len(told) == 2

# daily line: once per day with counts and share
lines, p = [], st()
E.tick(running, now=NOW, daily=lines.append, state=p); E.tick(running, now=NOW + 60, daily=lines.append, state=p)
assert lines == ["express 6, show stoppers 1, share 60% (6/10 running)"], lines
E.tick(running, now=NOW + 86400 + 60, daily=lines.append, state=p); assert len(lines) == 2
# review fixes: system-set express (canary, Health-filed) is kept over the cap
sysq = [iss(1, "express", "canary"), iss(2, "express", "canary"), dict(iss(3, "express"), title="Health: G3 red"), dict(iss(4, "express"), title="Health regression: Q6 x"),
        iss(5, "express"), iss(6), iss(7), iss(8)]
assert E.plan(sysq) == [] and E.plan(sysq, 0) == [5], E.plan(sysq)
assert not set(E.plan(sysq)) & {1, 2, 3, 4}
# a show stopper alarms ONCE per running issue, again only after it left and came back
sa, p = [], st()
E.tick([iss(10, "showstopper"), iss(11)], now=NOW, show_alarm=sa.append, state=p); E.tick([iss(10, "showstopper"), iss(11)], now=NOW + 600, show_alarm=sa.append, state=p)
assert len(sa) == 1 and "#10" in sa[0], sa
E.tick([iss(11)], now=NOW + 1200, show_alarm=sa.append, state=p); E.tick([iss(10, "showstopper")], now=NOW + 1800, show_alarm=sa.append, state=p); assert len(sa) == 2
# newest = when the label was added: an older express issue with a fresh comment (new updatedAt) is still kept
import json
ev = lambda *pairs: json.dumps([{"event": "labeled", "label": {"name": l}, "created_at": t} for l, t in pairs] + [{"event": "commented", "created_at": "2026-12-06T00:00:00Z"}])
old, new = E.events_time(ev(("express", "2026-12-05T10:00:00Z")), "express"), E.events_time(ev(("P1", "2026-12-05T23:00:00Z"), ("express", "2026-12-05T20:00:00Z")), "express")
assert 0 < old < new and E.events_time("not json", "express") == 0 and E.events_time("[]", "express") == 0
# #5692: every page of the events is read: the newest express label is on page 2 (GitHub lists the oldest first, 100 a page)
class Gh:
    REPO = "o/r"
    def __init__(self, events, broken=0): self.events, self.broken, self.pages = events, broken, []
    def run(self, cmd):
        import re
        path = cmd[-1]; assert cmd[:2] == ["gh", "api"] and path.startswith("repos/o/r/issues/7/events?"), cmd
        q = dict(re.findall(r"(\w+)=(\d+)", path)); size, page = int(q.get("per_page", 30)), int(q.get("page", 1)); assert size <= 100
        self.pages.append(page)
        return (1, "502") if page == self.broken else (0, json.dumps(self.events[(page - 1) * size:page * size]))
row = lambda t, l="express": {"event": "labeled", "label": {"name": l}, "created_at": t}
long_ = [row("2026-12-01T10:00:00Z")] + [{"event": "mentioned", "created_at": "2026-12-02T10:00:00Z"}] * 149 + [row("2026-12-05T10:00:00Z")]
assert E.labeled_at(7, "express", Gh(long_)) == old, "the newest express label, not the one on the first page"
g = Gh(long_[:100]); assert E.labeled_at(7, "express", g) > 0 and g.pages == [1, 2]      # exactly full page: the next one is asked
g = Gh(long_[:5]); E.labeled_at(7, "express", g); assert g.pages == [1]                  # a short list: one read, as before
assert E.labeled_at(7, "express", Gh(long_, broken=2)) == 0                              # an unreadable page: unknown, never half an answer
kept = E.plan([iss(1, "express", at=old), iss(2, "express", at=new), iss(3, "express", at=new + 5)] + [iss(i) for i in range(4, 7)])
assert kept == [], kept
assert E.plan([iss(1, "express", at=old), iss(2, "express", at=new), iss(3, "express", at=new + 5)], 1) == [2, 3]      # allowed 1: the OLDEST label time stays, however fresh its comments are
print("ok")
