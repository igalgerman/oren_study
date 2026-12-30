#!/usr/bin/env python3
"""#4687 An open issue the runner would never pick must not look fine: three small pieces on one rule.
- label_reason(labels): None = the labels do not stop a start; else the reason ("missing ready-for-agent", "label blocked"...). eta.py prints it instead of a time.
- invisible(cache, now): the open P0/P1 issues that are not startable and are in NO normal wait (no running run, no open blocker, no manual / parked label, no open PR),
  untouched for more than 2 h. alarm_tick(): ONE alarm per issue per day (the watchdog step `startable_tick`; state .runs/startable_alarm.json).
- `python3 tools/runner/unblock.py` below is the one way to clear `blocked` + `needs-orchestrator` of an issue: it puts `ready-for-agent` back when nothing else holds the issue,
  or refuses and says why (never a silent "free" issue that no lane sees). Pure plan(); the gh calls are injected (tests)."""
import json, os, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import no_lane as NL
sys.path.insert(0, str(Path(__file__).resolve().parents[1])); import utf8run      # #1111: the one UTF-8 subprocess helper
import owner_order as OO
import prio_ladder

READY = "ready-for-agent"
STOP = ("blocked", *NL.WAIT_STATES, *sorted(NL.NO_LANE), "later")                 # labels that stop select(): ready_issues() in runner.py
HANDLED = NL.NO_LANE | NL.HELD | {"needs-orchestrator", "ready-for-human", "owner-merge", "needs-info", "later", "wontfix", "parked-final", "in-progress", "tracker", "epic", "review"}   # a normal wait, or a state somebody owns
AFTER_S = 2 * 3600
DAY_S = 24 * 3600
STATE = "startable_alarm.json"

def label_reason(labels):
    """None when the labels allow a start (or the issue already runs: in-progress); else a short reason."""
    l = set(labels or ())
    if "in-progress" in l: return None
    if READY not in l: return f"missing {READY}"
    for s in STOP:
        if s in l: return f"label {s}"
    if prio_ladder.rung_of(l) == 5: return "nice to have: no worker starts it"      # #5720
    return None

def priority(labels):
    for p in (0, 1):
        if f"P{p}" in (labels or ()): return p
    return None

def invisible(cache, now, after_s=AFTER_S):
    """-> [(issue number, why)] of the open P0/P1 issues that sit unstarted with nothing that explains it, untouched for more than `after_s`."""
    out = []
    byn = {i["number"]: i for i in cache.get("open") or []}
    for n, i in sorted(byn.items()):
        L = OO._names(i)
        if priority(L) is None or READY in L or HANDLED & set(L) or OO.is_tracker(i): continue
        if any(b in byn for b in OO._blockers(i.get("body"))): continue          # an open blocker explains it
        if any(p.get("state") == "OPEN" for p in OO._prs_of(cache, n)): continue      # a PR is open: the run is in review / fix
        t = OO._iso(i.get("updatedAt")) or OO._iso(i.get("createdAt"))
        if not t or now - t <= after_s: continue
        out.append((n, f"P{priority(L)} open, {label_reason(L)}"))
    return out

def load_state(path):
    try: d = json.loads(Path(path).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def save_state(st, path):
    try: Path(path).write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass

def alarm_text(items):
    return ("NOT STARTABLE (#4687): " + ", ".join(f"#{n} ({why})" for n, why in items) + ". Open P0/P1 with no blocker, no open PR and no manual label, so no lane will ever take it. "
            "Fix: python3 tools/runner/unblock.py <n> (puts ready-for-agent back), or say why it waits. Not for the owner.")

def alarm_tick(items, now, st, send):
    """send(text) -> ONE batched line to the orchestrator, ONE per issue per day (st['sent'] = {issue: time}; a failed send is retried). -> the issue numbers newly alarmed."""
    sent = st.setdefault("sent", {})
    for k in [k for k, t in sent.items() if now - t > DAY_S]: sent.pop(k)
    new = [(n, w) for n, w in items if str(n) not in sent]
    if not new: return []
    try: send(alarm_text(new))
    except Exception: return []
    for n, _ in new: sent[str(n)] = now
    return [n for n, _ in new]

# ---------- unblock: the clearing script ----------
CLEAR = ("blocked", "stuck", "needs-orchestrator")

def plan(issue, blockers_open):
    """issue = {state, labels (names or {name}), ...}; blockers_open = the open 'Blocked by' numbers. -> (remove, add, refusal). refusal != "" = change nothing."""
    L = OO._names(issue)
    if str(issue.get("state", "open")).lower() != "open": return [], [], "the issue is closed"
    rm = [x for x in CLEAR if x in L]
    if not rm: return [], [], "it has neither blocked nor needs-orchestrator: nothing to clear"
    if blockers_open: return [], [], "Blocked by " + ", ".join(f"#{b}" for b in blockers_open) + " still open: clearing would hide it (the blocker line keeps it waiting by itself once ready-for-agent is there)"
    held = sorted(({"ready-for-human", "later", "in-progress"} | NL.NO_LANE) & set(L))
    if held: return [], [], f"label {', '.join(held)} holds it: the owner or a run owns it, decide that first"
    return rm, ([] if READY in L else [READY]), ""

def _gh(*a):
    p = utf8run.run(["gh", *a], capture_output=True, timeout=60)
    return p.returncode, p.stdout if p.returncode == 0 else (p.stderr or p.stdout)

def unblock(n, repo, gh=_gh, check=False):
    """-> (exit code, message). check = dry run (changes nothing)."""
    rc, out = gh("api", f"repos/{repo}/issues/{n}")
    try: issue = json.loads(out) if rc == 0 else None
    except ValueError: issue = None
    if not isinstance(issue, dict): return 1, f"#{n}: cannot read the issue ({(out or '').strip()[:150]})"
    bl = []
    for b in dict.fromkeys(OO._blockers(issue.get("body"))):
        rc, bo = gh("api", f"repos/{repo}/issues/{b}")
        try: st = json.loads(bo).get("state") if rc == 0 else None
        except ValueError: st = None
        if st != "closed": bl.append(b)      # unreadable counts as open: never free an issue on a guess
    rm, add, why = plan(issue, bl)
    if why: return 1, f"#{n}: not cleared: {why}"
    if check: return 0, f"#{n}: would remove {', '.join(rm)}" + (f" and add {', '.join(add)}" if add else "") + " (--check: nothing changed)"
    for x in rm:
        rc, o = gh("api", "-X", "DELETE", f"repos/{repo}/issues/{n}/labels/{x}")
        if rc != 0: return 1, f"#{n}: could not remove {x}: {(o or '').strip()[:150]}"
    for x in add:
        rc, o = gh("api", "-X", "POST", f"repos/{repo}/issues/{n}/labels", "-f", f"labels[]={x}")
        if rc != 0: return 1, f"#{n}: removed {', '.join(rm)} but could not add {x}: {(o or '').strip()[:150]}"
    return 0, f"#{n}: removed {', '.join(rm)}" + (f", put {', '.join(add)} back" if add else "")

def main(argv):
    nums = [a for a in argv if a.isdigit()]; flags = [a for a in argv if not a.isdigit()]
    if len(nums) != 1 or any(f != "--check" for f in flags):
        print("usage: unblock.py <issue number> [--check]   (clears blocked + needs-orchestrator and puts ready-for-agent back, or says why not)", file=sys.stderr); return 2
    sys.path.insert(0, str(Path(__file__).resolve().parents[1])); import projects as _P
    rc, msg = unblock(int(nums[0]), _P.repo_for("infra"), check="--check" in flags)
    print(msg); return rc

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
