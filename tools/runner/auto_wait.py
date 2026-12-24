"""#5830 (owner: every open, not-running task reads as ready or blocked, with what it waits for).
A ready task that cannot start (running work holds one of its files, or an open 'Blocked by' task) gets `blocked` + the mark `auto-wait` (ready-for-agent off) and one line
'Waits for #n ... (auto)' in its body; the first pass that finds it free gives ready-for-agent back and takes all three off. A `blocked` task held for the owner or the
orchestrator with no written reason gets the line too. A bare `blocked` label stays bare: ticket_groom / stuck_ladder take it off.
Caller: watchdog.blockers_tick. Pure but for the two effects passed in: read(n) -> the live {state, body, labels} or None, edit(n, add, remove, body or None) -> True."""
import re
import blocker_hygiene as BH, doublework
import no_lane as NL

MARK = "auto-wait"
EDITS_MAX = 10
HOLD = {"needs-orchestrator", "parked-final", "ready-for-human", "needs-info", "later", *NL.NO_LANE}      # another hold: never made ready by this module
LINE = re.compile(r"^Waits for\b.*\(auto\)\s*$")

def strip(body):
    """The body without this module's line."""
    lines = (body or "").split("\n")
    keep = [l for l in lines if not LINE.match(l)]
    return "\n".join(keep).rstrip() if len(keep) < len(lines) else body or ""

def file_marked(i):
    """A task marked for a FILE wait (a marked owner order keeps its files: doublework.ready_orders)."""
    return MARK in BH.names(i) and any(LINE.match(l) and ": same file " in l for l in (i.get("body") or "").split("\n"))

def _who(labels):
    if labels & {"ready-for-human", "needs-info"}: return "Waits for: an owner step (auto)"
    if labels & {"needs-orchestrator", "parked-final"}: return "Waits for: the orchestrator's decision (auto)"
    return ""

def _why(n, L, body, going, orders, pending, blockers):
    bl = [b for b in dict.fromkeys(blockers(body)) if b != n and b in pending]
    if bl: return "Waits for " + ", ".join(f"#{b}" for b in bl) + " (auto)"
    if doublework.red_p0(L): return ""
    why = doublework.overlap_why(n, body, going) or ("" if "owner-order" in L else doublework.overlap_why(n, body, orders, one=True))
    m = re.match(r"(#\d+) .*" + doublework.SAME_FILE + r" (\S+)$", why)
    return f"Waits for {m[1]}: same file {m[2]} (auto)" if m else ""

def plan(i, going, orders, with_pr, pending, resumes, blockers):
    """-> (add, remove, new body or None) for one open issue. with_pr None = the PR list is unknown: no new mark."""
    n, L, old = i["number"], BH.names(i), i.get("body") or ""
    body = strip(old)
    add, remove, line = set(), set(), ""
    ours = MARK in L
    free = not L & (HOLD | {"in-progress"}) and (ours or ("ready-for-agent" in L and "blocked" not in L and with_pr is not None))
    why = _why(n, L, body, going, orders, pending, blockers) if free and n not in (with_pr or ()) and not resumes(n) else ""
    if why:
        add, remove, line = {"blocked", MARK}, {"ready-for-agent"}, why
    elif ours:
        remove = {MARK}
        if "in-progress" in L: remove.add("blocked")
        elif L & HOLD: line = _who(L)
        else: add, remove = {"ready-for-agent"}, remove | {"blocked"}
    elif "blocked" in L and not BH.has_reason({**i, "body": body}) and not i.get("comments_cut"):
        line = _who(L)
    new = (body.rstrip() + "\n\n" + line).lstrip("\n") if line else body
    return sorted(add - L), sorted(remove & L), None if new == old else new

def tick(open_issues, read, edit, going=None, with_pr=frozenset(), pending=frozenset(), resumes=lambda n: False, blockers=None, log=lambda t: None, limit=EDITS_MAX):
    """One pass over the FULL open list. going = [(n, body)] of the files taken (runner.files_going). -> the issues changed."""
    blockers = blockers or (lambda body: BH.in_line(body))
    issues = [{**i, "labels": sorted(BH.names(i))} for i in open_issues]
    if going is None: going = [(i["number"], i.get("body") or "") for i in issues if "in-progress" in i["labels"]]
    orders, done = doublework.ready_orders(issues), []
    args = (going, orders, with_pr, pending, resumes, blockers)
    for i in sorted(issues, key=lambda i: i["number"]):
        if len(done) >= limit: break
        if not any(plan(i, *args)): continue
        live = read(i["number"])      # the cache may be minutes old: decide again on the live labels and body
        if not live or live.get("state", "OPEN") != "OPEN": continue
        cur = {**i, "body": live.get("body") or "", "labels": sorted(BH.names(live))}
        add, remove, body = plan(cur, *args)
        if not (add or remove or body is not None) or not edit(i["number"], add, remove, body): continue
        done.append(i["number"]); log(f"auto-wait: #{i['number']} +{add} -{remove}" + ("" if body is None else " (wait line)"))
    return done
