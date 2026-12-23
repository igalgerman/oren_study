"""Keep the free lanes full (#5402). The start checks that run AFTER the lanes were filled (closed, open PR with no step, fresh work) dropped a pick and left its lane
empty until a later pass; fill_lanes picks the next startable task instead. New code beside runner.py (#4912), which re-exports every name here
(`from runner_fill import *`); runner's names are read through _R() at call time."""
import sys

def _R(): return sys.modules["runner"]

__all__ = ['once', 'start_checks', 'as_running', 'fill_lanes']

def once(refuse):
    """A pass_choice refusal that asks `refuse` at most once per issue and pass: filling the lanes again repeats no GitHub read."""
    asked = {}
    def f(n):
        if n not in asked: asked[n] = refuse(n)
        return asked[n]
    f.first = getattr(refuse, "first", ())      # #2294: pass_choice still checks the unread picks first
    return f

def start_checks(cs, dropped, local):
    """The checks on picked issues right before the start -> the ones to start; `dropped` gets issue -> why for each removed pick."""
    R = _R()
    before = [c["number"] for c in cs]
    cs = R.drop_over(cs)                           # #1662: closed issue / merged PR: no run
    dropped.update({n: "closed" for n in before if n not in {c["number"] for c in cs}})
    cs = R.read_ok_each('open-pr', cs, lambda x: R.open_pr_resumes(x, R.resume_lookup), dropped, fresh=R.cache_fresh, local=local)     # #295; #2185: an issue with an open PR resumes; never a second worker
    return R.read_ok_each('fresh-work', cs, R.hold_fresh, dropped, fresh=R.cache_fresh, local=local)                                   # #843: nor on a fresh lane/<n> or claude/github-issue-<n>-* branch, nor on a live cloud session

def as_running(issues, running):
    """The issue list with the picks already kept (`running` = {n: where}) labelled in-progress: a refill counts their lanes, core slots and files as taken."""
    return [{**i, "labels": i["labels"] + ["in-progress"]} if i["number"] in running and "in-progress" not in i["labels"] else i for i in issues]

def fill_lanes(pairs, repick, checks):
    """checks(issues) -> the kept ones. repick(out, running) = the pass's pick again without the dropped numbers, the kept picks ({n: where}) as running: the next startable task takes the lane, is checked too,
    and so on until nothing new is picked. pairs = the first picks [(issue, where)]; each issue is checked once. -> (kept issues, {n: where}, every number picked)."""
    kept, where, seen, out = [], {}, [], set()
    new = list(pairs)
    while new:
        cs = [c for c, _ in new]
        where.update({c["number"]: w for c, w in new})
        seen += [c["number"] for c in cs]
        ok = checks(cs); kept += ok
        lost = {c["number"] for c in cs} - {c["number"] for c in ok}
        if not lost: break
        out |= lost
        running = {c["number"]: where[c["number"]] for c in kept if not _R().tester_waits(c["number"])}      # a tester wait holds no lane
        new = [(c, w) for c, w in repick(out, running) if c["number"] not in seen]
    return kept, where, seen
