"""#4467 owner-console decision and approval cards are NOT mirrored to the Dot: no new send, no retry, queued sends dropped; the console card stays; other Dot messages work.
Run: python3 tools/runner/test_no_card_mirror_4467.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import dot_approve as DA, roy_push as RP, dot_request as DR, slack_bridge as B, dot_factory as DF
assert DA.CARDS_TO_DOT is False, "default: no card mirror"

# 1. roy_push: no FACTORY CONFIRM post, no registration, no alarm; a card pushed earlier is closed once
card = {"key": "a1b2c3d4e5f6", "window": "#900", "text": "", "at": "", "en": "Allow the paid plan to renew? Recommended: yes."}
posts, routed, closed, alarms = [], [], [], []
st = {"cards": {"old": {"seen": 0, "pid": "oq-old-123456"}}}
for now in (1000.0, 5000.0, 90000.0):      # also after the alarm and the 2 h registration limit: a retry would show here
    RP.push_tick([card], st, now, lambda t: posts.append(t) or True, lambda k, m: alarms.append(k), close=closed.append, route=lambda *a: routed.append(a), private=True)
assert posts == [] and routed == [] and alarms == [], (posts, routed, alarms)
assert closed == ["oq-old-123456"], closed
# a failing post is not retried either
RP.push_tick([card], {}, 1.0, lambda t: posts.append(t) or False, lambda *a: None, private=True); assert posts == []

# 2. dot_request: the console card is made, nothing is queued to Slack
cards, ops = [], []
r = DR.request("q-4467a", "A", "Merge PR 7? Recommended: yes.", ref="pr-7-aa", action="merge PR 7 head aa", kind="merge_ok",
               post=lambda w, t, **k: cards.append((w, t)), queue=ops.append, seen={}, names=[], log=lambda m: None)
assert r == "ok" and len(cards) == 1 and ops == [], (r, cards, ops)
DA.CARDS_TO_DOT = True; ops2 = []
DR.request("q-4467b", "A", "Merge PR 8? Recommended: yes.", ref="pr-8-aa", action="merge PR 8 head aa", kind="merge_ok", post=lambda *a, **k: None, queue=ops2.append, seen={}, names=[], log=lambda m: None)
assert len(ops2) == 1, "switch on: the old route still works"; DA.CARDS_TO_DOT = False

# 3. a queued approval_expect op in the bridge outbox is dropped, never posted
src = (Path(__file__).resolve().parent / "slack_bridge.py").read_text(encoding="utf-8")
assert 'if op == "approval_expect":' in src and "DA_CARDS_TO_DOT()" in src and B.DA_CARDS_TO_DOT() is False
DA.CARDS_TO_DOT = True; assert B.DA_CARDS_TO_DOT() is True; DA.CARDS_TO_DOT = False

# 4. an open FACTORY CONFIRM ack is closed, not reposted
class Br:
    def __init__(s): s.state = {}; s.posted = []; s.dot_channel = "C1"; s.t = 10**6
    def clock(s): return s.t
    def post(s, ch, t): s.posted.append(t)
    def save(s): pass
    def send(s, *a): pass
    approvals = None
br = Br(); f = DF.FactoryTasks.__new__(DF.FactoryTasks); f.br = br; f.clock = br.clock; f.acks = {"oq-x-1": {"kind": "CONFIRM", "text": "FACTORY CONFIRM oq-x-1 t", "at": 0, "first_at": 0, "state": "sent", "reposted": 0}, "dt-1": {"kind": "TASK", "text": "FACTORY TASK dt-1 t", "at": 0, "first_at": 0, "state": "sent", "reposted": 0}}
br.state["factory_acks"] = f.acks
f._tick_acks()
assert f.acks["oq-x-1"]["state"] == "closed" and all("CONFIRM" not in p for p in br.posted), br.posted
assert f.acks["dt-1"]["state"] == "closed" and not br.posted, "#5270 an old task is never sent again"
print("test_no_card_mirror_4467: all ok")
