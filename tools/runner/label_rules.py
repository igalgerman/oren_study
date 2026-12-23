"""#5068 (owner, 21 Dec 2026): the label rules as ONE pure check. No watchdog tick and no alarm here: the stuck-item pass (stuck_wire.py, area f of #5067) calls findings(), stuck_ladder.py acts on it.
  manual_no_card: an issue labelled `manual` (= a step only the owner can do, no_lane.OWNER_STEP) with no open owner card and no open owner question, and no future date or Trigger line
                  (a dated owner step gets its card on its date). No card = it is not manual:
                  it is converted to a regular ready task, or to `hand`, or the card is made. Said only when the open cards are KNOWN (cards is a set); an unknown list = no claim.
                  #5195: not said for a task held on purpose: a `Due:` line still in the future (due.due_of) or a `Blocked by:` line naming an issue that is still open.
  later_old:      an issue labelled `later` for more than LATER_DAYS (7) with no future date and no `Trigger:` line. `later` is gone from the factory (no shelved work); only a true future plan
                  stays, with a date ("Parked until YYYY-MM-DD", "Due: ...") or a `Trigger:` line, outside the counts.
A rolling list or a pinned mailbox (no_lane.system_item) is never a finding. A live owner worker (owner-worker / in-progress) is hand work, not an owner step.
findings(open_issues, cards, now, since) -> [{n, rule, reason}] sorted by issue number. `since` = {(n, label): epoch} (the time the label was put on); a label with no time here is taken as put on `now`
(first_seen() keeps the first time this check saw it in a state file, when no event time is known). open_cards() builds `cards` from the owner to-do snapshot and the open owner questions.
Test: test_5068_labels.py"""
import re, time
import no_lane as NL

LATER_DAYS = 7
RULE_MANUAL, RULE_LATER = "manual_no_card", "later_old"
DATE_RE = re.compile(r"(?i)\b(?:until|due)\b[:\s]+(\d{4}-\d{2}-\d{2})")
TRIGGER_RE = re.compile(r"(?im)^[\s>*_-]*Trigger:\s*\S")

def _names(i): return {l.get("name") if isinstance(l, dict) else l for l in i.get("labels") or []}

def open_cards(snapshot, question_issues):
    """The issue numbers that have an open owner card (owner_todo.open_snapshot items, each with `issue`) or an open owner question. None when either list is unknown (None)."""
    if snapshot is None or question_issues is None: return None
    return {c["issue"] for c in snapshot if isinstance(c, dict) and isinstance(c.get("issue"), int)} | {n for n in question_issues if isinstance(n, int)}

def future_plan(i, now):
    """True when the body names a date that has not passed (until / due) or a `Trigger:` line: a true future plan."""
    body = str(i.get("body") or "")
    if TRIGGER_RE.search(body): return True
    d = DATE_RE.search(body)
    return bool(d and d[1] >= time.strftime("%Y-%m-%d", time.gmtime(now)))

def held_on_purpose(body, open_nums, now):
    """#5195: the task waits for a date (a future `Due:` line) or behind an open `Blocked by:` issue."""
    import due, runner
    d = due.due_of(body)
    return bool((d and d[1] > now) or set(runner.blockers(body)) & open_nums)

def first_seen(state, issues, now):
    """Keep the first time this check saw `manual` / `later` on an issue: state {"n|label": epoch}. Entries of labels that left are dropped. -> the state (changed in place)."""
    live = {f"{i['number']}|{l}" for i in issues for l in _names(i) if l in (NL.OWNER_STEP, "later")}
    for k in list(state):
        if k not in live: del state[k]
    for k in live: state.setdefault(k, now)
    return state

def findings(open_issues, cards, now, since=None, later_days=LATER_DAYS):
    """-> [{n, rule, reason}] for the issues that break a label rule (see the module text)."""
    since, out = since or {}, []
    open_nums = {i["number"] for i in open_issues or [] if str(i.get("state", "OPEN")).upper() == "OPEN"}
    for i in open_issues or []:
        if str(i.get("state", "OPEN")).upper() != "OPEN": continue
        L, n = _names(i), i["number"]
        if NL.system_item(L) or NL.HAND in L: continue
        if NL.OWNER_STEP in L and not ({"owner-worker", "in-progress"} & L) and cards is not None and n not in cards and not held_on_purpose(i.get("body"), open_nums, now) and not future_plan(i, now):      # #5195 holds; a dated owner step (until / Trigger too) gets its card on the date (22 Dec: #3706 alarmed weeks early)
            out.append({"n": n, "rule": RULE_MANUAL, "reason": "label manual (a step only the owner can do) but no open owner card or question: make the card, or it is a regular task / hand work"})
        if "later" in L and not future_plan(i, now):
            age = (now - since.get((n, "later"), now)) / 86400
            if age > later_days: out.append({"n": n, "rule": RULE_LATER, "reason": f"label later for {age:.0f} days (limit {later_days}) with no future date and no Trigger line: shelved work is not kept; make it a ready task with a priority"})
    return sorted(out, key=lambda f: (f["n"], f["rule"]))
