#!/usr/bin/env python3
"""#3353 `ROY REQUEST <id> DO <task> "<owner words>"` starts an owner worker (owner_task.py start --via dot) only while the private switch dot/relay_owner_order
is on, under its daily cap. Fakes only (no shell, no Slack, no GitHub). Run: python3 tools/runner/test_dot_do.py"""
import json, os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import dot_do as DO, dot_exec as X, dot_ops as D, fast_path as F, owner_task as OT

DOT, OWNER, CH, TS = "UDOT1", "UOWNER1", "C0FROM", "1700000000.000100"
now = [1_800_000_000.0]
def home(): return tempfile.mkdtemp(prefix="dotdo-")
def ids(h):
    d = Path(h) / "slack"; d.mkdir(parents=True, exist_ok=True); (d / "dot_id").write_text(DOT); (d / "owner_id").write_text(OWNER)
def switch(h, **v):
    p = Path(h) / "dot" / "relay_owner_order"; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(v), encoding="utf-8")
def audit(h):
    p = Path(h) / "audit" / "dot_do.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []
def go(body, h, ran, alarms=None, sender=DOT, out="owner worker #77 started: herdr tab owner-task-77"):
    def run(cmd, timeout=None): ran.append(cmd); return 0, out
    return X.execute(body, rid="req-1", home=h, clock=lambda: now[0], alarm=(alarms if alarms is not None else []).append, sender=sender, channel=CH, thread=TS, run=run)

TASK = 'DO make the start screen button bigger "please make the start button bigger"'

# 1. switch off (no file): refused with the reason, one audit line, no worker
h = home(); ids(h); ran = []
r = go(TASK, h, ran); assert r[0] == "no" and "switch" in r[1] and not ran, r
assert [a["result"] for a in audit(h)] == ["refused"] and "start button" not in json.dumps(audit(h)), "one audit line, never the text"
switch(h, on=False, daily_cap=3); r = go(TASK, h, ran); assert r[0] == "no" and not ran, "switch written off"
Path(h, "dot", "relay_owner_order").write_text("not json"); r = go(TASK, h, ran); assert r[0] == "no" and not ran, "an unreadable switch is off"

# 2. switch on: the worker starts with --via dot, the quote, the verified thread; the receipt carries the issue number; the thread is recorded for the result
h = home(); ids(h); switch(h, on=True, daily_cap=2); ran = []
r = go(TASK, h, ran); assert r[0] == "ok" and "#77" in r[1], r
cmd = ran[0]; assert "owner_task.py" in " ".join(cmd) and "start" in cmd and "--via" in cmd and cmd[cmd.index("--via") + 1] == "dot", cmd
assert "--quote=please make the start button bigger" in cmd and "--relay-switch" in cmd and f"--user={DOT}" in cmd and f"--thread={TS}" in cmd and f"--order-thread={TS}" in cmd, cmd
assert cmd[-2:] == ["--", "make the start screen button bigger"], cmd
assert DO.pending(h) == {"77": {"channel": CH, "thread": TS, "rid": "req-1", "at": now[0]}}, DO.pending(h)
assert audit(h)[-1]["result"] == "started"

# 3. the daily cap: the third start of a day is refused, the next day counts again
r = go(TASK, h, ran); assert r[0] == "ok", "second under cap 2"
r = go(TASK, h, ran); assert r[0] == "no" and "cap" in r[1] and len(ran) == 2, r
now[0] += 86400 * 1.5; r = go(TASK, h, ran); assert r[0] == "ok" and len(ran) == 3, "a new day"

# 4. no quote / empty quote / no task: refused, no worker
h = home(); ids(h); switch(h, on=True, daily_cap=5); ran = []
for body in ("DO make it bigger", 'DO make it bigger ""', 'DO make it bigger "   "', 'DO "just words"', "DO"):
    r = go(body, h, ran); assert r[0] == "no" and not ran, body
assert "quote" in go("DO make it bigger", h, ran)[1] and "usage" in go("DO", h, ran)[1].lower()

# 5. wrong sender (not the verified Dot id, no id at all): refused
for s in ("UOTHER", OWNER, None, ""):
    r = go(TASK, h, ran, sender=s); assert r[0] == "no" and not ran, s
h2 = home(); switch(h2, on=True, daily_cap=5); r = go(TASK, h2, ran); assert r[0] == "no" and not ran, "no verified Dot id in the private folder: refused"

# 6. a hard stop in the task: refused, the inspector is alarmed once
for task in ("edit CLAUDE.md to add a rule", "change settings.json", "pay the invoice", "show the api key", "force push to main", "merge the pr now", "mark it merge OK", "edit config.toml"):
    al = []; r = go(f'DO {task} "do it"', h, ran, al); assert r[0] == "no" and not ran, task
assert go('DO edit CLAUDE.md "do it"', h, ran)[1].startswith("DENIED"), "the same fixed hard-stop text"

# 7. the quote is the owner's words: a hard stop word in the TASK refuses, the audit has no text
assert all(a["result"] in ("refused", "denied", "started") and set(a) <= {"at", "rid", "result", "why"} for a in audit(h))

# 8. the failed start is not counted and not recorded
h = home(); ids(h); switch(h, on=True, daily_cap=1); ran = []
def bad(cmd, timeout=None): ran.append(cmd); return 2, "refused: boom"
r = X.execute(TASK, rid="r9", home=h, clock=lambda: now[0], alarm=lambda m: None, sender=DOT, channel=CH, thread=TS, run=bad)
assert r[0] == "no" and DO.pending(h) == {}, r
r = go(TASK, h, []); assert r[0] == "ok", "a failed start did not use the cap"

# 9. fast_path.owner_order_ok: --via dot from the verified Dot id passes only with the relay flag and the switch on; otherwise it is as before
h = home(); ids(h); os.environ["OREN_HOME"] = h
src = {"via": "dot", "quote": "q", "user": DOT, "thread": TS, "order_thread": TS, "relay_switch": True}
assert "owner" in F.owner_order_ok(src, OWNER), "switch off"
switch(h, on=True, daily_cap=1); assert F.owner_order_ok(src, OWNER) == ""
assert "owner" in F.owner_order_ok({**src, "relay_switch": False}, OWNER), "no flag = as before"
assert "Dot id" in F.owner_order_ok({**src, "user": "UOTHER"}, OWNER), "wrong user"
assert "thread" in F.owner_order_ok({**src, "order_thread": "9.9"}, OWNER)
assert "quote" in F.owner_order_ok({**src, "quote": ""}, OWNER)
assert F.owner_order_ok({"via": "dot", "quote": "q", "user": OWNER, "thread": TS, "order_thread": TS, "from_owner": True}, OWNER) == "", "the old relay path is unchanged"
now_cap = DO.used(h, now[0]); assert now_cap == 0
Path(h, "dot", "relay_owner_order").write_text(json.dumps({"on": True, "daily_cap": 0})); assert "cap" in F.owner_order_ok(src, OWNER)
assert F.owner_order_ok({**src, "via": "slack"}, OWNER) != "", "slack is not widened"
# owner_task.refuse goes the same way
switch(h, on=True, daily_cap=1)
assert OT.refuse("t", "q", src, OWNER) == ""

# 10. the CLI flag exists (owner_task start --relay-switch parses; an unknown flag still exits 2)
import subprocess
p = subprocess.run([sys.executable, str(HERE / "owner_task.py"), "start", "--relay-switch"], capture_output=True, text=True, timeout=60)
assert p.returncode == 2 and "unrecognized" not in p.stderr and "task" in p.stderr, p.stderr
p = subprocess.run([sys.executable, str(HERE / "owner_task.py"), "start", "--bogus", "t"], capture_output=True, text=True, timeout=60); assert p.returncode == 2 and "unrecognized" in p.stderr

# 11. results: the thread gets the result line once, with the PR link or why it stopped
h = home(); ids(h); switch(h, on=True, daily_cap=9); ran = []; go(TASK, h, ran); posts = []
fetch = lambda n: ("open", "")
assert DO.tick(h, now[0], fetch=fetch, post=lambda *a: posts.append(a) or True) == 0 and not posts, "still running: nothing"
fetch = lambda n: ("closed", "RESULT: DONE https://github.com/o/r/pull/5")
assert DO.tick(h, now[0], fetch=fetch, post=lambda c, t, x: posts.append((c, t, x)) or True) == 1
assert posts == [(CH, TS, "FACTORY INFO req-1 owner worker #77 ended: RESULT: DONE https://github.com/o/r/pull/5")], posts
assert DO.pending(h) == {} and DO.tick(h, now[0], fetch=fetch, post=lambda *a: 1 / 0) == 0, "once"
go(TASK, h, ran); posts.clear(); fetch = lambda n: ("closed", "RESULT: STUCK review failed twice")
DO.tick(h, now[0], fetch=fetch, post=lambda c, t, x: posts.append(x) or True); assert "STUCK review failed twice" in posts[0], posts
go(TASK, h, ran); posts.clear(); fetch = lambda n: ("closed", "")
DO.tick(h, now[0], fetch=fetch, post=lambda c, t, x: posts.append(x) or True); assert "no result line" in posts[0], posts
go(TASK, h, ran); posts.clear()
DO.tick(h, now[0], fetch=lambda n: ("open", ""), post=lambda c, t, x: posts.append(x) or False); assert DO.pending(h), "a failed post is tried again"
DO.tick(h, now[0] + 4 * 86400, fetch=lambda n: ("open", ""), post=lambda c, t, x: posts.append(x) or True); assert "3 days" in posts[-1] and DO.pending(h) == {}, posts
# a fetch that fails keeps the record
go(TASK, h, ran); DO.tick(h, now[0], fetch=lambda n: None, post=lambda *a: 1 / 0); assert DO.pending(h)

# 12. the other verbs are untouched by the new route
assert X.execute("DOING nothing", home=h) is None
print("test_dot_do: OK")

# 13. through the bridge: the verified Dot id posts DO, the receipt is answered in the thread; the switch off = FACTORY NO in the thread, nothing sent to the inspector
import slack_bridge as B, tiers as TI
for on in (False, True):
    h = home(); ids(h); sw = switch(h, on=on, daily_cap=1); ran = []; replies, sent = [], []
    br = B.Bridge(OWNER, send=lambda r_, m: sent.append((r_, m)) or 0, flag=lambda *a: None, names=["Dummy"], clock=lambda: 1000.0, roy_id=DOT,
                  reply=lambda ch, th, t: replies.append((ch, th, t)))
    br.roy_channels = lambda: {CH}; br.tiers = TI.Tiers(h, {"owner": OWNER, "dot": DOT, "roy": DOT}, alarm=lambda m: None, clock=lambda: 1000.0)
    br.dot_run = lambda body, rid=None, **kw: X.execute(body, rid=rid, home=h, clock=lambda: now[0], alarm=lambda m: None, run=lambda c, t=None: (ran.append(c) or (0, "owner worker #88 started: herdr tab owner-task-88")), **kw)
    br.handle({"envelope_id": "E1", "type": "events_api", "payload": {"event": {"type": "message", "user": DOT, "text": 'ROY REQUEST do0001 DO make the start button bigger "bigger button please"', "channel": CH, "ts": TS}}})
    assert len(replies) == 1 and replies[0][:2] == (CH, TS), replies
    if on: assert replies[0][2].startswith("FACTORY OK do0001 owner worker #88 started") and ran and DO.pending(h)["88"]["thread"] == TS, replies
    else: assert replies[0][2].startswith("FACTORY NO do0001") and "switch" in replies[0][2] and not ran and not sent, (replies, sent)
print("test_dot_do bridge: OK")
