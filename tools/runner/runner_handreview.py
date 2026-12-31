"""#289 / #3647: a review or fix of an issue's PR started by hand, and the note of every cloud review start (moved out of runner.py, #6793). runner.py re-exports
every name here (`from runner_handreview import *`); names the tests patch on runner are read through _R() at call time (test_runner_split.py checks it)."""
import sys

import small_review

__all__ = ['cloud_job', 'hand_review_plan', 'hand_review_note']

def _R(): return sys.modules["runner"]

def cloud_job(n, kind, text="", pr_for=None, start=None, fix_cap=None, pr=None, prs_of=None, pr_view=None):
    """#289 (ORCHESTRATOR.md): the orchestrator's review / fix of issue n's PR as a cloud session, never a local sub-agent.
    kind review -> the cloud reviewer prompt (#134); fix -> the cloud fix prompt with the points in text. -> one line."""
    try:
        if pr is not None:                            # #4033: the PR is named: branch, lock and review points come from it; one that is not this issue's is refused
            v = (pr_view or _R().remote.pr_view)(pr)
            if not v or not _R().remote.belongs(n, v.get("headRefName"), v.get("body")): return f"refused: PR #{pr} could not be read from GitHub now; try again" if v is None else f"refused: PR #{pr} does not belong to #{n} (its head is not lane/{n}[-x] and its body does not close or ref #{n})"      # #5857: a refused read is not 'not yours'
            pr, br = int(pr), v["headRefName"]
            hv = v
        else:
            if pr_for is None:                        # #4033: more than one open PR and none named: nothing starts
                prs = (prs_of or _R().remote.open_prs)(n)
                if len(prs) > 1: return f"refused: #{n} has {len(prs)} open PRs, name one with --pr=<number>: " + "; ".join(f"#{p['number']} ({p['headRefName']})" for p in prs)
            pr, br = (pr_for or _R().project_pr_for)(n)
            hv = None
    except _R().remote.ReadRefused as e: return f"RESULT: STUCK GitHub read refused: {e} (#2075, retry later)"
    if not pr: return f"no open PR for #{n}"
    if kind != "review":                              # #1997: no points given -> the failing checks; none -> refused
        if not _R().has_points(text): text = _R().head_fix_points(pr)     # #2682: no points given -> only the review of the current head; failing checks alone never start a round
        if not text: return f"refused: no fix round for #{n}: no review points for the current head of PR #{pr}; run --cloud-review first"
    pl = {}      # #5615: gets the trial half of the prompt
    task = "" if kind == "review" else _R().remote_fix_prompt(n, text, br, pr)
    if kind != "review" and fix_cap:                  # #2668: --cloud-fix respects the lane cap (P0 and a lane already counted go)
        ok, why = fix_cap(n)
        if not ok: return f"refused: {why}"
    lk, (start, cwd) = None, (start, _R().CFG.get("main_checkout", ".")) if kind == "review" else _R().fix_start(start)      # #5832
    if kind != "review":                              # #1473: one fix round per PR head; the lock stays until the head moves or its time limit
        lk = _R().fix_lock(n, pr, "cloud-fix by hand")
        ok, why = lk[0]()
        if not ok: return f"refused: {why}"
    rv_ = (_R().hand_review_plan(pr, hv, pr_view) if kind == "review" else {}) or dict(zip(("model", "effort"), _R().floors("reviewer", None) if kind == "review" else _R().read_rung(n) or _R().label_pick(n)))      # #3647: a hand review starts with the model + effort it will be logged with; #5108: a start always names its model; #5130: a fix of a blocked task keeps its saved rung
    small, source = small_review.prepare(_R(), n, pr, rv_.get("head")) if kind == "review" else ({}, None)
    if why := small_review.carry(_R(), pr, rv_.get("head"), source):
        small_review.log_skip(pr, rv_["head"], n, small, why, _R().RUNS)
        return f"PR #{pr} already has a review PASS ({why}, #6793)"
    tk = _R().review_start(n, pr, rv_.get("head", ""), "hand", **small_review.claim_options(small)) if kind == "review" else ("", "")      # #5578: a hand start takes the same claim as the runner and the watchdog
    if tk[0] == "pass": small_review.log_skip(pr, rv_["head"], n, small, "same-diff", _R().RUNS)
    if tk[0] in ("held", "pass"): return f"refused: {'a review of this diff is already running' if tk[0] == 'held' else 'this diff already has a review PASS'} on PR #{pr} (#5578)"
    drop = lambda: tk[0] == "go" and __import__("review_claim").release(_R().RUNS, pr, tk[1], "hand")
    if kind == "review":
        pl.update(small)
        task = _R().remote_review_prompt(n, pr, "", pl)
    try: s = (start or _R().remote.start)(n, task, cwd, model=rv_["model"], effort=rv_["effort"], **({"take_as": f"review-{n}-pr{pr}"} if kind == "review" else {}))
    except BaseException:
        drop()
        if lk: lk[1]()                                # #3137: a start that raised leaves no lock
        raise
    if not s.get("ok"):
        drop()
        if lk: lk[1]()                                # #3137: a refused / failed start leaves no phantom lock
        return f"cloud start failed: {s.get('error', '?')}"
    if lk: lk[2]()
    if rv_.get("head"): _R().hand_review_note(pr, rv_["head"], n, {**rv_, **pl}, "hand")
    return f"started {s.get('url') or '(no url)'}"

def hand_review_plan(pr, view=None, pr_view=None):
    """#3647: {model, effort, head} of a review started by hand for PR `pr`: the reviewer floors (floors) for the PR's labels, and its current head. {} when the head cannot be read (the start then runs as before, nothing is logged). Never raises."""
    try:
        v = view if view and view.get("headRefOid") else (pr_view or _R().remote.pr_view)(pr)
        head = (v or {}).get("headRefOid") or ""
        if not head: return {}
        labels = [l.get("name") if isinstance(l, dict) else l for l in (v.get("labels") or [])]
        try: diff = _R().pr_diff(pr)
        except Exception: diff = ""                                  # no diff: labels alone decide
        pl = _R().review_plan(labels, "", diff)                      # #4339: the same effort rule as the lane review (Tier R file, core, money, security -> high)
        return {"model": pl["model"], "effort": pl["effort"], "why": pl["why"], "head": head}
    except Exception: return {}

def hand_review_note(pr, head, n, plan, how, since=None):
    """#3647: remember a cloud review start (hand | lane) so its verdict comment, whenever it comes, is written to review_log (hand_review.py). Never raises."""
    try: import hand_review; return hand_review.note(pr, head, n, (plan or {}).get("model"), (plan or {}).get("effort"), how, since=since, runs=_R().RUNS, arm=(plan or {}).get("arm", ""),
                                      scope=(plan or {}).get("scope", ""), scope_reason=(plan or {}).get("scope_reason", ""), repo=(plan or {}).get("repo", ""))
    except Exception: return False
