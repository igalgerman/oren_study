"""#5068 (i) (owner, 21 Dec 2026, 19:03): a task that blocks others is as urgent as what it blocks. The EFFECTIVE priority is computed when the queue is ordered; the P label on the
issue is never changed, so the raise ends by itself when the blocked tasks are gone. Pure, no GitHub call. Two steps:
  1. inherit  the highest priority among all open tasks that wait on it, directly or through a chain (blocks a P1 -> P1).
  2. many     3 or more tasks wait on it: one level more urgent.
Never above P1, never to P0 (a P0 of its own stays P0). Not raised: a task that waits on the owner (label manual / ready-for-human, or an open owner card): it shows as a card.
A `later` task or a rolling list neither raises nor is raised (blocker_hygiene.never_blocks). A cycle is read once. Undo: hygiene flag `unblock-priority` = off (.runs/hygiene_flags.json).
Each change is one line in watchdog.log and in .runs/unblock_priority.jsonl (what, from, to, why). Used by: runner_rungs.order_key (pick order, queue.json; the cards of the last pass via cards_seen). Test: test_5068_unblock_priority.py."""
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import blocker_hygiene as BH, no_lane as NL

STATE, LOG = "unblock_priority.json", "unblock_priority.jsonl"
MANY, TOP = 3, 1
OWNER_WAITS = {NL.OWNER_STEP, "ready-for-human"}

def on():
    import hygiene_flags as HF; return HF.on("unblock-priority")
def own(i):
    import runner_rungs as RR; return RR.priority_of(BH.names(i))

def outside(i):
    """review of 5086: the repo is public: an issue opened by someone other than the owner or the bot never counts as a waiting task (three outside issues with a Blocked-by line
    would lift a task one level). An issue whose author is not in the data (a REST list) is not judged here: it counts, as before."""
    import trust
    return bool(trust.login(i)) and not trust.ok(i)

def waiting_on(issues):
    """-> {blocker: set of the open tasks that wait on it, directly or through a chain}."""
    by = {i["number"]: i for i in issues if not BH.never_blocks(i)}
    direct = {}
    for n, i in by.items():
        if outside(i): continue
        for b in set(BH.in_line(i.get("body"))):
            if b in by and b != n: direct.setdefault(b, set()).add(n)
    out = {}
    for b in direct:
        seen, todo = set(), list(direct[b])
        while todo:
            n = todo.pop()
            if n in seen or n == b: continue
            seen.add(n); todo += direct.get(n, ())
        out[b] = seen
    return out

def raises(issues, cards=()):
    """-> {number: {"from", "to", "blocks", "why"}} of the tasks whose effective priority is higher than their own. cards = numbers with an open owner card."""
    by, out = {i["number"]: i for i in issues}, {}
    for b, deps in waiting_on(issues).items():
        if b in cards or BH.names(by[b]) & OWNER_WAITS: continue
        p = own(by[b]); top = min(deps, key=lambda n: (own(by[n]), n)); e = min(p, max(TOP, own(by[top])))
        why = [f"blocks #{top} (P{own(by[top])})"] if e < p else []
        if len(deps) >= MANY and e > TOP: e -= 1; why.append(f"{len(deps)} tasks wait on it")
        if e < p: out[b] = {"from": p, "to": e, "blocks": sorted(deps), "why": ", ".join(why)}
    return out

def effective(issues, cards=()):
    """-> {number: priority 0-3} for every raised task ({} while the flag is off)."""
    return {n: r["to"] for n, r in raises(issues, cards).items()} if on() else {}

def cards_seen(runs):
    """review of 5093: the issue numbers with an open owner card, as the watchdog's last blockers pass saw them (no GitHub read here). Missing or bad file = none."""
    try: return {int(c) for c in json.loads((Path(runs) / STATE).read_text(encoding="utf-8")).get("cards") or ()}
    except (OSError, ValueError, TypeError, AttributeError): return set()

def tick(now, runs, issues, log=lambda t: None, cards=()):
    """The watchdog's blockers pass: writes what is raised now, and one line per change. -> the raised tasks."""
    runs = Path(runs); now_r = raises(issues, cards) if on() else {}; cl = sorted({int(c) for c in cards or ()})
    try: old = json.loads((runs / STATE).read_text(encoding="utf-8")); was, was_c = old.get("raised") or {}, old.get("cards")
    except (OSError, ValueError, AttributeError): was, was_c = {}, None
    lines = [{"n": n, "from": r["from"], "to": r["to"], "why": r["why"]} for n, r in sorted(now_r.items()) if (was.get(str(n)) or {}).get("to") != r["to"]]
    lines += [{"n": int(n), "from": r["to"], "to": None, "why": "raise removed: nothing that needs it waits on it now"} for n, r in sorted(was.items()) if int(n) not in now_r]
    if lines or was_c != cl or not (runs / STATE).exists():      # review of 5093: the cards are kept too, so the pick order (cards_seen) skips the same tasks as this log
        (runs / STATE).write_text(json.dumps({"at": now, "raised": {str(n): r for n, r in now_r.items()}, "cards": cl}), encoding="utf-8")
    if lines:
        with open(runs / LOG, "a", encoding="utf-8") as f: f.writelines(json.dumps({"ts": now, **x}) + "\n" for x in lines)
        for x in lines: log(f"priority: #{x['n']} P{x['from']} -> P{x['to']} in the queue ({x['why']})" if x["to"] is not None else f"priority: #{x['n']} {x['why']}")
    return now_r
