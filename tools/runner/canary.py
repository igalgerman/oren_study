"""#330 End-to-end canary: a broken step of the flow is found by the system, not by the owner.
Every EVERY_H (and after a merge that touches tools/runner or tools/mods) the watchdog runs ONE tiny issue (label canary, express,
P3, pack, ready-for-agent: append one line to tools/runner/.canary.md) and lets the normal flow run it.
#538: at most one run per canary_minutes (config, default 60), never on a governor STOP or while a P0 waits for a lane. The issue is
ONE rolling issue (TITLE): each run reopens it, sets its body to the new line, makes it ready again and comments; its PR touches only FILE. #450: 'express' gives it its
own express lane, so all normal lanes busy never delay it; it never starts on a governor STOP, and its 'start' clock waits meanwhile:
  start (in-progress or a PR) -> PR -> review (a VERDICT comment) -> merge -> issue closed.
Each step has a deadline (STEPS, minutes), counted from the time the step before it was seen done (start: from the opening).
A missed deadline -> ONE alarm per step to the orchestrator (the inspector only via the alerts.py fallback) naming the step, a NEEDS-ATTENTION line, and
ONE P0 issue 'Canary: step <s> of the flow is broken' (searched first, so never twice while open; owner 19:50).
Green (closed after its PR merged) -> 'flow ok HH:MM'. Still not green GIVE_UP_H after opening -> the canary closes its own
PR and issue (no leftovers); leftover open canary issues are closed before the next one opens.
Side paths, read-only, every hour: the cloud inbox/ask desks (.runs/desks.json, #306),
the GitHub budget (gh_cache.json, #329) > BUDGET_PCT. A new problem is told once; it stays on the NEEDS-ATTENTION line.
Panel + dashboard read .runs/canary.json {"text": ...}.
Usage: python tools/runner/canary.py   (prints the line)"""
import json, re, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import runner as R
import trust
import hygiene_flags as HF   # #4343 part 1B, row 12: flag `canary` ("off" = today's cadence)
import creator   # #4315: creator:<name> tag on every issue
import alarm_issue as AI   # #3335: one open issue per cause, one comment per hour, a new streak names the old issue
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); import utf8run   # #1111: one UTF-8 helper

EVERY_H = 6
def gap_minutes(cfg):
    """#1218: canary_minutes (360); usage_cuts_3 = false brings back the old 60."""
    return int(cfg.get("canary_minutes", 60)) if cfg.get("usage_cuts_3", True) else 60
GAP_MIN = gap_minutes(R.CFG)   # #538: never two canary runs closer than this
TITLE = "Canary: rolling end-to-end flow check (#330, #538)"
STEPS = (("start", 10), ("pr", 30), ("review", 20), ("merge", 20), ("close", 20))   # minutes per step
GIVE_UP_H = 3
CHECK_S = 120                   # GitHub is read at most this often while a canary runs
SIDE_EVERY_S = 3600
BUDGET_PCT = 20
LABEL, FILE = "canary", "tools/runner/.canary.md"
WATCH = ("tools/runner", "tools/mods", f":(exclude){FILE}")   # the canary's own merge does not start another one
STATE = R.RUNS / "canary.json"

# ---------- pure ----------
def cadence_h(gap_min=None):
    """#4576: THE hours between two scheduled canary runs: once a day under the hygiene flag, else EVERY_H, and never less than the config gap (canary_minutes).
    due() schedules by it and health.py's Q7 age limit adds the give-up time to it, so the two can not drift apart."""
    return max(24 if HF.on("canary") else EVERY_H, (GAP_MIN if gap_min is None else gap_min) / 60)

def due(st, now, changed_at, gap_min=None):
    """-> why a new canary starts now, or None. #538: never within gap_min (canary_minutes) of the last start."""
    if st.get("run"): return None
    if not st.get("started"): return "first run"
    if HF.on("canary") and now - st["started"] < DAY_S: HF.acted("canary", key=st["started"]); return None      # #4343 row 12: once a day (a tools change no longer starts one, the daily run covers it)
    if now - st["started"] < (GAP_MIN if gap_min is None else gap_min) * 60: return None
    if changed_at and changed_at > st["started"]: return "tools/runner or tools/mods changed"
    if now - st["started"] >= cadence_h(gap_min) * 3600: return f"every {cadence_h(gap_min):g} h"
    return None

DAY_S = 86400

def steps_done(issue, pr, verdict):
    """issue: gh issue JSON, pr: {state} or None, verdict: the PR's last VERDICT line -> set of steps done."""
    labels = {l["name"] if isinstance(l, dict) else l for l in issue.get("labels", [])}
    merged = bool(pr) and pr.get("state") == "MERGED"
    done = set()
    if pr or "in-progress" in labels: done.add("start")
    if pr: done.add("pr")
    if verdict or merged: done.add("review")
    if merged: done.add("merge")
    if merged and issue.get("state") == "CLOSED": done.add("close")
    return done

def advance(run, done, now):
    """Record the first time each step was seen done (a later step seen implies the earlier ones)."""
    at = run.setdefault("at", {})
    last = max((k for k, (s, _) in enumerate(STEPS) if s in done), default=-1)
    for s, _ in STEPS[:last + 1]: at.setdefault(s, now)
    return run

def late(run, now):
    """-> (step, minutes) of the first step not done whose deadline has passed, or None."""
    t = max(run["opened"], run.get("held", 0))      # #450: 'start' counts from the last tick a governor STOP held it
    for s, mins in STEPS:
        if s in run.get("at", {}): t = run["at"][s]; continue
        return (s, mins) if now - t > mins * 60 else None
    return None

def p0_waiting(issues):
    """#538: open P0 issues waiting for a lane (ready-for-agent, not running) -> their numbers; the canary gives them the slot."""
    names = lambda i: {l["name"] if isinstance(l, dict) else l for l in i.get("labels", [])}
    return [i["number"] for i in issues if {"P0", "ready-for-agent"} <= names(i) and "in-progress" not in names(i)]

def rebase(st, now, frozen_s):
    """#1288: frozen time never counts. Every step timer (opened, held, each step's first-seen time) and the queue clock move forward
    by the frozen seconds since the last tick (frozen_s(from, to); the watchdog skips canary_tick while frozen, so this is the first
    tick after unfreeze). Right after unfreeze nothing is late, stuck or given up. Seconds are added only to a run in progress."""
    last, st["tick_at"] = st.get("tick_at"), now
    gap = frozen_s(last, now) if last is not None and now > last else 0
    if gap:
        run = st.get("run")
        if run:
            for k in ("opened", "held"):
                if run.get(k): run[k] += gap
            run["at"] = {s: t + gap for s, t in run.get("at", {}).items()}
        if st.get("queued_at"): st["queued_at"] += gap

def hhmm(t): return time.strftime("%H:%M", time.localtime(t))

def line(st):
    """The panel/dashboard line."""
    bad, run = [], st.get("run") or {}
    if run.get("alarmed"):
        s = run["alarmed"][-1]
        bad.append(f"canary #{run['n']} step {s} late ({dict(STEPS)[s]} min)")
    elif st.get("fail"):
        f = st["fail"]
        bad.append(f"canary #{f['n']} stuck at {f['step']}, closed {hhmm(f['at'])}")
    bad += st.get("side", [])
    ok = f"flow ok {hhmm(st['last_ok'])}" if st.get("last_ok") else (f"flow: canary #{run['n']} running" if run else "flow: no canary yet")
    return ("NEEDS-ATTENTION: " + " · ".join(bad) + " · " + ok) if bad and st.get("last_ok") else \
           ("NEEDS-ATTENTION: " + " · ".join(bad)) if bad else ok

def issue_body(stamp):
    return (f"Canary (#330): an automatic end-to-end check of the flow, opened by the watchdog. Do not change it by hand.\n\n"
            f"Append this one line at the end of `{FILE}`:\n\n`canary {stamp}`\n\n"
            f"## Acceptance\n- `{FILE}` ends with the line `canary {stamp}`; the PR touches only `{FILE}` (no other file changes).\n"
            f"- Tests: none (one text line); CI runs as usual.\n\nOut of scope: everything else.\n")

def budget_problems(cache):
    """GitHub budget below BUDGET_PCT in the shared cache (#329) -> problem texts."""
    if not cache: return []
    ids = [("app ", cache.get("rate") or {}), ("owner ", cache["rate_owner"])] if cache.get("rate_owner") else [("", cache.get("rate") or {})]
    out = []
    for who, rate in ids:
        for k in ("graphql", "core"):
            if k in rate:
                rem, lim = rate[k]
                p = round(100 * rem / lim) if lim else 0
                if p < BUDGET_PCT: out.append(f"GitHub budget {who}{k} {p}% < {BUDGET_PCT}%")
    return out

def desks_problems(text):
    """The cloud inbox/ask desks line (#306) -> problem texts."""
    if text is None: return ["cloud desks: no status (.runs/desks.json)"]
    return [text] if "down" in text else []

# ---------- side effects ----------
def _sh(cmd, env=None):
    import remote
    return remote.sh(cmd, env)

def gov_stop():
    """#450: the governor says STOP now (.runs/governor.json, fresh, the 5h reset not passed) -> the canary cannot start."""
    try:
        gv = json.loads((R.RUNS / "governor.json").read_text(encoding="utf-8"))
        return R.gov_is_stop(gv)   # #2594: the runner's check, shared
    except Exception: return False

def _say(text):
    R.hc("send", "orchestrator", text, timeout=30)      # #3356: orchestrator only; the inspector gets it through the alerts.py fallback (the watchdog passes alerts)

def _log(msg):
    R.RUNS.mkdir(parents=True, exist_ok=True)
    with open(R.RUNS / "watchdog.log", "a", encoding="utf-8") as f: f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + "canary: " + msg + "\n")

def last_tool_change():
    """Commit time of the newest change to tools/runner or tools/mods in the main checkout (synced by the watchdog), 0 = unknown."""
    try:
        p = utf8run.run(["git", "-C", str(R.ROOT), "log", "-1", "--format=%ct", "HEAD", "--", *WATCH],
                           capture_output=True, timeout=30)
        return int(p.stdout.strip() or 0) if p.returncode == 0 else 0
    except (OSError, ValueError, subprocess.SubprocessError): return 0

def _desks():
    if int(R.CFG.get("status_minutes", 10)) == 0: return "off"
    try: return json.loads((R.RUNS / "desks.json").read_text(encoding="utf-8")).get("text", "")
    except (OSError, ValueError): return None

def _cache():
    import ghcache
    return ghcache.load()

def side_tick(st, now, say=_say, log=_log, cache=_cache, desks=_desks):
    """Every SIDE_EVERY_S: budget + desks. New problems told once. -> current problems."""
    if now - st.get("side_at", 0) < SIDE_EVERY_S: return st.get("side", [])
    st["side_at"] = now
    probs = budget_problems(cache()) + desks_problems(desks())
    st.pop("popup_at", None); st.pop("popup_err", None)     # #875: the daily popup check is gone; drop its old state
    new = [x for x in probs if x not in st.get("side", [])]
    if new:
        say("CANARY ALARM (#330, side path): " + " · ".join(new) + ". Fix it now.")
        log("side: " + " · ".join(new))
    st["side"] = probs
    return probs

def _load():
    try: return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def _save(st):
    R.RUNS.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({**st, "text": line(st)}, ensure_ascii=False), encoding="utf-8")

def _json(rc, out, default):
    try: return json.loads(out) if rc == 0 and out.strip() else default
    except ValueError: return default

LABELS = f"{LABEL},express,P3,pack,ready-for-agent"

def _open(run, st, now, why, log):
    """#538: reuse the ONE rolling canary issue (reopen, new body, ready again, a comment), or create it the first time.
    Other open canary issues (the old one-per-run ones) are closed. -> True when this run started."""
    if not st.get("label"):
        run(["gh", "label", "create", LABEL, "--repo", R.REPO, "--force", "--color", "bfd4f2", "--description", "end-to-end flow check (#330)"])
        st["label"] = True
    rc, out = run(["gh", "issue", "list", "--repo", R.REPO, "--label", LABEL, "--state", "all", "--limit", "200", "--json", "number,state,title,labels"])
    if rc: log("GitHub unreadable, canary not opened"); return False
    found = _json(rc, out, [])
    roll = min((i for i in found if i.get("title") == TITLE), key=lambda i: i["number"], default=None)
    for i in found:
        if i.get("state") == "OPEN" and i is not roll:
            run(["gh", "issue", "close", str(i["number"]), "--repo", R.REPO, "--reason", "not planned", "--comment", "Leftover canary, closed by the next one (#330)."])
    stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(now))
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
    import remote
    running = bool(roll) and roll.get("state") == "OPEN" and (
        "in-progress" in {l["name"] if isinstance(l, dict) else l for l in roll.get("labels", [])}
        or bool(remote.find_pr(roll["number"], run, state="open", fields="number", line="")))   # #1296: or an earlier run's PR is still open
    if running and now - st.get("queued_at", now) < GIVE_UP_H * 3600:
        # #1162: a worker is running the rolling issue now. Resetting it would orphan that run (it closes the issue, the new one
        # never starts, 'start late'). Queue the request; it opens when the running one is finished.
        # #1296/#1304: the same for an earlier run's PR that is still open: the runner would resume at review on it and step 'pr' would
        # never see a new PR (false P0). The request waits until that PR is merged or closed.
        if not st.get("queued"): st["queued"], st["queued_at"] = why, now
        log(f"#{roll['number']} still running, request queued ({why})")
        return False
    st.pop("queued", None); st.pop("queued_at", None)
    if roll:
        n = roll["number"]
        for k in ("resume", "resume_sha", "resume_verdict"):   # #5507: a resume stored by the run before would start this one at merge; removed before the issue is ready again
            try: R._resume_file(n, k).unlink(missing_ok=True)
            except OSError as e: log(f"canary #{n} {k} not removed: {e}")
        # #6349: leave a run comment for GitHub readers. #6359: persist the same boundary locally for the start gate.
        rc, out = run(["gh", "issue", "comment", str(n), "--repo", R.REPO, "--body", f"{R.CANARY_RUN}{stamp} ({why}): append `canary {stamp}` to `{FILE}` (see the body)."])
        if rc: log(f"canary #{n} not reused: {out.strip()[:200]}"); return False
        try: R.record_canary_run(n, since)
        except OSError as e: log(f"canary #{n} not reused: could not record the new run: {e}"); return False
        if roll.get("state") != "OPEN": run(["gh", "issue", "reopen", str(n), "--repo", R.REPO])
        rc, out = run(["gh", "issue", "edit", str(n), "--repo", R.REPO, "--body", issue_body(stamp), "--add-label", LABELS,
                       "--remove-label", "in-progress,blocked,manual,hand,parked-final"])   # #3866: a run the cap parked must not hold the next one
        if rc: log(f"canary #{n} not reused: {out.strip()[:200]}"); return False
        import starts
        try: starts.reset(n, keep_approver=True); starts.clear_day(n)      # #3866: the rolling issue's start counter is per run; the cap still stops one run that loops. #4957: its day count and wait throttle are per run too
        except OSError as e: log(f"canary #{n} start counter not reset: {e}")
        __import__("loops").mark_decided(n, now=now, event="unblocked")   # #5666: rules 11/31 count per run: the earlier runs' failed attempts never refuse this one or raise its model
    else:
        creator.ensure(lambda a: run([*a, "--repo", R.REPO]), "canary")
        rc, out = run(["gh", "issue", "create", "--repo", R.REPO, "--title", TITLE, "--label", LABELS + "," + creator.label("canary"), "--body", issue_body(stamp)])
        try: n = int(out.strip().rstrip("/").rsplit("/", 1)[-1]) if rc == 0 else 0
        except ValueError: n = 0
        if not n: log(f"canary not opened: {out.strip()[:200]}"); return False
    st["run"], st["started"] = {"n": n, "opened": now, "since": since, "at": {}, "alarmed": []}, now
    log(f"#{n} run started ({why})")
    return True

def _own_slot(): return int(R.CFG.get("canary_slot", 0)) > 0

def _blocked(run, stopped, own_slot=None):
    """#538: why no canary may start now (governor STOP, a P0 waiting for a lane), or '' when it may.
    #3432: with its own slot (canary_slot > 0, #910) the canary takes no lane from a P0, so a waiting P0 never blocks it
    (many P0 issues stay ready for days: the canary never started again after 3 Dec)."""
    if stopped(): return "governor STOP"
    if _own_slot() if own_slot is None else own_slot: return ""
    rc, out = run(["gh", "issue", "list", "--repo", R.REPO, "--state", "open", "--label", "P0", "--limit", "100", "--json", "number,title,labels"])
    if rc: return "GitHub unreadable"
    w = p0_waiting(_json(rc, out, []))
    return f"P0 #{w[0]} waiting" if w else ""

def p0_title(step): return f"Canary: step '{step}' of the flow is broken"

def _p0(run, step, n, detail, log, st=None, now=None):
    """Owner 19:50 (#330): a red step also opens ONE P0 issue, so the alarm is not lost when no window is up. Searched first.
    #3335: an open P0 with the same title is reused: the new canary is a comment on it (at most one per hour), never a second issue; after a close,
    a new streak's issue names the old one. A GitHub error -> nothing (the hc alarm went out)."""
    st = {} if st is None else st; now = time.time() if now is None else now
    alarm = st.setdefault("alarm", {})
    rc, out = run(["gh", "issue", "list", "--repo", R.REPO, "--state", "open", "--label", "P0", "--limit", "100", "--json", "number,title"])
    if rc: log(f"P0 for step {step} not checked (GitHub unreadable)"); return
    have = AI.open_number(_json(rc, out, []), title=p0_title(step))
    if have:
        if AI.may_comment(alarm, have, now): run(["gh", "issue", "comment", have, "--repo", R.REPO, "--body", f"Canary #{n}: step '{step}' is still broken ({detail})."])
        return
    creator.ensure(lambda a: run([*a, "--repo", R.REPO]), "canary")
    rc, out = run(["gh", "issue", "create", "--repo", R.REPO, "--title", p0_title(step), "--label", "P0,needs-orchestrator," + creator.label("canary"),
         "--body", AI.follow_line(AI.last_issue(alarm, "canary:" + step)) + f"Opened by the canary (#330): canary #{n}, step '{step}': {detail}.\n\nFind why that step of the flow is broken, "
                   f"fix it, then close this issue. The next canary shows whether it works again."])
    m = re.search(r"/issues/(\d+)", out or "")
    if rc == 0 and m: AI.remember(alarm, "canary:" + step, m[1])
    log(f"P0 opened for step {step} (canary #{n})")

def _check(run, st, now, say, log, stopped=gov_stop):
    """Read the canary's issue/PR, advance its steps, alarm late steps, finish (green) or give up."""
    import remote
    r = st["run"]; n = r["n"]
    refused = []
    def _run(c, env=None):                                     # #4128: remember a refused GitHub read (rc != 0)
        rc_, out_ = run(c, env) if env is not None else run(c)
        if rc_: refused.append(c)
        return rc_, out_
    rc, out = _run(["gh", "issue", "view", str(n), "--repo", R.REPO, "--json", "state,labels"])
    issue = _json(rc, out, None)
    if issue is None:                                          # GitHub unreadable: next tick
        if "start" not in r["at"]: r["held"] = now; log(f"#{n} GitHub reads refused: the 'start' clock waits")   # #4128
        return
    try: pr = remote.find_pr_repo(n, _run, state="all", fields="number,state", since=r.get("since"))[0]
    except (remote.ReadRefused, ValueError) as e: pr = None; refused.append(str(e))   # #4128: a refused read is unknown, not "no PR"   # #538: the rolling issue's earlier PRs are not this run's
    verdict = ""
    if pr:
        pv = _json(*_run(["gh", "pr", "view", str(pr["number"]), "--repo", R.REPO, "--json", "comments"]), {})
        verdict = remote.verdict_from([c.get("body", "") for c in trust.only(pv.get("comments", []))])[0]
    advance(r, steps_done(issue, pr, verdict), now)
    if "start" not in r["at"] and stopped(): r["held"] = now
    if refused and "start" not in r["at"]: r["held"] = now; log(f"#{n} GitHub reads refused: the 'start' clock waits")   # #4128: refused-read time is not counted toward the start deadline
    if "close" in r["at"]:
        st["run"], st["last_ok"], st["fail"] = None, now, None
        log(f"#{n} green: flow ok")
        return
    lt = late(r, now)
    if lt and lt[0] not in r["alarmed"]:
        r["alarmed"].append(lt[0])
        say(f"CANARY ALARM (#330): canary #{n} step '{lt[0]}' missed its {lt[1]} min deadline. That step of the flow is broken: check it now.")
        _p0(run, lt[0], n, f"missed its {lt[1]} min deadline", log, st, now)
        log(f"#{n} step {lt[0]} late")
    if now - r["opened"] >= GIVE_UP_H * 3600:
        step = next(s for s, _ in STEPS if s not in r["at"])
        if pr and pr.get("state") == "OPEN":
            run(["gh", "pr", "close", str(pr["number"]), "--repo", R.REPO, "--delete-branch", "--comment", f"Canary not green in {GIVE_UP_H} h, closed (#330)."])
        if issue.get("state") != "CLOSED":
            run(["gh", "issue", "close", str(n), "--repo", R.REPO, "--reason", "not planned", "--comment", f"Canary stuck at '{step}' for {GIVE_UP_H} h, closed (#330)."])
        st["run"], st["fail"] = None, {"n": n, "step": step, "at": now}
        say(f"CANARY ALARM (#330): canary #{n} stuck at '{step}' for {GIVE_UP_H} h: its PR and issue are closed; the next canary runs at the regular time.")
        _p0(run, step, n, f"stuck for {GIVE_UP_H} h, canary closed", log, st, now)
        log(f"#{n} given up at {step}")

def _frozen():
    import freeze
    return freeze.is_frozen(R.RUNS)

def _frozen_s(t0, t1):
    import freeze
    return freeze.frozen_seconds(R.RUNS, t0, t1)

def tick(run=_sh, say=_say, log=_log, now=None, st=None, changed=last_tool_change, side=side_tick, stopped=gov_stop, frozen=_frozen, frozen_s=_frozen_s):
    """Watchdog, every minute (GitHub at most every CHECK_S). #1288: while the runner is frozen: no run, no alarm, timers wait (rebase)."""
    now = time.time() if now is None else now
    if st is None:
        st = _st
        if not st.get("loaded"): st.update({**_load(), "loaded": True})   # survives a watchdog restart
    rebase(st, now, frozen_s)
    if frozen():
        _save(st)
        return st
    if now - st.get("checked", 0) >= CHECK_S:
        st["checked"] = now
        if st.get("run"): _check(run, st, now, say, log, stopped)
        if not st.get("run") and (why := st.get("queued") or due(st, now, changed())):
            if (b := _blocked(run, stopped)):     # #3432: a due canary that cannot start says why (panel, cutover_watch)
                if (st.get("blocked") or {}).get("why") != b: st["blocked"] = {"why": b, "at": now}
            else:
                st.pop("blocked", None)
                _open(run, st, now, why, log)
        else: st.pop("blocked", None)
    side(st, now)
    _save(st)
    return st

_st = {}

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(line(_load()))
