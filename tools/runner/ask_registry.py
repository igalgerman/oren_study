#!/usr/bin/env python3
"""#2439 Ask registry: every ask to the dot gets an id, a timeout (default 2 h, [dot_waits] ask_timeout_min) and a reminder rule. The watchdog/bridge tick calls tick():
one reminder per period, at most 3, then ONE plain escalation card for the owner; an answer stops it. Anti-deadlock: every ask records WHO owes the next move ("dot" or "us") and since when.
An ACK-only reply never closes an ask (it stays open until the content arrives). After a timeout the reminder goes to whoever owes the move: the dot gets a reminder through the dot;
if the move is ours the alarm goes to the inspector (never to the dot). Reminder texts hold ids and counts only (no topic, no data): they may be posted on shared channels.
State (private folder, never GitHub): <home>/asks.json = {"asks": {id: {created, owes, since, timeout_s, sent, last_sent, state}}}.
The ask id is the bridge's dq- id of the REQ post (the id the dot saw); slack_bridge closes/acks it from the dot's ROY ACK / RESULT / NACK and FACTORY OK/NO lines.
CLI: ask_registry.py new [--owes dot|us] [--timeout-min N] | ack ID | answer ID | move ID --owes dot|us | list"""
import argparse, json, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import tiers as TI, localcfg, israel_time

MAX_REMINDERS, DEFAULT_TIMEOUT_S = 3, 2 * 3600

def _file(home=None): return TI.home(home) / "asks.json"
def load(home=None):
    try: d = json.loads(_file(home).read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    return {"asks": d.get("asks") or {}}
def save(d, home=None):
    p = _file(home); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(d), encoding="utf-8")

def timeout_s(conf=None):
    if conf is None:
        try: conf = localcfg.load(HERE)
        except (OSError, ValueError): conf = {}
    try: v = float((conf.get("dot_waits") or {}).get("ask_timeout_min", 120)); return int(v * 60) if v > 0 else DEFAULT_TIMEOUT_S
    except (TypeError, ValueError): return DEFAULT_TIMEOUT_S

def new(home=None, now=None, owes="dot", timeout=None, aid=None):
    """Register an ask -> its id. owes = who owes the next move ('dot' for a fresh ask). aid = the id the dot saw (the bridge's dq- id of the REQ post); else akN."""
    now = now or time.time(); d = load(home)
    if aid and aid in d["asks"]: return aid
    if not aid: aid = "ak%d" % (1 + max([int(k[2:]) for k in d["asks"] if k[:2] == "ak" and k[2:].isdigit()] or [0]))
    d["asks"][aid] = {"created": now, "owes": "us" if owes == "us" else "dot", "since": now, "timeout_s": timeout or timeout_s(), "sent": 0, "last_sent": 0, "state": "open"}
    save(d, home); return aid

def _set(aid, home, fn):
    d = load(home); a = d["asks"].get(aid)
    if not a: return False
    fn(a); save(d, home); return True
def ack(aid, home=None):
    """A receipt only: the ask stays open and its clock keeps running."""
    return _set(aid, home, lambda a: a.__setitem__("acked", True))
def answer(aid, home=None, now=None):
    """The content arrived: the ask is closed, reminders stop."""
    return _set(aid, home, lambda a: a.update(state="closed", closed_at=now or time.time()))
def closed_ids(home=None):
    """#3986 the ids whose ask is closed (answer): the bridge drops them from every alarm set. A receipt only (ack) or an escalated ask is not closed."""
    return {k for k, a in load(home)["asks"].items() if a.get("state") == "closed"}
def move(aid, owes, home=None, now=None):
    """The move passed to the other side (e.g. the dot asked us for more): the clock restarts for the new owner."""
    def f(a): a.update(owes="us" if owes == "us" else "dot", since=now or time.time(), sent=0, last_sent=0)
    return _set(aid, home, f)

def due(a, now):
    """Pure. -> 'remind' | 'escalate' | ''. Reminder k (1..3) is due k periods after `since`; escalation one period after the third; never twice in one period (the k-th is due only k periods after `since`, and `sent` counts it)."""
    if a.get("state") != "open": return ""
    period, sent = a["timeout_s"], a["sent"]
    if now - a["since"] < period * (sent + 1): return ""
    return "remind" if sent < MAX_REMINDERS else "escalate"

def tick(send_dot, send_inspector, send_owner, home=None, now=None):
    """Send what is due. send_dot/send_inspector/send_owner(text). -> list of (id, action). Texts carry ids and counts only."""
    now = now or time.time(); d = load(home); out = []
    for aid, a in d["asks"].items():
        act = due(a, now)
        if not act: continue
        hours = max(1, round((now - a["since"]) / 3600))
        if act == "remind":
            a["sent"] += 1; a["last_sent"] = now
            if a["owes"] == "dot": send_dot(f"Reminder {a['sent']}/{MAX_REMINDERS}: request {aid} " + ("got your receipt but still waits for the content" if a.get("acked") else "is still waiting for your answer") + f" (open about {hours} h). A receipt alone does not close it.")
            else: send_inspector(f"ASK WE OWE THE MOVE ({aid}): we owe the next move for {hours} h (alarm {a['sent']}/{MAX_REMINDERS}). Make it now (the dot is not the one waiting).")
        else:
            a["state"] = "escalated"; a["last_sent"] = now
            who = "the dot" if a["owes"] == "dot" else "us"
            send_owner(f"Ask {aid} has had no content for about {hours} h after {MAX_REMINDERS} reminders; the next move is owed by {who}. Nothing is needed from you unless you want to step in.")
        out.append((aid, act))
    if out: save(d, home)
    return out

def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False); sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new"); n.add_argument("--owes", choices=("dot", "us"), default="dot"); n.add_argument("--timeout-min", type=float, default=0)
    for c in ("ack", "answer", "move"): p = sub.add_parser(c); p.add_argument("id"); (p.add_argument("--owes", choices=("dot", "us"), required=True) if c == "move" else None)
    sub.add_parser("list")
    a = ap.parse_args(argv)
    if a.cmd == "new": print(new(owes=a.owes, timeout=int(a.timeout_min * 60) or None)); return 0
    if a.cmd == "list":
        for k, v in load()["asks"].items(): print(k, v["state"], "owes=" + v["owes"], "since", israel_time.fmt(v["since"]), "reminders", v["sent"])
        return 0
    ok = ack(a.id) if a.cmd == "ack" else answer(a.id) if a.cmd == "answer" else move(a.id, a.owes)
    print("ok" if ok else "unknown id"); return 0 if ok else 1

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
