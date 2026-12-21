#!/usr/bin/env python3
"""#2439 ask registry: a helper ask makes an entry; reminders 1,2,3 after each timeout then ONE owner escalation; an answer stops it; one reminder per period;
an ACK-only reply keeps the ask open; when WE owe the move the alarm goes to the inspector, not the dot. Run: python3 tools/runner/test_ask_registry.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="askhome-")
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import ask_registry as A

fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)
H = tempfile.mkdtemp(prefix="asks-"); T = 7200; t0 = 1_000_000.0
box = {"dot": [], "ins": [], "own": []}
def tk(now):
    return A.tick(box["dot"].append, box["ins"].append, box["own"].append, home=H, now=now)

# 1. the helper creates an entry (and the slack_io dot op registers through it)
a = A.new(home=H, now=t0)
check(a in A.load(H)["asks"] and A.load(H)["asks"][a]["owes"] == "dot" and A.load(H)["asks"][a]["timeout_s"] == T, "new() makes an entry, owed by the dot, 2 h default")

# 2. reminders after each timeout, escalation after the third, one per period
check(tk(t0 + T - 60) == [] and not box["dot"], "nothing before the timeout")
check(tk(t0 + T + 10) == [(a, "remind")] and len(box["dot"]) == 1, "reminder 1 after the timeout, through the dot")
check(tk(t0 + T + 600) == [] and tk(t0 + 2 * T - 60) == [], "never twice in one period")
check(tk(t0 + 2 * T + 5) == [(a, "remind")] and len(box["dot"]) == 2, "reminder 2 after the next period")
check(tk(t0 + 3 * T + 5) == [(a, "remind")] and len(box["dot"]) == 3, "reminder 3")
check(tk(t0 + 3 * T + 900) == [] and not box["own"], "no escalation inside the period of reminder 3")
check(tk(t0 + 4 * T + 5) == [(a, "escalate")] and len(box["own"]) == 1 and not box["ins"], "escalation to the owner after the third, once")
check(tk(t0 + 9 * T) == [] and len(box["own"]) == 1 and len(box["dot"]) == 3, "nothing more after the escalation")
check(all(a in t and "#" not in t for t in box["dot"] + box["own"]), "texts carry the id only")

# 3. an answer stops it
b = A.new(home=H, now=t0); box = {"dot": [], "ins": [], "own": []}
check(tk(t0 + T + 5) == [(b, "remind")], "b gets reminder 1"); check(A.answer(b, H, t0 + T + 6), "answered")
check(tk(t0 + 5 * T) == [], "an answered ask never reminds again")

# 4. ACK-only keeps it open; the clock keeps running
c = A.new(home=H, now=t0); box = {"dot": [], "ins": [], "own": []}
A.ack(c, H); check(A.load(H)["asks"][c]["state"] == "open", "an ACK-only reply keeps the ask open")
check(tk(t0 + T + 5) == [(c, "remind")] and len(box["dot"]) == 1, "an acked ask still gets its reminder")

# 5. we owe the move -> alarm to the inspector, not the dot
d = A.new(home=H, now=t0, owes="us"); box = {"dot": [], "ins": [], "own": []}
check(tk(t0 + T + 5) == [(d, "remind")] and len(box["ins"]) == 1 and not box["dot"], "the move is ours: alarm to the inspector, none to the dot")
A.move(d, "dot", H, t0 + T + 10); check(A.load(H)["asks"][d]["owes"] == "dot" and A.load(H)["asks"][d]["since"] == t0 + T + 10, "move() hands over and restarts the clock")
check(tk(t0 + T + 100) == [], "after a hand-over the new period starts fresh")

# 6. config
check(A.timeout_s({"dot_waits": {"ask_timeout_min": 30}}) == 1800 and A.timeout_s({}) == T, "ask_timeout_min config, default 2 h")

# 7. the REAL flow through the bridge (the fix round): the ask is keyed by the dq- id the dot saw; ROY ACK keeps it open, ROY RESULT closes it, no reminder after
import slack_fakes as E, slack_bridge as B
def flow(answer_lines):
    clk = E.Clk(); br, hc, slack, flags = E.wired(clk)
    sent = []; real = br.send; br.send = lambda role, text: sent.append((role, text)) or real(role, text)
    assert br.outbox({"op": "dot", "by": "inspector", "text": "please check the lanes"}) == "queued"
    E.drive(br, clk, [], [], seconds=30)      # flush() posts REQ dq-...
    rid = next(t.split()[1].rstrip(":") for _, t, _ in slack.posts if t.startswith("REQ dq-"))
    for i, text in enumerate(answer_lines): br.handle(E.EV(E.DOT, text.format(id=rid), channel=E.DOT_CH, ts=f"90.{i}", bot_id="B0ROY", subtype="bot_message"))
    return clk, br, rid, sent
clk, br, rid, sent = flow([])
home = br.home if hasattr(br, "home") else None
ak = A.load(home)["asks"] if home else A.load()["asks"]
check(rid in ak and ak[rid]["owes"] == "dot", "the bridge registers the ask under the dq- id of the REQ post")
n0 = len(sent); A.tick(lambda t: sent.append(("dot", t)), lambda t: sent.append(("ins", t)), lambda t: sent.append(("own", t)), home=home, now=clk.t + T + 60)
check([r for r, t in sent[n0:] if r == "dot" and rid in t], "no answer: the reminder names the dq- id the dot saw")
clk, br, rid, sent = flow(["ROY ACK {id}"]); home = getattr(br, "home", None)
check(A.load(home)["asks"][rid]["state"] == "open" and A.load(home)["asks"][rid].get("acked"), "ROY ACK keeps the ask open (receipt only)")
clk, br, rid, sent = flow(["ROY ACK {id}", "ROY RESULT {id} done"]); home = getattr(br, "home", None)
check(A.load(home)["asks"][rid]["state"] == "closed", "ROY RESULT closes it")
n0 = len(sent); A.tick(lambda t: sent.append(("dot", t)), lambda t: sent.append(("ins", t)), lambda t: sent.append(("own", t)), home=home, now=clk.t + 5 * T)
check(len(sent) == n0, "no reminder after the result")

print("FAILED" if fails else "ok"); sys.exit(1 if fails else 0)
