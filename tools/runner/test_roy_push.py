"""#2281 every new open owner question is pushed to Roy as ONE top-level `FACTORY CONFIRM <id> ...` with a decision brief. Fakes only (no network, no token).
Run: python3 tools/runner/test_roy_push.py"""
import os, sys, tempfile, re
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import roy_push as OP, dot_factory as DF
import dot_approve as _DAsw; _DAsw.CARDS_TO_DOT = True      # #4467 this suite tests the mirror itself, so the switch is on (test_no_card_mirror_4467 tests it off)

def card(key="a1b2c3d4e5f6", n=2255, head="abc1234", extra=""):
    return {"key": key, "window": f"#{n}", "text": "", "at": "", "url": "https://github.com/x/y/issues/1#c1",
            "en": f"Merge OK for PR {n} head {head}? It changes one test file and the checks are green. Recommended: yes, merge. {extra}Link https://example.com/secret and cost $5 ignored."}
def keep(key="a1b2c3d4e5f6", extra=""):
    """a KEEP question (no PR head)."""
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
pid0 = st["cards"]["a1b2c3d4e5f6"].get("pid"); assert not pid0 or s.closed == [pid0], "#3518 the pushed card is closed with its push id, registered or not"
run([], st, 1500.0, s); assert len(s.closed) == 1, "closed once only"
# #3518 a card closed before the fix (pid kept, closed flag set) clears its ack once
old = {"cards": {"k1": {"closed": True, "pid": "oq-k1-aaaaaa"}}, "sent": {}}; so = Sink(); run([], old, 2000.0, so); assert so.closed == ["oq-k1-aaaaaa"]; run([], old, 2100.0, so); assert so.closed == ["oq-k1-aaaaaa"], "once"
# #3518 head moved: the old push id closes, even with no registration
sh, sm2 = {}, Sink(); run([card(head="aaaaaa1")], sh, 1000.0, sm2); p1 = sh["cards"]["a1b2c3d4e5f6"]["pid"]; run([card(head="bbbbbb2")], sh, 1100.0, sm2); assert sm2.closed == [p1]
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
# ---- #3553 merge cards DO go to the Dot now (this replaces #3114/#3125): pushed once per PR head, registered through `route` only with the private channel ----
for priv in (False, True):
    stm, sm = {}, Sink(); run([card(), keep(key="c1c2c3c4c5c6")], stm, 1000.0, sm, private=priv)
    assert len(sm.posts) == 2 and any("a1b2c3d4e5f6" in p and "PR 2197" not in p.split("SCOPE:")[0] for p in sm.posts), "both the merge card and the KEEP card are pushed"
    assert sorted(r[0] for r in sm.routed) == (["a1b2c3d4e5f6", "c1c2c3c4c5c6"] if priv else []), "registered only with the private channel"
hc = card(); hc["en"] = "אישור מיזוג: PR 5 head abc1234"; sm = Sink(); run([hc], {}, 1000.0, sm, private=True); assert len(sm.posts) == 1 and len(sm.routed) == 1, "Hebrew merge-OK prefix too"
# ---- the check stays narrow (#3125): a question that only mentions a PR number or head is a plain KEEP card (no merge_ok kind, no action) ----
mk = keep(key="d1d2d3d4d5d6"); mk["en"] = "Allow the paid plan to renew? Related to PR 77 head abc1234. Recommended: yes."
sm = Sink(); run([mk], {}, 1000.0, sm, private=True); assert len(sm.posts) == 1 and "d1d2d3d4d5d6" in sm.posts[0], "a decision question that mentions a PR head is pushed"
rk = OP.route_op(mk, "abc1234", "oq-d1d2d3d4d5d6-111111"); assert rk and rk["cls"] == "B" and not rk.get("kind") and not rk.get("ref"), "RED1: a KEEP card is never class A; it is a hard stop, class B (the Dot yes counts only with his console yes, qkey = the card key)"
assert rk["qkey"] == "d1d2d3d4d5d6", rk
ph = keep(key="e1e2e3e4e5e6"); ph["en"] = ""; ph["text"] = OP.CONSOLE_POINTER + " https://console"; assert OP.route_op(ph, "1", "oq-e1e2e3e4e5e6-111111") is None, "only the console pointer known: not registered"
rm = OP.route_op(keep(), "1", "oq-a1b2c3d4e5f6-111111"); assert rm["cls"] == "B" and '"' not in rm["action"] and "$" not in rm["action"], rm
ko = keep(extra="Which one? 1) monthly 2) yearly. "); assert OP.route_op(ko, "1", "oq-a1b2c3d4e5f6-111111") is None, "numbered options: console-only (a plain yes names no option)"
import owner_q as _oq, slack_io as _sio, dot_digest as _dd, runner as _R
_q = []; _p = []
_oq.question_comments = lambda *a, **k: [1]; _oq.open_questions = lambda cs: [mk]
_sio.queue_as = lambda op, who: _q.append(op); _dd.slack_post = lambda run, t: _p.append(t) or True
OP._private = lambda: True; OP.tick(now=1000.0)
assert len(_p) == 1 and [o["cls"] for o in _q if o.get("op") == "approval_expect"] == ["B"], "a KEEP card that mentions a PR head is pushed and registered as class B only"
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

# #4788 with the card mirror off (default) tick() pushes nothing and reads nothing from GitHub
def _t4788():
    import types, importlib
    _DAsw.CARDS_TO_DOT = False
    try:
        import owner_q; boom = lambda *a, **k: (_ for _ in ()).throw(AssertionError("GitHub read with the mirror off"))
        old = owner_q.question_comments; owner_q.question_comments = boom
        import runner as R, tempfile, pathlib; oldr = R.RUNS; R.RUNS = pathlib.Path(tempfile.mkdtemp(prefix="rp4788-"))
        try: rc = OP.tick(now=1.0)
        finally: owner_q.question_comments = old; R.RUNS = oldr
        assert rc == 0, rc
    finally: _DAsw.CARDS_TO_DOT = True
_t4788(); print("test_roy_push 4788 ok")
