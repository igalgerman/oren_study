"""#6849: the owner gate and the day start limit are read BEFORE a step starts. A start they would refuse is written once (RUNS/<n>/start_wait) and tried
again only when the gate, the limit or the PR head changes. A closed gate is raised once by the normal owner-question route.
No gate is weakened: this only stops starts, the merge guard and starts.take decide as before. runner.py re-exports every name here
(`from runner_startwait import *`); names of runner are read through _R() at call time. Test: test_6849_start_wait.py."""
import json, sys
from runner_spent import HELD_CACHE_S      # a kept gate answer is read again after this long, as a merge-OK hold is (#2294)

def _R(): return sys.modules["runner"]

__all__ = ['start_blocked', 'start_recorded', 'closed_task_gate', 'raise_closed_gate', 'gate_at_open']

def _file(n): return _R()._resume_file(n, "start_wait")

def _record(n):
    try: r = json.loads(_file(n).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return r if isinstance(r, dict) else {}

def _save(n, rec):
    f = _file(n); f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(rec), encoding="utf-8")

def _limited(n):
    lim = _R().starts.day_limit()
    return lim > 0 and _R().starts.day_count(n, _R().RUNS) >= lim

def _stored_step(n):
    try: return _R()._resume_file(n, "resume").read_text(encoding="utf-8").strip()
    except OSError: return None

def _step(n, info):
    """The step the next run of n would start: the stored one, else the one its open PR gives; '' = a new worker."""
    step = _stored_step(n)
    if step is not None: return step
    return _R().resume_of(dict(info))[0] if info and info.get("pr") else ""

def _is_work(n, step, info):
    """A start the day limit refuses: a new worker, a fix round or a send to the cloud session. The steps of an open PR are never refused (#5279)."""
    if _R().pending_answer(n) or step == "fix": return True
    return not step and not (info and info.get("pr"))

def _gate_read(k, pr, head="", d=None):
    """-> (the owner gate of task k without the merge cards of PR `pr`, his deciding answer, True when a card of the gate is open in front of him),
    None = unreadable. The PR's own merge card is the merge-OK hold's business (held_merge_ok releases it when the approver is asked again).
    A closed gate is decided again as the merge guard does (head_gate): an approver-approved head ignores merge cards of other PRs and older heads
    (#3520, #4901), any other head the retired ones (#5428)."""
    import owner_q as OQ, merge_ok as MO
    ics, qcs = OQ.gate_read(k)
    if ics is None or qcs is None: return None
    cards = [c for c in qcs if not (pr and (m := MO.MARK_RE.search(c.get("body") or "")) and m[1] == str(pr))]
    local = OQ.local_chat()
    state = OQ.merge_state(k, ics, cards, local)
    if state == "closed" and pr and head:
        ok = _R().APPROVER_OK(pr, head, d) if d is not None else False
        if ok is None: return None      # #4983: the approver check was not read
        state = OQ.merge_state(k, ics, cards, local, approver_ok=bool(ok), no_owner_ok=not ok, pr=pr, head=head)
    done = OQ.answered_keys(qcs) | OQ.notgate_keys(qcs)
    shown = any((m := OQ.KEY_RE.search(b := c.get("body") or "")) and k in OQ.gates_of(b) and m[1] not in done and not OQ.answered_elsewhere(m[1])
                for c in _R().trust.only(cards))
    return state, OQ.verdict(k, ics, cards, local), shown

def closed_task_gate(pr, head, issues, d=None):
    """-> (the first of `issues` whose owner gate is CLOSED for PR `pr`, or None; True when a gate could not be read). `d` = the PR read (_body).
    His standing approval opens it, as in the merge guard (head_gate)."""
    unread = False
    for k in issues:
        got = _gate_read(k, pr, head, d)
        if got is None: unread = True
        elif got[0] == "closed":
            return (None if _R().STANDING(pr, head, issues) == "open" else k), False
    return None, unread

def raise_closed_gate(k, pr=None, head="", d=None):
    """The closed gate of task k goes to the owner, once. A card of the gate still open in front of him = no second question on it. He answered
    already (a no, or words that open nothing) = never asked again. -> True when it was raised now."""
    import owner_q as OQ
    R = _R()
    mark = R.RUNS / f"gate_raised_{k}"
    if mark.exists(): return False
    got = _gate_read(k, pr, head, d)
    if got is None or got[0] != "closed" or got[1] or got[2]: return False
    OQ.post(f"#{k}", f"QUESTION: the work of #{k} waits: its owner gate is closed. May it go on? Options: 1) yes (recommended) 2) not now", gates=(k,), keep="judgment",
            why=f"משימה #{k} מחכה לתשובה שלך ולא יכולה להתקדם בלעדיה", card=OQ.worker_card(f"#{k}"))
    mark.parent.mkdir(parents=True, exist_ok=True); mark.write_text(str(int(R.time.time())), encoding="utf-8")
    return True

def _body(pr):
    rc, out = _R().gh("pr", "view", str(pr), "--json", "body,headRefOid,labels")
    try: return json.loads(out) if rc == 0 else None
    except ValueError: return None

def gate_at_open(n, pr):
    """The owner gate is read when the runner takes an opened PR of issue n (once per PR); a closed one is raised then. -> pr. Never raises."""
    R = _R()
    try:
        mark = R._resume_file(n, "gate_read_pr")
        if not pr or (mark.exists() and mark.read_text(encoding="utf-8") == str(pr)): return pr
        d = _body(pr)
        if d is None: return pr
        head = d.get("headRefOid") or ""
        k, unread = closed_task_gate(pr, head, R.pr_issues(d.get("body")), d)
        if k: raise_closed_gate(k, pr, head, d)
        if not unread: mark.parent.mkdir(parents=True, exist_ok=True); mark.write_text(str(pr), encoding="utf-8")
    except Exception as e: R.log_line(f"{R.now()} #{n}: owner gate of PR #{pr} not read at open: {type(e).__name__}: {e}")
    return pr

def _wait(n, rec, why):
    """Keep the wait; one log line per kind and head."""
    old = _record(n)
    _save(n, rec)
    if (old.get("kind"), old.get("sha")) != (rec["kind"], rec["sha"]):
        _R().log_line(f"{_R().now()} #{n}: start waits: {why}; it starts again when the gate, the limit or the head changes (#6849)")
    return why

def _limit_why(n): return f"#{n} had {_R().starts.day_limit()} model starts today (the day start limit)"

def _gate_why(k, pr, sha): return f"the owner gate of #{k} is CLOSED (PR #{pr} head {sha[:7]})"

def start_blocked(n, lookup=None, now=None, derive=True):
    """Asked before a lane is taken: '' = start; else why this start would be refused (and the wait is written). derive=False: read the PR only when the
    day limit, a kept wait or a stored merge step needs it. A read that fails = start as before (the merge step and starts.take still decide)."""
    try: return _blocked(n, lookup, now, derive)
    except Exception as e:
        _R().log_line(f"{_R().now()} #{n}: the start wait was not read ({type(e).__name__}: {e}); started as before (#6849)")
        return ""

def _blocked(n, lookup, now, derive):
    R = _R()
    now = R.time.time() if now is None else now
    rec, stored, limited = _record(n), _stored_step(n), _limited(n)
    if not (limited or rec or stored == "merge" or (derive and stored is None)): return ""
    info = (lookup or R.resume_lookup)(n)
    sha, step = (info or {}).get("sha") or "", _step(n, info)
    if limited and _is_work(n, step, info):
        if (rec.get("kind"), rec.get("sha")) != ("limit", sha):
            R.starts.refuse_day(n, "fix" if info else "worker", sha, runs=R.RUNS)      # #4957: the park and its one alarm, as a refused start makes them
        return _wait(n, {"kind": "limit", "sha": sha}, _limit_why(n))
    if step == "merge" and info and info.get("pr") and not R.red_releases(rec, info):      # a red check: the merge step leads to the fix round
        pr, same = info["pr"], (rec.get("kind"), rec.get("sha")) == ("gate", sha)
        if same and now - rec.get("checked", 0) < HELD_CACHE_S: return _gate_why(rec["issue"], pr, sha)
        d = _body(pr)
        k, unread = closed_task_gate(pr, sha, R.pr_issues(d.get("body")), d) if d is not None else (None, True)
        if k is None and unread and same: k = rec["issue"]      # unreadable is no change
        if k:
            if not same: raise_closed_gate(k, pr, sha, d)
            return _wait(n, {"kind": "gate", "sha": sha, "issue": k, "checked": now}, _gate_why(k, pr, sha))
    if rec: _file(n).unlink(missing_ok=True)
    return ""

def start_recorded(n, lookup=None):
    """Read-only, for pr_waits (also asked by the alarms): the wait written by start_blocked still holds. No GitHub read but the lookup."""
    rec = _record(n)
    if not rec: return False
    info = (lookup or _R().resume_lookup)(n)
    if ((info or {}).get("sha") or "") != rec.get("sha"): return False
    step = _step(n, info)
    if rec.get("kind") == "limit": return _limited(n) and _is_work(n, step, info)
    return step == "merge" and not _R().red_releases(rec, info) and _R().time.time() - rec.get("checked", 0) < HELD_CACHE_S
