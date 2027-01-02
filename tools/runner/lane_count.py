"""#2597 one true working-lane count. N = issues in progress (local and cloud lanes alike, `manual` hand work excluded), M = the governor's allowed number
(the same one governor.log uses; `stop` = 0). `python tools/runner/startup.py state` prints `lanes: working N (#a, #b), allowed M`.
The watchdog calls tick() every minute: ONE log line (N, M, limiting factor, ready count); N > M = WARN over
the cap (at once; #3373: the under-use warning is folded into the one idle alarm, idle_kind.check); it raises ONE standing alarm to the orchestrator (LANES-COUNT, which owns it until N == M or it names the blocker) and writes one log line; #3374: told once per change of state (kind or limiting factor), no repeat;
N == M (or no ready work left) clears it with one log line. Pure functions apart from tick(); never raise."""
import no_lane as NL
import trust
import atomic_io as AW   # #5692
import json, os
from pathlib import Path
import idle_kind
from prio_ladder import STOPPERS


STALE_WAIT_S = 600                # #2977: a run waiting for a fix lane waits this long for an unread lane count, then goes (a broken read never holds a fix for ever)
FIX_LOCK_S = 7200                 # same limit as fixlock.LIMIT_S (fix_lock_minutes 120): a older lock is a dead round

EXPRESS_LABELS = ("express", "P0", "fast-path")      # #4104: the work that runs above the lane cap (#5177: the panel reads this one copy)

def pr_heads(prs):
    """#2711: {issue: head sha} of the open PRs (`prs` = the gh cache's PR list; issues named in the body by the runner's one rule, runner.pr_issues, #5244), one helper for startup and watchdog."""
    if prs is None: return None          # #2977: the PR list was not read = unknown (fix_rounds then keeps counting by lock age)
    try: from runner import pr_issues
    except Exception: return None        # no runner module = unknown too (counted never raises)
    h = {}
    for p in prs:
        if p.get("state") == "OPEN" and p.get("headRefOid"):
            for n in pr_issues(p.get("body")): h[n] = p["headRefOid"]
    return h

HAND_SEND_S = 7200                # #4124: a cloud session that got a message by hand counts as working at most this long (no RESULT ever = a dead session)

def issue_of_session(runs, session):
    """#4124: the issue whose worker session is `session` (.runs/<n>/remote.json, written by the run that started it), or None. Never raises."""
    try:
        for f in Path(runs).glob("*/remote.json"):
            try:
                if json.loads(f.read_text(encoding="utf-8")).get("session") == session and f.parent.name.isdigit(): return int(f.parent.name)
            except (OSError, ValueError): continue
    except OSError: pass
    return None

def note_send(runs, n, now):
    """#4124: a message went to the cloud session of issue n (remote.send, from the runner or by hand): it works again until its RESULT (sweep_hand_sends) or HAND_SEND_S.
    .runs/handsend/<n>.json = {"at"}. Never raises."""
    try:
        from atomic_io import write_text
        p = Path(runs) / "handsend" / f"{int(n)}.json"; p.parent.mkdir(parents=True, exist_ok=True); write_text(p, json.dumps({"at": now}))
    except Exception: pass

def hand_sends(runs, now, limit_s=HAND_SEND_S):
    """#4124: {issue: sent_at} of the cloud sessions that got a message within limit_s and have not ended (marks older than that are deleted). Never raises."""
    out = {}
    try:
        for f in (Path(runs) / "handsend").glob("*.json"):
            try: at = float(json.loads(f.read_text(encoding="utf-8")).get("at") or 0); n = int(f.stem)
            except (OSError, ValueError): continue
            if 0 <= now - at <= limit_s: out[n] = at
            elif now - at > limit_s: f.unlink(missing_ok=True)
    except OSError: pass
    return out

def sweep_hand_sends(runs, now, comments_of):
    """#4124: a hand-sent session stops counting when its RESULT line is out. comments_of(n) -> [{"body", "createdAt" (ISO UTC)}] or None (unreadable: keeps counting).
    A RESULT written after the message ends it; an older one is another run's. -> the issues dropped. Never raises."""
    import datetime
    gone = []
    for n, at in sorted(hand_sends(runs, now).items()):
        try:
            cs = comments_of(n)
            if cs is None: continue
            cs = trust.only(cs)                                                        # #5924: the repo is public
            since = datetime.datetime.fromtimestamp(at, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            if any(c.get("createdAt", "") >= since and any(l.strip().startswith("RESULT:") for l in (c.get("body") or "").splitlines()) for c in cs):
                (Path(runs) / "handsend" / f"{n}.json").unlink(missing_ok=True); gone.append(n)
        except Exception: continue
    return gone

def sweep_fix_locks(runs, now, comments_of):
    """#4704: a started fix lock ends when a RESULT line was posted after the lock's `at` (the round is over even when the PR head did not move).
    comments_of(n) -> [{"body", "createdAt"}] or None (unreadable: keeps counting). The lock file is deleted. -> sorted issues dropped. Never raises."""
    import datetime
    gone = set()
    try:
        for f in sorted((Path(runs) / "fixlock").glob("*.json")):
            try:
                d = json.loads(f.read_text(encoding="utf-8")); at = float(d.get("at", 0) or 0); n = int(f.name.split("-", 1)[0])
                if d.get("started") is not True: continue
                cs = comments_of(n)
                if cs is None: continue
                cs = trust.only(cs)                                                    # #5924
                since = datetime.datetime.fromtimestamp(at, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                if any(c.get("createdAt", "") >= since and any(l.strip().startswith("RESULT:") for l in (c.get("body") or "").splitlines()) for c in cs):
                    f.unlink(missing_ok=True); gone.add(n)
                    for c in (Path(runs) / "fixlock" / "pr").glob("*.json"):      # #5913: its shared-PR claim is no running round any more
                        cd = json.loads(c.read_text(encoding="utf-8"))
                        if cd.get("n") == n: c.write_text(json.dumps({**cd, "open": False}), encoding="utf-8")
            except Exception: continue
    except Exception: pass
    return sorted(gone)

def fix_rounds(runs, now, limit_s=FIX_LOCK_S, heads=None, issues=None):
    """#2668: issue numbers with a live cloud fix round (one .runs/fixlock/<n>-<head>.json younger than the lock limit; `runner.py --cloud-fix` has no in-progress label).
    #2711: a round is over, not a lane, when the PR head moved past the locked head (`heads` = {issue: current PR head sha}; an issue not in it = unknown = still counts)
    (a `nohead` lock never counts as moved).
    #2977: with `heads` known (a dict, not None) an issue with NO open PR in it has a merged / closed PR: its round is over too (a leftover lock is no lane);
    heads None = the PR list was not read = unknown = the lock age alone decides.
    #5145: `issues` (open issues, label names) given: a hand-send mark of a parked task (`blocked`) is ignored (kept on disk: unparked, it counts again)."""
    out = set()
    try:
        for f in (Path(runs) / "fixlock").glob("*.json"):
            try:
                d = json.loads(f.read_text(encoding="utf-8")); at = float(d.get("at", 0) or 0); n = int(f.name.split("-", 1)[0])
            except (OSError, ValueError): continue
            if d.get("started") is False: continue                                    # #3137: a lock whose cloud session never started is no lane
            if now - at > limit_s: continue
            h = (heads or {}).get(n)
            key = f.stem.split("-", 1)[1]
            if heads is not None and not h: continue                                  # #2977: no open PR left: the round is over
            if h and key != "nohead" and not h.startswith(key): continue          # head moved on: the round is over
            out.add(n)
    except OSError: pass
    parked = {i["number"] for i in issues or () if NL.held(i["labels"])}      # #5145: a parked task runs nothing
    return out | (set(hand_sends(runs, now)) - parked)             # #4124: a message sent by hand to a cloud worker is a fix round in effect: it works until its RESULT

def run_alive(runs, n):
    """#2977: True while the runner process of issue n is alive: it holds .runs/issue-<n>.lock (first line = its pid) for the whole run, review and fix rounds included.
    Never raises; the pid is checked with procs.alive (#5318), never the lock age."""
    try:
        pid = int((Path(runs) / f"issue-{n}.lock").read_text(encoding="utf-8").split("\n")[0].strip())
    except (OSError, ValueError): return False
    return __import__("procs").alive(pid)

def finished(runs, n):
    """#2668: True when issue n's worker output (.runs/<n>/worker1.out) ends in a RESULT: DONE / STUCK line and the run is in no fix / review stage (.runs/stage-<n>):
    the lane is over, the label may lag behind (merged PR, runner waiting). #2977: but never while the run's process is alive (run_alive): between two stages
    (review over, fix round not yet started) there is no stage file, yet the run still has a stage to run and keeps its lane. Never raises.
    #3574: nor while a new pick of n waits in the poller's queue: the RESULT line is the earlier run's (the new run deletes it only when it begins)."""
    runs = Path(runs)
    if __import__("lanes").is_queued(runs, n): return False
    try:
        if (runs / f"stage-{n}").read_text(encoding="utf-8").strip() in ("review", "fix"): return False
    except OSError: pass
    try:
        res = [l.strip() for l in (runs / str(n) / "worker1.out").read_text(encoding="utf-8", errors="replace").splitlines() if l.strip().startswith("RESULT:")]
    except OSError: return False
    return bool(res) and res[-1].startswith(("RESULT: DONE", "RESULT: STUCK")) and not run_alive(runs, n)

def working(issues, off_lane=None, canary_slot=False, extra=None, finished=None):
    """-> sorted numbers of the lanes really working, by the runner's own rule (#2597 review): in-progress (local and cloud), not `manual`, not the canary
    when it has its own slot (#910), not a run that holds no lane (`off_lane(n)`: waits for a core slot, sits past review PASS, API-credit review).
    #2668: `extra` = issues with a live cloud fix round: counted even without the label and even off lane (the fix holds a lane again); `finished(n)` = the worker's
    RESULT line is out: no lane."""
    off, fin = off_lane or (lambda n: False), finished or (lambda n: False)
    extra = set(extra or ())
    return sorted(i["number"] for i in issues or [] if not NL.no_lane(i["labels"]) and not (canary_slot and "canary" in i["labels"])
                  and (i["number"] in extra or ("in-progress" in i["labels"] and not off(i["number"]) and not fin(i["number"]))))

def hand_started(issues, stale=()):
    """#3311: hand-started and express runs (label `manual` + `in-progress`, e.g. owner-task) hold a lane's worth of burn; the lane line ignores them, the governor's running figure counts them.
    #4860: `stale` = owner workers whose owner-task tab is gone (stale_owner): nothing runs, no lane held."""
    st = set(stale or ())
    return sorted(i["number"] for i in issues or [] if NL.no_lane(i["labels"]) and "in-progress" in i["labels"] and not NL.held(i["labels"])      # #3655: a parked run (blocked + manual, e.g. at its start limit) runs nothing: it is not counted as running
                  and i["number"] not in st)

def holders(issues, runs, now, off=None, canary_slot=False, fx=(), fin=None):
    """#3574: THE issues that hold a lane, for the pass (what it starts, what it logs as busy and free) and for health C1: the working count (working(): off-lane and finished
    runs hold none, a live fix round `fx` does) plus the hand-started runs, which fill the cap too (#3655). -> sorted numbers."""
    fx, off, fin = set(fx or ()), off or (lambda n: False), fin or (lambda n: False)
    gone = lambda n: n not in fx and (off(n) or fin(n))
    return sorted(set(working(issues, gone, canary_slot, fx)) | {n for n in hand_started(issues, stale_owner(runs, now)) if not gone(n)})

START_TRACK_S = 1800              # #3574: a started run is followed this long; after that it has really worked

def note_started(runs, n, now):
    """#3574: a pass starts issue n (.runs/passstart/<n>.json): until it is named by started_gone or START_TRACK_S old, the pass log says when it holds no lane. Never raises."""
    try:
        p = Path(runs) / "passstart" / f"{int(n)}.json"; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps({"at": now}), encoding="utf-8")
    except OSError: pass

def note_end(runs, n, res):
    """#3574: the run of issue n ended with `res` (runner.process): kept beside its start mark, when a pass started it. A second start refused by the live first run
    (SKIPPED) is no end. -> res. Never raises."""
    try:
        p = Path(runs) / "passstart" / f"{int(n)}.json"
        if res and not str(res).startswith("SKIPPED") and p.exists():
            p.write_text(json.dumps({**json.loads(p.read_text(encoding="utf-8")), "end": " ".join(str(res).split())[:160]}), encoding="utf-8")
    except (OSError, ValueError, TypeError): pass
    return res

def started_gone(runs, issues, now, off=None):
    """#3574: {issue: why} of the runs a pass started that hold no lane now: 'ended (<result>)', 'off lane ...' or 'no end on record ...' (label gone, not queued, no live
    process). Each is told once (its mark is deleted). `issues` = open issues with label names, this pass's own starts labelled in-progress. Never raises."""
    out, off = {}, off or (lambda n: False)
    lab = {i["number"]: i["labels"] for i in issues or []}
    for f in sorted((Path(runs) / "passstart").glob("*.json")):
        try:
            n, d = int(f.stem), json.loads(f.read_text(encoding="utf-8"))
            if d.get("end"): out[n] = f"ended ({d['end']})"
            elif off(n): out[n] = "off lane (waits past review PASS or for a core slot)"
            elif "in-progress" not in lab.get(n, ()) and not __import__("lanes").is_queued(runs, n) and not run_alive(runs, n): out[n] = "no end on record (label gone, not queued, no live process)"
            if n in out or now - float(d.get("at") or 0) > START_TRACK_S: f.unlink(missing_ok=True)
        except (OSError, ValueError, TypeError, AttributeError): continue
    return out

STALE_MAX_AGE_S = 600

def stale_owner(runs, now, max_age_s=STALE_MAX_AGE_S):
    """#4860: the owner workers the watchdog found stale (OWNER-WORKER-STALE: still open, herdr tab owner-task-<n> gone), read from its .runs/owner_task.json.
    An old or unreadable record = no evidence = empty set (they are counted, as before)."""
    try: d = json.loads((Path(runs) / "owner_task.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return set()
    if not isinstance(d, dict) or now - float(d.get("at") or 0) > max_age_s: return set()
    out = {a.get("issue") for a in d.get("alarms") or [] if isinstance(a, dict) and a.get("kind") == "stale" and isinstance(a.get("issue"), int)}
    return out | {w["issue"] for w in d.get("workers") or [] if isinstance(w, dict) and w.get("state") in ("gone", "resumed") and isinstance(w.get("issue"), int)}      # #5068: the state itself says it: a resumed worker raises no stale alarm

def owner_running(issues, runs, now, nums):
    """#4136: the owner's own running work OUTSIDE `nums` (the counted workers), by the workers tile's rule: an open `owner-worker` issue (in-progress or not) unless it is
    blocked, waiting for the owner, stale or recorded in a state that is no work going on; `owner-now` / hand work counts while `in-progress` and not blocked or waiting."""
    try: d = json.loads((Path(runs) / "owner_task.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    fresh = isinstance(d, dict) and now - float(d.get("at") or 0) <= STALE_MAX_AGE_S
    state = {w.get("issue"): w.get("state") for w in (d.get("workers") or [] if fresh else []) if isinstance(w, dict)}
    stale, out = stale_owner(runs, now), []
    for i in issues or []:
        n, lab = i["number"], set(i["labels"])
        if n in set(nums or []) or lab & (NL.HELD | {"ready-for-human"}): continue
        if "owner-worker" in lab: run = n not in stale and (state.get(n) or "running") == "running"
        else: run = "in-progress" in lab and bool(lab & ({"owner-now"} | NL.NO_LANE))
        if run: out.append(n)
    return sorted(out)

def hand_text(nums):
    """#4860: the words the NO-START reason and the lanes line use for the hand-started runs that hold lanes."""
    return f"{len(nums)} hand-started worker{'s hold' if len(nums) != 1 else ' holds'} the lanes ({' '.join('#%d' % n for n in nums)})"

def busy_kinds(nums, issues, runs, now, heads=None):
    """#3643, pure: [(issue, kind)] of the busy lanes `nums`: 'fix round' (live cloud fix round), 'owner worker' (manual + in-progress), else 'lane'."""
    fx = set(fix_rounds(runs, now, heads=heads, issues=issues)); hand = set(hand_started(issues, stale_owner(runs, now)))
    return [(n, "fix round" if n in fx else "owner worker" if n in hand else "lane") for n in sorted(nums)]

def cloud_nums(runs, nums, fix=()):
    """#2961: which of the working lanes `nums` are cloud workers: the run's own record `.runs/<n>/where` == `remote` (runner.where_of / remote.where; the runner never
    puts a `cloud` label on its runs), or a live cloud fix round (`fix` = fix_rounds). The ONE place the log line, working.json and the journal read."""
    out = []
    for n in nums:
        try: w = (Path(runs) / str(n) / "where").read_text(encoding="utf-8").strip()
        except OSError: w = ""
        if w == "remote" or n in set(fix or ()): out.append(n)
    return out

def split(runs, nums, fix=()):
    """#2614, #2961: (local, cloud) counts of the working lanes, cloud by cloud_nums()."""
    c = len(cloud_nums(runs, nums, fix))
    return len(nums) - c, c

WORKING_MAX_AGE_S = 300

def write_working(runs, now, nums=None, local=0, cloud=0, ready=None, held=None, full=False, express=0, express_lanes=0):
    """#2614: the one count, in .runs/working.json (nums None = unknown: poller down). Governor log, over-cap alarm and panel read it.
    #3397: also the can-start list the lane line counted (`ready` = the startable numbers, `held` = {owner: [n], core: [n]}): board.build() reads the working AND the can-start
    number from here, so the lane line, board.json and the console cannot count them three ways."""
    rec = {"at": now, "unknown": True} if nums is None else {"at": now, "n": len(nums), "local": local, "cloud": cloud, "labels": list(nums)}
    if nums is not None and express_lanes: rec["express"], rec["express_lanes"] = express, express_lanes      # #6440: express runs sit beside the normal lanes (fix_room)
    if nums is not None and ready is not None: rec["ready"] = len(ready); rec["ready_nums"] = sorted(ready); rec["held"] = {k: sorted(v) for k, v in (held or {}).items()}
    try:
        f = Path(runs) / "working.json"
        try: old = json.loads(f.read_text(encoding="utf-8")).get("full_at", 0)
        except (OSError, ValueError, AttributeError): old = 0
        over = full or (nums is not None and ready is not None and not ready)      # #5263: also a minute with nothing startable
        rec["full_at"] = now if over else old      # #3626: the last minute that ended an idle episode (every allowed lane busy, or nothing startable)
        AW.write_text(f, json.dumps(rec))
    except OSError: pass

def full_at(runs):
    """#3626, #5263: epoch of the last lane-line minute with every allowed lane busy or nothing startable (0 = never / unreadable)."""
    try: return float(json.loads((Path(runs) / "working.json").read_text(encoding="utf-8")).get("full_at") or 0)
    except (OSError, ValueError, TypeError, AttributeError): return 0.0

def read_working(runs, now):
    """-> the last written count, or None when unknown / stale (older than WORKING_MAX_AGE_S)."""
    try: r = json.loads((Path(runs) / "working.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return None
    if r.get("unknown") or now - r.get("at", 0) > WORKING_MAX_AGE_S: return None
    return r

def running_for_governor(runs, now, fallback_n, issues=None):
    """#2614: what governor.tick / over_alarm get as `running`: the working count (reviewers and CI excluded).
    #3273: when working.json is unknown / stale, count the in-progress issues (`issues` = the gh cache's open issues with label names) instead of falling to 0;
    only with no issues either, the old figure."""
    r = read_working(runs, now); hand = hand_started(issues, stale_owner(runs, now))      # #3311: hand-started / express runs count (the figure was 1 while 6 ran)
    if r: return {"n": r["n"] + len([h for h in hand if h not in r["labels"]]), "labels": list(r["labels"]) + [h for h in hand if h not in r["labels"]]}
    if issues is not None:
        nums = sorted(set(working(issues)) | set(hand))
        return {"n": len(nums), "labels": nums}
    return {"n": fallback_n, "labels": []}

RECENT_START_S = 360              # #3273: a start in the last 6 min = the lane count may lag: no STARVED alarm

def started_recent(runs, now, limit_s=RECENT_START_S):
    """#3626: the issues with a `start` event in .runs/stats.jsonl within limit_s: the start event is written the moment a run starts, before the lock file or the
    in-progress label are readable by the watchdog, so a start seconds before an alarm counts. Reads only the tail of the file. Never raises."""
    try:
        with open(Path(runs) / "stats.jsonl", "rb") as f:
            f.seek(0, 2); f.seek(max(0, f.tell() - 65536)); tail = f.read().decode("utf-8", "replace")
        out = set()
        for line in tail.splitlines():
            try: e = json.loads(line)
            except ValueError: continue
            if isinstance(e, dict) and e.get("event") == "start" and 0 <= now - float(e.get("ts") or 0) < limit_s: out.add(int(e["issue"]))
        return out
    except (OSError, ValueError, TypeError, KeyError): return set()

def recent_start(runs, now, limit_s=RECENT_START_S):
    """#3273: True when a run started within limit_s (newest .runs/issue-<n>.lock mtime, or, #3626, a `start` event in stats.jsonl). Never raises."""
    try:
        if any(now - f.stat().st_mtime < limit_s for f in Path(runs).glob("issue-*.lock")): return True
    except OSError: pass
    return bool(started_recent(runs, now, limit_s))

def exempt_kind(labels):
    """#3998, #3766: THE one exempt rule (runner.exempt_labels calls it): why a run starts at once outside the normal cap, or None. The kinds: 'canary' (own slot), 'fast-path'
    (fast_ok: label fast-path / owner-now, no game/core label; own slot), 'express' (label express, or P0), 'owner-order' (the owner's own order)."""
    import fast_path
    l = set(labels or ())
    if "canary" in l: return "canary"
    if fast_path.is_fast(l) and fast_path.in_scope_labels(l): return "fast-path"
    if "express" in l or "P0" in l: return "express"
    if "owner-order" in l: return "owner-order"
    return None

def exempt_split(issues, nums, express_limit, fast_limit):
    """#3998: {kind: how many of the working runs `nums` are outside the cap}, each kind with the limit the runner applies: express / P0 at most `express_limit` (config express_lanes,
    same rule as governor.extra_in_use, #2461), fast-path at most `fast_limit` (config fast_lanes: its own slot), the canary none (it is taken out of the count by its own slot already),
    the owner's order has no lane limit of its own. A kind with 0 is left out."""
    lab = {i["number"]: i["labels"] for i in issues or []}
    cnt = {}
    for n in nums or []:
        k = exempt_kind(lab.get(n, []))
        if k: cnt[k] = cnt.get(k, 0) + 1
    lim = {"express": int(express_limit or 0), "fast-path": int(fast_limit or 0), "canary": 0}
    return {k: min(v, lim.get(k, v)) for k, v in cnt.items() if min(v, lim.get(k, v)) > 0}

def express_extra(issues, nums, express_limit):
    """Express / P0 runs may go above allowed by at most `express_limit` lanes (same rule as governor.extra_in_use, #2461)."""
    return exempt_split(issues, nums, express_limit, 0).get("express", 0)

def express_held(issues, nums, express_limit, fast_limit):
    """#6440: how many of the working runs `nums` sit in an express lane: label express only (a P0 without it holds a normal lane, as in pass_choice), not the fast
    path's own slot; at most `express_limit`."""
    lab = {i["number"]: i["labels"] for i in issues or []}
    n = sum("express" in lab.get(x, []) and not (fast_limit and exempt_kind(lab[x]) == "fast-path") for x in nums or [])
    return min(n, int(express_limit or 0))

def ready_nums(issues, sp=None):
    """#3397: the numbers `ready` counts. With a ready_hold split `sp` only the startable issues (held ones are not ready work)."""
    if sp is not None: return sorted(sp.get("startable", []))
    return sorted(i["number"] for i in issues or [] if "ready-for-agent" in i["labels"] and not ({"in-progress"} | NL.HELD | NL.NO_LANE) & set(i["labels"]))

def ready(issues, sp=None):
    """#2752: with a ready_hold split `sp` only the startable issues count (held ones are not ready work)."""
    return len(ready_nums(issues, sp))

def allowed_of(gv):
    return 0 if gv.get("stop") else int(gv.get("lanes") or 0)

def plan(gv, nums, extra=0):
    """#2599: THE one answer the panel and `startup.py state` both read: working N, allowed M (stop = 0), warn when N differs from M (express lanes above M count as allowed)."""
    n, m = len(nums), allowed_of(gv or {})
    return {"working": n, "allowed": m, "warn": n != m and not (n > m and n <= m + extra), "stop": bool((gv or {}).get("stop"))}

def outside_text(parts):
    """#3998: 'outside the cap: 2 (1 owner-order, 1 fast-path)' for the lane line ('' when none)."""
    return f"outside the cap: {sum(parts.values())} ({', '.join(f'{v} {k}' for k, v in sorted(parts.items()))})" if parts else ""

def state_line(nums, allowed, extra=0, ready=None, parts=None):
    """#3643: `ready` = the startable count (ready_nums with a ready_hold split), the same number the lane line and the lanes alarm use; None = not shown."""
    return f"lanes: working {len(nums)} ({', '.join('#%d' % n for n in nums) or 'none'}), allowed {allowed}" + (f" ({outside_text(parts)})" if extra and parts else f" (+{extra} express)" if extra else "") + ("" if ready is None else f", {ready} startable")

def factor(gv, n_ready, poller_ok, paused="", blocker="", working=None):
    """Pure: the plain limiting factor. #3373: the kind comes from idle_kind.classify (the ONE function the console and the scoreboard read too); this only turns the kind
    into the lane-line words. poller down first (no kind), then: C 'no ready work', E 'cloud starts paused', A (0 workers, a lane allowed) 'lanes free, nothing started: <blocker>',
    1..M-1 workers 'lanes free: N of M working' (+ blocker), and for a full allowance (working >= M) or 0 lanes (B) the governor words: CI gate, day limit, governor.
    `working` None (count unknown) = the governor words, as before. Neither A nor the partial case ever names the governor, the CI gate or the day limit."""
    if not poller_ok: return "poller down"
    m = allowed_of(gv or {})
    k = idle_kind.classify(0 if working is None else working, m, n_ready, paused=paused, blocker=blocker, gov_why=str((gv or {}).get("why") or ""))["kind"]
    if working is None and k in ("A", "B"): k = "unknown"      # C and E do not depend on the worker count; with it unknown only the governor words are left
    if k == "C": return "no ready work"
    if k == "E": return "cloud starts paused"
    bl = f": {blocker}" if blocker else ""
    if k == "A": return "lanes free, nothing started" + bl
    if k == "working" and working < m: return f"lanes free: {working} of {m} working" + bl
    cg = (gv or {}).get("ci_gate") or {}
    if cg.get("reason") and "CI gate" in str((gv or {}).get("why")): return "CI gate: " + str(cg["reason"])      # only when the gate really lowered the lanes (ci_gate.apply writes it on every pass)
    a = (gv or {}).get("auto") or {}
    if isinstance(a, dict) and a.get("room", 1) is not None and a.get("room", 1) <= 0: return "day limit used"
    return "governor: " + str((gv or {}).get("rule") or (gv or {}).get("why") or "?")[:120] + (f"; runner pass: {blocker}" if blocker else "")      # #4098: the idle alarm names the pass's own blocker

def stale_extra(runs, nums, gv, exempt=0):
    """#5590: while the usage reading is stale the allowance drops to the floor, and the governor gates only new starts: the runs started before `stale_since`
    finish. -> len(nums) when every other run fits the `exempt` slots (no over-cap alarm), else 0. A run with no start on record counts as new."""
    since = (gv or {}).get("stale_since")
    if not since or not nums: return 0
    import stats
    started = {e.get("issue"): e.get("ts") for e in stats.read_events(Path(runs) / "stats.jsonl") if e.get("event") == "start"}
    new = [n for n in nums if not (started.get(n) is not None and started[n] < since)]
    return len(nums) if len(new) <= exempt else 0

def check(st, n, m, n_ready, why, now, extra=0):
    """Pure: -> (event or None, state). event = {"kind": over|clear, "text"}. over: N>M at once. #3373: the under-use warning (N<M with ready work) is gone: the ONE idle
    alarm is idle_kind.check (watchdog idle_tick)."""
    st = dict(st or {}); kind = st.get("kind")
    base = f"working {n}, allowed {m}"
    if n > m + extra: want = "over"
    else: want = None
    if want is None:
        st.pop("since", None)
        if kind:
            st.pop("kind", None); return {"kind": "clear", "text": f"CLEARED lanes count: {base}" + ("" if n == m else f" ({why})")}, st
        return None, st
    st.setdefault("since", now)
    if kind == want: return None, st
    st["kind"] = want
    txt = f"WARN over the cap: {base}: more lanes work than the governor allows. Owner: orchestrator, until working equals allowed or the blocker is named."
    return {"kind": want, "text": txt}, st

def _journal(runs, now, nums, cloud):
    """#2758: the same count goes to the factory journal (running workers; requested / cap / actual). Never raises."""
    try:
        import journal_events
        import lanes
        q = [n for n in (nums or []) if lanes.is_queued(runs, n)]           # #3082: a pick still waiting for a lane is queued, not a running worker, and not an actual lane
        run_nums = None if nums is None else [n for n in nums if n not in q]
        journal_events.record_workers(runs, now, nums, cloud, now_known=nums is not None, queued=q); journal_events.record_lanes(runs, now, run_nums)
    except Exception: pass

SAMPLE_S = 300                    # #3402: one `sample` journal event per 5-minute slot

def _open_blocked(runs, now, issues, nums):
    """#6596: how many tasks are in the state 'Blocked' (an open blocker, never the label `blocked`): the board's own answer where it is fresh. None = unknown."""
    try:
        import ghcache, stats, task_state as TS
        f = TS.facts(issues, (ghcache.load() or {}).get("prs"), now=now, working=set(nums), record=TS.merged_record(stats.read_events(Path(runs) / "stats.jsonl")))
        return TS.count([i for i in issues if NL.is_task(i)], f, TS.board_states(runs, now))["blocked"]
    except Exception: return None

def _sample(runs, now, S, gv, issues, nums, rd, rsp, why, open_prs):
    """#3402: the ONE state record of the factory every 5 minutes, from the numbers this tick already has (no new poll). Unknown (poller down, no governor file, no PR
    count, no ready split) is written as unknown. `merged` = PRs merged since the previous sample, unknown when there is no sample within 15 min. Never raises."""
    try:
        slot = int(now // SAMPLE_S)
        if S.get("sample_slot") == slot: return
        import journal_events as JE
        prev = S.get("sample_at")
        known = issues is not None
        lab = lambda i: set(i.get("labels") or [])
        merged = JE.merged_between(runs, prev, now) if isinstance(prev, (int, float)) and 0 < now - prev <= 900 else None
        try: pb = len(JE.incidents_view(runs, now)["open"])
        except Exception: pb = None
        by_n = {i.get("number"): lab(i) for i in issues or []}
        ex = sum(1 for n in nums or [] if by_n.get(n, set()) & set(EXPRESS_LABELS)) if known else None       # #4104: how many of the counted workers are express
        ow = len(owner_running(issues, runs, now, nums)) if known else None   # the owner's own running work OUTSIDE `workers`: counted apart, never a cause of "over"
        JE.record_sample(runs, now, express=ex, owner=ow, why=JE.why_of_pass(JE.why_kind(why), runs, now) if known and not nums and gv and allowed_of(gv) > 0 else JE.why_kind(why), workers=len(nums) if known else None, allowed=allowed_of(gv) if gv else None,
                         can_start=rd if known else None, waits_you=len(rsp.get("owner", [])) if known and rsp is not None else None,
                         open_blocked=_open_blocked(runs, now, issues, nums) if known else None, prs=open_prs if known else None, merged=merged, problems=pb)
        S["sample_slot"], S["sample_at"] = slot, now
    except Exception: pass

def running(issues, runs, now, off_lane=None, canary_slot=False, heads=None):
    """#3136: THE running count (sorted issue numbers) for the lane line (tick) and the LANES STARVED alarm (watchdog.live_idle_full): one definition, one input."""
    return working(issues, off_lane, canary_slot, fix_rounds(runs, now, heads=heads, issues=issues), lambda n: finished(runs, n))

def counted(issues, runs, now, prs=None, off_lane=None, canary_slot=None):
    """#3422: THE one working count for every caller (runner start gate, startup.py state, watchdog alarms, lane line): running() with the runner's own lane rule
    (off_lane, canary slot; read from runner.py when not given) and the open-PR heads of `prs` (None = unknown: the lock age decides). Never raises on a missing runner."""
    if off_lane is None and canary_slot is None:
        try: import runner as R; off_lane, canary_slot = R.off_lane, R.CANARY_SLOT > 0
        except Exception: off_lane, canary_slot = None, False
    return running(issues, runs, now, off_lane, bool(canary_slot), pr_heads(prs))

def held(issues, runs, now, prs=None, off_lane=None, canary_slot=False):
    """#3574: holders() from the files and the gh cache's PR list, for a caller outside the runner (health C1)."""
    return holders(issues, runs, now, off_lane, canary_slot, fix_rounds(runs, now, heads=pr_heads(prs), issues=issues), lambda n: finished(runs, n))

def tick(now, issues, runs, log, alarm, off_lane=None, canary_slot=False, express_limit=0, heads=None, fast_limit=0, ready_split=None, paused=None, open_prs=None):
    """The minute step. open_prs = the count of open PRs (#3402, None = not read). ready_split(issues) -> ready_hold split or None (#2752: ready = startable only). issues = open issues with label names, or None when GitHub cannot be read (poller down: logged, no warning)."""
    runs = Path(runs); sp = runs / "lane_count.json"
    try: S = json.loads(sp.read_text(encoding="utf-8"))
    except (OSError, ValueError): S = {}
    if now - S.get("log_at", -60) < 55: return
    S["log_at"] = now
    try: gv = json.loads((runs / "governor.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): gv = {}
    m = allowed_of(gv)
    if issues is None:
        write_working(runs, now)
        _journal(runs, now, None, ())
        log(f"lanes: working ?, allowed {m}, limiting factor poller down, ready ?")
        _sample(runs, now, S, gv, None, None, None, None, "poller down", None)
    else:
        fx = fix_rounds(runs, now, heads=heads, issues=issues)
        nums, rd = running(issues, runs, now, off_lane, canary_slot, heads), None
        try: rsp = ready_split(issues) if ready_split else None
        except Exception: rsp = None
        rd = ready(issues, rsp)
        parts = exempt_split(issues, nums, express_limit, fast_limit); ex = sum(parts.values())      # #3998: every run the runner treats as exempt, with its limit
        import budget_zero as _bz; ex = max(ex, _bz.extra_running(len(nums), _bz.held(gv, now)))      # #3501: a budget 0 lets the runs already going finish: no over-cap warning
        ex = max(ex, stale_extra(runs, nums, gv, ex))      # #5590: a dead usage reader is its own alarm
        try: pz = paused() if paused else ""
        except Exception: pz = ""
        try: import reason as _rs; bl = _rs.alarm_why(runs, "") if len(nums) < m and rd else ""      # #4098: the saved reason of the last pass that started nothing
        except Exception: bl = ""
        hs = [h for h in hand_started(issues, stale_owner(runs, now)) if h not in nums]      # #4860: hand-started runs the pass counts as busy: the line names them (was silent: 0 working, idle)
        if hs and len(nums) < m and rd and hand_text(hs) not in bl: bl = hand_text(hs) + (f"; {bl}" if bl else "")
        why = factor(gv, rd, True, pz, bl, len(nums))
        loc, cl = split(runs, nums, fx); write_working(runs, now, nums, loc, cl, ready_nums(issues, rsp), {k: v for k, v in (rsp or {}).items() if k != "startable"}, full=bool(m) and len(nums) >= m, express=express_held(issues, nums, express_limit, fast_limit), express_lanes=int(express_limit or 0))
        _journal(runs, now, nums, cloud_nums(runs, nums, fx))
        _sample(runs, now, S, gv, issues, nums, rd, rsp, why, open_prs)
        log(f"{state_line(nums, m, ex, parts=parts)} [local {loc}, cloud {cl}], limiting factor {why}, ready {rd if rsp is None else __import__('ready_hold').text(rsp)}")
        ev, st = check(S.get("st"), len(nums), m, rd, why, now, ex); S["st"] = st
        if ev:
            log(("WARN " + ev["kind"] if ev["kind"] != "clear" else "CLEAR") + " lanes: " + ev["text"])
            S["raised"] = now; alarm("LANES-COUNT", "lanes", ev["text"])
            if ev["kind"] == "clear": S.pop("told_why", None)
            else: S["told_why"] = why
        elif st.get("kind") and S.get("told_why") != why:        # #3374: told once per change of state (the limiting factor), never repeated while nothing changed
            S["raised"] = now; S["told_why"] = why; alarm("LANES-COUNT", "lanes", "CHANGED " + f"{state_line(nums, m, ex, parts=parts)}; limiting factor {why}")
    try: AW.write_text(sp, json.dumps(S))
    except OSError: pass

def fix_room(runs, n, now, labels, gv, express_label=("P0",), own=True, stale_ok=True):
    """#2668: may `runner.py --cloud-fix` start a fix round for issue n? -> (ok, why). Reads the one working count (working.json). A P0 issue, an express issue with a free express lane (#6440) and an
    issue that already holds a lane always go (`own`); a stale or unknown count never blocks (`stale_ok`); otherwise working must be below allowed (stop = 0), else it says plainly it waits.
    #2977: a run past review PASS asks with own=False (its old entry in a lagging count is no lane held: it is not counted against itself, and does not let it through)
    and, for the first STALE_WAIT_S, stale_ok=False (an unread count is not a free lane: two runs took the one lane on a stale file, 12-13 Dec)."""
    if set(labels or []) & set(express_label): return True, ""
    r = read_working(runs, now)
    if own and r and n in r.get("labels", []):
        return True, ""
    x = int((r or {}).get("express") or 0); g = gv or {}      # #6440: express runs in their own lanes take no normal lane; an express fix round with a free one goes (not on a stop, budget 0 or an override's 0)
    if "express" in (labels or ()) and x < int((r or {}).get("express_lanes") or 0) and not (g.get("stop") or g.get("budget_zero")) and (g.get("pace_brake") or g.get("lane_changed_at") is None or allowed_of(g) > 0): return True, ""
    if (gv or {}).get("lane_changed_at") is not None and allowed_of(gv) == 0:
        return False, f"0 lanes allowed: the fix round for #{n} waits for a lane"
    if not r: return (True, "") if stale_ok else (False, f"the lane count was not read; the fix round for #{n} waits for it (P0 goes at once)")
    held = r["n"] - x - (not own and n in r.get("labels", []))
    held += len(started_recent(runs, now, max(0.0, now - float(r.get("at") or now))) - set(r.get("labels", [])) - {n})      # #3894: a run started after the count minute is not in it yet: it holds a lane
    # (#4870: a run that started and already ended inside that minute still counts until the next count: the safe direction, the fix waits at most one minute longer)
    gv = gv or {}; m = allowed_of(gv)
    if held == 0 and m == 0:        # #3037 floor (#1516): nothing works, nothing allowed: one hand fix round goes, unless a safety stop or the pace brake holds
        if gv.get("stop"): return False, f"safety stop: the fix round for #{n} waits until the stop is lifted (P0 goes at once)"
        bu = float((gv.get("pace") or {}).get("brake_until") or 0) if gv.get("pace_brake") else 0
        if bu > now:
            import datetime
            return False, f"pace brake: the fix round for #{n} waits until {datetime.datetime.fromtimestamp(bu).strftime('%H:%M')} (P0 goes at once)"
        return True, ""
    if held >= m: return False, f"over the cap: working {held}, allowed {m}; the fix round for #{n} waits until a lane is free (P0 goes at once)"
    return True, ""

def claim(runs, n, now, labels=()):
    """#2977: a fix round that was granted a lane writes itself into the one count at once (working.json), so the next waiter, which reads it before the watchdog's next
    minute step, sees the lane taken. #6440: an express round with a free express lane takes that lane too. Never raises."""
    r = read_working(runs, now)
    if not r or n in r.get("labels", []): return
    x, lanes = int(r.get("express") or 0), int(r.get("express_lanes") or 0)
    write_working(runs, now, sorted(r["labels"] + [n]), r.get("local", 0), r.get("cloud", 0) + 1, express=x + ("express" in (labels or ()) and x < lanes), express_lanes=lanes)

FIX_WAIT_S = 300                  # #4694/#4870: a live waiter rewrites its marker every poll (60 s): one older than a few polls is a dead waiter (killed runner, `finally` never ran)

def mark_fix_wait(runs, n, labels, now):
    """#4694: issue n's fix / resolve round waits for a lane (.runs/fixwait/<n>.json): the start pass keeps the next free lane for it. Never raises.
    #6823: `since` = the first poll of this wait, kept by the later polls (a dead waiter's old marker starts a new wait)."""
    try:
        d = Path(runs) / "fixwait"; d.mkdir(parents=True, exist_ok=True)
        f = d / f"{n}.json"; since = now
        try:
            old = json.loads(f.read_text(encoding="utf-8"))
            if 0 <= now - float(old["at"]) <= FIX_WAIT_S: since = float(old["since"])
        except (OSError, ValueError, KeyError, TypeError): pass
        AW.write_text(f, json.dumps({"at": now, "since": since, "labels": list(labels or [])}))
    except OSError: pass

def clear_fix_wait(runs, n):
    try: (Path(runs) / "fixwait" / f"{n}.json").unlink(missing_ok=True)
    except OSError: pass

def _fix_marks(runs, now, limit_s=FIX_WAIT_S):
    """{issue: marker} of the fresh fix-wait markers. Never raises."""
    out = {}
    try:
        for f in (Path(runs) / "fixwait").glob("*.json"):
            try: d = json.loads(f.read_text(encoding="utf-8")); n = int(f.stem)
            except (OSError, ValueError): continue
            if 0 <= now - float(d.get("at") or 0) <= limit_s: out[n] = d
    except OSError: pass
    return out

def fix_waiters(runs, now, limit_s=FIX_WAIT_S):
    """#4694: {issue: labels} of the fix / resolve rounds waiting for a lane now (fresh markers only). Never raises."""
    return {n: list(d.get("labels") or []) for n, d in _fix_marks(runs, now, limit_s).items()}

def fix_waited(runs, now):
    """#6823: {issue: seconds} each of those rounds has waited, from the first poll of its wait."""
    return {n: now - float(d.get("since") or d["at"]) for n, d in _fix_marks(runs, now).items()}

def _prio(labels):
    return next((k for k in range(4) if f"P{k}" in (labels or ())), 2)

FIRST_LABELS = ("P0", "P1", "owner-order", "owner-now", "express", "main-red")      # #4694: a new issue with one of these still goes before a waiting fix round

LONG_WAIT_S = 1200                # #6823: a fix round that waited this long goes before every new start but a show stopper (STOPPERS)

def fix_first(picks, waiters, free, waited=None, fast=()):
    """Pure (#4694): the new starts `picks` (slot-taking, queue order) against the fix / resolve rounds `waiters` ({issue: labels}) that wait for one of the
    `free` lanes. A pick with a FIRST_LABELS label, or a higher priority than a waiter, goes first; any other pick (same or lower priority) leaves a lane to
    each such waiter.
    #6823: a waiter with `waited` ({issue: seconds}) of LONG_WAIT_S or more is left a lane by every pick but a show stopper. `fast` = the fast-path picks:
    only such a long waiter holds them. -> (picks kept, log lines: one per decision, which run went first and why)."""
    if not waiters: return list(picks), []
    keep, lines, left, waited = [], [], free, waited or {}
    wp = sorted((_prio(l), n) for n, l in waiters.items())
    long = [(q, n) for q, n in wp if waited.get(n, 0) >= LONG_WAIT_S]
    name = lambda ws: ", ".join(f"#{n} (P{q}" + (f", waited {int(waited[n] // 60)} min" if n in waited else "") + ")" for q, n in ws)
    for c in picks:
        lab = c.get("labels", []); p = _prio(lab)
        if c["number"] in fast and not long: keep.append(c); continue      # #2596: outside the lane count while no round has waited long
        first = [x for x in FIRST_LABELS if x in lab and (not long or x in STOPPERS)] or ([x for x in lab if x in STOPPERS] if long else [])
        if first:
            keep.append(c); left -= 1
            lines.append(f"start #{c['number']} ({first[0]}) before the waiting fix round(s) {name(wp)}: {first[0]} goes first (#4694)")
            continue
        old_first = c["number"] in fast or any(x in FIRST_LABELS for x in lab)      # #4694: these go before a short waiter
        ahead = [(q, n) for q, n in wp if (q, n) in long or (q <= p and not old_first)]
        if left - len(ahead) > 0: keep.append(c); left -= 1; continue
        why = f"a round that waited {LONG_WAIT_S // 60} min goes before all but a show stopper, #6823" if long else "same or lower priority, #4694"
        lines.append(f"fix first: the lane goes to the waiting fix round of {name(ahead)}; new #{c['number']} (P{p}) waits ({why})")
    return keep, lines

def wait_for_fix_lane(runs, n, labels, gv, clock, sleep, poll_s=60, max_wait_s=7200, log=None, ended=None):
    """#2977: the fix round after a review FIX waits for a free lane (the run sits past review PASS = holds none, #2329; taking it back with no room check made
    working 2, allowed 1). Polls fix_room (P0 and a stale or unknown count go at once). -> True = go (lane claimed), False = the run ended while waiting.
    After max_wait_s it goes anyway (a lane never blocks the fix for ever); the wait is said once in the log.
    #5758: gv may be a function: the decision is read again at every poll (one read before the wait kept a lifted stop alive for up to 2 h).
    #4694: while it waits it is a fix-wait marker (mark_fix_wait), so the start pass gives it the next free lane before a new issue (fix_first)."""
    log = log or (lambda m: None); t0 = clock(); said = False
    try:
        while True:
            if ended and ended(): return False
            ok, why = fix_room(runs, n, clock(), labels, gv() if callable(gv) else gv, own=False, stale_ok=clock() - t0 >= STALE_WAIT_S)
            if ok or clock() - t0 >= max_wait_s:
                if not ok: log(f"#{n}: no lane free after {int((clock() - t0) / 60)} min: the fix round goes anyway (#2977)")
                claim(runs, n, clock(), labels); return True
            if not said: log(f"#{n}: {why}"); said = True
            mark_fix_wait(runs, n, labels, clock())
            sleep(poll_s)
    finally: clear_fix_wait(runs, n)
