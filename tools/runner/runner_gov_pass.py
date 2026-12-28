"""Runner governor pass (#4912 split, plan move 7 #6403): which issues a pass starts now (limit requeue, pass choice, cap hold, lane assignment inputs)
and the governor pass with its forecast / cost / credit / CI steps. Moved unchanged from runner.py; runner.py re-exports every name here (`from runner_gov_pass import *`).
Names the tests patch on runner (and runner's own state, config and helpers) are read through _R() at call time, so a fake set on runner reaches this code (test_runner_split.py checks it)."""
import functools, json, threading, sys
from datetime import datetime
import budget_zero, fast_path
from runner_picks import order_key, nice_only

def _R(): return sys.modules["runner"]

__all__ = ['limit_requeue', 'requeue_limit_hit', 'requeue_on_limit', '_refuse_why', '_COUNT_ONLY', 'count_only', 'cap_skip', 'pass_choice', 'cap_hold', 'lane_issues', 'canary_slot_text', 'fix_due_cached', '_DUE_CACHED_ONLY', 'pass_now', 'lane_fix_state', 'wait_fix_lane', 'tester_waits', 'stop_filter', 'floor_clamp', 'zero_note', 'decision_line', 'override_on', 'auto_on', 'measured_rates', 'week_shape', 'owner_margin', 'forecast_step', 'cost_step', 'away_step', 'budget_zero_step', '_open_prs', 'credit_step', '_read_json', 'lane_running', 'governor_pass', '_governor_pass']

def limit_requeue(res, limit_hit):
    """Pure (#703): a worker that died without a RESULT line while the limit was hit goes back to the queue, not BLOCKED."""
    return bool(limit_hit) and (not res or res.startswith("RESULT: STUCK cloud worker died"))

def requeue_limit_hit(now=None, max_age=3 * 3600):
    """#3256: limit_hit for the requeue decision. governor_now() reads False once governor.json is older than 15 min (right for the lane count),
    but a worker that ran for hours ends long after the last write, so here a hit up to `max_age` old counts; a hit from before the weekly
    reset is over. Only W >= 99 sets limit_hit: a worker that dies at the #698/#700 week stop (97 to 98.9 %) is a real death and goes to BLOCKED."""
    now = _R().time.time() if now is None else now
    try:
        gv = json.loads((_R().RUNS / "governor.json").read_text(encoding="utf-8"))
        return bool(gv.get("limit_hit")) and now - gv["at"] < max_age and not (gv.get("week_reset") and gv["week_reset"] <= now)
    except Exception: return False

def requeue_on_limit(n, lane, res, limit_hit):
    """#3256: the call site of limit_requeue. Died worker + limit hit -> label swap back to ready, one comment; returns the WAITING line, else None."""
    if not limit_requeue(res, limit_hit): return None
    _R().stat(n, lane, "waiting", why="limit hit")
    _R().set_labels(n, add=["ready-for-agent"], remove=["in-progress"])
    _R().gh("issue", "comment", str(n), "--body", "Runner: limit hit, back in the queue (the worker died without a RESULT line while the usage limit was hit).")
    return "WAITING: limit hit, back in the queue"

def _refuse_why(c, locked, refuse, gv):
    """#3873: why pass_choice refused a pick: lock, the start checks (pr-wait ...: REFUSED), run cap or the follow-up rule."""
    n = c["number"]
    if locked(n): return "lock (another run holds the issue)"
    if refuse and refuse(n):
        if _R().REFUSED.get(n) == "budget-spent": return "start check (budget spent: the GitHub read was refused, not read, retried next pass, #4643)"
        if _R().REFUSED.get(n) == "time-limit": return "start check (time limit of this pass: not read, retried next pass, #2294, #5417)"
        return "start check" + (f" ({_R().REFUSED[n]})" if _R().REFUSED.get(n) else " (PR waits, fresh work or stale session)")
    if _R().run_cap.refused(n, c.get("labels", [])): return "run cap"
    if __import__("loops").retry_stopped(n): return "rule 11 (3 failed worker attempts: stopped, waits for the groomer's decision)"
    return "follow-up rule (budget surplus only)"

_COUNT_ONLY = threading.local()      # #4220: .v = True while a count-only pass runs in this thread (the stall alarm's counts): no 'pick refused' line

def count_only():
    return getattr(_R()._COUNT_ONLY, "v", False)

def cap_skip(issues):
    """#4786: {n: why} of the ready issues the run cap refuses (parked, at the cap, token ceiling). pass_choice leaves them out before select(), so a parked task at
    the top of the ready order never takes the pick of a free lane. Each is logged once per refusal (state in .runs/cap_skip.json, shared by the watchdog and
    the pass), not every minute; a released task leaves the file and is logged again if it is parked again. Never raises (an error = no skip, the old per-pick check holds)."""
    try:
        out = {i["number"]: w for i in issues if "ready-for-agent" in i["labels"] and (w := _R().run_cap.refused(i["number"], i.get("labels", [])))}
        p = _R().RUNS / "cap_skip.json"
        try: seen = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError): seen = {}
        new = {str(n): w for n, w in out.items()}
        for n, w in out.items():
            if seen.get(str(n)) != w and not count_only(): _R().log_line(f"{_R().now()} pick #{n} refused: run cap ({w}); skipped until released (#4786)")
        if count_only(): return out       # #4220: a count-only pass logs nothing and leaves the state to the real pass (which logs each change once)
        if new != seen: _R().RUNS.mkdir(exist_ok=True); p.write_text(json.dumps(new), encoding="utf-8")
        return out
    except Exception: return {}

def pass_choice(issues, local_lanes, remote_lanes, gv, core_held_n, locked, where=None, refuse=None, off=None, tester=None, fast_local_ok=True, fx=(), fin=None, due=None):
    """#279: what a runner pass starts now -> [(issue, 'local'|'remote')] (before the open-PR lookup). The ONE lane check, shared by
    run_pass and the watchdog (which spawns a pass only when this is not empty): Acceptance gate, select(), issue locks, governor stop, free slots."""
    where = where or _R().where_of
    off = off or _R().off_lane
    issues, _ = _R().gate(issues)
    if fx or fin:        # #2977: ONE count with the watchdog's alarm (lane_count.working): a live fix round (`fx`, no in-progress label) holds a lane even when its run sits past PASS; a run whose worker is finished (`fin(n)`) holds none
        fx, fin0, off0 = set(fx or ()), fin or (lambda n: False), off
        issues = [{**i, "labels": i["labels"] + ["in-progress"]} if i["number"] in fx and "in-progress" not in i["labels"] else i for i in issues]
        off = lambda n: (off0(n) or fin0(n)) and n not in fx
    off = functools.lru_cache(maxsize=None)(off)      # #5504: once per issue and call: off starts `tasklist` on the PC, and every selection round asked again for every running issue
    import lane_count; busy = lane_count.holders(issues, _R().RUNS, _R().time.time(), off, _R().CANARY_SLOT > 0)      # #3574: the one count of the pass, its log and health C1; #910: a running canary in its own slot is no busy lane
    hand = lane_count.hand_started([i for i in issues if i["number"] in busy])      # #3655: a hand-started run (owner-task: manual + in-progress, not parked) holds a lane too: the gate counts it, so a pass never starts new work above the allowed number
    rbusy = _R().remote_count(busy, where, off)
    available = local_lanes + remote_lanes
    slots = min(available, max(int(gv["lanes"]), 1)) if gv.get("lanes") is not None else available
    if gv.get("lane_changed_at") is not None and not gv["lanes"] and not (gv.get("stop") or gv.get("budget_zero")):
        slots = 0
    out, dropped = [], set()
    hold = None
    _R().PICK_WHY.clear(); _R().PICK_REFUSED.clear(); _R().PICK_DROPPED.clear(); dropped |= _R().recall_refused()      # #4098: the step that emptied the picks (the 'starts nothing' reason and the idle alarm name it)
    if not gv.get("lanes") and gv.get("lane_changed_at") is not None and not gv.get("stop") and not gv.get("budget_zero"):
        _R().PICK_WHY.append(gv.get("lane_rule") or "0 lanes allowed")
        return []
    if refuse: refuse = _R().checked_once(refuse, lambda: {i["number"] for i in _R().ready_issues(issues, _R().pending_nums(full), nice=nice)})      # #3739: at most once per pass; #2294: last pass's unread picks first
    if gv.get("pace_far"):                    # #1337: far ahead of the daily pace: normal ready work takes no slot, so P0 / express / main-red start
        import pace
        hold = lambda labels: not (pace.urgent(labels) or fast_path.urgent(labels))
    k = max(0, slots - len(hand))
    going = _R().files_going(issues)      # #5268
    waits_due = _R().due_skip(issues)      # #5455
    capped, full = cap_skip(issues), issues; pick_order, nice = order_key(full), nice_only(full)   # #4786: a task parked / at the run cap is no pick at all (never first in the order again, never re-logged each pass)
    issues = [i for i in issues if i["number"] not in capped and i["number"] not in waits_due]
    def rounds(skip):
        nonlocal dropped
        for _ in range(len(issues) + 1):          # #1167: a refused head-of-queue issue (locked, #843 fresh work) is dropped BEFORE lanes are filled: the next ready issue takes its slot
            pool = [i for i in issues if i["number"] not in dropped and i["number"] not in skip]
            picks = _R().select(pool, k, _R().core_limit_now(), _R().EXPRESS, core_held_n, _R().BREAK_GLASS, {n for n in lane_count.working(issues) if off(n)}, hold, tester, _R().CANARY_SLOT, _R().FAST_LANES,
                           open_nums=_R().pending_nums(full), due=due, order=pick_order, nice=nice)   # #4786: a capped blocker is still open; #3492: due = a task whose open PR is red / conflicting starts past its open blocker; #2839: open blockers from the full list: a refused blocker (PR waits for the merge-OK) is still open
            bad = {c["number"] for c in picks if locked(c["number"]) or (refuse and refuse(c["number"])) or _R().run_cap.refused(c["number"], c.get("labels", [])) or __import__("loops").retry_stopped(c["number"]) or _R().severity.followup_refused(c.get("labels", []), gv)}   # #3675: a follow-up issue only on a budget surplus; #3674: a blocked / at-cap / over-ceiling task is never started
            clash = _R().pick_clashes(picks, going, lambda n: n in bad or bool(tester and tester(n)), due, _R().waiting_orders(_R().ready_issues(issues, _R().pending_nums(full), due, nice) + [i for i in issues if _R().auto_wait.file_marked(i)], bad | skip | _R().recalled_bad(), hold))      # #5268: two picks of ONE pass never name the same file either; #5597: a waiting owner order keeps its files
            if not bad and not clash: return picks
            for c in picks:      # #3873: every refused pick is logged once with its number and the reason
                if c["number"] in bad | set(clash) and c["number"] not in dropped: _R().note_refused(c, clash.get(c["number"]) or _refuse_why(c, locked, refuse, gv), bad, going)      # #5056: the refusing rule per pick (the step text, pass.json, the all-refused alarm)
            bad |= set(clash)
            dropped |= bad
        return []
    held_n = {i["number"] for i in issues if _R()._held_file(i["number"])} if refuse else set()      # #4643: a held PR's check reads GitHub (merge-OK hold): the fresh issues of the whole pool are checked first, across all rounds
    out = rounds(held_n)
    if held_n and len(out) < k:               # #4643: held PRs come back only for the slots no fresh pick took; the accepted fresh picks are kept (their checks are cached, no new read)
        keep = {c["number"] for c in out}
        both = rounds({i["number"] for i in issues if i["number"] not in held_n and i["number"] not in keep})
        if keep <= {c["number"] for c in both}: out = both
    pool = [i for i in issues if i["number"] not in dropped]
    _step = __import__("functools").partial(__import__("reason").step, _R().PICK_DROPPED, _R().PICK_WHY)      # #5293: records each pick a step removes; names the step that empties them
    if not out and hand and k == 0 and any("ready-for-agent" in i["labels"] for i in pool):      # #4870: only when hand took every slot (a free slot left = the cause is elsewhere); #4860: the hand-started runs took the slots: name them (the reason blamed core limit / blocker / pace)
        _R().PICK_WHY.append(lane_count.hand_text(hand) + f": {len(hand)} of {slots} slot(s), the owner-worker issues are manual + in-progress")
    if not out:
        ready_n = sum("ready-for-agent" in i["labels"] and not {"in-progress", "blocked"} & set(i["labels"]) for i in pool)
        if not dropped and _R().FACTORY_HELD: _R().PICK_WHY.append(f"factory cap holds {len(_R().FACTORY_HELD)} ready issue(s) ({', '.join('#' + str(n) for n in _R().FACTORY_HELD[:5])}), limit {_R().FACTORY_MAX:g}% factory starts (7 d): a game start frees them")      # #3873
        elif capped and not dropped and not ready_n: _R().PICK_REFUSED.update(__import__("reason").cap_refused(full, capped, sum(1 for b in busy if not off(b)) < max(slots, 1))); _R().PICK_WHY.append(f"run cap: {len(capped)} ready issue(s) parked or at the cap (" + ", ".join(f"#{n}" for n in sorted(capped)[:5]) + "): the planner's re-spec frees them")      # #4786
        elif dropped: _R().PICK_WHY.append(f"start checks: all {len(dropped)} pick(s) refused: " + "; ".join(f"#{n} {_R().PICK_REFUSED.get(n, 'refused')}" for n in sorted(dropped)[:5]))      # #5056: the rule per pick, never the generic list
        elif ready_n: _R().PICK_WHY.append(f"select: {ready_n} ready, none chosen with {slots} slot(s), core limit {_R().core_limit_now()} (core held {core_held_n}), pace hold {'on' if hold else 'off'}, factory share cap {_R().FACTORY_MAX:g}%: core limit, open blocker, pace hold or factory share cap")
    before = out
    chosen = stop_filter(out, gv)
    _step(before, chosen, "stop_filter", f"governor stop / week or limit used / pace far (stop={gv.get('stop')}, week_pct={gv.get('week_pct')})")
    b2 = chosen
    chosen = budget_zero.filter_starts(chosen, gv, tester)
    _step(b2, chosen, "budget_zero", "budget 0 holds new starts")
    b3 = chosen      # #3501: a budget 0 holds new starts too, P0 and express included (they spend the same allowance); a tester wait, the canary and the owner's order go on
    chosen = cap_hold(chosen, sum(1 for b in busy if not off(b)), slots, tester)
    _step(b3, chosen, "cap_hold", f"{sum(1 for b in busy if not off(b))} busy of {slots} slot(s)")      # #3422: tester-wait and fast-path starts take no slot, but a full cap still holds them (P0 / main-red excepted)
    free = [c for c in chosen if (tester and tester(c["number"])) or (_R().CANARY_SLOT > 0 and "canary" in c.get("labels", []))]      # #1624: a tester wait holds no plan lane: it goes to the cloud at once (the governor stop above still applies); #910: nor does the canary in its own slot
    waiters = {n: l for n, l in lane_count.fix_waiters(_R().RUNS, _R().time.time()).items() if n not in {c["number"] for c in chosen}}
    if waiters:          # #4694: a fix / resolve round waiting for a lane goes before a new issue of the same or lower priority (P1 / owner order still first)
        lanes_left = max(0, max(slots, 1) - sum(1 for b in busy if not off(b)))
        slot_picks = [c for c in chosen if c not in free and not _R().fast_ok(c.get("labels", []))]
        kept, lines = lane_count.fix_first(slot_picks, waiters, lanes_left)
        b4 = chosen
        chosen = [c for c in chosen if c not in slot_picks or c in kept]
        _step(b4, chosen, "fix_first", "the free lane goes to a waiting fix round (" + ", ".join(f"#{n}" for n in sorted(waiters)) + ")")
    if not count_only(): _R().log_fix_first(lines if waiters else [])      # #5177: no waiter = the wait ended: a later identical decision is logged again
    fl = max(0, _R().FAST_LOCAL - sum(where(b) == "local" and not off(b) and _R().fast_ok(i["labels"]) for b in busy for i in issues if i["number"] == b)) if fast_local_ok else 0     # #2596: free local fast slots
    lbusy = sum(where(b) != "remote" and not off(b) for b in busy)      # #4139: an off-lane local run (finished worker, waiting) holds no local lane, as remote_count for the cloud
    rest = _R().assign_where([c for c in chosen if c not in free], lbusy, rbusy, local_lanes, remote_lanes, _R().BREAK_GLASS, fl)
    _step(chosen, free + [c for c, _ in rest], "assign_where", f"no free local or cloud slot (local {lbusy}/{local_lanes}, cloud {rbusy}/{remote_lanes} busy)")
    return [(c, "remote") for c in free] + rest

def cap_hold(chosen, busy_n, cap, tester=None):
    """Pure (#3422): the bypass starts (tester wait, fast path) hold no lane, so the governor cap never slowed them (21 cloud starts in 3 h at cap 1).
    With the lanes full (busy_n >= cap) they wait like normal work; only P0 / main-red and an owner-now task (the owner asked for it) go past.
    The canary keeps its own slot (#910: one cheap Sonnet probe, never more than one).
    #3478: the table of the real starts showed an express fix round (fix_room) went past the cap; it now counts inside it (only P0 goes at once)."""
    if busy_n < max(cap, 1): return chosen      # the owner floor (rule 1516): at least 1 lane
    byp = lambda c: (tester and tester(c["number"])) or _R().fast_ok(c.get("labels", []))
    free_ok = lambda c: {"P0", "main-red", fast_path.NOW} & set(c.get("labels", [])) or (_R().CANARY_SLOT > 0 and "canary" in c.get("labels", []))
    return [c for c in chosen if not byp(c) or free_ok(c)]

def lane_issues(issues):
    """#910: the issues that count as lanes (governor busy count, lane assignment): with a canary slot the running canary is outside them."""
    return [i for i in issues if not (_R().CANARY_SLOT > 0 and "canary" in i["labels"])]

def canary_slot_text(issues):
    """#910: 'canary slot 1/1 busy|free' for the panel and the dashboard; '' when canary_slot is 0."""
    if _R().CANARY_SLOT <= 0: return ""
    used = sum("canary" in i["labels"] and "in-progress" in i["labels"] for i in issues)
    return f"canary slot {min(used, _R().CANARY_SLOT)}/{_R().CANARY_SLOT} " + ("busy" if used >= _R().CANARY_SLOT else "free")

def fix_due_cached(lookup):
    """#4638: -> due(n) that only reads what an earlier real pass already found (_DUE_CACHE, any age); never a live PR read. For the watchdog's stall alarm:
    each live due() was find_pr + pr view + issue view per blocked ready issue (up to 8 per loop, ~95 gh calls) and got sos_tick abandoned at 240 s."""
    return lambda n: bool((_R()._DUE_CACHE.get((n, lookup)) or (0, False))[1])

_DUE_CACHED_ONLY = [False]      # #4638: set by stall_counts for its one pass_now call (the tests replace pass_now with 3-argument lambdas)

def pass_now(issues, gv=None, refuse=None, where=None, kept=()):
    """#279: pass_choice with this PC's live inputs (governor, cloud refusal pause, PC load, core slots, issue locks)."""
    gv = gv or _R().governor_now()
    low = _R().diskwatch.stop_lanes_now(_R().RUNS)         # #1863/#3038: disk free below disk_stop_gb: no new LOCAL work; cloud dispatch has its own admission (run_pass says why)
    fx, fin = lane_fix_state(issues)
    fx = set(fx) | set(kept)      # #5402: a pick this pass already keeps holds its lane, also when an earlier worker of it reads as finished
    return _R().pass_choice(issues, 0 if low else _R().local_lanes_now(_R().pcload.busy(_R().RUNS)), gv["lanes"] if gv.get("provider") else _R().lanes_now(gv["lanes"], _R().refusal_state(), _R().time.time(), _R().dead_state()), gv,
                       _R().core_held(), lambda n: _R().FileLock(f"issue-{n}").held_by_other() or _R().issue_held(n), where=where, refuse=refuse, tester=tester_waits, fast_local_ok=not (_R().pcload.busy(_R().RUNS) or low), fx=fx, fin=fin, due=_R().due_saved().__contains__ if _R().DUE_FILE[0] else fix_due_cached(_R().resume_lookup) if _DUE_CACHED_ONLY[0] else _R().fix_due_lookup(_R().resume_lookup, has_pr=_R().open_pr_checker()))

def lane_fix_state(issues=None):
    """#2977: (live fix rounds, finished(n)) read the way the watchdog's lane count reads them (lane_count.fix_rounds with the open-PR heads of the gh cache), so the
    start gate and the over-cap alarm count the same lanes. A read that fails = nothing extra (the gate stays as it was)."""
    try:
        import lane_count, ghcache as gc      # a local import, as before the move (#6403): not runner's name
        c = gc.view() if gc.freshness(max_age=600)[0] == "ok" else None
        heads = lane_count.pr_heads((c or {}).get("prs")) if c else None
        return lane_count.fix_rounds(_R().RUNS, _R().time.time(), heads=heads, issues=issues), (lambda n: lane_count.finished(_R().RUNS, n))
    except Exception: return (), None

def wait_fix_lane(n, labels, log=None, ended=None):
    """#2977: the fix round after a review FIX waits for a free lane before the run takes its lane back (clear_pass); P0 goes at once, express counts inside the cap (#3478), a stale count never blocks."""
    try:
        import lane_count
        gv = lambda: json.loads((_R().RUNS / "governor.json").read_text(encoding="utf-8"))      # #5758: read at every poll, not once; no readable file = go (below)
        return lane_count.wait_for_fix_lane(_R().RUNS, n, labels, gv, _R().time.time, _R().time.sleep, log=(lambda m: _R().log_to(log, "[runner] " + m)) if log else None, ended=ended)
    except Exception: return True

def tester_waits(n):
    """#1624: True when issue n's reviewed PR is stored to resume at merge (review PASS, the tester gate runs there): read-only and short, so it needs no plan lane."""
    try: return _R()._resume_file(n, "resume").read_text(encoding="utf-8").strip() == "merge"
    except OSError: return False

def stop_filter(chosen, gv, glass=None):
    """Pure (#269): on a governor stop only owner-approved 'express' issues still start, and only below 100%.
    #450: the canary (express too, for its own lane) never starts on a stop."""
    W = gv.get("week_pct")
    if (W is not None and W >= (100 if gv.get("end_free") else 99)) or gv.get("limit_hit"): return []          # #703: a used-up week / hit limit: nothing starts, express too
    if gv.get("pace_far"):                                                       # #1337: far ahead of the daily pace: only P0 / express / main-red start (not a stop)
        import pace
        chosen = [c for c in chosen if pace.urgent(c.get("labels", [])) or _R().fast_ok(c.get("labels", []))]    # #2596: a fast-path task is urgent too
    if not gv["stop"]: return chosen
    ok = lambda c: (_R().glass_ok(c.get("labels", []), _R().BREAK_GLASS if glass is None else glass) or _R().fast_ok(c.get("labels", []))) and "canary" not in c.get("labels", [])
    return [c for c in chosen if ok(c)] if (gv.get("pct") or 0) < 100 and (W is None or W < 98) else []

def floor_clamp(gv, ready, now=None, waiting=None):
    """Pure (#1134): the LAST step, after the override: ready work and no stop -> at least GOV['floor'] lanes.
    ready None (unknown) or 0 = no floor. lanes_now() can still cut starts after this on a safety pause (refused / silent cloud, #841).
    #1138: when the budget cannot pay the floor (need < 0, or N_week under the floor) usage is lowered by model/effort, not by stopping:
    no budget shift +1 (workers run at their floor model/effort); the lanes stay at the floor."""
    n = _R().floor_now(_R().GOV, gv.get("need"), now if now is not None else gv.get("now"))
    if gv.get("stop") or not (ready or waiting) or gv.get("pace_brake"): return gv      # #3289: `waiting` = ready-for-agent issues + open PRs: the floor holds when the core ready count is 0 or unknown but the queue has work. #1516: the pace brake (0 lanes, at most 1 h) is the one 0 the floor does not lift
    out = gv
    tight = (gv.get("need") is not None and gv["need"] <= 0) or (gv.get("n_week") is not None and gv["n_week"] < n)
    if tight and gv.get("shift"):
        out = {**out, "shift": 0, "why": f"{gv['why']}; budget tight: no model/effort raises"}
    if out["lanes"] >= n: return out
    return {**out, "lanes": n, "rule": f"floor {n} (ready work)", "why": f"floor {n} (ready work): {out['lanes']} -> {n} lanes; {out['why']}"}

def zero_note(gv, now=None):
    """Pure (#3289): why the allowed lanes are 0 and until when -> {"text", "until"} or None when lanes > 0. Only three 0s are allowed: the safety stop
    (until the stop moves), the week budget 0 (#3501: until its expected restart time, hours) and the pace brake (at most 1 h, until brake_until); anything else is named as the bug it is."""
    if not gv.get("stop") and (gv.get("lanes") or 0) > 0: return None
    if gv.get("stop"): return {"text": f"0 lanes because safety stop ({gv.get('why')}), until the stop moves", "until": None}
    if gv.get("pause_until"):
        return {"text": "0 lanes because the owner paused starts", "until": gv["pause_until"]}
    if gv.get("lane_hold_until") is not None:
        return {"text": gv["lane_rule"], "until": gv["lane_hold_until"]}
    if gv.get("owner_lanes") == 0:
        return {"text": "0 lanes because the owner ordered 0", "until": (gv.get("override") or {}).get("until")}
    if (gv.get("budget_zero") or {}).get("text"):      # #3501: the week budget would run out: why, and the expected restart time
        z = gv["budget_zero"]; return {"text": z["text"], "until": z.get("until")}
    if gv.get("pace_brake"):
        u = float((gv.get("pace") or {}).get("brake_until") or 0)
        try: import israel_time; at = israel_time.fmt(u)[-5:] if u else "?"
        except Exception: at = "?"
        return {"text": f"0 lanes because pace brake (at most 1 h), until {at}", "until": u or None}
    return {"text": "0 lanes with NO REASON (no pace brake, no safety stop): a bug, the floor is 1", "until": None}

def decision_line(gv, busy=0, now=None):
    """Pure (#1138): ONE plain line per governor decision: result | rule used | inputs. E.g.
    '2 lanes | rule: floor 2 (ready work) | week 9%, 161 h to reset, budget 0.53%/h, base burn 0.89%/h (fit), lane 0.20%/h (prior), 1 busy, 95 ready, 5h 11%'."""
    n = 0 if gv.get("stop") else gv.get("lanes")
    rule = f"stop ({gv['why']})" if gv.get("stop") else gv.get("lane_rule") or gv.get("rule") or gv.get("why") or "?"
    if not gv.get("stop") and gv.get("override") and "override" in str(gv.get("why")): rule = rule + " after override " + _R().override_text(gv["override"])
    ins = []
    if gv.get("week_pct") is not None: ins.append(f"week {gv['week_pct']:.0f}%")
    if gv.get("hours") is not None: ins.append(f"{gv['hours']:.0f} h to reset")
    if gv.get("budget_h") is not None: ins.append(f"budget {max(0.0, gv['budget_h']):.2f}%/h")
    how = (gv.get("rates") or {}).get("source")          # #2875: 'measured' / 'carried' beats the fit and the priors
    if gv.get("b0") is not None: ins.append(f"base burn {gv['b0']:.2f}%/h" + (f" ({how})" if how else " (fit)" if gv.get("fit") else " (prior)"))
    if gv.get("b") is not None: ins.append(f"lane {gv['b']:.2f}%/h" + (f" ({how})" if how else " (fit)" if gv.get("fit") and gv.get("burn_b") else " (prior)"))
    ins.append(f"{busy} busy")
    if gv.get("ready") is not None: ins.append(f"{gv['ready']} ready")
    if gv.get("pct") is not None: ins.append(f"5h {gv['pct']:.0f}%")
    if gv.get("credit_line"): ins.append(gv["credit_line"])     # #1465: the API credit review lane (reviewing / used up / key bad / bottleneck)
    zn = zero_note(gv, now) if n == 0 else None
    return f"{n} lanes | rule: {rule} | " + ", ".join(ins) + (f" | {zn['text']}" if zn else "")

def override_on(now, wr=None):
    """Whether an active owner order names a lane limit."""
    return _R().lane_order(now, wr).get("mode") in ("fast", "save", "lanes")


def auto_on():
    """Select the automatic weekly budget pace calculation."""
    return bool(_R().CFG.get("auto_lanes", True))

def measured_rates(hist, now):
    """#2875: the ONE measured burn (forecast.py: week meter + usage table by cause), with the governor agent's calibration factors. None = not measured yet. Never raises."""
    try:
        import forecast, gov_rules
        st = gov_rules.load(_R().RUNS)
        r = forecast.rates(hist, now, _R().RUNS, save=not _R().DRY)
        return forecast.scaled(r, gov_rules.param("base_scale", 1.0, now, st=st), gov_rules.param("cost_scale", 1.0, now, st=st))
    except Exception: return None

def week_shape():
    """#3501 (owner 10 Dec): the weekly plan's weight function (auto_lanes.shape_fn): Friday and Saturday weigh 1 + config [week_shape] fri_sat_bonus, the other days 1; None = no bonus. Never raises."""
    try:
        import auto_lanes
        return auto_lanes.shape_fn((_R().CFG.get("week_shape") or {}).get("fri_sat_bonus", 0))
    except Exception: return None

def owner_margin(now, hist=None, rates=None, reset=None):
    """#2875: f(a, b) = points of the week kept for the owner between two times (busy Fridays and Saturdays, from history; owner_days.py)."""
    try:
        import away
        if away.active(now, _R().RUNS) and reset: return away.margin(now, reset)      # #3528: away: 2 points kept, not the busy days'
        import gov_rules, owner_days
        return owner_days.plan(_R().CFG, _R().RUNS, now, hist, rates, reset, gov_rules.param("margin_scale", 1.0, now, runs=_R().RUNS), _R().GOV["ceiling"])
    except Exception: return lambda a, b: 0.0

def forecast_step(gv, rates, now, hist=None):
    """#2875: the weekly projection of the same measured numbers the daily lanes use (one view); the old slope stays as `slope_projected`. Never raises."""
    try:
        if not rates or gv.get("week_pct") is None or gv.get("week_reset") is None or gv["week_reset"] <= now: return gv
        import forecast
        kept = _R().owner_margin(now, hist, rates, gv["week_reset"])(now, gv["week_reset"])
        proj = forecast.project(gv["week_pct"], (gv["week_reset"] - now) / 3600, rates["base_h"], rates["cost"], rates.get("busy") or 0.0) + kept
        return {**gv, "owner_kept": kept, "rates": rates, "slope_projected": gv.get("week_projected"), "week_projected": proj, "week_slope": f"{rates.get('source', 'measured')} 24 h"}
    except Exception: return gv

def cost_step(gv, core_lanes, hist, now):
    """Propose a budget pace count from the measured cost per agent-hour."""
    try:
        if auto_on():                                # #2412: lanes are automatic and week-only (auto_lanes.py); lane_cost.py is the old step
            import auto_lanes
            import gov_rules
            st = gov_rules.load(_R().RUNS)
            par = lambda name, default: gov_rules.param(name, default, now, st=st)      # #2875: the governor agent's runtime calibration, bounded and time limited
            g = {"ceiling": _R().GOV["ceiling"], "target": float(_R().CFG.get("auto_week_goal", 99)),
                 "reserve": par("reserve", float(_R().CFG.get("auto_week_reserve", 3))), "day_max": par("day_max", auto_lanes.BAND_HI), "rates": gv.get("rates"), "shape": week_shape(), "margin": _R().owner_margin(now, hist, gv.get("rates"), gv.get("week_reset"))}
            return auto_lanes.apply(gv, core_lanes, hist, now, g)
        import lane_cost, pace
        return lane_cost.apply(gv, core_lanes, hist, now, {"daily": pace.daily(_R().CFG)}, None)
    except Exception: return {**gv, "lanes": core_lanes}

def away_step(gv, now):
    """#3528: while away, a week at 98 % or more starts no new worker (away.py). Never raises."""
    try:
        import away
        return away.stop_step(gv, now, _R().RUNS)
    except Exception: return gv

def budget_zero_step(gv, now, prev_zero=False, mem=None):
    """Include the weekly budget brake in the proposed count for automatic pacing."""
    try:
        if not auto_on() or not _R().CFG.get("budget_zero", True): return gv
        import gov_rules
        target = float(_R().CFG.get("auto_week_goal", 99)) - gov_rules.param("reserve", float(_R().CFG.get("auto_week_reserve", 3)), now, runs=_R().RUNS)
        on, off = gov_rules.shares(float(_R().CFG.get("budget_on_share", budget_zero.ON_SHARE)), float(_R().CFG.get("budget_off_share", budget_zero.OFF_SHARE)), now, runs=_R().RUNS)      # #3543: the agent's two dials, else the config
        return budget_zero.apply(gv, now, target, prev_zero, _R().GOV["floor"], on, off, mem)
    except Exception: return gv

def _open_prs():
    """#1868: open PRs per the cache (a rough count of reviews that could use the credit), None when unreadable."""
    try: return int((_R().ghcache.view() or {}).get("open_prs"))
    except Exception: return None

def credit_step(gv, plan_busy, now):
    """#1465: the API credit review lane (#1460) in the governor decision. `plan_busy` already leaves out the run whose review is on the credit
    (off_lane), so the plan usage, the burn fit and the lane count never see it; here only the decision line says what the lane does, and the ONE
    line `credit lane is the bottleneck` is logged at most once an hour when the single credit lane is busy nearly all the time while other runs
    are in flight (their reviews run on the plan). Never raises, never changes the lane count."""
    try:
        info = _R().credit_lane.sample(_R().CFG, _R().RUNS, now)
        bn = _R().credit_lane.bottleneck(_R().CFG, info, plan_busy)
        text = _R().credit_lane.line(info, bn)
        if bn and not _R().DRY and now - float(_R().credit_lane._json(_R().RUNS / "credit_lane.json").get("bottleneck_at", 0)) >= 3600:
            d = _R().credit_lane._json(_R().RUNS / "credit_lane.json"); d["bottleneck_at"] = now; (_R().RUNS / "credit_lane.json").write_text(json.dumps(d), encoding="utf-8")
            _R().log_line(f"{datetime.fromtimestamp(now).astimezone():%Y-%m-%d %H:%M:%S} governor: {text}")
        pace = {}
        try:                                    # #2478: ONE alarm a day at 80 percent of the daily credit cap (orchestrator / owner push / Dot, never GitHub, no dollars)
            if not _R().DRY and info.get("state") != "off":
                _R().credit_cap.check_alarm(_R().CFG, _R().RUNS, now, lambda t: __import__("alerts").raise_alarm("CREDIT-CAP", "daily-80", t, every=1440))
        except Exception: pass
        try:                                    # #1868: the credit pace: lanes up while behind, back by itself; alerts go to the orchestrator once a day
            if not _R().DRY and info.get("state") != "off":
                pace = _R().credit_pace.tick(_R().CFG, _R().RUNS, now, send=_R().tell_orchestrator, prs_waiting=_open_prs())
        except Exception: pace = {}
        try:                                    # #1870: nothing to review and the credit still behind pace: the lane takes the next read-only job (its own process)
            if not _R().DRY and pace.get("status") == "behind":
                # prs_waiting=0 on purpose (#1870): lane state "idle" already means no review wants the lane, and a job holds its own lock, never a review slot: do not "fix" it with _open_prs()
                _R().credit_jobs.tick(_R().CFG, _R().RUNS, now, pace_status="behind", prs_waiting=0, lane_state=info.get("state"), lanes=pace.get("lanes", 1))
        except Exception: pass
        return {**gv, "credit": info, "credit_line": text, "credit_pace": pace.get("line", ""), "credit_lanes": pace.get("lanes", 1)}
    except Exception: return gv

def _read_json(name):
    try:
        d = json.loads((_R().RUNS / name).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def lane_running(running, remote_busy, now):
    """#2614: the governor log's `running` = the one working count (lane_count.py, local + cloud, reviewers and CI excluded); the pipeline figure only when unknown."""
    try:
        import lane_count; w = lane_count.read_working(_R().RUNS, now)
    except Exception: w = None
    base = dict(running or {"n": remote_busy})
    return {**base, "working": w["n"], "labels": w["labels"]} if w else base

def governor_pass(remote_busy, now=None, ready=None, models=None, stages=0, running=None, waiting=None):
    """Compute one lane decision for the pass or the watchdog refresh."""
    if _R().DRY:
        return _governor_pass(remote_busy, now, ready, models, stages, running, waiting)
    with _R().FileLock("governor-decision", wait=1, every=0.1):
        return _governor_pass(remote_busy, now, ready, models, stages, running, waiting)


def _governor_pass(remote_busy, now, ready, models, stages, running, waiting):
    now = now or _R().time.time()
    try: usage = json.loads((_R().RUNS / "usage.json").read_text(encoding="utf-8"))
    except Exception: usage = None
    def jsonl(name, tail):
        out = []
        try:
            for l in (_R().RUNS / name).read_text(encoding="utf-8").splitlines()[-tail:]:
                try: out.append(json.loads(l))
                except Exception: pass
        except Exception: pass
        return out
    hist = jsonl("usage_hist.jsonl", 20000)      # #709: 8 days
    events = [e for e in jsonl("stats.jsonl", 5000) if e.get("ts", 0) > now - 16 * 3600]   # #245
    wins = _R().gov_windows([h for h in hist if now - h.get("at", 0) < 16 * 3600], events, now)
    previous = _read_json("governor.json")
    if not _R().DRY and previous.get("lane_changed_at") is not None and previous.get("at", 0) > now:
        return previous
    prev = previous.get("formula_lanes", previous.get("lanes"))
    stale_since = previous.get("stale_since")
    try:
        prev_wr = float(previous.get("week_reset_seen") or previous.get("week_reset"))
    except (TypeError, ValueError):
        prev_wr = None
    prev_mode = previous.get("mode")
    bz = previous.get("budget_proposal_zero") or previous.get("budget_zero") or {}
    prev_zero = bool(bz) and budget_zero.same_day(bz.get("at"), now)
    bz_mem = {"since": bz.get("since"), "capped": previous.get("budget_zero_capped")}
    q_eff = ready if ready else (1 if waiting else ready)     # #3289: the core plan's floor must not read 0 ready while the queue has work (the real `ready` stays in the line)
    rates = _R().measured_rates(hist, now)                # #2875: measured burn by cause replaces the fitted constants (priors only while nothing is measured)
    rates_config = {"b": rates["cost"], "b0": rates["base_h"]} if rates else {}
    gv = _R().governor(usage, hist, now, g={**rates_config, "budget_only": True}, prev=prev,
                  stale_since=stale_since, busy=remote_busy, ready=q_eff, prev_week_reset=prev_wr)
    prev_log = previous.get("lanes")
    gv = forecast_step(gv, rates, now, hist)
    gv = _R().credit_step(gv, remote_busy, now)
    gv = cost_step(gv, gv["lanes"], hist, now)
    if not auto_on():
        import pace
        gv = pace.apply(gv, pace.load(_R().RUNS), now)
    gv = _R().floor_clamp(gv, ready, waiting=waiting)
    gv = away_step(gv, now)
    gv = _R().budget_zero_step(gv, now, prev_zero, bz_mem)
    gv = _R().decide_lanes(gv, previous, _R().lane_order(now, gv.get("week_reset"), prev_wr), now)
    sig = _read_json("ci_signals.json")
    try:
        if sig and now - float(sig.get("at") or 0) <= 1800:
            import ci_gate
            gv, _ = ci_gate.apply(gv, {}, sig, now)  # diagnostics only
    except (TypeError, ValueError):
        pass
    if _R().DRY:
        return gv
    gv = _R().run_cap.governor_step(gv)                                             # #3674: over pace (pace_far / budget zero) tightens the per-task run cap and token ceiling (read by starts.limit()); the lane count is untouched
    try:
        _R().RUNS.mkdir(exist_ok=True)
        sp = gv["pct"] if gv["pct"] is not None else (usage or {}).get("five_h_pct")     # #704: samples go on while stale (the frozen check needs them)
        wsp = gv.get("week_pct")
        if sp is not None or wsp is not None:        # #709: 8 days of samples, all buckets + busy lanes per model (#245: the 5h windows read the last 16 h)
            hist = [h for h in hist if now - h.get("at", 0) < _R().HIST_KEEP_S] + [{"at": now, "pct": None if sp is None else float(sp), "reset": (usage or {}).get("five_h_reset"),
                    "week": wsp, "buckets": (usage or {}).get("buckets"), "busy": remote_busy, "stages": stages, "lanes": gv["lanes"],
                    "models": models or {}, "wlanes": _R().weighted_lanes(models) if models and not _R().GOV["fix_inputs"] else remote_busy}]     # #1220: n_week divides by b with PLAIN busy lanes: the fit's lane column is plain too (old: weighted)
            (_R().RUNS / "usage_hist.jsonl").write_text("".join(json.dumps(h) + "\n" for h in hist), encoding="utf-8")
            wins = _R().gov_windows([h for h in hist if now - h.get("at", 0) < 16 * 3600], events, now)
        import atomic_io
        atomic_io.write_text(_R().RUNS / "governor.json", json.dumps({**gv, "week_reset_seen": gv.get("week_reset") or prev_wr, **_R().eff_fields(wins), "line": _R().decision_line(gv, remote_busy, now), "text": _R().governor_text(gv) + _R().eff_text(wins) + _R().alarm_text() + _R().budget_text() + _R().core_text() + _R().governor_stamp_text(), "at": now}))
        try:                                         # #2414: ONE line per decision + one per change of the allowed lanes (governor.py log --last 2h)
            import governor as GL
            ov = gv.get("override")
            try: import usage_entities as UE; burn = GL.burn_by_role((UE.load() or {}).get("rows"))
            except Exception: burn = {}
            GL.log_decision(gv, now, lane_running(running, remote_busy, now), ov, _R().RUNS, burn=burn, express_lanes=int(_R().CFG.get("express_lanes", 0)), note=(zero_note(gv, now) or {}).get("text", ""))
        except Exception: pass
        pc = _R().plan_change(prev_mode, gv.get("mode"))
        if pc: _R().log_line(f"{datetime.fromtimestamp(now).astimezone():%Y-%m-%d %H:%M:%S} governor: {pc}")     # #705: once, at the change
        if prev_log is not None and gv["lanes"] != prev_log:
            _R().log_line(f"{datetime.fromtimestamp(now).astimezone():%Y-%m-%d %H:%M:%S} governor: lanes {prev_log} -> {gv['lanes']} ({_R().decision_line(gv, remote_busy)})")     # #245, #1138: one plain line per change
    except Exception: pass
    return gv
