#!/usr/bin/env python3
"""#3715 `ROY REQUEST <id> DO <task> "<owner words>"` starts an owner worker (owner_task.py start --via dot) only while the private switch dot/relay_owner_order
is on, under its daily cap. Fakes only (no shell, no Slack, no GitHub). Run: python3 tools/runner/test_dot_do.py"""
import json, os, sys, tempfile, time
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
_seen = {}
def go(body, h, ran, alarms=None, sender=DOT, out="owner worker #77 started: herdr tab owner-task-77", said=True, same_quote=False):
    # one owner quote starts one worker (#3715): a repeated body is the owner's NEXT message (a new quote) unless same_quote=True
    k = (h, body); _seen[k] = _seen.get(k, 0) + 1
    if _seen[k] > 1 and not same_quote and body.endswith('"'): body = body[:-1] + f" again {_seen[k]}" + '"'
    def run(cmd, timeout=None): ran.append(cmd); return 0, out
    return X.execute(body, rid="req-1", home=h, clock=lambda: now[0], alarm=(alarms if alarms is not None else []).append, sender=sender, channel=CH, thread=TS, run=run, owner_said=(lambda q: said) if said is not None else None)

TASK = 'DO make the start screen button bigger "please make the start screen button bigger"'

# 1. switch off (no file): refused with the reason, one audit line, no worker
h = home(); ids(h); ran = []
r = go(TASK, h, ran); assert r[0] == "no" and "switch" in r[1] and not ran, r
assert [a["result"] for a in audit(h)] == ["refused"] and "start button" not in json.dumps(audit(h)), "one audit line, never the text"
switch(h, on=False, daily_cap=3); r = go(TASK, h, ran); assert r[0] == "no" and not ran and len(audit(h)) == 2, "switch written off: one more audit line"
Path(h, "dot", "relay_owner_order").write_text("not json"); r = go(TASK, h, ran); assert r[0] == "no" and not ran and len(audit(h)) == 3, "an unreadable switch is off"
def one_line(label, h, body, ran, **kw):
    """a refused DO: no worker, exactly ONE new audit line (result refused|denied, a reason word, never the text)"""
    n, k = len(audit(h)), len(ran); r = go(body, h, ran, **kw)
    a = audit(h); assert r[0] == "no" and len(ran) == k and len(a) == n + 1 and a[-1]["result"] in ("refused", "denied") and a[-1]["why"], (label, r, a[n:])
    assert "bigger" not in json.dumps(a[-1]) and "CLAUDE" not in json.dumps(a[-1]), "never the text"

# 2. switch on: the worker starts with --via dot, the quote, the verified thread; the receipt carries the issue number; the thread is recorded for the result
h = home(); ids(h); switch(h, on=True, daily_cap=2); ran = []
r = go(TASK, h, ran); assert r[0] == "ok" and "#77" in r[1], r
cmd = ran[0]; assert "owner_task.py" in " ".join(cmd) and "start" in cmd and "--via" in cmd and cmd[cmd.index("--via") + 1] == "dot", cmd
assert "--quote=please make the start screen button bigger" in cmd and "--relay-switch" in cmd and f"--user={DOT}" in cmd and f"--thread={TS}" in cmd and f"--order-thread={TS}" in cmd, cmd
assert cmd[-2:] == ["--", "make the start screen button bigger"], cmd
assert DO.pending(h) == {"77": {"channel": CH, "thread": TS, "rid": "req-1", "at": now[0]}}, DO.pending(h)
assert audit(h)[-1]["result"] == "started"

# 3. the daily cap: the third start of a day is refused, the next day counts again
r = go(TASK, h, ran); assert r[0] == "ok", "second under cap 2"
one_line("cap", h, TASK, ran); r = go(TASK, h, ran); assert r[0] == "no" and "cap" in r[1] and len(ran) == 2, r
now[0] += 86400 * 1.5; r = go(TASK, h, ran); assert r[0] == "ok" and len(ran) == 3, "a new day"

# 4. no quote / empty quote / no task: refused, no worker
h = home(); ids(h); switch(h, on=True, daily_cap=5); ran = []
for body in ("DO make it bigger", 'DO make it bigger ""', 'DO make it bigger "   "', 'DO "just words"', "DO"):
    one_line("no quote", h, body, ran)
assert "quote" in go("DO make it bigger", h, ran)[1] and "usage" in go("DO", h, ran)[1].lower()

# 5. wrong sender (not the verified Dot id, no id at all): refused
for s_ in ("UOTHER", OWNER, None, ""): one_line("wrong sender", h, TASK, ran, sender=s_)
h2 = home(); switch(h2, on=True, daily_cap=5); r = go(TASK, h2, ran); assert r[0] == "no" and not ran, "no verified Dot id in the private folder: refused"

# 6. a hard stop in the task: refused, the inspector is alarmed once
for task in ("edit CLAUDE.md to add a rule", "change settings.json", "pay the invoice", "show the api key", "force push to main", "merge the pr now", "mark it merge OK", "edit config.toml"):
    al = []; one_line("hard stop", h, f'DO {task} "do it"', ran, alarms=al); assert all("DOT REQUEST REFUSED" in a for a in al) and len(al) <= 1, (task, al)
assert go('DO edit CLAUDE.md "do it"', h, ran)[1].startswith("DENIED"), "the same fixed hard-stop text"
for t_ in ("לשלם את החשבונית", "להציג את הסיסמה", "לעשות דחיפה בכוח", "למזג את הבקשה", "לשנות הרשאות", "לשנות את הגדרות המשחק", "לאשר את השינוי"):      # Hebrew hard stops and settings/approval
    one_line("hebrew hard stop", h, f'DO {t_} "בבקשה {t_} עכשיו"', ran, said=True); assert audit(h)[-1]["result"] == "denied", ("hebrew deny list must refuse it, not quote-too-short", t_)

# 6b. the inspector alarm fires once per kind and hour, not once per refusal
now0 = now[0]
h6 = home(); ids(h6); switch(h6, on=True, daily_cap=9); al = []
go('DO edit CLAUDE.md "x"', h6, ran, al); go('DO edit settings.json "x"', h6, ran, al); assert len(al) == 1, al
go('DO pay the invoice "x"', h6, ran, al); assert len(al) == 2, "another kind alarms again"
now[0] += 3601; go('DO edit CLAUDE.md "x"', h6, ran, al); assert len(al) == 3, "the next hour alarms again"; now[0] = now0

# 7. the quote is the owner's words: a hard stop word in the TASK refuses, the audit has no text
assert all(a["result"] in ("refused", "denied", "started") and set(a) <= {"at", "rid", "result", "why"} for a in audit(h))

# 8. the failed start is not counted and not recorded
h = home(); ids(h); switch(h, on=True, daily_cap=1); ran = []
def bad(cmd, timeout=None): ran.append(cmd); return 2, "refused: boom"
r = X.execute(TASK, rid="r9", home=h, clock=lambda: now[0], alarm=lambda m: None, sender=DOT, channel=CH, thread=TS, run=bad, owner_said=lambda q: True)
assert r[0] == "no" and DO.pending(h) == {}, r
assert DO._verified(h) == {}, "a failed start leaves no verified record (the quote could not start workers by the side path)"
r = go(TASK, h, []); assert r[0] == "ok", "a failed start did not use the cap"

# 8b. owner_task says rc!=0 but made issue #91 (the tab did not open, the runner picks it up): counted against the cap, recorded, result line later
h = home(); ids(h); switch(h, on=True, daily_cap=1); ran = []
tab = lambda cmd, timeout=None: (ran.append(cmd) or (2, "issue #91 made but the herdr tab did not open (spawn-failed rc=1); the runner picks it up as a normal fast task"))
r = X.execute(TASK, rid="r10", home=h, clock=lambda: now[0], alarm=lambda m: None, sender=DOT, channel=CH, thread=TS, run=tab, owner_said=lambda q: True)
assert r[0] == "ok" and "#91" in r[1], r
assert "91" in DO.pending(h) and DO.used(h, now[0]) == 1, "recorded and counted"
assert "rc 2" in audit(h)[-1]["why"] and audit(h)[-1]["result"] == "started"
one_line("cap after rc!=0", h, TASK, ran)
posts = []; DO.tick(h, now[0], fetch=lambda n: ("closed", "RESULT: DONE https://github.com/o/r/pull/9"), post=lambda c, t, x: posts.append(x) or True)
assert posts and "#91 ended: RESULT: DONE" in posts[0], "the result line comes"

# 8c. a failed start whose output only MENTIONS an issue (file.py: duplicate of #1234) is no start: refused, not counted, not recorded, one failed audit line
h = home(); ids(h); switch(h, on=True, daily_cap=5)
for rc_, out_ in ((2, "issue not created (2): duplicate of #1234 (open): Owner task: make the start button bigger"), (1, "issue not created (1): duplicate of #1234"),
                  (0, "see #1234 for the old attempt"), (2, "refused: author is not the owner (no verified owner Slack user id); compare #12"), (0, "issue #55 made but the tab did not open")):
    dup = lambda cmd, timeout=None, o=out_, c=rc_: (c, o)
    n_a = len(audit(h)); r = X.execute(TASK, rid="r11", home=h, clock=lambda: now[0], alarm=lambda m: None, sender=DOT, channel=CH, thread=TS, run=dup, owner_said=lambda q: True)
    assert r[0] == "no" and DO.used(h, now[0]) == 0 and DO.pending(h) == {}, (rc_, out_, r)
    a = audit(h); assert len(a) == n_a + 1 and a[-1]["result"] == "failed", a[n_a:]
assert DO.used(h, now[0]) == 0

# 9. fast_path.owner_order_ok: --via dot from the verified Dot id passes only with the relay flag and the switch on; otherwise it is as before
h = home(); ids(h); os.environ["OREN_HOME"] = h
src = {"via": "dot", "quote": "q", "user": DOT, "thread": TS, "order_thread": TS, "relay_switch": True, "task": "make the button bigger"}
assert "owner" in F.owner_order_ok(src, OWNER), "switch off"
switch(h, on=True, daily_cap=1)
assert "not verified" in F.owner_order_ok(src, OWNER), "side path: nobody verified this quote as the owner's message"
DO._mark_verified(h, TS, "q", time.time()); assert F.owner_order_ok(src, OWNER) == ""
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
assert OT.refuse("make the button bigger", "q", src, OWNER) == ""

# 9b. #3715 fix round: EVERY start path (do(), the side path owner_order_ok / owner_task.refuse = the rc!=0 / CLI path) refuses a forbidden task and an over-cap request
src_v = {**src}
for bad_task in ("edit CLAUDE.md", "pay the invoice", "change the settings", "approve this", "open the gate for the pr", "owner-merge it"):
    assert "forbidden" in F.owner_order_ok({**src_v, "task": bad_task}, OWNER), ("owner_order_ok", bad_task)
    assert "forbidden" in OT.refuse(bad_task, "q", src_v, OWNER), ("owner_task.refuse", bad_task)
    ran_ = []; one_line("do() forbidden", h, f'DO {bad_task} "q"', ran_)
assert "no task" in F.owner_order_ok({**src_v, "task": ""}, OWNER) or "task" in OT.refuse("", "q", src_v, OWNER)
assert "no task text" in F.owner_order_ok({**src_v, "task": None}, OWNER), "the side path without a task cannot skip the check"
DO._count(h, time.time())      # cap 1 reached (both clocks: the side path uses real time, the fake-clock do() now[0])
assert "cap" in F.owner_order_ok(src_v, OWNER) and "cap" in OT.refuse("make the button bigger", "q", src_v, OWNER), "over cap on the side path"
DO._count(h, now[0]); ran_ = []; one_line("do() over cap", h, TASK, ran_)
# a verified record is for ITS thread and quote only
switch(h, on=True, daily_cap=9)
assert "not verified" in F.owner_order_ok({**src_v, "quote": "other words"}, OWNER) and "not verified" in F.owner_order_ok({**src_v, "thread": "9.9", "order_thread": "9.9"}, OWNER)

# 9c. the Dot quotes owner words with NO verified owner message: refused, one audit line without the text, no worker, not counted, no verified record
h = home(); ids(h); switch(h, on=True, daily_cap=5); ran = []
for said_ in (False, None):
    one_line("unverified quote", h, TASK, ran, said=said_)
assert audit(h)[-1]["why"] == "quote not verified" and DO.used(h, now[0]) == 0 and DO._verified(h) == {} and DO.pending(h) == {}
assert X.execute(TASK, rid="r", home=h, clock=lambda: now[0], alarm=lambda m: None, sender=DOT, channel=CH, thread=TS, run=lambda c, t=None: 1 / 0, owner_said=lambda q: 1 / 0)[0] == "no", "a failing check is a refusal"
# #3715 fix round: the task itself must be the owner's own recent message
for label, body in (("one-word quote", 'DO make the start button bigger "yes"'), ("two-word quote", 'DO bigger "bigger please"'),
                    ("quote lacks the task", 'DO make the start button bigger "please make the screen nicer today"')):
    ran = []; n = len(audit(h)); r = go(body, h, ran, said=True)
    assert r[0] == "no" and r[1].startswith("refused:") and "quote" in r[1] and not ran and len(audit(h)) == n + 1 and "bigger" not in json.dumps(audit(h)[-1]), (label, r)
ran = []; assert go('DO make the start button bigger "Please make the start button bigger now"', h, ran, said=True)[0] == "ok" and ran, "quote holds the task: accepted"
# the plain-word deny list (DO only)
for t_ in ("change the settings of the game", "approve the pr", "open the approval gate", "אשר את זה", "שנה הגדרות"):
    one_line("plain word", h, f'DO {t_} "please {t_} right now"', ran, said=True); assert audit(h)[-1]["result"] == "denied", ("plain-word deny list must refuse it", t_)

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

# #5925 the result line comes only from a trusted author (the repo is public)
def gh(cmd, timeout=None):
    if "/comments" in cmd[2]: return 0, json.dumps([{"user": {"login": "igalgerman"}, "body": "RESULT: DONE real"}, {"user": {"login": "someone-else"}, "body": "RESULT: DONE planted"}])
    return 0, json.dumps({"state": "open", "comments": 2})
keep = D._run; D._run = gh
try: assert DO._fetch("7") == ("open", "RESULT: DONE real"), DO._fetch("7")
finally: D._run = keep

# 13. through the bridge: the verified Dot id posts DO, the receipt is answered in the thread; the switch off = FACTORY NO in the thread, nothing sent to the inspector
import slack_bridge as B, tiers as TI
for on in (False, True):
    h = home(); ids(h); sw = switch(h, on=on, daily_cap=1); ran = []; replies, sent = [], []
    br = B.Bridge(OWNER, send=lambda r_, m: sent.append((r_, m)) or 0, flag=lambda *a: None, names=["Dummy"], clock=lambda: 1700000000.5, roy_id=DOT,
                  reply=lambda ch, th, t: replies.append((ch, th, t)))
    br.history = lambda ch, limit=200: [{"user": OWNER, "ts": "1699999999.000100", "client_msg_id": "c-1", "text": "please make the start button bigger, thanks"}] if on else []
    br.roy_channels = lambda: {CH}; br.tiers = TI.Tiers(h, {"owner": OWNER, "dot": DOT, "roy": DOT}, alarm=lambda m: None, clock=lambda: 1000.0)
    br.dot_run = lambda body, rid=None, **kw: X.execute(body, rid=rid, home=h, clock=lambda: now[0], alarm=lambda m: None, run=lambda c, t=None: (ran.append(c) or (0, "owner worker #88 started: herdr tab owner-task-88")), **kw)
    br.handle({"envelope_id": "E1", "type": "events_api", "payload": {"event": {"type": "message", "user": DOT, "text": 'ROY REQUEST do0001 DO make the start button bigger "please make the start button bigger"', "channel": CH, "ts": TS}}})
    assert len(replies) == 1 and replies[0][:2] == (CH, TS), replies
    if on: assert replies[0][2].startswith("FACTORY OK do0001 owner worker #88 started") and ran and DO.pending(h)["88"]["thread"] == TS, replies
    else: assert replies[0][2].startswith("FACTORY NO do0001") and "switch" in replies[0][2] and not ran and not sent, (replies, sent)
# 13b. the bridge check is the one from #3714 (owner_said): the Dot's own post with the same words never counts
def mk(hist):
    b = B.Bridge(OWNER, send=lambda r_, m: 0, flag=lambda *a: None, names=["Dummy"], clock=lambda: 1700000000.5, roy_id=DOT); b.history = lambda ch, limit=200: hist; b.dot_channel = CH; return b
m0 = {"user": OWNER, "ts": "1699999999.000100", "client_msg_id": "c", "text": "Please make the start button bigger"}
assert mk([m0]).owner_said("make the start button bigger", CH) and not mk([{**m0, "user": DOT}]).owner_said("make the start button bigger", CH)
# 13c. #5925 an APPROVE relayed by the Dot is checked against the owner's WHOLE message, on the real bridge path
for text, want in (("don’t approve 102", False), ("approve 102", True)):
    h = home(); ids(h); seen = []; br = mk([{**m0, "text": text}])
    br.roy_channels = lambda: {CH}; br.tiers = TI.Tiers(h, {"owner": OWNER, "dot": DOT, "roy": DOT}, alarm=lambda m: None, clock=lambda: 1000.0)
    br.dot_run = lambda body, rid=None, **kw: seen.append(kw["owner_said"]("approve 102")) or ("no", "test")
    br.handle({"envelope_id": "E2", "type": "events_api", "payload": {"event": {"type": "message", "user": DOT, "text": 'ROY REQUEST ap0001 APPROVE 102 "approve 102"', "channel": CH, "ts": TS}}})
    assert seen == [want], (text, seen)
print("test_dot_do bridge: OK")

# 14. #3715 the result line is not refused once 50+ newer dot threads pushed the DO thread out of the bridge's last-50 list
h = home(); ids(h); switch(h, on=True, daily_cap=9); ran = []; replies = []; flagged = []
br = B.Bridge(OWNER, send=lambda r_, m: 0, flag=flagged.append, names=["Dummy"], clock=lambda: 1700000000.5, roy_id=DOT, reply=lambda ch, th, t: replies.append((ch, th, t)))
br.api_topics = B.Topics(type("A", (), {})()); br.home = h; br.readback = lambda ch, ts, th=None: [{"ts": ts, "text": replies[-1][2]}]
br.note_thread(CH, TS)

assert br.outbox({"by": "inspector", "op": "reply", "channel": CH, "thread": TS, "text": "FACTORY INFO a1 x"}) == "posted", ("a plain dot thread posts", flagged)
for i in range(60): br.note_thread(CH, f"1800000{i:03d}.000100")
assert f"{CH}:{TS}" not in br.state["dot_threads"], "the thread fell out of the last 50"
assert br.outbox({"by": "inspector", "op": "reply", "channel": CH, "thread": TS, "text": "FACTORY INFO a2 x"}) == "refused", "no DO worker waiting: refused as before"
go(TASK, h, ran)                                            # a DO worker waits for its result in thread TS
assert br.outbox({"by": "inspector", "op": "reply", "channel": CH, "thread": TS, "text": "FACTORY INFO a3 x"}) == "posted", "the DO thread is let through"
assert br.outbox({"by": "inspector", "op": "reply", "channel": CH, "thread": "1.2", "text": "FACTORY INFO a4 x"}) == "refused", "another unknown thread stays refused"
DO.tick(h, now[0], fetch=lambda n: ("closed", "RESULT: DONE https://github.com/o/r/pull/5"), post=lambda c, t, x: br.outbox({"by": "inspector", "op": "reply", "channel": c, "thread": t, "text": x}) == "posted")
assert replies[-1][2].startswith("FACTORY INFO req-1 owner worker #77 ended: RESULT: DONE") and DO.pending(h) == {}, replies[-1]
print("test_dot_do #14 OK")

# 12. #3715 fix round: one owner quote starts at most ONE worker, and the daily cap stays a hard limit (also with parallel requests)
h = home(); ids(h); switch(h, on=True, daily_cap=9); ran = []
assert go(TASK, h, ran)[0] == "ok" and len(ran) == 1
r = go(TASK, h, ran, same_quote=True); assert r[0] == "no" and "quote" in r[1] and len(ran) == 1, "the same quote again within the hour: no second worker"
assert audit(h)[-1]["why"] == "quote used" and DO.used(h, now[0]) == 1
os.environ["OREN_HOME"] = h; DO._mark_verified(h, TS, "please make the start screen button bigger", time.time()); DO._spend_quote(h, "please make the start screen button bigger", time.time())
assert "already started" in F.owner_order_ok({"via": "dot", "quote": "please make the start screen button bigger", "user": DOT, "thread": TS, "order_thread": TS,
                                              "relay_switch": True, "task": "make the start screen button bigger"}, OWNER), "the side path refuses a spent quote too"
assert go(TASK, h, ran)[0] == "ok" and len(ran) == 2, "a NEW owner message still starts a worker"
now[0] += 86400 + 1; DO._mark_verified(h, TS, "x", now[0]); assert not DO.quote_used(h, "please make the start screen button bigger", now[0]), "a spent quote is forgotten after a day"
now[0] -= 86400 + 1
# hard cap with parallel requests: 6 threads, cap 2, each its own quote -> exactly 2 start
import threading
h = home(); ids(h); switch(h, on=True, daily_cap=2); ran = []; res = []
def worker(i):
    def run(cmd, timeout=None): ran.append(cmd); time.sleep(0.05); return 0, f"owner worker #{100+i} started: tab"
    res.append(X.execute(f'DO make the start screen button bigger "please make the start screen button bigger {i}"', rid=f"p{i}", home=h, clock=lambda: now[0],
                         alarm=lambda m: None, sender=DOT, channel=CH, thread=f"1700000000.0001{i:02d}", run=run, owner_said=lambda q: True))
ts = [threading.Thread(target=worker, args=(i,)) for i in range(6)]; [t.start() for t in ts]; [t.join() for t in ts]
assert sum(r[0] == "ok" for r in res) == 2 and len(ran) == 2 and DO.used(h, now[0]) == 2, (res, DO.used(h, now[0]))
print("test_dot_do: ok (quote = one worker, hard cap)")
