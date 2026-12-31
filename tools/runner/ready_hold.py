"""#2724 Which ready issues can really start? One rule for the C2 idle minutes (health.py) and the IDLE alarm (watchdog live_idle_data).
A ready issue (runner.ready_issues: label ready-for-agent, no blocked / manual / later / open 'Blocked by') is
  owner   - held by the owner: its own Tier R label (no-automerge / owner-merge) or an open PR of it with one, or the runner's merge_ok_hold file for it (#2730, no label needed) (waits for the owner's merge-OK),
  core    - a core issue while the core limit is full (max_core, core_held),
  pr_wait - an open PR with no resume step (the pass's pr_waits rule, #4707, or its recent refusal when cached comments are cut, #6271),
  same_file - the file-overlap rule or a recent same-file refusal from the pass (#6271),
  stacked - its open PR is stacked on an unmerged one or sits inside a held PR (the pass's stack_why, #5222),
  due     - its PR is merged and it waits: its `Due:` time is ahead (#5455), its after-merge step is due (#5562) or only a live reading is left (#6780) (runner.due_hold),
  run_cap - the run cap or token ceiling refuses it (run_cap.refused, as the pass, #5222),
  stopped - rule 11 stopped it after 3 failed worker attempts (loops.retry_stopped, as the pass, #1832): it waits for the groomer's decision,
  locked  - a live run holds its lock, or it is held for 1 h after its own refused cloud start (the pass's `locked` check, #3574),
  startable - the rest. Only startable work makes a free lane an idle minute; the alarm names the holder, not the governor."""
import json
import no_lane as NL
import re
import time

OWNER_LABELS = {"no-automerge", "owner-merge"}
FIXES = re.compile(r"(?i)\b(?:fix(?:e[sd])?|close[sd]?|resolve[sd]?)\s*:?\s+(?:\S*#)(\d+)")
NAMES = {"factory": "factory start cap (config factory_max_pct)", "owner": "owner merge-OK on an open PR", "core": "core limit full", "day": "day limit (the daily budget stops starts)", "startable": "startable work (governor / pass)"}

def _names(x): return [l.get("name") if isinstance(l, dict) else l for l in x.get("labels") or []]

def owner_held(prs):
    """Issue numbers with an open PR carrying a Tier R label (PR head lane/<n> or a Fixes line)."""
    out = set()
    for p in prs or []:
        if p.get("state", "OPEN") != "OPEN" or not OWNER_LABELS & set(_names(p)): continue
        m = re.fullmatch(r"lane/(\d+)", p.get("headRefName") or "")
        out |= {int(m[1])} if m else set()
        out |= {int(n) for n in FIXES.findall(p.get("body") or "")}
    return out

def open_pr_issues(prs):
    """#4408: issue numbers with an open PR (head lane/<n> or a Fixes line)."""
    out = set()
    for p in prs or []:
        if p.get("state", "OPEN") != "OPEN": continue
        m = re.fullmatch(r"lane/(\d+)", p.get("headRefName") or "")
        out |= {int(m[1])} if m else set()
        out |= {int(n) for n in FIXES.findall(p.get("body") or "")}
    return out

def _hold_file(R, n):
    """#4408: the runner's merge_ok_hold record of issue n as a dict ({} = the file exists but is unreadable), None = no hold file."""
    if not hasattr(R, "_resume_file"): return None
    f = R._resume_file(n, "merge_ok_hold")
    if not f.exists(): return None
    try:
        d = json.loads(f.read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def game_prs(cache):
    """#5047: the GAME repo's PR list of the gh cache (None when both projects share one repo)."""
    return ((cache or {}).get("game") or {}).get("prs")

def _cached_pr_lookup(prs, R, game):
    by_n = {}
    for p in prs or []:
        if p.get("state", "OPEN") != "OPEN": continue
        for n in open_pr_issues([p]): by_n.setdefault(n, p)
    def f(n):
        return by_n.get(n) or next((g for g in game or [] if g.get("state", "OPEN") == "OPEN"
                                   and R.remote.belongs(n, g.get("headRefName"), g.get("body"), R.remote.repos.GAME)), None)
    return f

def _comments_cut(p):
    return p.get("comments_cut") or p.get("_nocomments")

def cached_lookup(prs, R, game=None):
    """#4707: cached resume info. Missing PRs, drafts and PRs with cut comments give no resume info."""
    find = _cached_pr_lookup(prs, R, game)
    def f(n):
        p = find(n)
        if not p or p.get("isDraft") or _comments_cut(p): return None
        return R.pr_resume_info(p)
    return f

PASS_HOLDS = "pass_holds.json"
PASS_HOLD_S = 10 * 60      # #6271: same freshness window as the start guard's refusal memory

def _pass_holds(R, now=None):
    """The latest real fill's local refusals. Older or unreadable evidence leaves the queue count alone."""
    try:
        record = json.loads((R.RUNS / PASS_HOLDS).read_text(encoding="utf-8"))
        if 0 <= (time.time() if now is None else now) - record["at"] < PASS_HOLD_S:
            holds = record["holds"]
            if isinstance(holds, dict): return holds
    except (AttributeError, OSError, ValueError, KeyError, TypeError):
        pass
    return {}

def _pr_wait_fn(prs, R, game, holds):
    """Use the pass's own PR rule, with its recent refusal as evidence when cached comments are cut."""
    if prs is None or not (hasattr(R, "pr_waits") and hasattr(R, "pr_resume_info")): return lambda n: False
    look = cached_lookup(prs, R, game)
    find = _cached_pr_lookup(prs, R, game) if "pr_wait" in holds.values() else None
    def f(n):
        try:
            if find and holds.get(str(n)) == "pr_wait":
                p = find(n)
                if p and not p.get("isDraft") and _comments_cut(p): return True
            return bool(R.pr_waits(n, lookup=look))
        except Exception: return False
    return f

def _stack_fn(prs, R, game=None):
    """#5222: n -> '' or why the pass refuses n as stacked (runner.stack_why, the rule of pr_waits), from the cache."""
    if prs is None or not (hasattr(R, "stack_why") and hasattr(R, "pr_resume_info")): return lambda n: ""
    look = cached_lookup(prs, R, game)
    def f(n):
        try: return R.stack_why(n, look)
        except Exception: return ""
    return f

def _cap_why(n, labels, R):
    """#5222: '' or why run_cap.refused (the pass's own check) holds n: at the run cap, parked, over its token ceiling."""
    cap = getattr(R, "run_cap", None)
    try: return cap.refused(n, labels) if cap else ""
    except Exception: return ""

def _stopped(n):
    """#1832: True when rule 11 stops n (loops.retry_stopped, the pick's own check): the pick refuses it, so it is not startable work."""
    try: return bool(__import__("loops").retry_stopped(n))
    except Exception: return False

def _locked(n, R):
    """#3574: True when the pass refuses n by its lock check (runner.pass_now): a live run holds issue-<n>.lock, or n is held after its own refused cloud start."""
    try: return bool(R.FileLock(f"issue-{n}").held_by_other() or R.issue_held(n))
    except Exception: return False

def startable_now(issues, max_core, core_held=0, runner=None):
    """#5222: the start counters' number: split() over the CACHED open PRs (None when there is no cache: unknown, never an empty list)."""
    try: import ghcache; cache = ghcache.load() or {}
    except Exception: cache = {}
    return len(split(issues, cache.get("prs"), max_core, core_held, runner=runner, game_prs=game_prs(cache))["startable"])

def split(issues, prs, max_core, core_held=0, runner=None, waits=None, game_prs=None):
    """issues: open issues with label NAMES (and body); prs: the cache's PR list. -> {"startable": [n], "owner": [n], "core": [n]}.
    #4408: only the owner really holds an issue in "owner". Extra keys, present only when used: "approver" (the hold is the Opus approver's, model: true: no owner card by design),
    "refused" (the owner answered 'not now' on the head's card: nothing to ask). An owner LABEL on an issue with no open PR holds nothing (prs None = unknown: the label counts as before)."""
    R = runner or __import__("runner")
    held = owner_held(prs)
    with_pr = None if prs is None else open_pr_issues(prs)
    custom = waits is not None
    waits = waits or (lambda n: _hold_file(R, n) is not None)      # #2730: the runner's own hold file = the PR waits for the owner's merge-OK, whatever labels the PR has
    out, core = {"startable": [], "owner": [], "core": []}, core_held
    refused = getattr(R, "guard_refused", lambda n: False)      # #3109: the start guard refused it a moment ago: not startable work
    pass_holds = _pass_holds(R)
    parked, same_file, pr_wait = _parked_fn(R), _same_file_fn(issues), _pr_wait_fn(prs, R, game_prs, pass_holds)
    stacked = _stack_fn(prs, R, game_prs)
    due = getattr(R, "due_hold", lambda n, body: "")
    for i in sorted(R.ready_issues(issues), key=lambda i: i["number"]):
        if refused(i["number"]): out.setdefault("guard", []).append(i["number"])      # only present when used
        elif due(i["number"], i.get("body")): out.setdefault("due", []).append(i["number"])      # #5455: merged, waits for its Due time
        elif parked(i["number"]): out.setdefault("parked", []).append(i["number"])      # #3626: at the model-start cap: the start would be refused / parked
        elif _cap_why(i["number"], i["labels"], R): out.setdefault("run_cap", []).append(i["number"])      # #5222
        elif pass_holds.get(str(i["number"])) == "same_file" or same_file(i): out.setdefault("same_file", []).append(i["number"])          # #3626: names a file an in-progress issue names: it waits for that one
        elif stacked(i["number"]): out.setdefault("stacked", []).append(i["number"])      # #5222: before the owner bucket: a stacked PR's merge step leaves a hold file too
        elif waits(i["number"]) or i["number"] in held or (OWNER_LABELS & set(i["labels"]) and (with_pr is None or i["number"] in with_pr)):
            h = {} if custom else (_hold_file(R, i["number"]) or {})      # #4408: who holds it
            out.setdefault("approver" if h.get("model") else "refused" if h.get("refused") else "owner", []).append(i["number"])
        elif pr_wait(i["number"]): out.setdefault("pr_wait", []).append(i["number"])      # #4707: its open PR has no resume step: pr_waits refuses it, so not startable
        elif _stopped(i["number"]): out.setdefault("stopped", []).append(i["number"])      # #1832: after the PR holds (they keep their own name), before core: it takes no core slot
        elif _locked(i["number"], R): out.setdefault("locked", []).append(i["number"])      # #3574
        elif R.lane_of(i["labels"]) == "core":
            if core >= max_core: out["core"].append(i["number"])
            else: core += 1; out["startable"].append(i["number"])
        else: out["startable"].append(i["number"])
    out.setdefault("owner", [])
    return _factory(out, issues, R)

def _parked_fn(R):
    """#3626: n -> True when issue n reached the model-start cap (or was parked by it): the runner refuses its next start, so it is not startable work."""
    S = getattr(R, "starts", None)
    def f(n):
        try: lim = S.limit(); return bool(S.hit(n) or (lim > 0 and S.count(n) >= lim))
        except Exception: return False
    return f if S is not None else (lambda n: False)

def _same_file_fn(issues):
    """#3626: issue -> True when an in-progress issue names the same file (doublework.overlap_why, the rule the start uses: only one of them runs).
    #5597: or, for a task that is no owner order, a ready owner order names it (the order goes first)."""
    import doublework, runner, runner_samefile      # #5758: runner first: runner_samefile reads it
    others = runner_samefile.working_only(issues)      # #5670/#5758: a run that only waits holds no files here either
    orders = doublework.ready_orders(issues)
    return (lambda i: not doublework.red_p0(i["labels"]) and bool(doublework.overlap_why(i["number"], i.get("body") or "", others)
            or ("owner-order" not in i["labels"] and doublework.overlap_why(i["number"], i.get("body") or "", orders, one=True))))

def _factory(out, issues, R):
    """#3873: the factory start cap (#3766) also holds startable issues: move them to out['factory'], same rule as select() (first start of the week counts, exempt labels do not)."""
    if not (hasattr(R, "factory_over") and hasattr(R, "side_counts") and R.FACTORY_MAX < 100): return out
    try: n = dict(R.side_counts(R.stats.read_events(R.RUNS / "stats.jsonl")))
    except Exception: return out
    lab = {i["number"]: i["labels"] for i in issues}
    keep, held = [], []
    for k in out["startable"]:
        L = lab.get(k, [])
        if R.exempt_labels(L): keep.append(k); continue
        side = R.side_of(L)
        if side == "infra" and R.factory_over(n): held.append(k); continue
        n[side] += 1; keep.append(k)
    if held and not any(R.side_of(lab.get(k, [])) != "infra" for k in keep):      # #4458: no game issue startable: the cap holds nothing (select() starts them)
        keep, held = keep + held, []
    out["startable"] = keep
    if held: out["factory"] = held      # only present when used
    return out

def day_limit_held(gv, busy):
    """#4429: True when the daily budget stops a start: the governor's day room is used up (auto.room <= 0) AND the floor of one worker is already running (busy >= 1).
    A free floor lane (busy 0) can still start work: the floor wins over the budget, so that minute stays idle time."""
    a = (gv or {}).get("auto") or {}
    return bool(isinstance(a, dict) and a.get("room", 1) is not None and a.get("room", 1) <= 0 and (busy or 0) >= 1)

def main_cause(counts):
    """The biggest bucket of {owner, core, startable} counts -> its plain name ('none' when all are 0)."""
    k = max(NAMES, key=lambda k: (counts or {}).get(k, 0))
    return NAMES[k] if (counts or {}).get(k, 0) else "none"

def text(sp):
    """#2752: the one reading of a split for lane texts: '0 startable, 2 held (#5 owner, #7 core)'."""
    held = [(n, k) for k in ("owner", "approver", "refused", "core", "factory", "same_file", "parked", "pr_wait", "stacked", "run_cap", "due", "stopped", "locked", "guard") for n in (sp or {}).get(k, [])]
    return f"{len((sp or {}).get('startable', []))} startable, {len(held)} held" + (" (" + ", ".join(f"#{n} {k}" for n, k in sorted(held)) + ")" if held else "")

def blocked(issues, runner=None):
    """#3047: ready issues that wait behind another open issue -> {n: 'blocked behind #b (running|not started)'}. Blockers whose PR only waits for the owner
    do not count (pending_nums: such an issue starts stacked on that PR); so the text names the real holder. Shown by the stall notice (runner.stall_counts)."""
    R = runner or __import__("runner")
    pend, by_n = R.pending_nums(issues), {i["number"]: i for i in issues}
    out = {}
    for i in sorted(issues, key=lambda i: i["number"]):
        L = set(i["labels"])
        if "ready-for-agent" not in L or ({"in-progress", "later"} | NL.HELD | NL.NO_LANE) & L: continue
        bl = [b for b in R.blockers(i.get("body")) if b in pend and b != i["number"]]
        if bl: out[i["number"]] = "blocked behind " + ", ".join(f"#{b} ({'running' if 'in-progress' in by_n.get(b, {}).get('labels', ()) else 'not started'})" for b in bl)
    return out

def reasons(issues, prs, max_core, core_held=0, runner=None, waits=None, game_prs=None):
    """#3118: why each open ready-for-agent issue did or did not start -> {n: reason}. Every ready-labelled issue is in it. 'startable ...' = split()'s startable
    list (the governor's queue and the idle alarm use the same split), so the counts cannot disagree."""
    R = runner or __import__("runner")
    sp = split(issues, prs, max_core, core_held, runner=R, waits=waits, game_prs=game_prs)
    held = owner_held(prs)
    pend = R.pending_nums(issues)
    out = {}
    for i in sorted(issues, key=lambda i: i["number"]):
        L, n = set(i["labels"]), i["number"]
        if "ready-for-agent" not in L: continue
        if "in-progress" in L: out[n] = "running now (in-progress)"
        elif NL.held(L): out[n] = "blocked label (a worker or reviewer parked it)"
        elif NL.is_owner_step(L): out[n] = "manual label (a step only the owner can do: it has an owner card)"
        elif NL.is_hand_work(L): out[n] = "hand label (an agent outside the lanes works on it)"
        elif "later" in L: out[n] = "later label (waits for a live check)"
        elif [b for b in R.blockers(i.get("body")) if b in pend and b != n]:
            out[n] = "waits for " + ", ".join(f"#{b}" for b in R.blockers(i.get("body")) if b in pend and b != n) + " (Blocked by, still open)"
        elif n in sp.get("guard", []): out[n] = "the start guard refused it a moment ago"
        elif n in sp["owner"]: out[n] = "held by the owner (Tier R label or PR waiting for the merge-OK)" + (" [open PR]" if n in held else "")
        elif n in sp.get("approver", []): out[n] = "held by the Opus approver (no owner card needed)"
        elif n in sp.get("refused", []): out[n] = "the owner answered 'not now' on its merge card"
        elif n in sp.get("same_file", []): out[n] = "waits for another task that names the same file"
        elif n in sp.get("pr_wait", []): out[n] = "its open PR waits (no resume step: an owner question on the PR)"
        elif n in sp.get("stacked", []): out[n] = "held: " + _stack_fn(prs, R, game_prs)(n)
        elif n in sp.get("due", []): out[n] = R.due_hold(n, i.get("body"))
        elif n in sp.get("run_cap", []): out[n] = "held by the run cap: " + _cap_why(n, i["labels"], R)
        elif n in sp.get("stopped", []): out[n] = "stopped by rule 11 (3 failed worker attempts: waits for the groomer's decision)"
        elif n in sp.get("locked", []): out[n] = "locked (a live run holds it, or its own cloud start was refused under 1 h ago)"
        elif n in sp["core"]: out[n] = "core limit full"
        else: out[n] = "startable (the next pass starts it when a lane is free)"
    return out

def owner_line(issues, prs, max_core, core_held=0, runner=None, waits=None, game_prs=None):
    """#3118: the one plain line for the owner: how many ready issues can run now, and the biggest reason the rest cannot."""
    why = reasons(issues, prs, max_core, core_held, runner=runner, waits=waits, game_prs=game_prs)
    n = sum(v.startswith("startable") for v in why.values())
    rest = [v.split(" (")[0] for v in why.values() if not v.startswith("startable")]
    top = max(set(rest), key=rest.count) if rest else ""
    return f"{n} issue{'s' if n != 1 else ''} can run now of {len(why)} ready-for-agent" + (f"; the rest wait mostly: {top}" if top else "")

def pr_view(rest_prs):
    """#3118: REST pulls (state open/closed, head.ref, labels [{name}]) -> the shape owner_held() reads (state OPEN, headRefName, body, labels)."""
    return [{"number": p.get("number"), "state": str(p.get("state", "open")).upper(), "headRefName": (p.get("head") or {}).get("ref", ""),
             "body": p.get("body") or "", "labels": p.get("labels") or []} for p in rest_prs or []]

def idle_cause(allowed, busy, total, refusal=""):
    """#3118: startable work waits while lanes are free: who holds it? governor lane limit (allowed <= busy), the runner's own refusal code (disk-stop, cloud-pause,
    dead-lanes, pc-load), else no known refusal: the pass is not picking it up (pass.lock, start guard, fresh-work probe)."""
    if refusal: return f"the runner refuses starts: {refusal} (not the governor)"
    if allowed is not None and busy >= allowed: return f"the governor allows only {allowed} lanes ({busy} busy of {total} possible): a lane rule or the week pace limits it"
    return "no refusal and the governor allows more lanes: the pass is not starting it (check pass.lock, the start guard and fresh-work probe)"

def owner_line_cached(cache="load", runner=None):
    """#3118: owner_line() from the gh cache, '' when unreadable. For the governor status and the IDLE alarm text. No GitHub call at all (#5758: answers_from_cache; a stacked PR and a task over its run cap too, #5857)."""
    try:
        if cache == "load": import ghcache; cache = ghcache.load()
        if not cache: return ""
        R = runner or __import__("runner")
        issues = [{**i, "labels": [l["name"] if isinstance(l, dict) else l for l in i.get("labels") or []]} for i in cache.get("open") or []]
        prs = cache.get("prs")
        with __import__("runner").answers_from_cache(issues, (prs or []) + (game_prs(cache) or [])):
            return owner_line(R.lane_issues(issues) if hasattr(R, "lane_issues") else issues, prs, R.core_limit_now(), R.core_held(), runner=R, game_prs=game_prs(cache))
    except Exception: return ""

if __name__ == "__main__":      # #3118: python3 tools/runner/ready_hold.py -> one line + a reason per ready issue (live, read-only)
    import sys, json
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1])); import utf8run
    R = __import__("runner")
    pages = json.loads(utf8run.run(["gh", "api", f"repos/{R.REPO}/issues?state=open&per_page=100", "--paginate", "--slurp"], capture_output=True, check=True).stdout)
    li = [i for pg in pages for i in pg if "pull_request" not in i]
    prs = pr_view([x for pg in json.loads(utf8run.run(["gh", "api", f"repos/{R.REPO}/pulls?state=open&per_page=100", "--paginate", "--slurp"], capture_output=True, check=True).stdout) for x in pg])
    for i in li: i["labels"] = _names(i)
    li = R.lane_issues(li)
    print(owner_line(li, prs, R.core_limit_now(), R.core_held(), runner=R))
    for n, v in reasons(li, prs, R.core_limit_now(), R.core_held(), runner=R).items(): print(f"#{n}: {v}")
