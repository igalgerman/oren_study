"""#3674 review severity part 1: every agent run of a task counts (starts.take, cap 6) and has a token ceiling; this module holds the rest.

- refused(n, labels): the dispatcher's check (a blocked task, a parked-for-good task, a task at the cap or over its token ceiling never starts).
- ceiling_info / ceiling / task_tokens / token_block: per-task token ceiling (#3754) = max(mult x p50(group), p95(group), mult x p50(all)), mult = token_ceiling_mult (3),
  over pace x0.75 on the result. group = tasks merged in the last 7 days with the same (effort, model, area) as the task's FIRST run (area: game = the game folder,
  runner = tools/runner/, tools, other; by most files of the merged PR, for a task not merged yet by the files its issue names; unknown = skip that level);
  a group needs MIN_GROUP (20) tasks, else (effort, model), then (effort), then all tasks (fewer than 3 = no ceiling).
  tokens = input + output of the run lines in stats.jsonl (#2051; cache reads are not counted). The refusal text names the group, its sample count and the limit.
- tighten(gv, ...): the governor lowers the cap and the ceiling while over pace (pace_far / budget zero); starts.limit() reads it from governor.json.
- on_cap(n, why, ...): the at-cap flow. First time: blocked label + park flag, ONE diagnosis issue, ONE planner run (re-spec or split); when the
  planner frees the task the watchdog calls release() and the counter starts at 0. A second failure after that: held (blocked + parked-final), no new issue;
  the orchestrator decides within 60 minutes (#5280, hold_rules.third_hit); it shows in the daily summary line (summary_line: rounds per task + downgrade rate).
- watchdog_tick: parks a task over the cap or with no state change in stall_park_hours (6 h); repairs a park flag whose blocked label was never added (#3388).
- #4411: on_cap saves cap_pending {why, at} before its label write and clears it only when the flow is done (diagnosis, planner, comment, stage); a run killed
  in between leaves a hold that cap_hold reads as the cap's own (never a hand `manual`), and the next watchdog_tick finishes it. Each step saves its result
  (diag, planner, cap_noted), so finishing twice files no second diagnosis issue, planner run or comment.
State per task: .runs/<n>/model_starts.json (starts.py) with the keys stage ('' | replanned | parked-final), stage_at, rounds (runs of earlier rounds), tok_since, diag,
cap_pending (#4411; a state file without it loads as before).
Run: python3 tools/runner/test_run_cap.py"""
import no_lane as NL
import json, os, time
from pathlib import Path
import starts, localcfg, hold_rules

HERE = Path(__file__).resolve().parent
RUNS = starts.RUNS
DAY = 86400
NOW = time.time            # tests swap it
SKIP = NL.NO_LANE | {"later", "ready-for-human", "needs-triage", "owner-merge", "no-automerge"}   # a task waiting for a person is not stalled
_cache = {}

def cfg():
    try: return localcfg.load(HERE)
    except (OSError, ValueError): return {}

def _num(key, default):
    try: return float(cfg().get(key, default))
    except (TypeError, ValueError): return float(default)

# ---------- tokens
def load_events(runs=None, tail=30000):
    f = Path(runs or RUNS) / "stats.jsonl"
    try: st = f.stat()
    except OSError: return []
    key = (str(f), st.st_mtime_ns, st.st_size)
    if _cache.get("k") == key: return _cache["v"]
    import stats
    out = stats.read_events(f)[-tail:]      # #5687: a start appends a line: only that line is parsed again
    _cache.update(k=key, v=out)
    return out

CEILING_ROLES = ("worker", "fix")   # #5279: the ceiling counts the task's own work, never its reviews, tests or resolves

def task_tokens(events, n, since=0):
    """pure: input + output tokens of the worker and fix lines of task n since `since` (cache reads are not counted)."""
    t = 0
    for e in events:
        if isinstance(e, dict) and e.get("issue") == n and e.get("role") in CEILING_ROLES and e.get("ts", 0) >= since:
            t += int(e.get("input") or 0) + int(e.get("output") or 0)
    return t

def median(xs):
    xs = sorted(xs); k = len(xs)
    return 0 if not k else (xs[k // 2] if k % 2 else (xs[k // 2 - 1] + xs[k // 2]) / 2)

MIN_GROUP = 20                  # #3754: a group of similar tasks needs this many to set the ceiling (a constant, not a setting)
AREAS = (("game", "oren2/"), ("runner", "tools/runner/"), ("tools", "tools/"))   # game-tree-ok: a path-name prefix match, nothing is read from the game tree

def area_of_paths(paths):
    """pure (#3754): the area with most files among `paths` (built index.html copies left out): game (the game folder), runner (tools/runner/), tools (other tools/), other. '' = no files."""
    cnt = {}
    for p in paths or ():
        p = str(p)
        if p.endswith("index.html"): continue
        a = next((name for name, pre in AREAS if p.startswith(pre)), "other")
        cnt[a] = cnt.get(a, 0) + 1
    return max(cnt, key=lambda a: (cnt[a], -[x[0] for x in AREAS].index(a) if a != "other" else -9)) if cnt else ""

def area_of_text(text):
    """pure (#3754): area of a task that is not merged yet = by the files its issue names; '' = names none (the area level is skipped)."""
    import re
    return area_of_paths(re.findall(r"(?<![\w/.-])((?:oren2|tools|docs)/[\w./-]*\w|[\w-]+\.(?:py|js|css|html|toml|json|md|sh))", text or ""))

def _tokens_by_issue(events):
    t = {}
    for e in events:
        if isinstance(e, dict) and e.get("issue") is not None and e.get("role") in CEILING_ROLES: t[e["issue"]] = t.get(e["issue"], 0) + int(e.get("input") or 0) + int(e.get("output") or 0)
    return t

def _firsts(events):
    """issue -> its FIRST start event (a later escalated rung does not change the group; no effort label = medium, no model = sonnet like stats.py)."""
    f = {}
    for e in sorted((e for e in events if isinstance(e, dict) and e.get("event") == "start" and e.get("issue") is not None), key=lambda e: e.get("ts", 0)):
        f.setdefault(e["issue"], e)
    return f

_agg = {}

def _totals(events):
    """(tokens by issue, first starts, merged areas). #5687: the pick step asks once per ready issue, so for the list load_events holds they are added up once."""
    if _agg.get("ev") is events: return _agg["v"]
    v = (_tokens_by_issue(events), _firsts(events), {e["issue"]: e.get("area") for e in events if isinstance(e, dict) and e.get("event") == "merged" and e.get("area")})
    if events is _cache.get("v"): _agg.update(ev=events, v=v)
    return v

def _key(first, area=""):
    first = first or {}
    return (first.get("effort") or "medium", first.get("model") or "sonnet", area or first.get("area") or "")

def task_key(events, n):
    """(effort, model, area) of task n: from its first start event ('' area = unknown)."""
    return _key(_totals(events)[1].get(n))

def percentile(xs, q):
    xs = sorted(xs)
    if not xs: return 0
    import math
    return xs[max(0, min(len(xs) - 1, math.ceil(q * len(xs)) - 1))]

def ceiling_info(events, now, mult, min_tasks=3, key=None, scale=1.0):
    """pure (#3754): -> (limit, group label, sample count); limit 0 = no ceiling (mult 0, or fewer than min_tasks merged tasks with numbers).
    limit = max(mult x p50(group), p95(group), mult x p50(all)) x scale (scale 0.75 over pace).
    group = tasks merged in the last 7 days with the same (effort, model, area) as `key`; fewer than MIN_GROUP: (effort, model), then (effort), then all.
    effort/model/area come from the task's first start event; the area of a merged task = by the files of its PR (merged event)."""
    if not mult or mult <= 0: return 0, "", 0
    tok, first, area = _totals(events)
    merged = {e["issue"] for e in events if isinstance(e, dict) and e.get("event") == "merged" and e.get("issue") is not None and e.get("ts", 0) >= now - 7 * DAY}
    rows = [(_key(first.get(n), area.get(n)), tok[n]) for n in merged if tok.get(n, 0) > 0]
    if len(rows) < min_tasks: return 0, "", 0
    allv = [t for _, t in rows]
    floor = mult * median(allv)
    levels = []
    if key:
        if key[2]: levels.append(("/".join(key), lambda k: k == tuple(key)))
        levels += [("/".join(key[:2]), lambda k: k[:2] == tuple(key[:2])), (key[0], lambda k: k[0] == key[0])]
    label, g = "all", allv
    for lab, same in levels:
        v = [t for k, t in rows if same(k)]
        if len(v) >= MIN_GROUP: label, g = lab, v; break
    return int(max(mult * median(g), percentile(g, 0.95), floor) * scale), label, len(g)

def ceiling(events, now, mult, min_tasks=3, key=None, scale=1.0):
    """pure: the ceiling of ceiling_info (0 = none)."""
    return ceiling_info(events, now, mult, min_tasks, key, scale)[0]

def mult_scale(runs=None):
    """(config mult, scale): scale < 1 while the governor tightens (over pace: x0.75 on the result)."""
    m = _num("token_ceiling_mult", 3)
    t = float(starts.governor(runs).get("token_mult") or 0)
    return m, (min(1.0, t / m) if t > 0 and m > 0 else 1.0)

def token_block(n, d=None, runs=None):
    """'' or the reason: task n used its token ceiling (since its last re-spec). Names the group, its sample count and the limit (#3754)."""
    d = starts._read(n, runs) if d is None else d
    ev = load_events(runs)
    if not ev: return ""
    m, scale = mult_scale(runs)
    key = task_key(ev, n)                            # a task not merged yet: its area is the one written on its start event (the files its issue names); '' = skip that level
    limit, label, k = ceiling_info(ev, NOW(), m, key=key, scale=scale)
    if not limit: return ""
    used = task_tokens(ev, n, int(d.get("tok_since") or 0))
    hard = hold_rules.token_limit(d, limit)          # #5280: 2x for an owner order (below it: a warning), 1.5x after the second chance
    if used >= hard: return f"token ceiling reached ({used} of {hard}; group {label}, {k} tasks)"
    if used >= limit and d.get("owner_order"): hold_rules.warn_ceiling(n, d, used, limit, runs)
    return ""

# ---------- the dispatcher check
def cap_hold(n, runs=None, d=None):
    """#3699: n is in the run cap's own hold (on_cap: blocked + hand, stage replanned, the planner has not freed it yet), not in a hand `manual` hold."""
    d = starts._read(n, runs) if d is None else d
    return bool(d.get("cap_pending")) or (d.get("stage") == "replanned" and not d.get("released"))   # #4411: an interrupted on_cap is still the cap's hold

def limit_hold(n, runs=None):
    """#5279: n is held by a limit (run cap, parked for good, day limit): auto_resume may take that hold off for a resolve, review or merge step."""
    d = starts._read(n, runs)
    return cap_hold(n, runs, d) or d.get("stage") == "parked-final" or bool(d.get("day_hold"))

HAS_PR = None   # runner.py sets it: has_pr(n) -> the task has an open PR

def _has_pr(n):
    try: return bool(HAS_PR and HAS_PR(n))
    except (Exception, SystemExit): return False

def out_for_rereview(n, head, runs=None):
    """#3699 / #5279: auto_resume took a limit hold's labels off for a PR step on `head`: the watchdog must not read that as the planner's release."""
    d = starts._read(n, runs); d["rereview_out"] = head; starts._write(n, d, runs)

def refused(n, labels, runs=None, lim=None):
    """'' (may start) or why the dispatcher must not start a run for task n. #5279: the run cap and the token ceiling never stop the run of
    a task with an open PR (its merge, review, resolve and test steps); a worker or fix start inside it is still refused by starts.take."""
    if "blocked" in (labels or ()): return "blocked"
    d = starts._read(n, runs)
    hold_rules.note_labels(n, labels, d, runs)
    if d.get("rereview_out") and not NL.no_lane(labels): return ""   # out of a limit hold for a PR step
    if d.get("stage") == "parked-final": return "parked for good (second failure at the cap)"
    lim = starts.limit() if lim is None else lim
    if d.get("parked"): return f"at the cap ({d.get('count')} runs, cap {lim})" if lim > 0 and int(d.get("count", 0) or 0) >= lim else "parked at the cap"
    def why_of(d):
        cap = hold_rules.starts_limit(d, lim)
        return f"at the cap ({d.get('count')} runs, cap {cap})" if cap > 0 and int(d.get("count", 0) or 0) >= cap else token_block(n, d, runs)
    why = why_of(d)
    if why and hold_rules.can_extend(n, d): why = why_of({**d, "ext_on": True, "ceiling_warned": True})   # #5280: take() gives the second chance
    return "" if why and _has_pr(n) else why

# ---------- #4032: a fix round that pushed no commit does not repeat
def pr_state(head, body, labels):
    """#4180: pure. What a fix round can change on its PR: `<head sha>|<body hash>|<sorted labels>`. A body-only or label-only fix (the pre-check
    asked for Refs instead of Fixes, or for a label) needs no commit and still is progress."""
    import hashlib
    return f"{head or ''}|{hashlib.sha1((body or '').encode('utf-8')).hexdigest()[:12]}|{','.join(sorted(labels or []))}"

def fix_pushed(n, before, after, runs=None):
    """A fix round ended: True when the PR moved: a new head, or (#4180, `before`/`after` from pr_state) a changed PR description or label. The same state =
    it did nothing: the head is marked, no second fix round starts on it (the next fix round needs a change by hand, a new head clears the mark by itself)."""
    if not before or after != before: return True
    d = starts._read(n, runs); d["nopush_head"] = before.split("|")[0]; starts._write(n, d, runs)
    return False

def fix_repeats(n, head, runs=None):
    """True when a fix round already ended on exactly this head without a push (the runner and auto-resume start no fix round on it)."""
    return bool(head) and starts._read(n, runs).get("nopush_head") == head

# ---------- the governor
def tighten(gv, base_cap, base_mult, minimum):
    """pure: the governor decision with run_cap and token_mult; over pace (pace_far / budget zero) lowers both."""
    over = bool(gv.get("pace_far") or gv.get("budget_zero"))
    cap = max(int(minimum), int(base_cap) - 2) if over else int(base_cap)
    return {**gv, "run_cap": min(cap, int(base_cap)), "token_mult": round(base_mult * (0.75 if over else 1.0), 3)}

def governor_step(gv):
    """The runner's governor pass: the cap and the ceiling of this decision. Never raises."""
    try:
        if int(cfg().get("model_start_limit", starts.DEFAULT_LIMIT)) <= 0: return gv
        return tighten(gv, int(cfg().get("model_start_limit", starts.DEFAULT_LIMIT)), _num("token_ceiling_mult", 3), int(_num("run_cap_min", 3)))
    except Exception: return gv

# ---------- the at-cap flow
def _prompt(n, diag, why):
    where = "The diagnosis is the comment above on this issue." if diag == n else f"Diagnosis issue: #{diag}."   # #4343: the diagnosis is a comment on the task itself
    held = " and ".join(sorted({"blocked"} | NL.NO_LANE))                                  # #5173: every label the hold adds, from no_lane, never a second list
    return (f"Planner run (#3674) for issue #{n}: its agent runs hit the cap ({why}) and it is labelled blocked. {where} "
            f"Read issue #{n} and its PR/comments, find why the runs did not finish, then do ONE of: (a) split what is left into smaller issues (`python3 tools/file.py issue --creator groomer ...`, `Blocked by` only where one part needs another one) and close #{n} with a comment, or (b) rewrite its Acceptance list smaller and clearer. "
            f"If you re-spec, remove the labels {held} from #{n} and add ready-for-agent. Do not change code. "
            f"Post `RESULT: DONE <what you did>` on #{diag}. No play data, never the kid's name.")

def on_cap(n, why, *, set_labels, file_issue, start_planner, comment, runs=None, now=None, task_state=None, pr_status=None, labels=None):
    """The task hit the cap / the token ceiling / stalled. -> 'replanned' (first time), 'parked-final' (second failure) or 'rehold' (#3699: back into
    the hold after the free re-review). Idempotent per stage.
    The park flag (starts.hit) is set at once and stays until the planner frees the task (release(): the watchdog sees the labels gone):
    every restart path is refused meanwhile, not only the dispatcher. labels (#4870) = the live labels of the task when the caller has them (the watchdog tick)."""
    now = NOW() if now is None else now
    d = starts._read(n, runs)
    stage, count = d.get("stage", ""), int(d.get("count", 0) or 0)
    pending = d.get("cap_pending")
    if pending:                                                                            # #4411: an earlier on_cap was killed mid-flow: finish it, never start over
        why = (pending.get("why") if isinstance(pending, dict) else "") or why
        try: pr = pr_status(n) if pr_status else None                                    # #4870: the same live input as the first try, never pr=None
        except Exception: pr = None
        return _cap_flow(n, why, d, count, now, set_labels, file_issue, start_planner, comment, runs, pending.get("state", "open") if isinstance(pending, dict) else "open", pr, labels)
    if stage == "parked-final":
        if d.pop("rereview_out", None):                                                      # #5279: a fix start refused after a PR step left the hold
            set_labels(n, add=["blocked", "parked-final"], remove=["in-progress", "ready-for-agent"]); starts._write(n, d, runs)
        return "parked-final"
    if stage == "replanned" and not d.get("released"):                                      # the cap hold (#3699: this stage without `released` tells it from a hand manual)
        if not d.get("rereview_out"): return "replanned"                                    # the same event seen again: the planner has not freed the task yet
        set_labels(n, add=["blocked"], remove=["in-progress", "ready-for-agent"])           # #3699: a start refused after its free re-review: back into the hold
        d.pop("rereview_out", None); d.pop("seen_blocked", None); starts._write(n, d, runs) # the watchdog sees the label again before any release (#3388)
        comment(n, f"Runner (#3699): {why}; back in the cap hold (blocked).")
        return "rehold"
    if stage == "replanned":                                                                # a second failure after the re-spec: parked for good, no alarm, no issue
        set_labels(n, add=["blocked", "parked-final"], remove=["in-progress", "ready-for-agent"])
        d.update(stage="parked-final", stage_at=int(now), parked=d.get("parked") or int(now), rounds=int(d.get("rounds", 0) or 0) + count, why=why[:200])
        starts._write(n, d, runs)
        comment(n, f"Runner (#3674): second failure after the re-spec ({why}); held (blocked + parked-final). The orchestrator decides within 60 minutes (#5280).")
        hold_rules.third_hit(n, d, why, now, runs)
        return "parked-final"
    if d.get("diag_done"):                                                                  # #4311: the one diagnosis was given before (the state was reset by hand): parked for good, no comment, no planner run
        set_labels(n, add=["blocked", "parked-final"], remove=["in-progress", "ready-for-agent"])
        d.update(stage="parked-final", stage_at=int(now), parked=d.get("parked") or int(now), rounds=int(d.get("rounds", 0) or 0) + count, why=why[:200])
        starts._write(n, d, runs)
        hold_rules.third_hit(n, d, why, now, runs)
        return "parked-final"
    state, pr = "open", None                                                                # #4311: still-true check, read live (an unreadable answer = open, no PR: the diagnosis goes on)
    try: state = (task_state(n) if task_state else "open") or "open"
    except Exception: state = "open"
    try: pr = pr_status(n) if pr_status else None
    except Exception: pr = None
    if _still_true_skip(n, d, state, pr, comment, runs, now): return "skip"                 # #4311: closed / ready to merge: nothing is blocked, no diagnosis, no planner
    for k in ("diag", "planner", "cap_noted"): d.pop(k, None)                               # #4870: a new cap hit never trusts these keys from an earlier flow (a hand reset)
    d["cap_pending"] = {"why": why[:200], "at": int(now), "state": state}                  # #4411: saved BEFORE the label write; cleared only when the flow is done
    starts._write(n, d, runs)
    return _cap_flow(n, why, d, count, now, set_labels, file_issue, start_planner, comment, runs, state, pr)

def _cap_flow(n, why, d, count, now, set_labels, file_issue, start_planner, comment, runs, state, pr, labels=None):
    """The first-time at-cap steps (#3674), resumable (#4411): every step saves its result, so a rerun after a kill skips the done ones."""
    if labels is not None and d.get("planner") is True and "blocked" not in labels: landed = True   # #4870: the label landed before the planner started, and the planner freed the task since: no re-add
    else: landed = set_labels(n, add=["blocked"], remove=["in-progress", "ready-for-agent"]) is True   # #3723: the adapter reads the labels back; True = blocked is on the issue
    diag = d.get("diag")                                                                    # #4411: filed before a kill: never a second one
    if not diag:
      try:
        import diagnosis_rule as DR   # #4343 row 2: the diagnosis is a comment on the parent task, never a new issue, one per task, ever (flag `diagnosis` off = today's new issue)
        dec = DR.decide({"number": n, "state": state}, ["worker"] * max(count, 1), max(count, 1), pr=pr, done=[n] if d.get("diag_done") else ())
        if dec["action"] == "comment-diagnosis":
            if DR.apply(dec, n, lambda k, t: (lambda r: r is not False and not (isinstance(r, tuple) and r and r[0]))(comment(k, t))): d["diag_done"] = True
            diag = n                                                                          # the planner works on the parent itself
        elif dec["action"] == "skip-done": diag = n
      except Exception: dec = None
      if diag is None:
        try: diag = file_issue(f"Diagnosis: #{n} hit the agent-run cap", f"Task #{n} hit its cap ({why}); {count} agent runs so far. "
                             f"Find why the runs did not finish (missing Acceptance, too big, flaky test, conflict loop) and propose a smaller spec or a split. "
                             f"One planner run was started on this issue; a second failure of #{n} parks it for good. (#3674)")
        except Exception: diag = None
      if diag: d["diag"] = diag; starts._write(n, d, runs)                                  # #4411: saved at once
    started = bool(d.get("planner"))
    if diag and "planner" in d: pass                                                       # #4411: the planner step already ran before a kill
    elif diag:
        if diag == n:                                       # #4343: the planner runs on the capped task itself: starts.take lets exactly this one plan-<n> start through (stage replanned + planner_pending)
            d.update(stage="replanned", stage_at=int(now), parked=d.get("parked") or int(now), planner_pending=True); starts._write(n, d, runs)
        try: started = bool(start_planner(diag, n, _prompt(n, diag, why)))
        except Exception: started = False
        if diag == n: d = starts._read(n, runs); d.pop("planner_pending", None)
        d["planner"] = started; starts._write(n, d, runs)                                  # #4411: saved at once
    d.update(stage="replanned", stage_at=int(now), parked=d.get("parked") or int(now), diag=diag, planner=started, why=why[:200])
    if landed: d["seen_blocked"] = int(now)           # #3723: the label is known to have landed, so a planner that frees the task before the first watchdog tick is a release, not a failed add
    if not d.get("cap_noted"):
        comment(n, f"Runner (#3674): {why}. Blocked; {'the diagnosis is the comment above' if diag == n else ('diagnosis issue #%s' % diag) if diag else 'diagnosis issue could not be filed'}; "
                   f"{'one planner run re-specs or splits it' if started else 'the planner did not start'}. A second failure parks it for good.")
        d["cap_noted"] = int(now)
    d.pop("cap_pending", None)
    starts._write(n, d, runs)
    return "replanned"

def _still_true_skip(n, d, state, pr, comment, runs, now):
    """#4311: the still-true check before a diagnosis. A closed task gets nothing; an open task whose PR is green and reviewed gets ONE comment (ready to merge). True = skip the at-cap flow.
    The park flag is cleared (nothing to diagnose); ready_noted keeps the watchdog from asking again and again. Flag `diagnosis` off = no check (today's flow)."""
    import diagnosis_rule as DR
    dec = DR.decide({"number": n, "state": state}, ["worker"] * max(int(d.get("count", 0) or 0), 1), 1, pr=pr)
    if dec["action"] not in ("skip-closed", "comment-ready"): return False
    if dec["action"] == "comment-ready" and not d.get("ready_noted"):
        try: DR.apply(dec, n, lambda k, t: (lambda r: r is not False and not (isinstance(r, tuple) and r and r[0]))(comment(k, t)))
        except Exception: pass
    d.pop("parked", None); d["ready_noted"] = int(now)
    starts._write(n, d, runs)
    return True

def release(n, runs=None, now=None):
    """The planner freed the re-specced task (blocked/hand labels gone): its counter and token base start again; the next cap hit is the second failure."""
    now = NOW() if now is None else now
    d = starts._read(n, runs)
    d.update(rounds=int(d.get("rounds", 0) or 0) + int(d.get("count", 0) or 0), count=0, released=int(now), tok_since=int(now), stage_at=int(now))
    for k in ("parked", "work_refused", *hold_rules.FRESH): d.pop(k, None)     # #5280: `extended` stays: the second chance is once
    starts._write(n, d, runs)

# ---------- the watchdog
def release_token(n, d, runs=None, lim=None):
    """#3753: task n was held only because of the token ceiling and is under the (changed) ceiling now: clear the hold flags in its state
    (the token base and the run counter stay: the ceiling still counts from the last re-spec). True = freed; the caller fixes the labels."""
    lim = starts.base_limit() if lim is None else lim
    if d.get("confirmed") or int(d.get("count", 0) or 0) >= hold_rules.starts_limit(d, lim) > 0 or token_block(n, d, runs) or not load_events(runs): return False
    for k in ("stage", "parked", "why", "limit_why", "seen_blocked", "rereview_out", "released", "work_refused"): d.pop(k, None)
    starts._write(n, d, runs)
    return True

def watchdog_tick(issues, now, *, set_labels, file_issue, start_planner, comment, runs=None, stall_h=None, lim=None, task_state=None, pr_status=None):
    """issues: open issues [{number, labels, updatedAt}]. Parks (on_cap) a task over the cap and an in-progress task with no state change for stall_h hours;
    repairs a park whose blocked label never landed (#3388: a failed label add must not look like 'the planner freed it'); releases a re-specced
    task once its blocked label was seen (by a tick, or confirmed by on_cap, #3723) and is gone. The cap used is the CONFIGURED one: a governor-tightened cap holds new runs only, it never
    parks the running tasks in one tick. -> the issue numbers parked or repaired."""
    stall_h = _num("stall_park_hours", 6) if stall_h is None else stall_h
    lim = starts.base_limit() if lim is None else lim
    done = []
    for i in issues:
        n, labels = i["number"], set(i.get("labels") or [])
        d = starts._read(n, runs)
        hold_rules.note_labels(n, labels, d, runs)
        stage = d.get("stage", "")
        if d.get("cap_pending"):                                                           # #4411: an on_cap killed mid-flow: finish it now (never left as a silent hold)
            on_cap(n, "", set_labels=set_labels, file_issue=file_issue, start_planner=start_planner, comment=comment, runs=runs, now=now, task_state=task_state, pr_status=pr_status, labels=labels)
            done.append(n); continue
        held = bool(labels & ({"blocked"} | NL.NO_LANE))
        if stage in ("replanned", "parked-final") and str(d.get("why", "")).startswith("token ceiling") and held and release_token(n, d, runs, lim):   # #3753
            set_labels(n, add=["ready-for-agent"], remove=["blocked", *sorted(NL.NO_LANE), "parked-final", "in-progress"])
            comment(n, "Runner (#3753): it was held only by the token ceiling and is now under the new one; released.")
            done.append(n); continue
        if stage == "replanned" and not d.get("released"):
            if held:
                if not d.get("seen_blocked"): d["seen_blocked"] = int(now); starts._write(n, d, runs)
            elif d.get("rereview_out"): pass                                               # #3699: out of the hold for a PR step, not freed by the planner
            elif d.get("seen_blocked"): release(n, runs, now)                              # the planner freed it
            else: set_labels(n, add=["blocked"], remove=["in-progress", "ready-for-agent"]); done.append(n)   # the label add never landed: add it again
            continue
        if stage == "parked-final":
            if "blocked" in labels and d.get("decide_by") and now >= d["decide_by"]: hold_rules.third_hit(n, d, d.get("why", ""), now, runs, late=True)
            if "blocked" not in labels and not d.get("rereview_out"): set_labels(n, add=["blocked", "parked-final"], remove=["in-progress", "ready-for-agent"]); done.append(n)
            continue
        if ("blocked" in labels and "auto-wait" not in labels) or labels & SKIP: continue      # #5830: a wait mark is no hold: a task at the cap is still parked
        if d.get("ready_noted") and not stage: continue                                    # #4311: its PR is green and reviewed, the merge is pending: no cap flow again
        why = ""
        if d.get("parked"): why = d.get("limit_why") or "the park flag was set but the blocked label was missing"
        elif lim > 0 and int(d.get("count", 0) or 0) >= hold_rules.starts_limit(d, lim) and not _has_pr(n) and not hold_rules.extend(n, d, runs, now): why = f"{d.get('count')} model starts (cap {lim})"
        elif "in-progress" in labels:
            last = max(_iso(i.get("updatedAt")), int(d.get("stage_at") or 0), max([int(x.get("ts", 0)) for x in d.get("log", [])] or [0]))
            if last and now - last >= stall_h * 3600: why = f"no state change for {int((now - last) // 3600)} h"
        if not why: continue
        on_cap(n, why, set_labels=set_labels, file_issue=file_issue, start_planner=start_planner, comment=comment, runs=runs, now=now, task_state=task_state, pr_status=pr_status)
        done.append(n)
    return done

def _iso(s):
    try: return int(time.mktime(time.strptime(s, "%Y-%m-%dT%H:%M:%SZ")) - time.timezone)
    except (TypeError, ValueError): return 0

# ---------- the daily summary (the only place a parked-for-good task shows)
def summary_line(runs=None, now=None, reviews=None, window_h=24):
    """ONE line: tasks that hit the cap in the window with their rounds (agent runs), parked-for-good ones marked, and the downgrade rate
    (share of reviews that ended with notes only). No alarm."""
    now = NOW() if now is None else now
    rows = []
    for f in sorted(Path(runs or RUNS).glob("*/model_starts.json")):
        try: n = int(f.parent.name); d = json.loads(f.read_text(encoding="utf-8"))
        except (ValueError, OSError): continue
        if not isinstance(d, dict) or not d.get("stage") or now - int(d.get("stage_at") or 0) > window_h * 3600: continue
        rows.append(f"#{n} {int(d.get('rounds', 0) or 0) + int(d.get('count', 0) or 0)} rounds" + (" parked for good" if d["stage"] == "parked-final" else ""))
    if reviews is None:
        reviews = []
        try:
            for l in (Path(runs or RUNS) / "review_log.jsonl").read_text(encoding="utf-8").splitlines()[-2000:]:
                try: r = json.loads(l)
                except ValueError: continue
                if r.get("ts", 0) >= now - window_h * 3600 and r.get("kind") in ("review", "rereview"): reviews.append(r)
        except OSError: pass
    notes = sum(1 for r in reviews if r.get("verdict") == "notes")
    rate = f"{round(100 * notes / len(reviews))}% ({notes} of {len(reviews)} reviews)" if reviews else "unknown (no reviews)"
    return f"RUN-CAP: {'; '.join(rows) if rows else 'no task at the cap'} | downgrade rate {rate}"
