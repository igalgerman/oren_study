"""Runner picks (#4912 split, move 2 #5675): which issue starts next: blockers, acceptance gate, stacks waiting for the owner, fix due, side counts, queue,
select. Moved unchanged from runner.py; runner.py re-exports every name here (`from runner_picks import *`). Names the tests patch on runner (and
runner's own state and helpers) are read through _R() at call time, so a fake set on runner reaches this code (test_runner_split.py checks it)."""
import json, re, sys
import time as _time
import blocker_hygiene as BH, fast_path, no_lane as NL, prio_ladder

def _R(): return sys.modules["runner"]

__all__ = ['blockers', 'ACCEPT_RE', 'has_acceptance', 'ACCEPT_EXEMPT', 'no_acceptance', 'acceptance_line', 'acceptance_due', 'ask_acceptance', 'demote', 'untrusted_not_ready', 'gate', 'pending_nums', 'owner_waiting', '_unchained', 'fix_due', '_DUE_CACHE', 'DUE_TTL_S', 'DUE_MAX_CALLS', 'DUE_MAX_S', 'fix_due_lookup', 'open_pr_checker', 'ready_issues', 'open_blockers', 'side_of', 'exempt_labels', 'side_counts', 'factory_over', 'queue_order', 'write_queue', 'glass_ok', 'fast_ok', 'FACTORY_HELD', 'select', 'express_running', 'express_picks', 'zero_but_express', 'brake_only', 'express_place']

def blockers(body):
    """Issue numbers in 'Blocked by: #1, #2' lines."""
    out = []
    for line in (body or "").splitlines():
        if line.lstrip(" 	-*>").lower().startswith("blocked by"):
            out += BH.refs(line)      # #5068: owner/repo#12 is another repo's issue, never a local blocker
    return out

ACCEPT_RE = re.compile(r"^#{2,3}\s*Acceptance\b", re.I | re.M)

def has_acceptance(body):
    """#186: the issue body has an '## Acceptance' heading (checkable points + tests + Out of scope)."""
    return bool(ACCEPT_RE.search(body or ""))

ACCEPT_EXEMPT = ("express", "bug", "P0")                      # #186: urgent work keeps flowing without the list

def no_acceptance(issues):
    """#186: ready issues the runner would start but that have no '## Acceptance' section (P0, express and bug issues are exempt)."""
    return [i for i in issues if "ready-for-agent" in i["labels"] and "in-progress" not in i["labels"]
            and not NL.no_lane(i["labels"]) and not any(l in ACCEPT_EXEMPT for l in i["labels"]) and not has_acceptance(i.get("body"))]

def acceptance_line(issues):
    return "add Acceptance lists: " + " ".join(f"#{i['number']}" for i in issues)

def acceptance_due(last, now, every=3600):
    """Pure (#186): at most one batched inbox line per hour."""
    return not last or now - last >= every

def ask_acceptance(bad, now=None):
    """#186: no worker starts these issues, and nothing is relabelled one by one: at most once per hour ONE line to the inbox window."""
    now = _R().time.time() if now is None else now
    mark = _R().RUNS / "acceptance_ask.txt"
    try: last = float(mark.read_text().strip())
    except (OSError, ValueError): last = 0
    if not bad or not acceptance_due(last, now): return False
    try:
        if _R().USE_HERDR: _R().hc("send", "inbox", acceptance_line(bad), timeout=30)
    except Exception as e: print(f"acceptance ask failed (will retry next pass): {e!r}"); return False   # timeout / missing hc must not crash the pass
    try: _R().RUNS.mkdir(exist_ok=True); mark.write_text(str(now))
    except OSError: pass
    return True

def demote(i):
    return {**i, "labels": [l for l in i["labels"] if l != "ready-for-agent"] + ["needs-info"]}

def untrusted_not_ready(issues):
    """#800 Pure: the runner starts only issues opened by a trusted author: an untrusted one loses `ready-for-agent` here (never started)."""
    return [i if _R().trust.ok(i) else {**i, "labels": [l for l in i["labels"] if l != "ready-for-agent"]} for i in issues]

def gate(issues):
    """#186: (issues with the Acceptance-less ones demoted, the refused list). Shared by the pass and the watchdog idle alarm."""
    refused = no_acceptance(issues)
    return [demote(i) if i in refused else i for i in issues], refused

def pending_nums(issues, waiting=None):
    """#465: numbers of the given (open) issues that still block their dependents. An open issue labelled 'later'
    (code merged, only a live/owner check left, #453; #652: 'later' is the owner-held state) counts as done. Shared by select() and the dashboard.
    #3047: so does an open issue whose PR only waits for the owner's merge-OK (owner_waiting): waiting for the owner is not work and must not stop
    the issues behind it; they start stacked on its PR head (note_stack) and cannot merge before it (stack_refusal)."""
    waiting = _unchained(owner_waiting() if waiting is None else waiting)
    return {i["number"] for i in issues if "later" not in i["labels"] and not BH.never_blocks(i) and i["number"] not in waiting}   # #2633: ["labels"] like select(); #5067: the ONE rule for what can block

def owner_waiting():
    """#3047: {issue: {pr, sha}} of the issues whose open PR waits for the owner's merge-OK on this head (the runner's merge_ok_hold files; a model-gate wait is not the owner)."""
    out = {}
    try: dirs = [d for d in _R().RUNS.iterdir() if d.is_dir() and d.name.isdigit()]
    except OSError: return out
    for d in dirs:
        try: h = json.loads((d / "merge_ok_hold").read_text(encoding="utf-8"))
        except (OSError, ValueError): continue
        if isinstance(h, dict) and h.get("pr") and h.get("sha") and not h.get("model"): out[int(d.name)] = {"pr": h["pr"], "sha": h["sha"]}
    return out

def _unchained(waiting):
    """#3264: the owner-waiting issues a child may stack on. One that is itself stacked on a still-open issue (its own parent PR is unmerged)
    is left out: a worker stacked on it finds an unmerged chain and blocks at once, so the child waits like for a plain open blocker."""
    return {b: v for b, v in waiting.items() if not any(g != b and _R().blocker_open(g) for g in _R().stacked_on(b))}

def fix_due(info):
    """#3492: True when the open PR described by `info` (resume_lookup / pr_resume_info) needs a fix or resolve run now: a failed check on its head or a conflict.
    No PR, a draft (resume_lookup gives None) or green = False."""
    return bool(info and info.get("pr") and (info.get("ci_red") or (info.get("mergeable") or "").upper() == "CONFLICTING"))

_DUE_CACHE = {}      # {n: (time, due)}: the watchdog asks every tick; one PR read per blocked issue per DUE_TTL_S
DUE_TTL_S = 120

DUE_MAX_CALLS = 8     # #4209: per-pass cap on due() PR reads
DUE_MAX_S = 30        # #4209: per-pass cap on the time spent in due() PR reads

def fix_due_lookup(lookup, now=_time.time, has_pr=None, max_calls=DUE_MAX_CALLS, max_s=DUE_MAX_S):
    """#3492: -> due(n) for ready_issues / select: True when issue n's open PR is red or conflicting (`lookup(n)` -> pr_resume_info or None). Asked only for an issue that
    waits for an open blocker (ready_issues) or for a running task on the same file (pick_clashes), at most once per DUE_TTL_S; a failed read = False (the old rule: it keeps waiting).
    #4209: has_pr(n) (the already-read open-PR list) False = no lookup at all; one pass (one due() built per pass) makes at most max_calls reads and spends at most max_s
    seconds on them, past the cap the answer is False."""
    st = {"calls": 0, "t0": None}
    def due(n):
        t = now(); hit = _DUE_CACHE.get((n, lookup))
        if hit and t - hit[0] < DUE_TTL_S: return hit[1]
        if has_pr is not None:
            try:
                if not has_pr(n): return False
            except (Exception, SystemExit): return False
        if st["t0"] is None: st["t0"] = t
        if st["calls"] >= max_calls or t - st["t0"] >= max_s: return False
        st["calls"] += 1
        try: v = fix_due(lookup(n))
        except (Exception, SystemExit): v = False
        _DUE_CACHE[(n, lookup)] = (t, v)      # #4030: keyed by the function itself (holds it), never id(): a freed lambda's id is reused and read a stale answer
        return v
    return due

def open_pr_checker():
    """#4209: -> has_pr(n) from ONE open-PR list read (bulk_find_pr), lazily on the first ask; a refused or failed read = True (look it up, the cap bounds it)."""
    box = {}
    def has_pr(n):
        if "l" not in box:
            try:
                rc, out = _R().remote.rest(_R().run, "pr", "list", "--repo", _R().cur_repo(), "--state", "open", "--limit", "100", "--json", "number,headRefName,createdAt,body,isCrossRepository")
                box["l"] = json.loads(out) if rc == 0 else None
            except (Exception, SystemExit): box["l"] = None
        if box["l"] is None: return True
        return bool(_R().bulk_find_pr(n, {_R().cur_repo(): box["l"]}, None))
    return has_pr

def ready_issues(issues, open_nums=None, due=None, nice=None):
    """The issues select() may start (ready, not running, not blocked). #3492: due(n) True (its open PR is red or conflicting) = a waiting 'Blocked by' does not hold it:
    the fix / resolve run of an existing PR must not wait for the blocker's merge. #5720: a nice-to-have task (nice_only; `nice` = that set from the FULL list) is never one of them."""
    open_nums, nice = pending_nums(issues) if open_nums is None else open_nums, _R().nice_only(issues) if nice is None else nice
    return [i for i in issues if "ready-for-agent" in i["labels"] and (i["number"] not in nice or (due is not None and due(i["number"])))
            and "in-progress" not in i["labels"] and "blocked" not in i["labels"] and not NL.no_lane(i["labels"]) and not NL.system_item(i["labels"]) and "later" not in i["labels"]      # #5344: a non-task never starts
            and (not any(b in open_nums for b in blockers(i.get("body"))) or (due is not None and due(i["number"])))]

def open_blockers(body, issues):
    """#2225: the 'Blocked by:' numbers of `body` that are still open in `issues` (same pending_nums rule as ready_issues)."""
    pend = pending_nums(issues)
    return [b for b in blockers(body) if b in pend]

def side_of(labels):
    """#1228: 'game' (label core, game or area:game; #5720: also any project of projects.toml) or 'infra' (label infra, or none). #4260: area:game alone is game too."""
    l = set(labels or ())
    return "game" if prio_ladder.is_project(l) else "infra"

def exempt_labels(labels):
    """#3766: work that starts at once and is not counted in the factory cap: the owner's order, express, P0, the canary and the fast path (own slots). #3998: the rule lives in lane_count.exempt_kind."""
    import lane_count
    return lane_count.exempt_kind(labels) is not None      # #3998: ONE rule, shared with the lanes over-cap alarm (lane_count.exempt_split)

def side_counts(events, now=None, days=7):
    """#3766: {'game': n, 'infra': n} = the NEW work (first start of an issue, each issue once; a restart or fix round is not new) started in the last `days` days,
    from the stats `start` events that carry a side; exempt starts (`free`) are not counted."""
    now = _R().time.time() if now is None else now
    out, seen = {"game": 0, "infra": 0}, set()
    for e in events or ():
        if e.get("event") == "start" and e.get("cause") == "first" and e.get("side") in out and not e.get("free") and now - days * 86400 < e.get("ts", 0) <= now:
            if e.get("issue") is not None:
                if e["issue"] in seen: continue      # a refused start that came back as `first` again is the same issue
                seen.add(e["issue"])
            out[e["side"]] += 1
    return out

def factory_over(n, max_pct=None):
    """#3766: True when one more factory start would pass max_pct % (config factory_max_pct) of the new starts; n = {'game': g, 'infra': f}. max_pct >= 100 = no cap."""
    max_pct = _R().FACTORY_MAX if max_pct is None else max_pct
    return max_pct < 100 and (n["infra"] + 1) * 100 > max_pct * (n["game"] + n["infra"] + 1)

def queue_order(issues):
    """#1120: the numbers of the ready issues in the order select() takes them (pure; no GitHub call)."""
    return [i["number"] for i in sorted(_R().ready_issues(issues), key=_R().order_key(issues))]

def write_queue(issues, path=None, now=None):
    """#1120: .runs/queue.json {at, order, ladder (#5720: the panel's UP NEXT)} for the board, from the issues this pass already read. Never raises."""
    try:
        (path or _R().RUNS / "queue.json").write_text(json.dumps({"at": _R().time.time() if now is None else now, "order": queue_order(issues), "ladder": _R().ladder_rows(issues)}), encoding="utf-8")
    except Exception: pass

def glass_ok(labels, glass):
    """#1261: True when an express issue may use an express lane (glass None = every express issue, #6440) / start on a stop (glass = the break-glass labels from config); the canary always counts (its own lane, #450)."""
    return "express" in labels and (glass is None or "canary" in labels or bool(set(glass) & set(labels)))   # canary: always its own lane (#450); stop_filter still keeps it out on a stop

def fast_ok(labels):
    """#2596: a fast-path issue that may use the fast slot: label fast-path / owner-now and no game/core label (runner and tooling work only)."""
    return fast_path.is_fast(labels) and fast_path.in_scope_labels(labels)

FACTORY_HELD = []    # #3873: numbers the last select() held back only because of the factory cap

def select(issues, max_parallel, max_core=1, express_lanes=0, core_held=0, glass=None, off=(), hold=None, tester=None, canary_slot=0, fast_lanes=0, open_nums=None, history=None, due=None, order=None, nice=None):
    """issues: [{number, labels:[names], createdAt, body}] -> issues to start now (express first, then oldest).
    An issue waits while any issue in its 'Blocked by:' line is still open (= in this list) and not 'later' (#465).
    #72: label 'express' = owner-approved. It gets its own extra lane (express_lanes), starts before any other ready issue,
    and an express core issue in that lane ignores max_core. When the express lane is busy it uses a normal slot.
    #6440: the pass gives glass None (every express issue gets one of the express_lanes), and config express_break_glass only on the weekly stop;
    an express issue past the X lanes counts inside max_parallel as normal work.
    #1395: off = numbers of runs holding no lane (past review PASS, #1219): they count neither for lanes nor for the core limit.
    #277: core_held = core runs holding or waiting for a core slot; a core run counts even when its label says otherwise.
    #1337: hold(labels) -> True = this ready issue waits now (far ahead of the daily pace: normal work); it takes no slot, so urgent work gets it.
    #1624: tester(n) -> True = a reviewed PR (resume step merge) that only waits for its read-only tester: it takes no lane slot and starts even when all are busy.
    #910: canary_slot = 1 reserves one lane for the canary (label canary), outside the normal lanes and outside the express lanes: a running canary holds
    no slot, a ready canary starts at once when the slot is free (never behind express) and waits only for another running canary.
    #2596: fast_lanes = extra slots for the fast path (labels fast-path / owner-now, runner and tooling work only): such an issue starts at once even when
    every lane is busy or the governor plans 0 lanes (day limit used), owner-now first; it takes no normal slot and never a core slot. #5068: order = order_key(the FULL list): a filtered task still raises its blocker; #5720: nice = nice_only(the FULL list) for the same reason."""
    if open_nums is None: open_nums = pending_nums(issues)   # #465: an open 'later' blocker is done; #2839: the caller may give the set from the FULL list (refused issues still block)
    active = [i for i in issues if "in-progress" in i["labels"] and not NL.no_lane(i["labels"]) and i["number"] not in off]   # #177: hand work (label manual) takes no lane; #1395: nor a run past review PASS
    can_free = 0
    if canary_slot > 0:                                                 # #910: the canary has its own slot, it is not an express or a normal lane
        can_free = max(0, canary_slot - sum("canary" in i["labels"] for i in active))
        active = [i for i in active if "canary" not in i["labels"]]
    core_running = max(core_held, sum(_R().lane_of(i["labels"]) == "core" for i in active))
    fast_free = 0
    if fast_lanes > 0:                                                  # #2596: the fast path has its own slot(s), outside the governor count
        fast_free = max(0, fast_lanes - sum(_R().fast_ok(i["labels"]) for i in active))
        active = [i for i in active if not _R().fast_ok(i["labels"])]
    exp_active = sum(glass_ok(i["labels"], glass) for i in active)
    exp_free = max(0, express_lanes - exp_active)
    slots = max_parallel - (len(active) - min(exp_active, express_lanes))
    ready = _R().ready_issues(issues, open_nums, due, nice); order = order or _R().order_key(issues)      # #3492
    chosen = []
    if hold: ready = [i for i in ready if not hold(i["labels"])]
    free = [i for i in ready if tester and tester(i["number"])]       # #1624
    chosen += free
    if fast_free > 0:                                                   # #2596: fast path first (owner-now before fast-path), in its own slot(s)
        for i in [i for i in sorted(ready, key=order) if _R().fast_ok(i["labels"]) and i not in free][:fast_free]: chosen.append(i); free.append(i)
    if canary_slot > 0:                                                 # #910: the canary starts first, in its own slot
        for i in [i for i in ready if "canary" in i["labels"] and i not in free][:can_free]: chosen.append(i); free.append(i)
    n = dict(_R().side_counts(_R().stats.read_events(_R().RUNS / "stats.jsonl")) if history is None else history)     # #3766: the new starts of the last 7 days; only issues that really start are added
    def start(i):
        nonlocal slots, core_running, exp_free
        if glass_ok(i["labels"], glass) and exp_free > 0:
            exp_free -= 1; chosen.append(i); return True
        if slots <= 0: return False
        if _R().lane_of(i["labels"]) == "core":
            if core_running >= max_core: return False
            core_running += 1
        chosen.append(i); slots -= 1
        if not exempt_labels(i["labels"]): n[side_of(i["labels"])] += 1
        return True
    held = []
    for i in sorted([i for i in ready if i not in free and not (canary_slot > 0 and "canary" in i["labels"])], key=order):   # #5720: the ladder (queue_key)
        if side_of(i["labels"]) == "infra" and not exempt_labels(i["labels"]) and order(i)[0] > 1 and factory_over(n): held.append(i); continue      # #3766: a later game start may free it
        start(i)
    for i in held:
        if not factory_over(n): start(i)
    for i in held:                       # #4458 (owner 16 Dec): a lane still free and no game issue could take it: the cap does not leave it idle
        if i not in chosen and slots > 0: start(i)
    FACTORY_HELD[:] = [i["number"] for i in held if i not in chosen] if slots > 0 else []      # #3873: ready issues only the factory cap still holds (pass_choice names them)
    return chosen

def express_running(issues, busy, limit, off):
    """#6440: the busy runs that sit in one of the `limit` express lanes (label express, not the fast path's own slot): they hold no normal lane."""
    lab = {i["number"]: i.get("labels", []) for i in issues}
    return [b for b in busy if not off(b) and glass_ok(lab.get(b, []), None) and not (_R().FAST_LANES > 0 and _R().fast_ok(lab.get(b, [])))][:max(0, limit)]

def express_picks(chosen, free):
    """#6440: the numbers of the picks that take one of the `free` express lanes (queue order)."""
    return [c["number"] for c in chosen if glass_ok(c.get("labels", []), None) and not _R().fast_ok(c.get("labels", []))][:max(0, free)]

def express_place(i, cloud, local_lanes, glass):
    """#6440: -> [(issue, where)] of a pick in an express lane: the cloud, also at governor number 0 (cloud = not paused). Paused with no local lane only a `glass` one starts."""
    if cloud: return [(i, "remote")]
    return [(i, "local")] if local_lanes > 0 or glass_ok(i.get("labels", []), glass) else []

def zero_but_express(gv):
    """#6440: the governor number is 0 only because of the daily pace (brake / far ahead): the express lanes still start."""
    return _R().EXPRESS > 0 and bool(gv.get("pace_far") or gv.get("pace_brake"))

def brake_only(chosen, gv):
    """#6440: at 0 lanes by the pace brake only express picks start."""
    if gv.get("lanes") or gv.get("lane_changed_at") is None or gv.get("stop") or not zero_but_express(gv): return chosen
    return [c for c in chosen if "express" in c.get("labels", [])]
