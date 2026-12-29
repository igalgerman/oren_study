"""The owner gate of one PR head: the merge guard's decision (runner._merge_block) and `owner_q.py gate #n --pr N` use the SAME functions (#5429), and the
refusal text. runner.py re-exports every name here (`from runner_ownerok import *`); names of runner are read through _R() at call time (test_runner_split.py
checks it). Tests: test_5424_gate_same_answer.py."""
import json, sys

def _R(): return sys.modules["runner"]

__all__ = ['gate_message', 'owner_allow', 'head_gate', 'pr_owner_gate', 'ask_owner']

def ask_owner(n, pr, question, flag):
    """PURPLE: the question goes to the owner via the orchestrator (never to the worker); on hold the issue is parked. -> True when the run parks.
    #6529: a task that gates its PR on the owner's answer never parks here: the run goes on to the tester and then the merge card, which shows the question; a plain 'merge it?' is asked
    only there. A task that could not be read is no gated task here: its question is asked and the run parks, as for any task."""
    R = _R()
    gated = R._MO.task_gated([n]) is True; parks = flag == "hold" and not gated
    R.gh("issue", "comment", str(n), "--body", R.redact(f"Reviewer PURPLE question for the owner ({flag}, PR #{pr}): {question}"))
    if gated and R._MO.plain_merge_question(question):
        R.tell_orchestrator(f"#{n} owner question: {question[:300]} - the merge card of PR #{pr} asks it once the checks and the tester are green; nothing to post"); return parks
    if parks:
        R.set_labels(n, add=["blocked", "ready-for-human"], remove=["in-progress"]); R.run_log_reason(n, f"parked on a reviewer owner question: {question[:200]}")   # #2859
    try:                                                  # #220: into the questions issue -> a question window asks the owner
        import owner_q; owner_q.post(f"review-{n}", "QUESTION: " + question, why=f"הבדיקה של PR #{pr} מצאה החלטה שרק הבעלים מכריע בה (שאלה סגולה)", keep="judgment", card=owner_q.worker_card(f"#{n}"))   # #3399, #3737
    except Exception: pass
    R.tell_orchestrator(f"#{n} owner question ({flag}): {question[:300]} - he answers on the console card or in the inspector chat; post his answer on the issue")
    return parks

def gate_message(n, st, pr=None, head=None):
    """The refusal text for gate_status: a CLOSED gate, or an unreadable one (#636: #557 was merged while the owner's #64 question was unanswered).
    #5429: with the PR it names the head, the card the gate waits for and the command that answers for that head (the same text on every pass)."""
    if st != "closed": return f"cannot read the owner gate of #{n}"
    if not pr: return f"the owner gate of #{n} is CLOSED (`python3 tools/runner/owner_q.py gate '#{n}' --pr <PR>`)"
    import owner_q as OQ
    key = OQ.waiting_card(n, pr, head or "")
    what = f"waits for the card {key}" if key else "is not opened by any recorded answer"
    return f"the owner gate of #{n} is CLOSED (PR #{pr} head {(head or '')[:7]} {what}; `python3 tools/runner/owner_q.py gate '#{n}' --pr {pr}`)"

def owner_allow(pr, head, d, body, his=""):
    """#904/#5429: does the owner's merge-OK (or the approver's approval) let head `head` of a Tier R PR through? -> (allow, by_approver, refusal or '').
    #6493: `his` = why the approval rule gives this PR to the owner (merge.his_reason): then only his recorded answer opens it, no review and no approver."""
    R = _R()
    st = R.MERGE_OK(pr, head, R.pr_issues(body))
    if st == "error": return False, False, "cannot read the owner gate of PR #%s (merge-OK)" % pr
    if his: return st == "open", False, "" if st == "open" else R._MO.refusal_hint("PR has label owner-merge") + f"; the change is the owner's: {his} (#6493)"
    allow = st == "open"; by_approver = False
    if not allow and R.AUTO_OK(pr, head, d) and R.model_gate_cleared(pr, head, R.pr_issues(body)) and not R.owner_question_open_or_answered(R.pr_issues(body)): allow = True  # #1910: PASS + green CI + no owner reason: no owner card; #2837: not when an owner question gates the issue (an answer to another question is no merge-OK)
    aok = R.APPROVER_OK(pr, head, d) if not allow else False
    if aok:                                              # #1607: a separate Opus approver approved this exact head and no owner-only reason exists
        allow = by_approver = True
    elif aok is None and st != "open": return False, False, R.APPROVER_UNREADABLE % pr      # #4983: a failed read in the approver check: unreadable, retry (never a refusal)
    if st != "open" and not by_approver and (rj := R.approver_head_rejected_why(pr, head, R.pr_issues(body))): return False, False, rj      # #4871: name the rejecting head; #4870: also on the #1910 path (only the owner's own yes beats an approver REJECT)
    return allow, by_approver, ""

def head_gate(pr, head, body, check_body, by_approver, plain, no_log=False):
    """#636/#4523/#5429: the owner gate of the issues of `check_body` for head `head` -> None (open / not gated) or (n, 'closed'|'error').
    `body` = the PR body (the standing approval covers the whole PR). #5314: no_log=True (the disarm sweep without a review log) reads the plain gate."""
    import owner_q as OQ
    R = _R()
    if by_approver: bad = R.gate_status(check_body, R.GATE_APPROVED, pr, head)      # #3520: an approver-approved head ignores an unanswered merge-OK card of an older head
    else: bad = R.gate_status(check_body, OQ.plain_gate(pr, head, R.GATE) if plain and not no_log else R.GATE)
    if bad and bad[1] == "closed" and R.STANDING(pr, head, R.pr_issues(body)) == "open": return None   # #4523: the owner's standing chat approval (merge_ok.standing_state, the same _standing as gate_state); a 'no' / 'not now' on any gated question, an unnamed issue, another unanswered gated question or an unreadable record keeps it CLOSED
    return bad

def pr_owner_gate(n, pr):
    """#5429: the owner gate of issue n for the CURRENT head of PR `pr`, decided as the merge guard decides it -> ('open'|'closed'|'error', head, why)."""
    import owner_q as OQ
    R = _R()
    rc, js = R.gh("pr", "view", str(pr), "--json", "isDraft,labels,body,files,headRefName,headRefOid,isCrossRepository")
    try: d = json.loads(js) if not rc and (js or "").strip() else None
    except ValueError: d = None
    if not isinstance(d, dict) or not d.get("headRefOid"): return "error", "", "cannot read PR body/labels (%s)" % R.unreadable_cause(js, rc)
    body, head = d.get("body") or "", d["headRefOid"]
    if d.get("isCrossRepository"): return "closed", head, R.merge_refusal(js)      # #5883: the guard never merges a fork PR
    eff, bad = R.effective_labels(R.with_patches(pr, d, None), lambda k: R.ISSUE_LABELS(k, None), None)
    if bad: return "error", head, bad
    try: eff, his = R.owner_labelled(pr, eff)      # #6493
    except R.GateUnreadable as e: return "error", head, str(e)
    d["labels"] = eff; plain = not R.merge_ok_labels(eff); by_approver = False
    if not plain:
        allow, by_approver, why = owner_allow(pr, head, d, body, his)
        if not why and not allow: return "closed", head, gate_message(n, "closed", pr, head)
    else:
        OQ.carry_first(pr, head, R.pr_issues(body))
        why = OQ.plain_reject_why(pr, head, R.pr_issues(body))
    if why: return "error" if R.unreadable_gate(why) else "closed", head, why
    bad = R.head_gate(pr, head, body, f"Fixes #{n}", by_approver, plain)
    if not bad: return "open", head, ""
    return bad[1], head, gate_message(n, bad[1], pr, head)
