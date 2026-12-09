"""#2281 every new open owner question is pushed to Roy as ONE top-level `FACTORY CONFIRM <id> ...` with a decision brief. Fakes only (no network, no token).
Run: python3 tools/runner/test_roy_push.py"""
import os, sys, tempfile, re
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import roy_push as OP, dot_factory as DF

def card(key="a1b2c3d4e5f6", n=2255, head="abc1234", extra=""):
    return {"key": key, "window": f"#{n}", "text": "", "at": "", "url": "https://github.com/x/y/issues/1#c1",
            "en": f"Merge OK for PR {n} head {head}? It changes one test file and the checks are green. Recommended: yes, merge. {extra}Link https://example.com/secret and cost $5 ignored."}
def keep(key="a1b2c3d4e5f6", extra=""):
    """a KEEP question (no PR head): still pushed to the Dot (#3114 only stops merge cards)."""
    return {"key": key, "window": "#900", "text": "", "at": "", "url": "https://github.com/x/y/issues/1#c1",
            "en": f"Allow the paid plan to renew? It is a money question. Recommended: yes, renew. {extra}Link https://example.com/secret and cost $5 ignored."}
class Sink:
    def __init__(s): s.posts, s.alarms, s.closed, s.routed = [], [], [], []
    def post(s, t): s.posts.append(t); return True
    def alarm(s, k, m): s.alarms.append((k, m))
    def close(s, k): s.closed.append(k)
    def route(s, c, rev, pid): s.routed.append((c["key"], rev, pid))
def run(cards, st, now, s, **kw): return OP.push_tick(cards, st, now, s.post, s.alarm, close=s.close, route=s.route, **kw)

# ---- synthetic card: exactly one push, no link, no dollars, all brief parts ----
st, s = {}, Sink(); run([keep()], st, 1000.0, s)
assert len(s.posts) == 1, s.posts
p = s.posts[0]
assert re.match(r"FACTORY CONFIRM [A-Za-z0-9_-]{4,40} ", p) and "\n" not in p
assert "http" not in p and "www" not in p and "$" not in p and "dollar" not in p.lower(), p
for part in ("SCOPE", "WHAT", "defer", "TRADE-OFFS", "FACTORY RECOMMENDATION", "DOT RECOMMENDATION", "ANSWER ROUTE"):
    assert part in p, (part, p)
assert "question a1b2c3d4e5f6" in p and "yes, renew" in p.lower(), p
body = p.split(" ", 3)[3]        # after "FACTORY CONFIRM <id>"
assert re.match(r"[A-Za-z]", body), "starts with a plain name, not a number: " + body
assert not re.search(r"\b(?:PR|issue)\s*#?\d", body.split("SCOPE:")[0]), "the reference comes after, never in the lead: " + body
# once per card
run([keep()], st, 1100.0, s); assert len(s.posts) == 1, "same card again: no second push"
# ---- answered / closed card: nothing posted, marked closed, code revoked ----
n = len(s.posts); run([], st, 1400.0, s); assert len(s.posts) == n and all(k.get("closed") for k in st["cards"].values()), "closed card posts nothing and is marked closed"
run([], st, 1500.0, s); assert not s.closed, "no code was registered (no private channel): nothing to revoke"
# ---- test cards are never pushed ----
st2, s2 = {}, Sink(); run([keep(key="7e57aaaaaaaa")], st2, 1000.0, s2); assert not s2.posts, "test key never pushed"
# ---- secret in the card: not pushed, alarm ----
st3, s3 = {}, Sink(); bad = keep(key="b1b2b3b4b5b6"); bad["en"] += " token xoxb-123456789012-abcdefghijkl"
run([bad], st3, 1000.0, s3); assert not s3.posts, "a secret never leaves"
# ---- alarm: open over 10 min and not pushed (post failed) ----
st4, s4 = {}, Sink(); s4.post = lambda t: False
run([keep()], st4, 1000.0, s4); assert not s4.alarms, "not yet 10 min"
run([keep()], st4, 1000.0 + 601, s4); assert len(s4.alarms) == 1, s4.alarms
run([keep()], st4, 1000.0 + 700, s4); assert len(s4.alarms) == 1, "one alarm per card"
# ---- the private channel exists: the code route is used too ----
st5, s5 = {}, Sink(); run([keep()], st5, 1000.0, s5, private=True); assert len(s5.routed) == 1 and s5.routed[0][:2] == ("a1b2c3d4e5f6", "1") and len(s5.posts) == 1
st6, s6 = {}, Sink(); run([keep()], st6, 1000.0, s6, private=False); assert not s6.routed and len(s6.posts) == 1, "works without the private channel"
# ---- code route keys: an answered card revokes the registered code ----
pid1 = s5.routed[0][2]
run([keep()], st5, 1100.0, s5, private=True); assert not s5.closed and len(s5.routed) == 1, "same card: nothing new"
run([], st5, 1300.0, s5, private=True); assert s5.closed == [pid1], "answered card revokes the registered code"
# ---- #3114 merge cards never go to the Dot: no push, no code route, in either channel mode; a KEEP card beside it still does ----
for priv in (False, True):
    stm, sm = {}, Sink(); run([card(), keep(key="c1c2c3c4c5c6")], stm, 1000.0, sm, private=priv)
    assert len(sm.posts) == 1 and "c1c2c3c4c5c6" in sm.posts[0] and "a1b2c3d4e5f6" not in sm.posts[0], "only the KEEP card is pushed"
    assert [r[0] for r in sm.routed] == (["c1c2c3c4c5c6"] if priv else []), "no merge code route"
stm, sm = {}, Sink(); run([card()], stm, 1000.0, sm, private=True); run([card()], stm, 1000.0 + 900, sm, private=True)
assert not sm.posts and not sm.routed and not sm.alarms, "a merge card: nothing posted, nothing routed, no 'not pushed' alarm"
hc = card(); hc["en"] = "אישור מיזוג: PR 5 head abc1234"; sm = Sink(); run([hc], {}, 1000.0, sm, private=True); assert not sm.posts and not sm.routed, "Hebrew merge-OK prefix too"
# ---- #3125 the check is narrow: a KEEP / decision question that only mentions a PR number or head still reaches the Dot; the kind merge_ok stays off ----
mk = keep(key="d1d2d3d4d5d6"); mk["en"] = "Allow the paid plan to renew? Related to PR 77 head abc1234. Recommended: yes."
sm = Sink(); run([mk], {}, 1000.0, sm, private=True); assert len(sm.posts) == 1 and "d1d2d3d4d5d6" in sm.posts[0], "a decision question that mentions a PR head is pushed"
kc = keep(key="e1e2e3e4e5e6"); kc["kind"] = "merge_ok"; sm = Sink(); run([kc], {}, 1000.0, sm, private=True); assert not sm.posts and not sm.routed, "kind merge_ok stays off the Dot"
# ---- #3125 tick() queues no merge_ok op (the old PR-head route is gone): a KEEP card that mentions a PR head is posted and queues nothing else ----
import owner_q as _oq, slack_io as _sio, dot_digest as _dd, runner as _R
_q = []; _p = []
_oq.question_comments = lambda *a, **k: [1]; _oq.open_questions = lambda cs: [mk]
_sio.queue_as = lambda op, who: _q.append(op); _dd.slack_post = lambda run, t: _p.append(t) or True
OP._private = lambda: True; OP.tick(now=1000.0)
assert len(_p) == 1 and not [o for o in _q if o.get("op") == "approval_expect" or o.get("kind") == "merge_ok"], "no merge_ok / approval_expect op for a KEEP card that mentions a PR head"
# ---- watchdog glue (#445): GitHub unreadable (-1) is quiet and retried next tick; a failed tick (-2) is logged once per hour by step() ----
import owner_q, watchdog as W
owner_q.question_comments = lambda *a, **k: None
assert OP.tick() == -1, "GitHub unreadable -> -1"
def broken(*a, **k): raise OSError("boom")
owner_q.question_comments = broken
assert OP.tick() == -2, "a failing tick -> -2"
wl = []; W.log = wl.append; W._step_err.clear()
owner_q.question_comments = lambda *a, **k: None
W.step("roy_push_tick", W.roy_push_tick, now=5000); assert wl == [], wl
owner_q.question_comments = broken
W.step("roy_push_tick", W.roy_push_tick, now=5000); W.step("roy_push_tick", W.roy_push_tick, now=5060)
assert len(wl) == 1 and "roy push failed" in wl[0], wl
print("test_roy_push: all ok")
import dot_factory as DF2
assert DF2.WATCH_RE.match(s.posts[0]), "the bridge ack tracking (ROY ACK) picks the push up"
