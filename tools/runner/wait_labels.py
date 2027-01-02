"""#6594 (owner, 29 Dec 2026): `blocked` means one thing, "waits for another open task". Everything else that stops a task has its own label:
  verifying      merged code that only waits for a live reading (it blocks nothing, #6445);
  stuck          a guard refusal, failed runs or a due decision: one body line says what ends it and who does it;
  waiting-owner  the owner's answer or step: the same kind of line.
None of them (no_lane.HELD) is ever started by the picker. Writers still park with `blocked`; this pass, run by watchdog.auto_wait_pass every minute, gives each task its
own label. A release (ready-for-agent back, or a run going) drops the label and its line. auto_wait.py owns the tasks it marked (`auto-wait`).
The one-time relabel of the open tasks is once(): the watchdog runs it at the first pass, and by hand:
  python3 tools/runner/wait_labels.py [--check | --undo | --stops]
--stops prints the new stops per day (#6812). --check writes nothing. Each edit of the one-time run goes to .runs/wait_relabel_undo.json before the next one; --undo puts the labels and bodies back."""
import json, re, sys, time
from pathlib import Path

import atomic_io, auto_wait as AW, blocker_hygiene as BH, due, no_lane as NL, trust

UNDO = "wait_relabel_undo.json"
MERGES = "wait_merges.json"
LOOKUPS_MAX, MERGED_TTL_S, UNMERGED_TTL_S = 10, 86400, 3600      # a merge stays a merge (re-read for a reopen); a new one shows up in the PR cache
EDITS_MAX = 10
STATE_LINE = re.compile(r"^(?:Stuck|Waiting for the owner|Block dependents): .*\(auto\)\s*$")
# #6722: `later` alone frees the dependents (blocker_hygiene.never_blocks); a task with no merged code keeps blocking them
BLOCK_LINE = "Block dependents: not built yet, it waits for its day (#6722) (auto)"
OWNER_LABELS = {NL.OWNER_STEP, "ready-for-human", "needs-info", "owner-decision"}
OWNER_KINDS = {"owner", "permission", "money", "privacy", "secrets"}
COLORS = {"verifying": "1D76DB", "stuck": "B60205", "waiting-owner": "0E8A16"}
ABOUT = {"verifying": "merged: waits for a live reading (#6594)", "stuck": "stopped: the body says what ends it (#6594)",
         "waiting-owner": "waits for the owner's answer or step (#6594)"}

def strip_state(body):
    """The body without this module's line."""
    lines = (body or "").split("\n")
    keep = [ln for ln in lines if not STATE_LINE.match(ln)]
    return "\n".join(keep).rstrip() if len(keep) < len(lines) else body or ""

def named(i, by, edges):
    """The open tasks this one names: 'Blocked by' (blocker_hygiene.live_edges) or 'Waits for #n'."""
    n = i["number"]
    waits = [b for ln in (i.get("body") or "").splitlines() if AW.LINE.match(ln) or ln.startswith("Waits for #")
             for b in BH.refs(ln) if b != n and b in by and not BH.never_blocks(by[b])]
    return edges.get(n, []) + waits

def merge_time(R, n):
    """The merge time of issue n's PR read live, 0 = none (or an open PR resumes). Raises when it cannot be told."""
    if R.remote.find_pr_repo(n, R.run)[0]: return 0
    pr = R.remote.find_pr_repo(n, R.run, "merged", merged_since=R.reopened_at(n, 1, strict=True) or None,
                               fields="number,headRefName,mergedAt")[0]
    if not pr: return 0
    at = BH.event_time(pr.get("mergedAt"))
    if at is None: raise ValueError(f"#{n}: merged PR with no merge time")
    return at

def recall(cache, runs, lookup, now, limit=LOOKUPS_MAX):
    """The PR cache holds the last 100 PRs only, so 'not in it' is not 'never merged'. For each held task that may wait for a reading and has no PR
    in the cache: the kept record, else a live lookup(n). -> ({n: merge time}, {n that cannot be told now}); both go to blocker_hygiene.with_readings."""
    if not cache or cache.get("prs") is None: return {}, set()
    import world_map as WM      # here, not at the top: a broken world_map must not stop this module from loading (#6209)
    cached = {WM._pr_issue(p) for _, p in WM.all_prs(cache)}
    path = Path(runs) / MERGES
    try: kept = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError): kept = {}
    old, found, unknown, asked = dict(kept), {}, set(), 0
    for i in cache.get("open", []):
        n, L, body = i["number"], BH.names(i), i.get("body") or ""
        if (n in cached or "in-progress" in L or not L & (NL.HELD | AW.DEPENDENCY_HOLDS) or not trust.ok(i)
                or not ("verifying" in L or due.due_of(body) or BH.READING.search(body)
                        or any("The issue stays open:" in (c.get("body") or "") for c in trust.only(i.get("comments"))))):
            continue
        row = kept.get(str(n))
        if not row or now - row["checked"] >= (MERGED_TTL_S if row["at"] else UNMERGED_TTL_S):
            if asked < limit:
                asked += 1
                try: row = kept[str(n)] = {"at": lookup(n), "checked": now}
                except Exception: pass      # an older record stands; with none it is unknown
        if not row: unknown.add(n)
        elif row["at"]: found[n] = row["at"]
    if kept != old:
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_io.write_text(path, json.dumps(kept))
    return found, unknown

def _state(i, by, edges, active_prs):
    """-> (the one label the held or merged task should carry or None, what ends it)."""
    L, body = BH.names(i), i.get("body") or ""
    if named(i, by, edges): return ("blocked" if L & NL.HELD else None), ""
    if i.get("merge_unknown"): return None, ""      # merged or not cannot be told: the hold stays as it is
    held = BH.comment_hold(i) is not None or bool(BH.BODY_HOLD.search(body))
    merged = i.get("reading_only") or ("last_merge" in i and i["number"] not in active_prs and due.due_of(body))
    if merged and not L & OWNER_LABELS and not held and NL.is_task(i) and (L & NL.HELD or "ready-for-agent" not in L):
        return "verifying", ""
    if "verifying" in L and not L & (OWNER_LABELS | {"blocked"}) and not held: return "verifying", ""
    if not L & NL.HELD: return None, ""
    kind = AW.held_kind(i)
    # #6722: waits for its day. Merged or a reading = verifying; else `later` (put off to that day; stuck again when it passes)
    if AW.waits_for_day(i) and AW.held_kind({**i, "body": _no_due(body)}) not in OWNER_KINDS:
        return ("verifying" if "verifying" in L or i.get("reading_only") or BH.READING.search(body) else "later"), ""
    if L & OWNER_LABELS or kind in OWNER_KINDS:
        return "waiting-owner", AW.STEPS[kind if kind in OWNER_KINDS else "owner"]
    if kind == "guard": return "stuck", AW.STEPS["guard"]
    if "parked-final" in L: return "stuck", "the orchestrator decides on the run cap: release, split or close"
    if steps := AW.NEXT_STEP.findall(body): return "stuck", re.sub(r"(?i)^.*?next step:\s*", "", steps[-1].strip())
    if kind: return "stuck", AW.STEPS[kind]
    return "stuck", "the orchestrator reads it and releases, splits or closes it"

def _no_due(body): return "\n".join(ln for ln in body.splitlines() if not due.DUE_RE.match(ln))

def _blocking(i, body):
    """The body of a task put on `later` by this module: an unbuilt one says it still blocks."""
    if "last_merge" in i or "later" in BH.names(i) or BH.KEEP_BLOCKING.search(body): return body
    return (body.rstrip() + "\n\n" + BLOCK_LINE).lstrip("\n")

def plan(i, by, edges, active_prs=frozenset()):
    """-> (add, remove, new body or None) for one open issue."""
    L, old = BH.names(i), i.get("body") or ""
    if AW.MARK in L: return [], [], None
    stale = BLOCK_LINE in old and "later" not in L      # released: the line must not outlive the script's `later`
    if "in-progress" in L or ("ready-for-agent" in L and "blocked" not in L and (L & set(NL.WAIT_STATES) or stale)):
        want, step = None, ""      # it runs, or somebody released it
        remove = L & set(NL.WAIT_STATES)
        add = set()
        if not (remove or BLOCK_LINE in old): return [], [], None
    else:
        want, step = _state(i, by, edges, active_prs)
        if want is None: return [], [], None
        add = {want} - L
        remove = (L & NL.HELD) - {want}
        if want != "blocked": remove |= L & {"ready-for-agent"} if L & NL.HELD else set()
    body = strip_state(old)
    if want in ("stuck", "waiting-owner"):
        body = AW.strip(body)
        head = "Stuck" if want == "stuck" else "Waiting for the owner"
        body = (body.rstrip() + f"\n\n{head}: {step.replace(chr(10), ' ')} (auto)").lstrip("\n")
        kept = [ln for ln in old.splitlines() if STATE_LINE.match(ln)]
        if not add and kept and kept[0].startswith(head + ":"): body = old      # written once
    elif want == "later": body = _blocking(i, body)
    return sorted(add), sorted(remove), None if body == old else body

def tick(open_issues, read, edit, active_prs=frozenset(), skip=frozenset(), limit=EDITS_MAX, log=lambda t: None, record=lambda row: None):
    """One pass over the FULL open list (with reading_only / last_merge from blocker_hygiene.with_readings). Each edit is decided again on the live issue. -> the numbers changed."""
    by = {i["number"]: {**i, "labels": sorted(BH.names(i))} for i in open_issues}
    edges = BH.live_edges(by)
    done = []
    for n, i in sorted(by.items()):
        if len(done) >= limit: break
        if n in skip or not trust.ok(i) or not any(plan(i, by, edges, active_prs)): continue
        live = read(n)
        if not live or live.get("state", "OPEN") != "OPEN" or not BH.comments_read(live): continue
        cur = {**i, **live, "labels": sorted(BH.names(live)), "body": live.get("body") or ""}
        add, remove, body = plan(cur, {**by, n: cur}, BH.live_edges({**by, n: cur}), active_prs)
        if not (add or remove or body is not None) or not edit(n, add, remove, body): continue
        record({"n": n, "added": add, "removed": remove, "old": cur["body"], "new": body})
        done.append(n); log(f"wait labels: #{n} +{add} -{remove}")
    return done

# ---------- #6722: every stuck task gets a day, and the orchestrator one list when the days pass ----------
STUCK = "stuck_decide.json"
DAY_S, LIST_EVERY_S = 86400, 3 * 3600
ANY_STEP = "release, name a blocker, owner card, or close with the reason"

def stuck_old(runs, now):
    """How many tasks are stuck for more than 24 hours (the daily board line; target 0)."""
    return sum(now - r.get("since", now) >= DAY_S for r in _load(runs).get("tasks", {}).values())

def _load(runs):
    try: d = json.loads((Path(runs) / STUCK).read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    return d if isinstance(d, dict) else {}

def _retire(body):
    """Every `Due:` line kept as history: the script's new line is the only one, so it is never taken for a second, newer date."""
    return "\n".join(re.sub(r"(?i)\bDue\b:?[*_]*:?", "Earlier date:", ln, count=1) if due.DUE_RE.match(ln) else ln for ln in body.split("\n"))

def _with_line(body, line, first=False):
    """The body whose first `Due:` line (the one every reader takes) is `line`. first: there is none left, add it."""
    old = "" if first else due.due_line(body)
    return body.replace(old, line, 1) if old else (body.rstrip() + "\n\n" + line).lstrip("\n")

def _has_line(body):
    """Who, which step, until when: a `Due:` line with `(who: step)`, or a Due with a `Next step: <who>: <what>` line."""
    dated = due.due_of(body)
    if not dated: return False
    return bool(re.search(r"\w[^:()]*:\s*\w", due.due_line(body).split(dated[0][-5:], 1)[-1]) or AW.NEXT_STEP.search(body))

def _script_line(i, now):
    body, kind = i.get("body") or "", AW.refusal(i)
    steps = AW.NEXT_STEP.findall(body)
    step = AW.STEPS[kind] if kind else re.sub(r"(?i)^.*?next step:\s*", "", steps[-1].strip()) if steps else ANY_STEP
    at = (now + DAY_S) // 3600 * 3600      # whole hours: days written together pass together
    dated = due.due_of(body)
    if dated and now < dated[1] < at: at = dated[1]
    return f"Due: {time.strftime('%Y-%m-%d %H:%M', time.localtime(at))} (orchestrator: {step}; {due.SET_BY})"

def _signature(i, by):
    """What the orchestrator can write as a decision: -> [its own Due or '', the open blockers, released]."""
    body, L = i.get("body") or "", BH.names(i)
    dated = due.due_of(body)
    own = dated[0] if dated and due.SET_BY not in due.due_line(body) else ""
    return [own, sorted(b for b in BH.in_line(body) if b in by and b != i["number"]), "ready-for-agent" in L and not L & NL.HELD]

def _decided(i, seen, sig, now):
    ahead = bool(sig[0]) and due.due_of(i.get("body"))[1] > now
    if seen is None: return ahead or bool(sig[1]) or sig[2]      # the first pass: a standing decision
    return (ahead and sig[0] != seen[0]) or bool(set(sig[1]) - set(seen[1])) or (sig[2] and not seen[2])

def stuck_pass(open_issues, read, edit, send, card, runs, prs=(), now=None, log=lambda t: None, limit=EDITS_MAX, skip=frozenset()):
    """watchdog.auto_wait_pass, after the labels. send(text) = one message to the orchestrator (raises when it fails); card(n, title) = one owner card.
    open_issues = the FULL open list; skip = tasks another pass just changed: not edited now."""
    import task_state as TS
    now = time.time() if now is None else now
    by = {i["number"]: {**i, "labels": sorted(BH.names(i))} for i in open_issues}
    saved = _load(runs)
    first_run = "orch" not in saved
    orch, tasks, edits = saved.get("orch", {}), saved.get("tasks", {}), 0

    def live(n):
        cur = read(n)
        if not cur or not BH.comments_read(cur): return None
        return {**by.get(n, {"number": n}), **cur, "labels": sorted(BH.names(cur)), "body": cur.get("body") or ""}

    def change(n, add, remove, body):
        nonlocal edits
        if n in skip or edits >= limit or not edit(n, add, remove, body): return False
        edits += 1; log(f"stuck: #{n} +{add} -{remove}" + ("" if body is None else " (line)"))
        by[n] = {**by[n], "labels": sorted((set(by[n]["labels"]) - set(remove)) | set(add)), "body": by[n].get("body") if body is None else body}
        return True

    # the script's day goes when somebody wrote a date of their own, released the task, or named an open task (#6812: release_waits leaves a script-dated task alone)
    edges = BH.live_edges(by)
    for n, i in sorted(by.items()):
        lines = (i.get("body") or "").split("\n")
        ours = [ln for ln in lines if due.SET_BY in ln]
        if not ours or not trust.ok(i): continue
        released = "ready-for-agent" in i["labels"] and not set(i["labels"]) & NL.HELD
        if not released and not (edges[n] and not AW.refusal(i)) and not any(due.DUE_RE.match(ln) for ln in lines if ln not in ours): continue
        if cur := live(n): change(n, [], [], "\n".join(ln for ln in cur["body"].split("\n") if due.SET_BY not in ln).rstrip())

    # needs-orchestrator goes once a decision was written after the label (the first pass: a standing one counts)
    for key in [k for k in orch if int(k) not in by]:      # left the open list: a close is a decision
        cur = read(int(key))
        if not cur: continue
        if cur.get("state") == "CLOSED" and "needs-orchestrator" in BH.names(cur) and not edit(int(key), [], ["needs-orchestrator"], None): continue
        del orch[key]
    for n, i in sorted(by.items()):
        key = str(n)
        if "needs-orchestrator" not in i["labels"] or not trust.ok(i) or "in-progress" in i["labels"]:
            if "needs-orchestrator" not in i["labels"]: orch.pop(key, None)
            continue
        seen, sig = orch.get(key), _signature(i, by)
        fresh = seen is None and not first_run
        if not fresh and _decided(i, seen, sig, now) and (cur := live(n)) and "needs-orchestrator" in cur["labels"]:
            L, by[n] = set(cur["labels"]), cur
            add = []
            if not L & (NL.HELD | {"later", "ready-for-agent"}):      # keep it out of the lanes under a label that says why
                add = ["stuck" if AW.refusal(cur) else "blocked" if _signature(cur, by)[1] else "verifying" if cur.get("reading_only") else "later"]
            body = _blocking(cur, cur["body"]) if add == ["later"] else cur["body"]
            if change(n, add, ["needs-orchestrator"], None if body == cur["body"] else body): orch.pop(key, None); continue
        orch[key] = sig if seen is None else seen

    facts = TS.facts(list(by.values()), prs=prs, now=now)
    passed, held_labels = [], NL.HELD | {"needs-orchestrator", "later"}
    for n, i in sorted(by.items()):
        key, L = str(n), set(i["labels"])
        if not trust.ok(i) or not NL.is_task(i) or "in-progress" in L or ("ready-for-agent" in L and not L & held_labels):
            tasks.pop(key, None); continue
        r = tasks.get(key)
        # one new date after the list is taken; a second one is refused (the rule of #6605)
        if r and r.get("line"):
            dated = due.due_of(i.get("body"))
            if dated and dated[0] != r["due"] and due.SET_BY not in due.due_line(i["body"]):
                if not r["moves"]: r.update(due=dated[0], line=due.due_line(i["body"]), moves=1)
                elif (cur := live(n)) and change(n, [], [], _with_line(cur["body"], r["line"])):
                    r["refused"] = True; r.pop("told", None); i = by[n]
        state = TS.of(i, facts)[0]
        refused_permission = "waiting-owner" in L and AW.refusal(i) == "permission"
        if state != "stuck" and not refused_permission:
            if r: r.pop("since", None)
            if r and not L & (held_labels | {"verifying"}): del tasks[key]
            continue
        r = tasks.setdefault(key, {"moves": 0})
        if state == "stuck": r.setdefault("since", now)
        if not _has_line(i.get("body") or ""):
            if not (cur := live(n)) or _has_line(cur["body"]): continue
            if not change(n, [], [], _with_line(_retire(cur["body"]), _script_line(cur, now), first=True)): continue
            i = by[n]
        if refused_permission:
            if not r.get("carded"):
                try: card(n, i.get("title") or ""); r["carded"] = True
                except Exception as e: log(f"stuck: #{n} owner card failed: {e!r:.120}")
            continue
        dated = due.due_of(i["body"])
        if dated and dated[1] <= now: passed.append((n, dated[0], due.due_line(i["body"]), r))

    new = [p for p in passed if p[3].get("told") != p[1]]
    if new and now - saved.get("sent_at", 0) >= LIST_EVERY_S:
        rows = "; ".join(f"#{n}" + (" (second new date refused)" if r.get("refused") else "") for n, _, _, r in passed)
        try:
            send(f"STUCK DECIDE (#6722): the day of {len(passed)} stuck tasks passed: {rows}. End each one today: release "
                 "(python3 tools/runner/unblock.py <n>; remove `later` first), name a blocker (`Blocked by: #n`), owner card, or close with the reason. "
                 "One new date is taken, a second is refused.")
        except OSError as e: log(f"stuck: the list was not sent: {e!r:.120}")
        else:
            saved["sent_at"] = now
            for n, text, line, r in passed: r.update(told=text, due=text, line=line)
    for key in [k for k in tasks if int(k) not in by]: del tasks[key]
    saved.update(orch=orch, tasks=tasks)
    Path(runs).mkdir(parents=True, exist_ok=True)
    atomic_io.write_text(Path(runs) / STUCK, json.dumps(saved, ensure_ascii=False))

# ---------- #6812: every new stop gets its line at once; a technical failure restarts once; the rest is one list after 15 minutes ----------
STOP_LINE = re.compile(r"^Stop: .*\(auto\)\s*$")
STOPS = "stops.json"                   # .runs/<n>/stops.json: the runner's own record of why task n stopped
STOP_LABELS = {"blocked", "stuck", "waiting-owner", "needs-orchestrator"}
RESTART_S, LIST_S = 5 * 60, 15 * 60
SAME_S = 10 * 60                       # a record or a comment this close to the stop is its reason; an older one belongs to an earlier stop
LOG_DAYS = 14
UNTOUCHED = {"keep-owner", "hold-owner-design"}      # with stuck_ladder.NEVER_NUMBERS (#796): on hold by the owner, not even a line
LEFT = {"task", "guard", "owner"}      # the line is all such a stop gets: it ends by its own rule
CAUSE = {"technical": "technical failure", "tests": "tests red", "conflict": "conflict", "review": "review points left", "guard": "guard or permission",
         "owner": "owner", "cap": "cap", "unknown": "the cause could not be read"}
TECH = (("silent session", re.compile(r"\b(?:worker|reviewer|tester|session)\b(?: session)? silent\b|no runner process|session dead twice", re.I)),
        ("name taken", re.compile(r"name_taken|already named", re.I)),
        ("no verdict line", re.compile(r"\b(?:gave )?no (?:VERDICT|RESULT|TEST):? line", re.I)),
        ("refused post", re.compile(r"\b(?:post|comment)\b[^.;\n]{0,30}\b(?:refused|not posted)\b", re.I)),
        ("head moved", re.compile(r"\bhead moved\b|\bmoved head\b", re.I)))
TESTS_RED = re.compile(r"\bCI red\b|CI check failed|TEST: FAIL|FIX tester|\btests? (?:are |is )?(?:red|failed|fail)\b", re.I)
CAP_HIT = re.compile(r"\bmodel starts?\b|\brun cap\b|\btoken ceiling\b|\bat the cap\b", re.I)
FIX_LEFT = re.compile(r"VERDICT: (?:FIX|RED)|\bstill red\b|\bno new commit\b", re.I)
STOP_COMMENT = re.compile(r"^Runner(?: blocked)?: ")

def stops_on(cfg):
    import stuck_ladder as SL
    return bool(SL.rules_of(cfg)["stops"])

def stop_kind(why):
    """The cause a stop's own text names: guard, tests, conflict, review, cap, technical or unknown. A guard or permission word wins: such a stop is never restarted.
    Not in a reviewer's FIX: its points may talk about guard code, and nothing was refused."""
    why = why or ""
    if not re.search(r"VERDICT: (?:FIX|RED)", why) and any(p.search(why) for k, p in AW.KINDS if k in ("guard", "permission")): return "guard"
    if TESTS_RED.search(why): return "tests"
    if re.search(r"\bconflict", why, re.I): return "conflict"
    if FIX_LEFT.search(why): return "review"
    if CAP_HIT.search(why): return "cap"
    return "technical" if tech_name(why) else "unknown"

def tech_name(why): return next((name for name, p in TECH if p.search(why or "")), "")

def _stops(n, runs):
    try: d = json.loads((Path(runs) / str(n) / STOPS).read_text(encoding="utf-8"))
    except (OSError, ValueError): d = []
    return [r for r in d if isinstance(r, dict)] if isinstance(d, list) else []

def _save_stops(n, runs, rows):
    p = Path(runs) / str(n) / STOPS
    p.parent.mkdir(parents=True, exist_ok=True)
    atomic_io.write_text(p, json.dumps(rows[-5:], ensure_ascii=False))

def note_stop(n, why, log, runs, now=None):
    """runner.block / block_stuck: why task n stopped and the end of its log, written before the labels. -> the kind."""
    kind = stop_kind(why)
    _save_stops(n, runs, _stops(n, runs) + [{"at": time.time() if now is None else now, "why": why[:300], "kind": kind, "log": (log or "")[-600:]}])
    return kind

def last_stop(n, runs):
    rows = _stops(n, runs)
    return rows[-1] if rows else None

def stop_over(n, runs):
    """Task n was restarted: its last record explains no later stop."""
    if rows := _stops(n, runs):
        rows[-1]["over"] = True; _save_stops(n, runs, rows)

def technical_run(n, runs):
    """The technical failures in a row that end the record, each within a day of the last one."""
    rows, out = _stops(n, runs), []
    for r in reversed(rows):
        if r.get("kind") != "technical" or rows[-1]["at"] - r["at"] > DAY_S: break
        out.insert(0, r)
    return out

def guard_stop(n, runs): return (last_stop(n, runs) or {}).get("kind") == "guard"

def no_restart(n, runs):
    """True when no script may start task n again: a guard or permission refusal, or a second technical failure (the orchestrator has it)."""
    return guard_stop(n, runs) or len(technical_run(n, runs)) >= 2

def _clock(t): return time.strftime("%Y-%m-%d %H:%M", time.localtime(t))

def _untouched(i):
    import stuck_ladder as SL
    if i["number"] in SL.NEVER_NUMBERS or BH.names(i) & UNTOUCHED: return True
    explicit = BH.BODY_HOLD.search(i.get("body") or "") or BH.comment_hold(i)
    return bool(explicit) and AW.held_kind({**i, "labels": []}) == "owner"

def _reason(i, since, runs):
    """-> (kind, name of the technical failure) from the runner's record of this stop, else from its comment."""
    r = last_stop(i["number"], runs)
    if r and not r.get("over") and abs(r["at"] - since) <= SAME_S: return r["kind"], tech_name(r["why"])
    for c in reversed(trust.only(i.get("comments") or [])):
        text, at = (c.get("body") or "").strip().split("\n")[0], BH.event_time(c.get("createdAt"))
        if at is None or abs(at - since) > SAME_S: continue
        if STOP_COMMENT.match(text) and (kind := stop_kind(text)) != "unknown": return kind, tech_name(text)
    return "unknown", ""

def _judge(i, row, by, runs, cards, capped):
    """-> (kind, detail) of a stopped task."""
    n, L = i["number"], BH.names(i)
    kind, name = _reason(i, row["since"], runs)
    if kind == "guard" or AW.refusal(i): return "guard", ""
    if blk := list(dict.fromkeys(named(i, by, BH.live_edges({**by, n: i})))): return "task", " and ".join(f"#{b}" for b in blk)
    if L & (OWNER_LABELS | {"waiting-owner"}) or n in (cards or ()) or AW.held_kind(i) in OWNER_KINDS: return "owner", ""
    if "parked-final" in L or capped(n): return "cap", ""
    if kind == "unknown" and row.get("kind") not in (None, *LEFT): return row["kind"], row.get("detail", "")      # cut comments: a cause that was read stays
    return kind, name

def _stop_line(i, row):
    kind, detail = row["kind"], row.get("detail", "")
    cause = f"waits for task {detail}" if kind == "task" else CAUSE[kind] + (f" ({detail})" if detail else "")
    step, who, until = f"Next: {ANY_STEP}", "the orchestrator", _clock(row["since"] + LIST_S)
    if kind == "task": step, who, until = "Next: released by itself when it closes", "the runner", f"{detail} closes"
    elif kind == "guard": step, until = "Next: " + AW.STEPS["permission" if AW.refusal(i) == "permission" else "guard"], "that step is done"
    elif kind == "owner": step, who, until = "Next: his answer or step", "the owner", "he answers"
    elif row.get("decided") == "parked": step, until = "Decision: it stays parked", "the orchestrator resets it"
    elif row.get("decided"):
        line = due.due_line(i.get("body") or ""); day = due.due_of(i.get("body"))[0]
        said = re.search(r"\(([^:()]{2,40}):\s*([^()]{1,120})", line)
        step, who, until = "Decision: " + (said[2].strip(" .;") if said else "it waits for its day"), said[1].strip() if said else who, day
    elif row.get("listed"): step, until = f"Next: on the orchestrator's list since {_clock(row['listed'])}: {ANY_STEP}", _clock(row["listed"] + DAY_S)
    elif kind == "technical" and not row.get("refused"): step, who, until = "Next: the same step restarts by itself, once", "the runner", _clock(row["since"] + RESTART_S)
    return f"Stop: {cause}. {step}. Who: {who}. Until: {until} (auto)"

def _put_stop(body, line):
    """The body with this line as its one Stop line ('' = with none)."""
    kept = "\n".join(ln for ln in body.split("\n") if not STOP_LINE.match(ln)).rstrip()
    return (kept + "\n\n" + line).lstrip("\n") if line else kept

def _ends_by_script(body):
    """A bare `Waits for #n` line as the `Blocked by` line auto_wait.release_waits ends."""
    return re.sub(r"(?m)^Waits for:? (#\d+(?:, #\d+)*)[ \t.]*$", r"Blocked by: \1", body)

def stop_pass(open_issues, read, edit, send, restart, runs, *, cards=frozenset(), capped=lambda n: False, confirmed=lambda n: False,
              now=None, log=lambda t: None, limit=EDITS_MAX, skip=frozenset()):
    """watchdog.auto_wait_pass, after stuck_pass. restart(issue) -> True (restarted), False (a cap or another rule refuses it) or None (not now).
    cards = the open owner cards (None = not known: nothing restarts). The stops that stood before the first pass are no new ones."""
    from task_class import HANDS_OFF_LABELS
    now = time.time() if now is None else now
    by = {i["number"]: {**i, "labels": sorted(BH.names(i))} for i in open_issues}
    saved, edits = _load(runs), 0
    first, rows, past = "stops" not in saved, saved.get("stops", {}), saved.get("stop_log", [])

    def end(key):
        row = rows.pop(key)
        if not row.get("old"): past.append([int(key), row.get("kind", "unknown"), row["since"], row.get("end", now)])

    def live(n):
        cur = read(n)
        return {**by[n], **cur, "labels": sorted(BH.names(cur)), "body": cur.get("body") or ""} if cur and BH.comments_read(cur) else None

    def write(n, body):
        nonlocal edits
        if n in skip or edits >= limit or not edit(n, [], [], body): return False
        edits += 1; return True

    def is_stop(i, row):
        L = set(i["labels"])
        if not trust.ok(i) or not NL.is_task(i) or BH.rolling(i) or "in-progress" in L or ("ready-for-agent" in L and not L & STOP_LABELS): return False
        if row: return bool(L & STOP_LABELS) or bool(L & {"later", "verifying"} and _decided(i, row["sig"], _signature(i, by), now))
        return bool(L & STOP_LABELS) and not AW.waits_for_day(i, now)

    def still_technical(cur, row):
        """The restart is decided again on the live task: the cached one may be a version old or lack its comments."""
        return (cur.get("state") == "OPEN" and is_stop(cur, row) and not _untouched(cur)
                and _judge(cur, row, by, runs, cards, capped)[0] == "technical")

    todo, again = [], []
    for n, i in sorted(by.items()):
        key = str(n); row = rows.get(key)
        if not is_stop(i, row):
            if row: end(key)
            if any(STOP_LINE.match(ln) for ln in (i.get("body") or "").split("\n")) and (cur := live(n)): write(n, _put_stop(cur["body"], ""))
            continue
        r = last_stop(n, runs)
        fresh = r if r and not r.get("over") and 0 <= now - r["at"] <= SAME_S else None
        if row and fresh and fresh["at"] > row["since"]: end(key); row = None      # it ran and stopped again between two passes
        if row and row.get("old"): continue
        if _untouched(i):
            if row: end(key)
            continue
        if not row:
            row = rows[key] = {"since": fresh["at"] if fresh else now, "sig": _signature(i, by), **({"old": True} if first else {})}
            if first: continue
            __import__("hygiene_flags").acted("stuck.stops", now=now, runs=runs, key=f"{n}-{int(row['since'])}")
        kind, detail = _judge(i, row, by, runs, cards, capped)
        if row.get("kind") in LEFT and kind != row["kind"]:      # that wait is over: what stands now is a stop of its own
            end(key); row = rows[key] = {"since": now, "sig": _signature(i, by)}
        row.update(kind=kind, detail=detail)
        if kind not in LEFT and not row.get("decided"):
            if confirmed(n): row["decided"] = "parked"
            elif due.due_of(i.get("body")) and _decided(i, row["sig"], _signature(i, by), now): row["decided"] = "day"
            if row.get("decided"): row.setdefault("end", now)
        todo.append((n, i, row))

    def line(n, i, row):
        want = _stop_line(i, row)
        if want in (i.get("body") or "").split("\n"): return True
        if not (cur := live(n)): return False
        body = _put_stop(_ends_by_script(cur["body"]) if row["kind"] == "task" else cur["body"], want)
        if body != cur["body"] and not write(n, body): return False
        by[n] = {**i, "body": body}; log(f"stop: #{n} {want}")
        return True

    for n, i, row in todo:
        written = row.get("line")
        ok = line(n, i, row)
        row["line"] = bool(written or ok)
        if row["kind"] in LEFT:
            if ok: row.setdefault("end", now)
            continue
        if row["kind"] != "technical" or row.get("decided") or row.get("listed") or row.get("refused") or not written: continue
        if len(technical_run(n, runs)) >= 2: again.append((n, row)); continue
        if set(i["labels"]) & HANDS_OFF_LABELS or not technical_run(n, runs): row["refused"] = True; continue      # with no record of its own a restart could not be counted
        if cards is None or n in skip or not (cur := live(n)) or not still_technical(cur, row): continue
        got = restart(cur)
        if got: row["end"] = now; end(str(n)); log(f"stop: #{n} restarted once ({row['detail']})")
        elif got is False: row["refused"] = True

    if again:
        say = lambda r: f"{_clock(r['at'])} {r['why']} | log: {' / '.join((r.get('log') or 'none kept').split(chr(10)))}"
        try: send("STOPPED AGAIN (#6812): a second technical failure, no script restarts it. "
                  + " ;; ".join(f"#{n}: first {say(t[-2])} ;; second {say(t[-1])} ;; whole log: .runs/{n}/run.log" for n, _ in again for t in [technical_run(n, runs)])
                  + f". For each: {ANY_STEP}.")
        except OSError as e: log(f"stop: the second failures were not sent: {e!r:.120}")
        else:
            for n, row in again: row["listed"] = now
    told = {n for n, _ in again}
    waiting = [(n, i, row) for n, i, row in todo if str(n) in rows and n not in told and row["kind"] not in LEFT and not row.get("decided") and not row.get("listed")]
    if any(now - row["since"] >= LIST_S for _, _, row in waiting):      # all that wait now, the younger ones too: no second wake for them
        due_now = [(n, row) for n, _, row in waiting if row["kind"] != "technical" or row.get("refused") or now - row["since"] >= LIST_S]
        try:
            send(f"STOPPED (#6812): {len(due_now)} stopped tasks with no action yet: "
                 + "; ".join(f"#{n} {CAUSE[row['kind']]} ({int((now - row['since']) // 60)} min)" for n, row in due_now)
                 + f". End each one: {ANY_STEP} (python3 tools/runner/unblock.py <n> releases); a `Due: <time> (<who>: <step>)` line counts as your decision.")
        except OSError as e: log(f"stop: the list was not sent: {e!r:.120}")
        else:
            for _, row in due_now: row["listed"] = now
    for n, i, row in todo:
        if row.get("listed") == now and str(n) in rows: line(n, by[n], row)
    for key in [k for k in rows if int(k) not in by]: end(key)
    saved.update(stops=rows, stop_log=[r for r in past if now - r[2] < LOG_DAYS * DAY_S])
    Path(runs).mkdir(parents=True, exist_ok=True)
    atomic_io.write_text(Path(runs) / STUCK, json.dumps(saved, ensure_ascii=False))

def stop_numbers(runs, now=None):
    """-> one line per day: the new stops by cause, how many passed 15 minutes with no action, the longest. An action: the line of a wait, guard or owner stop; else a restart, a decision or a release."""
    now = time.time() if now is None else now
    saved, days = _load(runs), {}
    open_rows = [[int(n), r.get("kind", "unknown"), r["since"], r.get("end", now)] for n, r in saved.get("stops", {}).items() if not r.get("old")]
    for _, kind, since, till in saved.get("stop_log", []) + open_rows:
        days.setdefault(_clock(since)[:10], []).append((kind, till - since))
    out = []
    for day, got in sorted(days.items()):
        kinds = [k for k, _ in got]
        by_kind = ", ".join(f"{k} {kinds.count(k)}" for k in ("technical", "tests", "conflict", "review", "cap", "unknown", "task", "guard", "owner") if k in kinds)
        out.append(f"{day}: {len(got)} stops ({by_kind}); {sum(s > LIST_S for _, s in got)} passed 15 minutes with no action; longest {int(max(s for _, s in got) // 60)} min")
    return out

def counts(issues):
    return {s: sum(s in BH.names(i) for i in issues) for s in ("blocked", *NL.WAIT_STATES)}

def _text(c): return ", ".join(f"{k} {v}" for k, v in c.items())

def once(open_issues, read, edit, runs, active_prs=frozenset(), check=False, say=print):
    """The one-time relabel. check: only say what would change. -> the numbers."""
    after = {i["number"]: {**i, "labels": sorted(BH.names(i))} for i in open_issues}
    before, rows = counts(after.values()), []

    def keep(row):
        rows.append(row)
        if not check: atomic_io.write_text(Path(runs) / UNDO, json.dumps(rows, ensure_ascii=False))

    def apply(n, add, remove, body):
        if not check and not edit(n, add, remove, body): return False
        after[n]["labels"] = sorted((set(after[n]["labels"]) - set(remove)) | set(add))
        return True

    if not check: Path(runs).mkdir(parents=True, exist_ok=True)
    done = tick(open_issues, read, apply, active_prs, limit=len(after), record=keep, log=say if check else lambda t: None)
    say(f"{'would change' if check else 'changed'} {len(done)} tasks; before: {_text(before)}; after: {_text(counts(after.values()))}")
    return done

def undo(read, edit, runs, say=print):
    """Put back what once() changed. A body somebody changed since stays."""
    try: rows = json.loads((Path(runs) / UNDO).read_text(encoding="utf-8"))
    except (OSError, ValueError): say("nothing to undo"); return []
    done = []
    for row in rows:
        live = read(row["n"])
        if not live: continue
        body = row["old"] if row["new"] is not None and (live.get("body") or "").strip() == row["new"].strip() else None
        if edit(row["n"], row["removed"], row["added"], body): done.append(row["n"])
    say(f"undone {len(done)} of {len(rows)}")
    return done

def main(argv):
    if argv not in ([], ["--check"], ["--undo"], ["--stops"]):
        print(__doc__); return 2
    import runner as R, startup, tempfile
    if argv == ["--stops"]:
        print("\n".join(stop_numbers(R.RUNS)) or "no stops recorded yet"); return 0

    def read(n):
        rc, out = R.gh("issue", "view", str(n), "--json", "state,body,labels,title,comments,author")
        try: return json.loads(out) if rc == 0 else None
        except ValueError: return None

    def edit(n, add, remove, body):
        args = ["issue", "edit", str(n)] + [x for a in add for x in ("--add-label", a)] + [x for a in remove for x in ("--remove-label", a)]
        for a in add:
            if a in COLORS: R.gh("label", "create", a, "--color", COLORS[a], "--description", ABOUT[a], "--force")
        if body is None: return R.gh(*args)[0] == 0
        with tempfile.TemporaryDirectory(prefix="relabel-") as d:
            f = Path(d) / "body.md"; f.write_text(body, encoding="utf-8", newline="\n")
            return R.gh(*args, "--body-file", str(f))[0] == 0

    if argv == ["--undo"]:
        undo(read, edit, R.RUNS); return 0
    c = startup._cache()
    if not c or not c.get("open_complete"):
        print("the open list is not complete in the GitHub cache: try again after the next watchdog tick"); return 1
    import ready_hold
    found, unknown = recall(c, R.RUNS, lambda n: merge_time(R, n), time.time(), limit=len(c.get("open", [])))
    issues, _ = BH.with_readings(c, found, unknown)
    once(issues, read, edit, R.RUNS, ready_hold.open_pr_issues(c.get("prs")) | ready_hold.open_pr_issues(ready_hold.game_prs(c)), check=argv == ["--check"])
    return 0

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
