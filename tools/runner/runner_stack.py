"""Runner stack (#4912 split, #5066): a PR that starts stacked on a blocker's unmerged PR (#3047): the record, the worker's prompt part, the merge guard, and
the wait while the parent PR is not merged (never 'merge step failed' + blocked). runner.py re-exports every name here (`from runner_stack import *`); names the
tests patch on runner are read through _R() at call time (test_runner_split.py checks it). Tests: test_stack_blocked.py, test_5066_stack_wait.py."""
import json, re, sys

def _R(): return sys.modules["runner"]

__all__ = ['note_stack', 'stacked_on', 'stack_note', 'stack_pr_merged', 'stack_refusal', 'STACK_WAIT_RE', 'stack_wait', '_STACK_CACHE', 'STACK_TTL_S', 'stack_waits', 'base_why', 'stack_why']

def note_stack(issue, waiting=None):
    """#3047: a ready issue that starts only because its blockers' PRs wait for the owner is STACKED on them: writes RUNS/<n>/stacked_on
    ({blocker: {pr, sha}}; the worker prompt and the merge guard read it). -> that dict ({} = nothing to stack, no file)."""
    waiting = _R().owner_waiting() if waiting is None else waiting
    st = {b: waiting[b] for b in _R().blockers(issue.get("body")) if b in waiting}
    if st:
        n = issue["number"]; (_R().RUNS / str(n)).mkdir(parents=True, exist_ok=True)
        _R()._resume_file(n, "stacked_on").write_text(json.dumps({str(b): v for b, v in st.items()}), encoding="utf-8")
    return st

def stacked_on(n):
    try: d = json.loads(_R()._resume_file(n, "stacked_on").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return {int(b): v for b, v in d.items()} if isinstance(d, dict) else {}

PR_NAMES = re.compile(r"(?i)\b(?:fix(?:e[sd])?|close[sd]?|resolve[sd]?|refs?|part\s+of)\s*:?\s+(?:[\w.-]+/[\w.-]+)?#(\d+)")

def stack_holders(n, prs, open_, runs):
    """#5191, pure (health, board): the open issues (`open_`) that hold issue n's PR as a stack: the stacked_on records of n AND of every issue its open PR in `prs`
    names, followed through those issues' open PRs to any depth (a PR two or three steps up has no record of its own). A record whose PR `prs` shows merged holds
    nothing (#5066: a rolling list's issue stays open)."""
    import conflicts
    names, todo, merged = {n}, [n], {p.get("number") for p in prs or [] if p.get("mergedAt") or p.get("state") == "MERGED"}
    while todo:
        at = todo.pop()
        for p in prs or []:
            if p.get("state") in (None, "OPEN") and conflicts.issue_of(p) == at:
                new = {int(x) for x in PR_NAMES.findall(p.get("body") or "")} - names
                names |= new; todo += new
    out = set()
    for i in names:
        try: d = json.loads((runs / str(i) / "stacked_on").read_text(encoding="utf-8"))
        except (OSError, ValueError): continue
        if isinstance(d, dict): out |= {int(b) for b, v in d.items() if int(b) in open_ and int(b) != n and not (isinstance(v, dict) and v.get("pr") in merged)}
    return out

def stack_note(n):
    """#3047: the prompt part for a stacked worker ('' for any other issue)."""
    st = stacked_on(n)
    if not st: return ""
    cmds = " ".join(f"`git fetch {_R().REMOTE} pull/{v['pr']}/head:stack-{b}` (#{b})" for b, v in sorted(st.items()))
    first = sorted(st)[0]
    return (f"STACKED (#3047): this issue is blocked by {', '.join('#%d' % b for b in sorted(st))}, whose PR only waits for the owner's merge-OK. Build on that code: {cmds}, then create "
            f"lane/{n} from `stack-{first}` instead of {_R().BRANCH} (merge the other stack branch(es) in when there are several). The PR still targets {_R().BRANCH}; the runner "
            f"does not merge it before the blocker has merged, and then updates it from {_R().BRANCH}. Do not change the blocker's files beyond what the issue needs.\n")

def stack_pr_merged(b, v):
    """#5066: True when the PR that `v` (a stacked_on record {pr, sha}) names is merged and belongs to blocker #b. Unreadable = not merged."""
    if not (isinstance(v, dict) and v.get("pr")): return False
    rc, out = _R().gh("pr", "view", str(v["pr"]), "--json", "state,headRefName,body")
    try: d = json.loads(out) if rc == 0 else {}
    except (ValueError, TypeError): return False
    return isinstance(d, dict) and d.get("state") == "MERGED" and _R().remote.belongs(b, d.get("headRefName"), d.get("body"))

def stack_refusal(issue_nums, state=None, labels=None, merged=None):
    """#3047 merge guard: '' or the reason a PR stacked on an unmerged blocker may not merge yet (state(b) OPEN/CLOSED, labels(b); a 'later' blocker is done).
    #5066: so is a blocker whose PR merged (merged(b, record)) while its issue stays open: a rolling follow-up list never closes."""
    state = state or _R().issue_state_live
    labels = labels or (lambda b: _R().ISSUE_LABELS(b))
    merged = merged or stack_pr_merged
    for n in issue_nums:
        for b, v in stacked_on(n).items():
            if state(b) == "OPEN" and "later" not in (labels(b) or []) and not merged(b, v): return f"stacked on #{b} (its PR is not merged yet); the merge waits (#3047)"
    return ""

STACK_WAIT_RE = re.compile(r"stacked on #\d+ \(its PR is not merged yet\)")
def stack_wait(why):
    """Pure (#5066): True when a failed merge step only means 'the parent PR is not merged yet' (stack_refusal): a wait, never a STUCK."""
    return bool(STACK_WAIT_RE.search(why or ""))

_STACK_CACHE = {}      # {n: (time, refusal)}: every pass and tick asks; the merge guard itself always reads live
STACK_TTL_S = 60
def stack_waits(n, info):
    """#5066: True while the only step left for issue n's open PR (`info`, resume_lookup) is the merge and its parent PR is unmerged: no run, no lane, no
    auto-resume. A conflict, a red check, a FIX or a missing review is still worked on. Released by the parent's merge (nothing is stored)."""
    if not info or not info.get("pr") or not stacked_on(n) or _R().resume_of(info)[0] != "merge": return False
    prs = _R().cached_prs()
    if prs is not None:      # #5857: a status line: the parent is open in the cached list and so is its PR; not kept for the pass, which reads live
        open_prs = {p.get("number") for p in prs}
        return bool(_R().stack_refusal([n], state=lambda b: "OPEN" if _R().blocker_open(b) else "CLOSED", labels=lambda b: [],
                                       merged=lambda b, v: isinstance(v, dict) and bool(v.get("pr")) and v["pr"] not in open_prs))
    t = _R().time.time(); hit = _STACK_CACHE.get(n)
    if not hit or t - hit[0] >= STACK_TTL_S: hit = _STACK_CACHE[n] = (t, _R().stack_refusal([n]))
    return bool(hit[1])

def base_why(info):
    """#5222: '' or why only a merge is left and it cannot run: the PR's base is not main (stacked on an unmerged, e.g. held, PR; the merge step raises for it, #3615)."""
    base = (info or {}).get("base")
    if not base or base == _R().BRANCH or _R().resume_of(info)[0] != "merge": return ""
    return f"its PR sits on {base}, not merged into {_R().BRANCH}"

def stack_why(n, lookup):
    """#5222: '' or why the pass refuses issue n as stacked: the SAME two checks as pr_waits (stack_waits, base_why), so the start counters name it."""
    if stacked_on(n) and stack_waits(n, lookup(n)): return "stacked on " + ", ".join(f"#{b}" for b in sorted(stacked_on(n))) + ", its PR is not merged"
    return base_why(lookup(n))
