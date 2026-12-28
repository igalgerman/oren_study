"""Runner stack (#4912 split, #5066): a PR that starts stacked on a blocker's unmerged PR (#3047): the record, the worker's prompt part, the merge guard, and
the wait while the parent PR is not merged (never 'merge step failed' + blocked), and the release of a PR rebuilt from main (#5425). runner.py re-exports every name here (`from runner_stack import *`); names the
tests patch on runner are read through _R() at call time (test_runner_split.py checks it). Tests: test_stack_blocked.py, test_5066_stack_wait.py."""
import json, re, sys

def _R(): return sys.modules["runner"]

__all__ = ['note_stack', 'stacked_on', 'stack_note', 'stack_pr_merged', 'stack_rebuilt', 'stack_refusal', 'STACK_WAIT_RE', 'stack_wait', '_STACK_CACHE', 'STACK_TTL_S', 'stack_waits', 'base_why', 'stack_why']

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

def _own_pr(v, pr):
    """Pure (#6379): is `pr` the parent PR of the record `v`? It never holds itself. The hand merge command gives the number as text, the record holds a number."""
    return bool(pr and isinstance(v, dict) and str(v.get("pr")) == str(pr))

def _released(v, pr, sha):
    """Pure (#5425): the merge guard stored in the record `v` that child PR `pr` at head `sha` is not built on this parent (note_release)."""
    free = v.get("free") if isinstance(v, dict) else None
    return bool(pr and sha and isinstance(free, dict) and free.get(str(pr)) == sha)

def stack_holders(n, prs, open_, runs, released=True):
    """#5191, pure (health, board): the open issues (`open_`) that hold issue n's PR as a stack: the stacked_on records of n AND of every issue its open PR in `prs`
    names, followed through those issues' open PRs to any depth (a PR two or three steps up has no record of its own). A record whose PR `prs` shows merged holds
    nothing (#5066: a rolling list's issue stays open). A record holds no PR that is itself the recorded parent (#6379). #5425: a release applies to the PR
    and head the guard checked (a PR rebuilt from main). released=False ignores those releases (runner's start cover)."""
    import conflicts
    names, todo, via, merged = {n}, [n], {}, {p.get("number") for p in prs or [] if p.get("mergedAt") or p.get("state") == "MERGED"}
    while todo:
        at = todo.pop(); known = names - {n} if at == n else set(names)
        for p in prs or []:
            if p.get("state") in (None, "OPEN") and conflicts.issue_of(p) == at:
                named = {int(x) for x in PR_NAMES.findall(p.get("body") or "")} | ({n} if at == n else set())
                for i in named - known: via.setdefault(i, []).append(p)      # the PRs whose merge the record of issue i holds
                todo += named - names; names |= named
    out = set()
    for i in names:
        try: d = json.loads((runs / str(i) / "stacked_on").read_text(encoding="utf-8"))
        except (OSError, ValueError): continue
        if not isinstance(d, dict): continue
        for b, v in d.items():
            if int(b) not in open_ or int(b) == n or (isinstance(v, dict) and v.get("pr") in merged): continue
            if via.get(i) and all(
                _own_pr(v, p.get("number"))
                or (released and _released(v, p.get("number"), p.get("headRefOid")))
                for p in via[i]
            ): continue
            out.add(int(b))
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

def _pr_commits(pr):
    """#5425, read live: (pull, {its commit shas}) of a PR to main, or None when a read fails or the list is not whole (GitHub cuts it at 250) or misses the head."""
    import pr_read
    repo = _R().cur_repo(); gh = lambda cmd: _R().gh(*cmd[1:])
    rc, d = pr_read._get(gh, f"repos/{repo}/pulls/{pr}")
    if rc or not isinstance(d, dict) or (d.get("base") or {}).get("ref") != _R().BRANCH: return None      # another base: its list leaves out the commits below that base
    rc, cs = pr_read.commits(gh, repo, pr)      # always asks GitHub, never the kept list (#5777)
    if rc: return None
    shas = {c["oid"] for c in cs} - {""}
    return (d, shas) if len(shas) == d.get("commits") and (d.get("head") or {}).get("sha") in shas else None

def stack_rebuilt(b, v, pr, sha):
    """#5425, read live: is child PR `pr` at head `sha` NOT built on the recorded parent PR `v` ({pr, sha}) of blocker #b? True = it shares no commit with that PR and
    does not contain the recorded head (rebuilt from main); False = really stacked; None = something could not be read whole (the hold stays)."""
    if not (isinstance(v, dict) and v.get("pr") and v.get("sha") and pr and sha): return None
    try:
        rc, out = _R().gh("api", f"repos/{_R().cur_repo()}/compare/{v['sha']}...{sha}", "--jq", ".status")
        st = (out or "").strip() if rc == 0 else ""
        if st in ("ahead", "identical", "behind"): return False      # one head contains the other
        if st != "diverged": return None
        child = _pr_commits(pr); parent = child and _pr_commits(v["pr"])
    except _R().subprocess.TimeoutExpired: return None
    if not child or not parent or child[0]["head"]["sha"] != sha: return None
    if not _R().remote.belongs(b, parent[0]["head"].get("ref"), parent[0].get("body")): return None      # not the blocker's PR: the record is wrong
    return not child[1] & parent[1]

def note_release(n, b, v, pr, sha, free):
    """#5425: keep the guard's live answer in the stack record of issue n: free -> `free: {child PR: the head it was checked on}` under parent #b, else that entry goes.
    The pure readers (stack_holders) honour it only while the PR has that head. A record rewritten meanwhile (another parent PR or head) is left alone."""
    d = stacked_on(n); at = d.get(b)
    if not isinstance(at, dict) or (at.get("pr"), at.get("sha")) != (v.get("pr"), v.get("sha")): return
    old = at.get("free") if isinstance(at.get("free"), dict) else {}
    new = {k: s for k, s in old.items() if k != str(pr)} | ({str(pr): sha} if free else {})
    if new == old: return
    d[b] = {**{k: x for k, x in at.items() if k != "free"}, **({"free": new} if new else {})}
    import atomic_io
    try: atomic_io.write_text(_R()._resume_file(n, "stacked_on"), json.dumps({str(k): x for k, x in d.items()}))
    except OSError: pass      # not stored: health and the board show the hold until the next check

def stack_refusal(issue_nums, state=None, labels=None, merged=None, pr=None, sha=""):
    """#3047 merge guard: '' or the reason a PR stacked on an unmerged blocker may not merge yet (state(b) OPEN/CLOSED, labels(b); a 'later' blocker is done).
    #5066: so is a blocker whose PR merged (merged(b, record)) while its issue stays open: a rolling follow-up list never closes.
    #5425: a parent that the child PR (`pr` at head `sha`) is not built on does not hold it (stack_rebuilt, always read live, per parent); the answer is stored for health and the board."""
    state = state or _R().issue_state_live
    labels = labels or (lambda b: _R().ISSUE_LABELS(b))
    merged = merged or stack_pr_merged
    why = ""
    for n in issue_nums:
        for b, v in stacked_on(n).items():
            if _own_pr(v, pr): continue
            if state(b) == "OPEN" and "later" not in (labels(b) or []) and not merged(b, v):
                free = stack_rebuilt(b, v, pr, sha)
                if free is not None: note_release(n, b, v, pr, sha, free)
                if not free: why = why or f"stacked on #{b} (its PR is not merged yet); the merge waits (#3047)"
    return why

STACK_WAIT_RE = re.compile(r"stacked on #\d+ \(its PR is not merged yet\)")
def stack_wait(why):
    """Pure (#5066): True when a failed merge step only means 'the parent PR is not merged yet' (stack_refusal): a wait, never a STUCK."""
    return bool(STACK_WAIT_RE.search(why or ""))

_STACK_CACHE = {}      # {n: (time, refusal, (PR, head))}: every pass and tick asks; the merge guard itself always reads live
STACK_TTL_S = 60
def stack_waits(n, info):
    """#5066: True while the only step left for issue n's open PR (`info`, resume_lookup) is the merge and its parent PR is unmerged: no run, no lane, no
    auto-resume. A conflict, a red check, a FIX or a missing review is still worked on. Released by the parent's merge, or when the PR was rebuilt from main (#5425)."""
    if not info or not info.get("pr") or not stacked_on(n) or _R().resume_of(info)[0] != "merge": return False
    at = (info["pr"], info.get("sha") or "")
    prs = _R().cached_prs()
    if prs is not None:      # #5857: a status line: the parent is open in the cached list and so is its PR, and the merge guard's stored answer did not release it (#5425); not kept for the pass, which reads live
        open_prs = {str(p.get("number")) for p in prs}
        return bool(_R().stack_refusal([n], state=lambda b: "OPEN" if _R().blocker_open(b) else "CLOSED", labels=lambda b: [],
                                       merged=lambda b, v: isinstance(v, dict) and bool(v.get("pr")) and (str(v["pr"]) not in open_prs or _own_pr(v, at[0]) or _released(v, *at))))
    t = _R().time.time(); hit = _STACK_CACHE.get(n)
    if not hit or t - hit[0] >= STACK_TTL_S or hit[2] != at: hit = _STACK_CACHE[n] = (t, _R().stack_refusal([n], pr=at[0], sha=at[1]), at)
    return bool(hit[1])

def base_why(info):
    """#5222: '' or why only a merge is left and it cannot run: the PR's base is not main (stacked on an unmerged, e.g. held, PR; the merge step raises for it, #3615)."""
    base = (info or {}).get("base")
    if not base or base == _R().BRANCH or _R().resume_of(info)[0] != "merge": return ""
    return f"its PR sits on {base}, not merged into {_R().BRANCH}"

def stack_why(n, lookup):
    """#5222: '' or why the pass refuses issue n as stacked: the SAME two checks as pr_waits (stack_waits, base_why), so the start counters name it."""
    if stacked_on(n) and stack_waits(n, info := lookup(n)):
        pr, sha = info.get("pr"), info.get("sha")
        parents = ", ".join(
            f"#{b}" for b, v in sorted(stacked_on(n).items())
            if not _own_pr(v, pr) and not _released(v, pr, sha)
        )
        return f"stacked on {parents}, its PR is not merged"
    return base_why(lookup(n))
