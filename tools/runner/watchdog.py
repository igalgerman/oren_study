"""Watchdog: keeps the flow from getting stuck. Runs forever in the herdr window `watchdog` (started by tools/orchestrator.cmd).
Every minute it checks, deterministically:
  1. a worker/reviewer/intake window waiting for an answer (status blocked)  -> tells the orchestrator (once per new screen; also a worker whose last line is QUESTION:)
     and posts the question in the pinned issue 'Questions for the owner' (owner_q.py, #193; once per window+question); an owner reply there -> tells the orchestrator
  1b. every open owner question (qwin.py, #220; #875: no page, no window, no phone push): a recorded chat answer whose final marker is missing is finished; the owner answers on the console card or in the chat with the inspector
  2. a worker/reviewer that stopped without its RESULT:/VERDICT: line for 10 min -> tells the orchestrator
  3. free lanes + ready issues but no runner pass running                       -> starts a runner pass
  3b. a window waiting for the owner longer than park_minutes (the runner parks it itself; this is the fallback): issue gets blocked + ready-for-human, lane freed
  3c. owner lane: no intake window open + a needs-triage/needs-info issue -> opens ONE `intake-<n>` (oldest issue); NEEDS YOU only when it waits for an answer (#3521)
  5. every observer_minutes: observer.py applies deterministic rules (make_ready, rerun, fix Blocked-by lines) within limits
  5b. every ai_observer_minutes (#203): ai_observer.py, ONE read-only headless Sonnet check in a thread, or the cloud task relay (#289); new findings -> the orchestrator
  5c. every tick (#262): an open PR that conflicts with main and has auto-merge or a review PASS -> a cloud resolve session (#289, conflicts.py)
      #5036: it and the #364 quiet-PR net (every 5 min) read one per-pass snapshot of the gh cache (_pass_snap: open PRs + issues); per PR only comments the cache cut off, or a PR written since the refresh
  5c. #219 nightly.py: once a day at retro_hour ONE read-only headless Sonnet retro, or the cloud task relay (#289), + handoff (issue 'Daily retro <date>', handoff PR);
      batch trigger: tells the inbox to run /batch once a day, and early when >= 8 ready P2/P3 issues share a lane
  5d. #282 parked.py, once an hour: closed batch -> its open members get ready-for-agent back; a polish list at 8 notes or 24 h -> ready-for-agent P3;
      later (not manual) 2 h+ with no owner question, run, PR or future date -> 'parked without owner question: #n' to the orchestrator; night report at retro_hour
  5d. #280 stuck.py, every 10 min: an open issue with no live state (ready-for-agent, run, PR, open batch, owner question) for 6 h
      -> ONE 'STUCK ISSUES' note to the orchestrator (#1287: no owner push); an owner question 4 h old -> one more push,
      24 h old -> its recommended option when it says 'skip is safe', else 'waiting for owner Nh' on the dashboard
  5e. #241 due.py, every 10 min: an open issue's 'Due: YYYY-MM-DD HH:MM' passed -> one 'Due reached' comment, the orchestrator told,
      label owner -> an owner question (popup)
  5d. #306 desks.py: keeps the two cloud sessions 'Game inbox (cloud)' / 'Game ask (cloud)' alive and every status_minutes
      writes the session links + dashboard.py --text into ONE pinned issue (edited in place, nothing committed)
  5d. #330 canary.py: every 6 h (and after a merge into tools/runner or tools/mods; #538: at most once per canary_minutes) ONE rolling canary issue runs the whole flow;
      a step past its deadline -> alarm to the orchestrator + inspector, NEEDS-ATTENTION on panel/dashboard; side paths hourly
  5f. #293/#1144 pcload.py, every 2 min: CPU / free RAM / heavy process counts -> .runs/pc.json, one quiet line (panel, dashboard);
      a log line + console notice only when RAM stays low > 30 min AND local work fails. Nothing is typed into a session. Never kills.
  5g. #1177 main_red.py, every 2 min: main red for 30+ min -> ONE P0 issue (tools/file.py), green again -> closed; an unreadable CI state changes nothing
      #6555: main's newest `tests` run cancelled or timed out -> its failed jobs run again once; the second try not green -> ONE alarm (job, last finished test); merges stay held
  5h. week_fill.py, every 5 min: startable under the larger of 5 and two per allowed worker -> tasks parked only by the value gate's daily cap are filed by script (#6534); still under for 10 min goes to the inbox (#6445); forecast alarms retain their existing route (#3121)
  5h. #3731 gap_check.py, every 5 min in its OWN thread (gap_check_tick only starts it): wanted lanes > running with startable work for 2 checks -> every unstarted task gets a reason code; all GOOD = EXPLAINED (request lowered, one log line); BAD = fixed remedy (max 3 per incident, 6 per day) then HELD (ONE alert, one reminder after 4 h, no push at night)
  5h. #2328 main_idle.py, every 5 min: main head has no finished tests run after main_idle_min (asked again by head_sha first, #5302) -> ONE alarm per sha (Slack dot, no owner tag, + orchestrator)
  5h. #2595 sos.py, every 2 min: no lane for 30 min with ready work / every start failing the same / poller older than the code -> ONE standing SOS task to the orchestrator, re-sent every 10 min while open, cleared when a lane runs and an issue started; a stale poller is restarted with a log line: killed when idle, else asked to exit once its lanes finish (never cuts a live run)
  5h. #1209 orphan_tick, every 2 min: an in-progress cloud issue with an open lane PR and NO live run (PC reboot) -> handed to the lanes poller again at its step (review/fix/resolve/merge), logged
      #6555: a merge step only waits, so it is never capped; a local run whose process died (its issue lock holds a dead pid) goes back to ready-for-agent after the same 5 min
  5e. #2783 ticket_groom.py, once a day at ticket_groom_hour (no model): open tickets checked for duplicates, outdated text, blocked-label gaps, missing Acceptance/lane/model/effort,
      overdue live proofs and failed runs with no ticket; reversible fixes = label + one comment; ONE report line to the orchestrator; missed or failed run -> one re-run, then alarm GROOM-FAILED (#5068 b)
  5e. #187 once a week: tools/test_garden.py (test trim proposal: ONE issue 'Test trim proposal (week N)'; it never deletes a test)
  6. #1877 every tick (sync_minutes = 1): git pull --ff-only of the main checkout when clean (logs when it can't), so runner/watchdog/panel never run old code
  6b. #326 mainsync.py: behind 15+ min, fast-forward failed or tree dirty (at once) -> alarm (orchestrator + inspector, names the dirty files);
     a sync that changed the panel mod -> /reload-plugins to the orchestrator, CLAUDE.md/ORCHESTRATOR.md/inbox prompt -> re-read (when idle)
  7. #304: a network error (sync, or a tick that raised a network/timeout error) is retried next tick and only logged + told to the
     orchestrator on the NET_ALARM-th in a row; nightly.prune_if_due removes .runs/<n> of issues closed > 24 h once a day
  4. the orchestrator window is gone                                           -> writes it in the log (the owner sees it in /status)
  4a. #890 control_health.py: orchestrator/inbox/inspector/executor error screen, approval prompt or frozen session -> owner push + inspector note (backoff), read-only
  4b. orchestrator / inbox / inspector terminal finished (#140)                -> removed by address and started again (recover.py commands)
  4c. #492 a finished run-/run-pass-/issue-/review-/resolve-/question- terminal 5+ min old -> removed by address (sweep_tick, no gh needed; first-seen times in .runs/sweep_seen.json survive a reload)
  8. #1084 owner_weekly_tick: the ONE weekly owner page (console tab 'שבועי', project `weekly`) is built from the health card, the game-health page, the self-fixes and pushed (plain script, no model, no GitHub)
It never answers questions or presses keys in other windows; it only tells the orchestrator and starts the runner.
Usage: python watchdog.py [--once | --lock | --alarms-once]
"""
import atomic_io as AW
import argparse, calendar, contextlib, os, hashlib, importlib, json, re, shutil, subprocess, sys, time, threading
from pathlib import Path

HERE = Path(__file__).parent
SRC_HASH = hashlib.md5(Path(__file__).read_bytes()).hexdigest()   # #127: the content this running copy was loaded from
sys.path.insert(0, str(HERE))
import ghauth     # #363: GitHub App token for the bots
import runner as R   # config, gh(), select(), hc paths
import model_pins
import no_lane as NL
import term_adapter
import pr_list    # #5068: the heavy-field reuse of the open-PR list reads (step() sets pr_list.reusing)
import restread as RR    # #2271: open issue/PR list reads by one REST call (GraphQL refused or not)

PR_SNAP_FIELDS = "number,title,labels,state,isDraft,mergeable,mergeStateStatus,autoMergeRequest,statusCheckRollup,updatedAt,createdAt,headRefName,headRefOid,body,commits,comments,files"
_pr_snap_box = {}      # repo key ("" = the current repo) -> {"ev": Event, "prs": list or None}: the open PRs read once in this loop
_pr_snap_lock = threading.Lock()   # guards the dict only; NEVER held during a network read (an abandoned read must not block the next loop)
_pr_snap_last = {}     # #4172: repo key -> (epoch, prs) of the newest GOOD read (kept across loops): the stall alarm's tail thread takes it instead of its own heavy read
SNAP_KEEP_S = 240      # #4172: how old that kept snapshot may be for the stall alarm (it runs every 2 min; branch heads are kept 5 min)
SNAP_WAIT_S = 30
PR_HEAVY_REUSE_S = 300   # #3949: unchanged PRs keep their comments/commits/files/checks between loops (the list call still sees every change: updatedAt, head, merge state). #5068: 90 -> 300 s: a loop takes 120-200 s, so 90 s re-read every PR every loop (22 PRs x ~5 REST calls = ~100 s). #5930: past it only pr_list.REFILL_MAX per pass are read again, the rest up to pr_list.WAITED_REUSE_S
LIVE_PR_STEPS = frozenset(("merge_ok_sweep_tick", "review_gap_tick", "ci_gate_tick"))   # #5068: every other step reads the open-PR list with the PR_HEAVY_REUSE_S reuse (pr_list.reusing, set in step()); these read live PR state, with separate reuse of versioned scan details
NOMEMO_STEPS = frozenset(("ghcache_tick", "merge_ok_sweep_tick", "ci_gate_tick"))   # #3949: the cache refresh and the merge path always read live (#4422: mergegap_tick reuses its reads; only its merge call reads live)

def _pr_snap_reset():
    """#3153: a new loop starts: the next PR read is live again. Never waits for a read still running (it fills the old dict, nobody reads that)."""
    global _pr_snap_box
    with _pr_snap_lock: _pr_snap_box = {}
    pr_list.new_pass()      # #4587: an unchanged PR read in this pass is not read again, however long the pass is
    _pass_drop()

# #5036: net_due_tick and conflicts_tick answer from ONE per-pass snapshot of the gh cache (ghcache_tick keeps it): the full list above asks for check names and every
# comment, which the cache does not hold, so each step re-read the open PRs one by one (up to 95 gh calls, 74 s).
_pass_box = {}      # {"snap": ghcache.open_snapshot() or None} of the running loop; empty outside it
WRITTEN_FIELDS = "number,state,isDraft,mergeable,headRefName,headRefOid,body,labels,createdAt,commits,comments"   # re-read for a PR written after the refresh

def _pass_drop():
    global _pass_box
    _pass_box = {}

def _pr_read(n, rp, fields):
    """One live read of PR n of repo rp (REST first, exactly one --repo) -> dict, or None when unreadable."""
    a = ("pr", "view", str(n), "--repo", rp, "--json", fields)
    rc, out = R.remote.rest1(R.run, *a)
    if rc != 0: rc, out = R.run(["gh", *a])
    try: d = json.loads(out) if rc == 0 else None
    except ValueError: d = None
    return d if isinstance(d, dict) else None

def _pass_build():
    """The cache's open PRs and issues, the PRs written since its refresh read again. A repo with too many of those, or one unreadable, is left out."""
    import ghcache
    snap = ghcache.open_snapshot()
    if snap is None or R.remote.REPO not in snap["prs"]: return None
    for rp, prs in list(snap["prs"].items()):
        hit = [p for p in prs if p["number"] in snap["written"].get(rp, ())]
        fresh = [_pr_read(p["number"], rp, WRITTEN_FIELDS) for p in hit] if len(hit) <= ghcache.SNAP_MAX_DIRTY else [None]
        if None in fresh: del snap["prs"][rp]; continue
        for p, f in zip(hit, fresh):
            p.update(f, mergeStateStatus=""); p.pop("comments_cut", None)      # the old merge state would outlive the new `mergeable`
        snap["prs"][rp] = [p for p in prs if p.get("state", "OPEN") == "OPEN"]
    return snap

def _pass_snap():
    """This loop's one snapshot (built on first use, dropped at the end of the pass), None = no usable cache. Outside a loop: built anew."""
    if not _in_tick["on"]: return _pass_build()
    box = _pass_box
    if "snap" not in box: box["snap"] = _pass_build()
    return box["snap"]

def _pass_prs(rp):
    """The open PRs of repo rp for net_due_tick / conflicts_tick: a full list this loop already read, else the pass snapshot, else _snap_repo (a live read)."""
    done = _pr_snap_done("" if rp == R.remote.REPO else rp)
    if done is not None: return done
    snap = _pass_snap()
    return snap["prs"][rp] if snap and rp in snap["prs"] else _snap_repo(rp)

def _fill_comments(p, rp):
    """The one field the cache may not hold: older comments (comments_cut). -> False when they cannot be read (p is left as it was)."""
    if not p.get("comments_cut"): return True
    got = _pr_read(p["number"], rp, "comments")
    if got is None or "comments" not in got: return False
    p["comments"] = got["comments"]; p.pop("comments_cut")
    return True

def _pr_snap(key, gh, repo=""):
    """#3153: the open PRs of one repo with every field any watchdog reader asks for, read ONCE per loop. Outside a tick: a live read. Unreadable = None, never cached.
    The read runs outside the lock; a second reader of the same key waits for it at most SNAP_WAIT_S, then reads on its own."""
    if not _in_tick["on"]: return _snap_keep(key, pr_list.read(gh, PR_SNAP_FIELDS, repo=repo, reuse_s=PR_HEAVY_REUSE_S))
    with _pr_snap_lock:
        box = _pr_snap_box
        e = box.get(key)
        mine = e is None
        if mine: e = box[key] = {"ev": threading.Event(), "prs": None}
    if not mine:
        if e["ev"].wait(SNAP_WAIT_S) and e["prs"] is not None: return e["prs"]
        return _snap_keep(key, pr_list.read(gh, PR_SNAP_FIELDS, repo=repo, reuse_s=PR_HEAVY_REUSE_S))
    try: e["prs"] = _snap_keep(key, pr_list.read(gh, PR_SNAP_FIELDS, repo=repo, reuse_s=PR_HEAVY_REUSE_S))
    finally:
        if e["prs"] is None:
            with _pr_snap_lock:
                if box.get(key) is e: del box[key]        # a failed read is never cached
        e["ev"].set()
    return e["prs"]

def _snap_keep(key, prs):
    """#4172: a good read is also kept as the newest snapshot of `key` (with its time); None (unreadable) is never kept. -> prs."""
    if prs is not None:
        with _pr_snap_lock: _pr_snap_last[key] = (time.time(), prs)
    return prs

def _pr_snap_done(key):
    """#4587: this loop's finished snapshot of `key` (a successful read, whichever thread made it), else None. The tail groups (sos_tick) run on their own threads after the main
    loop's `_in_tick` is off, so _pr_snap alone would read again there: they ask this first."""
    with _pr_snap_lock: e = _pr_snap_box.get(key)
    return e["prs"] if e and e["ev"].is_set() else None

def _pl_read(fields):
    """#3274: an open-PR list with heavy fields (comments, commits, files, checks) through pr_list.read: a refused (too large) read retries on the small form. -> (rc, json text) like _gh_read; unreadable = rc 1, never an empty list.
    #3153: inside a tick the list is the loop's one snapshot, cut to the asked fields. Outside it (a tail step) the read reuses the heavy fields of unchanged PRs (step() sets pr_list.reusing, #5068)."""
    if pr_list.is_scanning():
        with R.ghcache.live_prs():
            prs = pr_list.read(_gh_read, fields)
        if prs is None:
            # Older gh versions or a refused scan can still use the original live read.
            with R.ghcache.live_prs():
                prs = pr_list.read(_gh_read, fields, reuse_s=0, scan=False)
    elif not _in_tick["on"]:
        prs = pr_list.read(_gh_read, fields)
    else:
        snap = _pr_snap("", _gh_read)
        want = [f for f in (fields.split(",") if isinstance(fields, str) else fields) if f]
        prs = None if snap is None else [{k: p[k] for k in want if k in p} for p in snap]
    return (1, "") if prs is None else (0, json.dumps(prs))

def _gh_read(*a):
    """#2271: a list read REST can answer goes by REST (own rate limit, no GraphQL); anything else (or a REST failure) R.gh as before."""
    try:
        r = RR.try_gh(a) if getattr(R.gh, "__module__", "") == "runner" else None     # a test's own fake gh answers its reads itself
        if r is not None and r[0] == 0: return r
    except Exception: pass
    return R.gh(*a)
import merge_rules  # #2805: the one green-rollup rule
import precheck
import merge_ok as MO  # #542
import owner_q as OQ # #193: the pinned 'Questions for the owner' issue
import backoff as BO # #842: exponential backoff + one alert for a job that keeps failing
import pc_down as PD   # #3564
import freeze   # #1268: the frozen flag gates tick steps and alarms
import private_jobs   # #5516

EVERY = int(R.CFG.get("watchdog_seconds", 60))
LOG = R.RUNS / "watchdog.log"
told = {}          # window -> hash of the screen we already reported
idle_since = {}    # window -> first time seen stopped without a marker
waiting_since = {} # window -> first time seen waiting for a person (blocked menu or unanswered QUESTION:)

def log(msg):
    R.RUNS.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")

def run_rows(ts):
    """#289: the live windows + one virtual live run-<n> per lane of the ONE poller (`lanes` window), which has no run-<n> window."""
    return R.with_lanes(ts)

def windows():
    rc, out = R.hc("ls", "--json", timeout=30)
    if rc: return []
    try: return json.loads(out.strip().splitlines()[-1]).get("terminals", [])
    except Exception: return []

def _seam_run(timeout):
    """#4998: a run(argv)->rc for owner_task, whose argv starts with term_adapter.CMD: the rest goes to runner.hc."""
    return lambda c: R.hc(*c[1:], timeout=timeout)[0]
def _send_linked(who, text):
    """#5323: an alarm to a control role that is on another machine: over the link. -> rc"""
    import msg; return msg.send("watchdog", who, "ALARM", text)["rc"]
def _send_orch(text):
    if _place.get("here") is False: return _send_linked("orchestrator", text)
    return R.hc("send", "orchestrator", text, timeout=30)[0]

def _send_to(who, text):
    """#1860: one message to a control session; a failed send raises (the caller retries it next tick)."""
    rc = _send_orch(text) if who == "orchestrator" else R.hc("send", who, text, timeout=30)[0]
    if rc != 0: raise OSError(f"send to {who} failed ({rc})")

_alarm_lock = globals().get("_alarm_lock") or threading.RLock()   # #2803: tail groups alarm/tell from several threads; alerts.json is read-changed-saved with no lock of its own

ALARM_LOCK_S = 30   # #3669: a step waits at most this long for the alarm lock (a step stuck behind a slow send was cut off, then waited on for minutes)

@contextlib.contextmanager
def _alarm_locked():
    """#3669: take _alarm_lock for at most ALARM_LOCK_S; busy -> yield False (the caller gives up with one log line)."""
    with R.ghcache.waiting("lock alarm"): got = _alarm_lock.acquire(timeout=ALARM_LOCK_S)
    try: yield got
    finally:
        if got: _alarm_lock.release()

def tell(text):
    with _alarm_locked() as ok:
        if not ok: log("alarm lock busy: tell skipped: " + text[:120]); return None
        return _tell(text)

def _tell(text):
    """#1216: urgent notes go at once, the rest are batched into one message per orch_notes_minutes (notes.py)."""
    import notes
    rc = notes.note(text, _send_orch)
    if rc == 0:                                      # #1224 H13: ONE event line per note (kind and role only, never the text); never raises
        try: import health_score; health_score.event("tell", "orchestrator")
        except Exception: pass
    queued = rc == 0 and not notes.urgent(text) and bool(R.CFG.get("orch_notes_batch", True))
    if queued: __import__("hygiene_flags").acted("orch_notes_batch")
    log(("queued for orchestrator: " if queued else "told orchestrator: " if rc == 0 else "could not tell orchestrator: ") + text[:200])
    return rc

# The retry file has its own lock so a sender that times out can save its alarm
# even while the alarm lock is held across I/O. Never hold this lock while sending.
_pending_alarm_lock = globals().get("_pending_alarm_lock") or threading.Lock()

def _save_pending_alarms(path, pending):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        AW.write_text(path, json.dumps(pending))
    except OSError as e:
        log(f"could not save pending watchdog alarms: {e}")

def _pending_alarm_path():
    return R.RUNS / "pending_alarms.json"

def _alarm_cause(rule, text):
    import alerts
    # The login check stamps each attempt, so the timestamp is not part of its cause.
    if rule == "SERVER-LOGIN":
        text = re.sub(r" \(expiry #\d+\)$", "", text)
    return alerts.fingerprint(text)

def _matches_alarm_receipt(entry, rule, text):
    import alerts
    return (time.time() - entry.get("sent_at", 0) < alerts.REFRESH_MAX_S
            and entry.get("cause") == _alarm_cause(rule, text))

def _keep_alarm(key, args):
    path = _pending_alarm_path()
    with _pending_alarm_lock:
        pending = read_state(path)
        # A caller that timed out while a queued send finished can acknowledge
        # that delivery on its next try, just like a caller arriving after it.
        rule, _, text, _, _ = args
        if _matches_alarm_receipt(pending.get(key, {}), rule, text): return
        pending[key] = {"args": args}
        _save_pending_alarms(path, pending)

def _finish_pending_alarm(key, cause=None):
    path = _pending_alarm_path()
    with _pending_alarm_lock:
        pending = read_state(path)
        if key in pending:
            if cause is not None: pending[key] = {"sent_at": time.time(), "cause": cause}
            else: del pending[key]
            _save_pending_alarms(path, pending)

def alarm(rule, subject, text, info=False, every=None):
    """Raise through the normal route, retaining alarms blocked by the lock or a refresh."""
    key = f"{rule}|{subject}"
    args = (rule, subject, text, info, every)
    with _alarm_locked() as ok:
        if not ok:
            _keep_alarm(key, args)
            log(f"alarm lock busy: alarm {rule} {subject} queued")
            return None
        with _pending_alarm_lock:
            receipt = read_state(_pending_alarm_path()).get(key, {})
        if receipt.get("sent_at"):
            _finish_pending_alarm(key)
            if _matches_alarm_receipt(receipt, rule, text): return "suppressed"
        out = _alarm_send(*args)
        if out in (None, "deferred"): _keep_alarm(key, args)
        else: _finish_pending_alarm(key)
        return out

def alarm_digest_flush():
    """Retry pending alarms through their original route, then flush the usual digest."""
    import alerts
    path = _pending_alarm_path()
    with _pending_alarm_lock:
        pending = read_state(path)
        expired = [key for key, entry in pending.items()
                   if entry.get("sent_at") and time.time() - entry["sent_at"] >= alerts.REFRESH_MAX_S]
        if expired:
            for key in expired: del pending[key]
            _save_pending_alarms(path, pending)
    for key, entry in pending.items():
        if "args" not in entry: continue
        with _alarm_locked() as ok:
            if not ok: return
            # A caller may have already sent or replaced this alarm.
            with _pending_alarm_lock:
                entry = read_state(path).get(key, {})
            if "args" not in entry: continue
            args = entry["args"]
            if _alarm_send(*args) not in (None, "deferred"):
                # every=0 bypasses the normal repeat interval. Let a caller that
                # is still retrying acknowledge this send once.
                _finish_pending_alarm(key, cause=_alarm_cause(args[0], args[2]) if args[-1] == 0 else None)
    with _alarm_locked() as ok:
        if ok: alerts.flush_digest(_send_orch)

def _alarm_send(rule, subject, text, info, every):
    import alerts, notes
    if rule in alerts.REMOVED_RULES: return "dropped"      # #3374: no action in 7 days: the alarm is gone, and so is its log line
    if info and (rule in ("STUCK", "WEEK-FILL") or notes.info_only(text)):
        notes.board(text)
        log(f"alarm {rule} {subject}: board: " + text[:160])
        return "board"
    away = {"orch_state": "live", "health": {}, "digest_h": 0, "inspector": lambda t: _send_linked("inspector", t)} if _place.get("here") is False else {}      # #6061: the inspector (STUCK-ITEM) is on the other machine too
    out = alerts.raise_alarm(rule, subject, text, info, tell=lambda t: _send_orch(t + __import__("alarm_do").hint(rule, subject)), every=every, **away)   # #1216: alarms never wait in the notes batch (alerts.py dedupes them and needs the send result for its inspector fallback)
    log(f"alarm {rule} {subject}: {out}: " + text[:160])
    return out

def retain_event(event, key, detail=None):
    """#3513: ONE neutral factory journal event per failure of a removed alarm that keeps its history (REVIEW-GAP -> review_start_failed, LIVE-BUILD ->
    live_build_mismatch); the same key on later loops adds nothing (journal_events.note_once). Sends nothing, no alarm state. Never raises."""
    try:
        import journal_events as E
        return E.note_once(R.RUNS, "watchdog", event, key, detail)
    except Exception: return None

def _gh_quiet(): return float(R.CFG.get("gh_cache_alert_minutes", 10))

def gh_alert(text):
    """#1098: gh-cache failing/recovered go through alerts.py (rule + subject, counted), not straight to the orchestrator."""
    return alarm("GH-CACHE-RECOVERED" if text.endswith("recovered") else "GH-CACHE-FAILING", "gh-cache", text)

def screen_text(name):
    return R.hc("read", name, "--lines", "80", timeout=30)[1]

def screen_tail(name, n=12):
    rc, out = R.hc("read", name, "--lines", "60", timeout=30)
    lines = [l.rstrip() for l in out.splitlines() if l.strip() and not set(l.strip()) <= set("─╌│ ")]
    return "\n".join(lines[-n:])

def pin(t, on):
    """Pin a window that waits for the owner to the top of Herdr's agent lists (unpin when answered)."""
    if not t.get("address") or __import__("quiet").no_desktop("window pin", log): return      # #5318
    if Path(R.HERDR_APP).exists():
        R.run([R.HERDR_APP, "do", "terminal.pin", "--terminal", t["address"], "--pinned", "true" if on else "false"], timeout=30)      # herdr-only UI mod

def needs_you_line(name, q, tail):
    """One console line for the orchestrator: `NEEDS YOU: #n <question>`."""
    m = re.match(r"(?:issue|review)-(\d+)", name)
    who = f"#{m[1]}" if m else name
    what = re.sub(r"^QUESTION:\s*", "", q) if q else "(waiting for an answer) " + (tail.strip().splitlines() or [""])[-1]
    return f"NEEDS YOU: {who} {what}".rstrip()

def check_windows(ts):
    names = {t.get("name") or "" for t in ts}
    if "orchestrator" not in names: log("orchestrator window is not running")
    now = time.time()
    for t in ts:
        name, status = t.get("name") or "", t.get("status", "")
        if t.get("state") != "live" or not name.startswith(("issue-", "review-", "intake")): continue
        screen = screen_text(name) if status in ("blocked", "done", "idle") else ""
        q = R.pending_question(screen) if status in ("done", "idle") else ""
        if status == "blocked" or q:
            since = waiting_since.setdefault(name, now)
            tail = chr(10).join(l for l in screen.splitlines() if l.strip() and not set(l.strip()) <= set("─╌│ "))[-1500:]
            if status == "blocked" and "trust this folder" in screen and now - since < 120: continue   # the runner accepts this dialog itself
            if status == "blocked" and now - since < 90: continue                                        # short menus the runner/owner answers at once: no alarm
            h = hashlib.sha1((q or tail[-600:]).encode()).hexdigest()
            url = OQ.post(name, q, tail, why="חלון העבודה נעצר ומחכה לתשובה לפני שימשיך", keep="judgment", card=OQ.worker_card(name))                        # #193, #3737: into the pinned owner-questions issue (once; retried while gh fails)
            if url: log(f"posted owner question for {name}: {url}")
            if told.get(name) != h:
                told[name] = h
                pin(t, True)
                what = f"asks: {q}" if q else "is waiting for an answer"
                alarm("WAITING", f"{name}-{h[:6]}", f"{needs_you_line(name, q, tail)}{chr(10)}WATCHDOG: window {name} {what}. NEW OWNER QUESTION"
                     + (f" (posted: {url})" if url else " (in the 'Questions for the owner' issue)")
                     + f": he answers on the console card or in the chat with the inspector (#875: no PC page, no popup). "
                     f"When it tells you OWNER ANSWERED, relay the answer (`python3 tools/runner/msg.py send {name} ANSWER \"..\"` or the menu option he picks). Its screen ends with:{chr(10)}{tail}")
            m = re.match(r"(?:issue|review)-(\d+)", name)       # fallback for a runner that did not park by itself
            if m and R.should_park(since, now, R.PARK_MINUTES + 3) and R.park_issue(int(m[1]), name, tail, since):
                log(f"parked #{m[1]} ({name} waiting since {time.strftime('%H:%M', time.localtime(since))})")
            continue
        if waiting_since.pop(name, None) is not None: pin(t, False)  # answered: unpin
        if told.get(name) not in (None, "idle"): told.pop(name)       # answered: a later new question is reported again
        if status in ("done", "idle") and name.startswith(("issue-", "review-")):
            marker = "VERDICT:" if name.startswith("review-") else "RESULT:"
            if R.find_marker(screen, marker):
                idle_since.pop(name, None); continue
            first = idle_since.setdefault(name, now)
            if now - first > 600 and told.get(name) != "idle" and not freeze.is_frozen(R.RUNS):   # #1268: no 'stopped' alarm while frozen
                told[name] = "idle"
                alarm("STUCK", name, f"WATCHDOG: {name} stopped 10+ minutes ago without its {marker} line. Read it (hc read {name}) and get it to finish "
                     f"(push, PR, last line {marker} ...), or ask the owner.")
        else:
            idle_since.pop(name, None); told.pop(name, None)

PASS_BACKOFF_S = 300   # #284: the same ready issues as the last start -> no new pass for 5 min (the pass started nothing for them)

def pass_decision(pass_held, key, last, now, backoff=PASS_BACKOFF_S, freed=False):
    """Pure (#284): (start?, why). pass_held: a runner pass holds the 'pass' lock; key: the ready issue numbers;
    last: {'ts', 'key'} of the watchdog's last start or None. #3371 freed: a lane freed after that start: the same-issues backoff never holds a start then."""
    if pass_held: return False, "a runner pass is running"
    if not freed and last and list(last.get("key") or []) == list(key) and now - float(last.get("ts", 0)) < backoff:
        return False, f"back off: same ready issues {list(key)} as the pass started {int(now - float(last['ts']))}s ago"
    return True, ""

def pass_failed(again, gov_zero):
    """Pure (#1491): a pass that started nothing counts as failed (backoff, alert) only when the governor did NOT hold 0 lanes on purpose."""
    return bool(again) and not gov_zero

def _gov_file():
    return R._read_json("governor.json")


ZERO_RECHECK_S = 180      # #5498: a 0 with a newer usage reading than the decision is recomputed after this

def gov_stale(gv, now, startable=0, read_at=None):
    """Pure (#1491): governor.json missing or older than 15 min (the age governor_now() trusts); #1516 review: or a pace brake whose end has passed.
    #5498: or a 0 (lanes or stop) with a usage reading (`read_at`) newer than the decision, at most every ZERO_RECHECK_S."""
    try:
        if startable and gv.get("owner_lanes") != 0 and not gv.get("lane_hold_until") and not gv.get("stop") and not gv.get("pace_brake") and not gv.get("budget_zero") and (gv.get("lanes") or 0) <= 0: return True      # #3289: a 0 with no stop and no brake while work is startable is recomputed at once; #3501: a budget 0 is a known 0
        if read_at and (gv.get("stop") or (gv.get("lanes") or 0) <= 0) and read_at > float(gv["at"]) and now - float(gv["at"]) >= ZERO_RECHECK_S: return True
        if PD.last_end(PD.load()) > float(gv["at"]): return True      # #3564: a pc_down since the reading: recompute at once
        return PD.up_age(float(gv["at"]), now, PD.load()) >= 15 * 60 or R.pace_brake_over(gv, now) or R.budget_zero.over(gv, now)
    except (KeyError, TypeError, ValueError): return True

def refresh_governor(issues, now=None):
    """#1491: a 0-lane hold (night floor 0) starts no pass, and only a pass wrote governor.json, so the 0 held until 07:00 whatever the week
    meter did. Stale -> recompute it here with the pass's own governor (local usage files, no gh call) so pass_now() reads a real value. -> gv or None."""
    now = time.time() if now is None else now
    try: read_at = R._ts(json.loads((R.RUNS / "usage.json").read_text(encoding="utf-8")).get("at"))
    except (OSError, ValueError, AttributeError): read_at = None
    previous = _gov_file()
    order = R.lane_order(now, previous.get("week_reset"), previous.get("week_reset_seen"))
    hold_ended = previous.get("lane_hold_until") is not None and previous["lane_hold_until"] <= now
    if not hold_ended and order == previous.get("lane_order", {}) and not gov_stale(previous, now, R.ready_count(issues), read_at):
        return None
    busy = [i["number"] for i in R.lane_issues(issues) if "in-progress" in i["labels"]]      # #910
    return R.governor_pass(R.remote_busy(busy), now, ready=R.ready_count(issues), models=R.busy_models(issues), waiting=R.waiting_count(issues))

ZERO_ALARM_S = 300      # #5498: with the watchdog's loop this stays inside the 10 min of the issue

def zero_lanes_tick(issues, now=None):
    """#5498: 0 lanes while work is ready for ZERO_ALARM_S (PC-off time not counted) -> one alarm to the orchestrator that names the reason."""
    now = time.time() if now is None else now
    gv, p = _gov_file(), R.RUNS / "zero_lanes.json"
    zero = bool(gv) and R.LOCAL_LANES == 0 and (gv.get("stop") or (gv.get("lanes") or 0) <= 0)
    ready = R.ready_count(issues) if zero else 0
    if not ready:
        p.unlink(missing_ok=True); return
    try: since = float(json.loads(p.read_text(encoding="utf-8"))["since"])
    except (OSError, ValueError, KeyError, TypeError):
        since = now; p.write_text(json.dumps({"since": now}), encoding="utf-8")
    age = PD.up_age(since, now, PD.load())
    if age < ZERO_ALARM_S: return
    why = (R.zero_note(gv, now) or {}).get("text", "")
    alarm("ZERO-LANES", "lanes", f"ALARM: 0 lanes for {age / 60:.0f} min with {ready} ready task(s). Reason: {why}. Rule: {gv.get('rule') or gv.get('why') or '?'}")

def last_pass_start():
    try: return json.loads((R.RUNS / "pass_start.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return None

def note_pass_start(key, now, rc=None, tail=None):
    """#1504: rc / tail (exit code and last lines of the `hc run` that started the pass) are added once the start returned."""
    R.RUNS.mkdir(parents=True, exist_ok=True)
    d = {"ts": now, "key": list(key)}
    if rc is not None: d.update(rc=rc, tail=tail or "")
    (R.RUNS / "pass_start.json").write_text(json.dumps(d), encoding="utf-8")

def mark_pass_live(now):
    """#1808: a run-pass window was seen live after the last start = that start worked (the issues may start a few seconds later). Adds live_at to pass_start.json."""
    d = last_pass_start()
    if not d or not d.get("ts"): return
    d["live_at"] = now
    try: (R.RUNS / "pass_start.json").write_text(json.dumps(d), encoding="utf-8")
    except OSError: pass

def pass_worked(last, events=()):
    """Pure (#1808): did the last pass start really start? Yes when its run-pass window was seen live (live_at), or a runner 'start' event is not older than the start.
    The cause of the false alarm: rc 0 + 'same ready issues again' was read as 'started nothing' although the window was live and the issues start a few seconds
    after it loads (the launcher output and the ready list were read, not the window, lock or lanes). A start with no window and no event is still a failure."""
    if not last: return False
    if last.get("live_at"): return True
    try: ts = float(last.get("ts", 0))
    except (TypeError, ValueError): return False
    return any(e.get("event") == "start" and float(e.get("ts") or 0) >= ts for e in events or () if isinstance(e, dict))

def tail_lines(out, n=3, width=300):
    """Pure (#1504): the last n non-empty lines of a command's output on one line, cut to `width` chars."""
    return " | ".join([l.strip() for l in (out or "").splitlines() if l.strip()][-n:])[-width:]

def pass_reason(last, own=None):
    """Pure (#1504): why the run-pass counts as failed = what the last start of it returned. Never empty.
    #4336 own: the pass's own pass.json ({idle_cause, step}): why it started nothing for ready issues, named in the alarm (not only the launcher's rc)."""
    if not last: return "no earlier pass start is recorded"
    ready = ", ".join("#%s" % n for n in last.get("key") or []) or "none"
    rc, tail = last.get("rc"), last.get("tail") or ""
    if rc is None: base = f"the last pass start for ready issues {ready} has no recorded result"
    elif rc != 0: base = f"the last pass start for ready issues {ready} exited rc {rc}: {tail or 'no output'}"
    else: base = f"the last pass start for ready issues {ready} returned rc 0 but started nothing" + (f" (output: {tail})" if tail else "")
    why = "; ".join(x for x in ((own or {}).get("step"), (own or {}).get("idle_cause")) if x)
    return base + (f". The pass says: {why}" if why else "")

def _pass_own():
    try: return json.loads((R.RUNS / "pass.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return None

LANE_READ_BUDGET_S = 80   # #3719: reads of the lane check stop after this (step limit 120 s): the rest of the ready issues are no candidate this tick

def refuse_unreadable(refuse, key="check_lanes", budget_s=None, clock=time.monotonic, unknown_ok=False):
    """#2247: a pass_choice refusal that reads GitHub, safe for the watchdog: a refused read (budget guard, ReadRefused) = unknown, so the issue is not
    a candidate this tick (True) and the step goes on; one log line per hour per key. (run_pass has the same in runner.refuse_safe.)"""
    t_start, asked = clock(), {}
    def f(n):
        if R.remote.step_cancelled(): raise R.remote.StepCancelled("step abandoned (#3719)")   # #3719: the loop over the issues ends at once
        if n in asked: return asked[n]                                                       # #3739: one check per issue and tick, also after the budget ran out (a cleared issue stays a candidate)
        if budget_s is not None and clock() - t_start > budget_s: return not unknown_ok                # #3719: out of time: start from the issues checked so far (not kept: never checked)
        try: asked[n] = refuse(n)
        except R.remote.ReadRefused as e:
            asked[n] = not unknown_ok      # #3949: unknown_ok (check_lanes): a refused read leaves the issue a candidate; the pass it starts checks again itself (runner.refuse_safe)
            k, t = (key, "read refused"), time.time()
            if t - _step_err.get(k, -STEP_ERR_EVERY_S) >= STEP_ERR_EVERY_S:
                _step_err[k] = t; log(f"{key}: #{n} not started this tick: {e} (#2247)")
        return asked[n]
    return f

def note_all_refused(issues, now=None):
    """#5056: this check found nothing to start, so no pass starts: record its refusals in pass.json for ALL-PICKS-REFUSED. A stop or a 0-lane hold is no refusal;
    a live pass writes its own result (its issue locks are no refusal either)."""
    try:
        now = time.time() if now is None else now
        if R.FileLock("pass").held_by_other(): return
        gv = _gov_file()
        held = gv.get("stop") or R.night_zero_held(gv, now) or R.pace_brake_held(gv, now) or R.budget_zero.held(gv, now)
        import dot_snapshot, runner_fill
        if not held and R.ci_queue_why():      # #5915: a hold, not a refusal; the idle alarms read this as their reason
            return dot_snapshot.write_pass(R.RUNS, R.ready_count(issues), 0, "the CI queue is long", now=now, code="CI-QUEUE")
        refusals = {} if held else __import__("reason").refused_all(R.PICK_WHY, R.PICK_REFUSED)
        if refusals: runner_fill.save_pass_holds([], {}, refusals, now=now)
        dot_snapshot.note_refused(R.RUNS, refusals, R.ready_count(issues), R.PICK_WHY[0] if R.PICK_WHY else "", now)
    except Exception as e: log(f"all-refused note failed: {e!r}")

PASS_LOCK_GRACE_S = 60      # #5527: a run-pass window just started has not taken pass.lock yet

# #6591: a step's read is kept while the item's stamp (from a shared open list) is the same, never past `ttl`. No stamp or no answer = always read.
# Never for a read right before a merge or a review start.
REUSE_S = 600
PR_WAIT_REUSE_S = 300      # a PR's checks and an owner answer move no stamp
_reuse = {}                # key -> (stamp, read at, value)

def reused(key, stamp, read, ttl=REUSE_S):
    """-> (value, True when it is a kept one)."""
    now, kept = time.time(), _reuse.get(key)
    if stamp is not None and kept and kept[0] == stamp and now - kept[1] < ttl: return kept[2], True
    value = read()
    if value is None or stamp is None: _reuse.pop(key, None)
    else: _reuse[key] = (stamp, now, value)
    return value, False

def _open_prs_complete(section, count):
    total = section.get("open_prs")
    return "prs" in section and (section.get("prs_complete") or isinstance(total, int) and count >= total)


def open_rows(kind, fields):
    """Stamp rows from the shared snapshot, falling back when it cannot answer."""
    cache = R.ghcache._usable(time.time())
    if cache:
        dirty = R.ghcache._dirty_since(cache["ts"])
        if not {"*", "?", "@" + kind} & dirty:
            if kind == "issue" and cache.get("open_complete"):
                return {row["number"]: row for row in cache["open"]}
            if kind == "pr" and "new" not in dirty:
                rows = {row["number"]: row for row in cache.get("prs") or [] if row.get("state") == "OPEN"}
                if _open_prs_complete(cache, len(rows)): return rows
    rc, out = _gh_read(kind, "list", "--state", "open", "--limit", "5000" if kind == "issue" else "100", "--json", fields)
    try: return {} if rc else {r["number"]: r for r in json.loads(out)}
    except (ValueError, KeyError, TypeError): return {}


def wait_stamp(n, issue, prs):
    """What can change the answer of pr_waits(n): the issue, the PRs that name it, the files of its run folder. None (no PR list, no issue time) = read."""
    if prs is None or not issue.get("updatedAt"): return None
    named = re.compile(rf"#{n}(?!\d)")
    mine = sorted((p, r.get("headRefOid"), r.get("updatedAt"), bool(r.get("isDraft"))) for p, r in prs.items()
                  if re.match(rf"(?:lane/|claude/github-issue-){n}(?!\d)", r.get("headRefName") or "") or named.search(r.get("body") or ""))
    try: files = sorted((f.name, f.stat().st_mtime_ns) for f in (R.RUNS / str(n)).iterdir())
    except OSError: files = []
    return issue.get("updatedAt"), tuple(mine), tuple(files)

def check_lanes(ts):
    import freeze
    if freeze.is_frozen(R.RUNS): return     # #139: frozen, start no runner pass
    if any((t.get("name") or "").startswith("run-pass") and t.get("state") == "live" for t in ts):
        mark_pass_live(time.time())                              # #1808: a live window = the last start worked
        if R.FileLock("pass").held_by_other() or time.time() - float((last_pass_start() or {}).get("ts") or 0) < PASS_LOCK_GRACE_S: return      # #5527: a window that only does housekeeping (pass.lock free) holds no start
    # This is a readiness hint. The pass rechecks its picks. An unusable
    # snapshot falls back to the existing REST-first read.
    cmd = ["gh", "issue", "list", "--state", "open", "--limit", "5000",
           "--json", "number,labels,createdAt,updatedAt,title,body"]
    hit = R.ghcache.answer(cmd + ["--repo", R.REPO])
    rc, out = hit if hit is not None else _gh_read(*cmd[1:])
    if rc: return
    issues = [{**i, "labels": [l["name"] for l in i["labels"]]} for i in json.loads(out)]
    __import__("provider_run").refusal_watch(R, issues, tell)      # #5346: Codex refused over 30 min with ready work = one alarm
    if not os.environ.get("OREN_TEST"): __import__("provider_run").setup_watch(R, tell)      # #5755: Codex enabled but not set up here = one alarm
    if not os.environ.get("OREN_TEST"): __import__("provider_run").agy_watch(R, tell)      # #6186: agy enabled but unused, or its usage unknown = one alarm
    refresh_governor(issues)                        # #1491: no pass for 15 min -> a fresh governor value first (a stale night 0 is lifted when the meter allows)
    zero_lanes_tick(issues)                         # #5498: still 0 with ready work = an alarm with the reason
    labels = {i["number"]: i["labels"] for i in issues}      # #6427: no live label read for a listed issue
    import startup
    by = {i["number"]: i for i in issues}
    cache = startup._cache() or {}
    sections = [cache, *([cache.get("game") or {}] if R.ghcache.GAME else [])]
    prs = {(repo, p["number"]): p for repo, section in enumerate(sections)
           for p in section.get("prs") or [] if p.get("state", "OPEN") == "OPEN"}
    if not prs and not all(_open_prs_complete(s, 0) for s in sections):
        prs = None
    def pr_waits(n):      # #6591, #6691: both answers are kept, "no wait" too (the common task has no PR); only a hint: the pass it starts checks its picks live
        return reused(("waits", n), wait_stamp(n, by.get(n, {}), prs), lambda: bool(R.pr_waits(n)), PR_WAIT_REUSE_S)[0]
    def waits(n):      # #5056: name a PR-wait pick's rule for ALL-PICKS-REFUSED, as run_pass does (REFUSED)
        guard = R.guard_refused(n)      # #5402: run_pass refuses it too: the check looks at the next task instead
        pr = guard or pr_waits(n); w = pr or R.queue_holds(n, labels.get(n)); R.REFUSED.pop(n, None)      # #5915: a long CI queue starts no pass for a new task
        if w: R.REFUSED[n] = "start-guard" if guard else "pr-wait" if pr else "ci-queue"
        return w
    ready = [i for i, _ in R.pass_now(issues, refuse=refuse_unreadable(waits, budget_s=LANE_READ_BUDGET_S, unknown_ok=True))]   # #3949: slow or refused GitHub reads never stop a pass from starting     # #2001: an issue whose PR waits (merge-OK hold, no step) is no candidate and takes no slot; #279: the pass's own lane check; no free lane -> no pass (and no gh call of it)
    if not ready: note_all_refused(issues)          # #5056: before the extra slot's check (it runs pass_choice again)
    ready = ready or __import__("provider_run").extra_ready(R, issues, refuse_unreadable(lambda n: pr_waits(n) or R.queue_holds(n, labels.get(n)), budget_s=LANE_READ_BUDGET_S, unknown_ok=True))      # #5098: nothing for Claude, maybe one for the extra slot
    ready = ready + R.after_pending(issues)      # #5562: a merge outside a run needs a pass for its closing step, with no start
    if not ready: return
    key, now = tuple(sorted(i["number"] for i in ready)), time.time()
    last = last_pass_start()
    freed = bool(last and R.lane_freed_since(float(last.get("ts") or 0)))   # #3371: a lane freed after the last start: no same-key backoff (a new situation, not a repeat of a pass that started nothing)
    ok, why = pass_decision(R.FileLock("pass").held_by_other(), key, last, now, freed=freed)   # #284/#250: one pass alive at a time
    if not ok: return
    again = not freed and bool(last and list(last.get("key") or []) == list(key))   # #842: same ready issues as the last start = that pass started nothing
    if again and pass_worked(last, __import__("stats").read_events(R.RUNS / "stats.jsonl")[-500:]): again = False   # #1808: unless its window was live / an issue started
    if again and not BO.due("run-pass", now): return
    if pass_failed(again, R.night_zero_held(_gov_file(), now) or R.pace_brake_held(_gov_file(), now) or R.budget_zero.held(_gov_file(), now)):   # a new ready issue resets the wait; #1491: a pass held at 0 lanes is no failure
        BO.failed("run-pass", now, tell, reason=pass_reason(last, _pass_own()))                                      # #1504: the alarm names why
    else: BO.ok("run-pass", now, tell)
    note_pass_start(key, now)
    orch = (R.hc_json("get", "orchestrator", "--json") or {}).get("address", "")
    name = f"run-pass-{int(time.time()) % 100000}"
    rc, out = R.run(R.pass_cmd(name, orch), timeout=60)   # #279: notify off; the pass tells the orchestrator only when it started/blocked something
    tail = tail_lines(out)
    note_pass_start(key, now, rc, tail)                   # #1504: the result is kept for the alarm of the next failed pass
    log(f"free lane + ready issue -> started {name} (rc {rc})" + (f": {tail}" if rc else ""))
    if rc: R.log_line(f"{R.now()} run-pass start {name} FAILED rc {rc}: {tail or 'no output'}")   # #1504: runner.log had no error line

INTAKE_DONE = ("done", "idle")      # #3296: a live intake window in these states has ended its turn: it holds no slot
INTAKE_STALE_MIN = 60               # #3296: a needs-triage issue this old with no intake window goes to the orchestrator
INTAKE_TRIED = R.RUNS / "intake_tried.json"   # issue number -> last time its window was opened (rotation)
INTAKE_COOLDOWN_MIN = 30            # #3296: an issue whose window was opened less than this ago is not opened again

def _intake_busy(ts):
    return any((t.get("name") or "").startswith("intake") and t.get("state") == "live" and (t.get("status") not in INTAKE_DONE or t.get("waiting")) for t in ts)   # a done window that waits for the owner's answer (QUESTION:) still holds the slot

INTAKE_OWN_EDIT_S = 2 * 3600

def _needs_info_due(i, tried, now):
    """#4805: a needs-info issue (not needs-triage) already tried is reopened only when it changed since (updatedAt) or once a day."""
    t = tried.get(i["number"], 0)
    if not t or "needs-triage" in i["labels"] or "needs-info" not in i["labels"]: return True
    import calendar
    try: up = calendar.timegm(time.strptime((i.get("updatedAt") or "")[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError: up = 0
    return up > t + INTAKE_OWN_EDIT_S or now - t >= 24 * 3600      # the window's own comments (first 2 h) are no change

def pick_intake(issues, ts, tried=None, now=None):
    """Pure (pass now): the needs-triage / needs-info issue whose window was opened longest ago (never-tried first, then oldest),
    unless a working intake-* window is live (never two). A done/idle window does not block (#3296), but its own issue is
    skipped, and so is an issue tried less than INTAKE_COOLDOWN_MIN ago (no reopen every tick). issues: labels as names."""
    if _intake_busy(ts): return None
    tried = tried or {}
    now = time.time() if now is None else now
    live = {t.get("name") for t in ts if t.get("state") == "live"}
    cand = [i for i in issues if {"needs-triage", "needs-info"} & set(i["labels"]) and not {"ready-for-agent", "followup"} & set(i["labels"]) and f"intake-{i['number']}" not in live   # #3988: a follow-up never needs the owner
            and now - tried.get(i["number"], 0) >= INTAKE_COOLDOWN_MIN * 60 and _needs_info_due(i, tried, now)]
    return min(cand, key=lambda i: (tried.get(i["number"], 0), i.get("createdAt") or "", i["number"])) if cand else None

def stale_triage(issues, ts, now, min_age=INTAKE_STALE_MIN):
    """Pure (#3296): needs-triage issues older than min_age minutes (createdAt, UTC) with no intake-<n> window."""
    import calendar
    have = {t.get("name") for t in ts}
    out = []
    for i in issues:
        if "needs-triage" not in i["labels"] or {"ready-for-agent", "followup"} & set(i["labels"]) or f"intake-{i['number']}" in have: continue   # #3652: already triaged; #3988: a follow-up never goes to intake
        try: t0 = calendar.timegm(time.strptime((i.get("createdAt") or "")[:19], "%Y-%m-%dT%H:%M:%S"))
        except ValueError: continue
        if now - t0 >= min_age * 60: out.append(i)
    return out

def mark_waiting(ts):
    """Copy of ts: live done/idle intake windows get waiting = R.waiting_now(...) (their screen ends in a QUESTION: for the owner)."""
    return [{**t, "waiting": R.waiting_now(t.get("status"), screen_text(t["name"]))}
            if (t.get("name") or "").startswith("intake") and t.get("state") == "live" and t.get("status") in INTAKE_DONE else t for t in ts]

def check_intake(ts):
    """Owner lane: open ONE `intake-<n>` window (grill-me) for the oldest issue that needs the owner; tell the orchestrator."""
    ts = mark_waiting(ts)
    if _intake_busy(ts): return
    rc, out = _gh_read("issue", "list", "--state", "open", "--limit", "5000", "--json", "number,labels,createdAt,updatedAt,title")
    if rc: return
    issues = [{**x, "labels": [l["name"] for l in x["labels"]]} for x in json.loads(out)]
    try: tried = {int(k): v for k, v in json.loads(INTAKE_TRIED.read_text(encoding="utf-8")).items()}
    except (OSError, ValueError): tried = {}
    for x in issues:    # #3652: ready-for-agent + leftover needs-triage -> the watchdog tick removes needs-triage
        if "ready-for-agent" in x["labels"] and "needs-triage" in x["labels"]:
            R.gh("issue", "edit", str(x["number"]), "--remove-label", "needs-triage")
    stale = stale_triage(issues, ts, time.time())
    if stale: alarm("INTAKE-IDLE", "needs-triage", "needs-triage older than %d min with no intake window: %s" % (INTAKE_STALE_MIN, ", ".join(f"#{x['number']}" for x in stale)), info=True)
    now = time.time()
    i = pick_intake(issues, ts, tried, now)
    if not i: return
    tried[i["number"]] = now
    try: INTAKE_TRIED.parent.mkdir(parents=True, exist_ok=True); INTAKE_TRIED.write_text(json.dumps(tried), encoding="utf-8")
    except OSError: pass
    n, name = i["number"], f"intake-{i['number']}"
    import recover, lean_start
    prompt = (f"/grill-me issue #{n} (python3 tools/runner/view.py issue {n}: trusted authors only), then write the result into #{n} (#5438): "
              f"#{n}'s body gets the '## Acceptance' section (3-7 checkable points + the tests that prove them) and 'Out of scope' (#186), #{n} stays open "
              f"and becomes ready-for-agent. One piece of work = no new ticket. If there are really separate parts, #{n} keeps the first part and /to-tickets "
              f"files new tickets only for further separate parts, each names #{n} and has the same sections; never a one-for-one replacement of #{n}, "
              f"and #{n} is not closed for the split. If #{n} repeats a bug that already has an open issue: add a comment there, close #{n} as a duplicate, "
              f"file nothing. A different bug found during intake is still filed. If #{n} is only waiting because it has no Acceptance section, "
              f"skip the grilling: just write that section. " + recover.TRIAGE_STEPS)
    model, effort = recover.inbox_pick(R)      # #5108
    args = model_pins.pin(["--bg", "--outlive-parent", *R.space_args(name), "--name", name, "--cwd", R.CFG.get("main_checkout", str(R.ROOT)),
           "--label", f"issue={n}", "--label", "role=intake", shutil.which("claude") or "claude", "--model", model, "--effort", effort, *lean_start.flags("intake"), R.argv_prompt(name, prompt)])
    rc, out = R.TERMS.run(*args, timeout=60)
    log(f"owner lane: opened {name} (rc {rc})")
    # #3521: no NEEDS YOU just because the window opened; check_windows tells once per question when it really waits

FINISHED_RE = re.compile(r"^(run|issue|review|intake|resolve)-|^watchdog|^flowtest")
IDLE_MIN = 15      # a live issue/review/intake window done/idle this long, with no live run-<n>, only holds RAM
PARKED_MIN = 60    # #123: a parked (blocked) issue's done/idle windows, after this long
quiet_since = {}   # live window name -> first time seen done/idle

def leftovers(ts, closed, blocked, human=frozenset(), stale=frozenset(), busy=frozenset(), old=frozenset(), passed=frozenset()):
    """Pure: names of windows to close. ts = hc terminals (name, state, status, marker True/False),
    closed = closed issue numbers, blocked = issue numbers labelled blocked (parked: keep their windows for the owner),
    human = issue numbers labelled ready-for-human (owner may look), stale = live window names done/idle for IDLE_MIN+,
    busy = issue numbers whose runner still holds issue-<n>.lock (#113: a CI merge auto-closes the issue before the deploy),
    old = live window names done/idle for PARKED_MIN+ (#123: a parked issue's windows go then; its screen is in the park comment)."""
    live = {t["name"] for t in ts if t.get("state") == "live"}
    live_run = {int(m.group(1)) for x in live for m in [re.match(r"^run-(\d+)(-\w+)?$", x)] if m}
    out = []
    for t in ts:
        name = t.get("name") or ""
        if t.get("state") != "live" and FINISHED_RE.match(name):            # any finished terminal: remove it (by address)
            if name not in live and name not in out: out.append(name)
            continue
        m = re.match(r"^(issue|review|run|intake)-(\d+)(-fix|-2|-resolve\d+)?$", name)   # #110: resolve rounds too
        if not m: continue
        n, role, suffix = int(m.group(2)), m.group(1), m.group(3) or ""
        if t.get("state") != "live": continue
        if n in passed and role in ("issue", "review") and not suffix.startswith("-resolve") and t.get("status") in ("done", "idle"):
            out.append(name); continue                                      # #164: review passed, runner only merges now
        if n in busy: continue                                              # #113: runner still deploying/closing it
        if role == "intake" and t.get("status") in INTAKE_DONE and (not t.get("waiting") or name in old): out.append(name); continue   # #3296: a finished intake window goes at once, unless it waits for the owner's answer (until PARKED_MIN)
        if n in closed: out.append(name); continue                          # issue done: everything for it goes (#123: even if labelled blocked)
        if n in blocked:                                                    # parked: the owner may look, for PARKED_MIN
            if name in old: out.append(name)
            continue
        if role != "run" and name in stale and n not in live_run and n not in human: out.append(name); continue
        if role in ("run", "intake") or t.get("status") not in ("done", "idle") or not t.get("marker"): continue
        # a worker/reviewer that printed its RESULT/VERDICT and was superseded by the next step's window
        if suffix.startswith("-resolve"):                                   # #110: superseded by the next resolve round
            if f"issue-{n}-resolve{int(suffix[8:]) + 1}" in live: out.append(name)
            continue
        later = {"issue": [f"review-{n}", f"review-{n}-2", f"issue-{n}-fix"] if not suffix else [f"review-{n}-2"],
                 "review": [f"issue-{n}-fix"] if not suffix else []}[role]
        if any(x in live for x in later): out.append(name)
    return out

def review_passed(nums, events=None, ever=False):
    """#164: issues whose CURRENT run (after its last start) has a review_pass event in stats.jsonl.
    ever=True (#1165): any review_pass in the history counts, a later auto-resume start does not clear it (held PRs)."""
    if events is None:
        import stats; events = stats.read_events(R.RUNS / "stats.jsonl")
    start, ok = {}, set()
    for e in sorted(events, key=lambda e: e.get("ts", 0)):
        n = e.get("issue")
        if n not in nums: continue
        if e.get("event") == "start": start[n] = e["ts"]; (None if ever else ok.discard(n))
        elif e.get("event") == "review_pass" and n in start: ok.add(n)
    return ok

def window_issues(nums):
    """#6591: (closed, blocked, ready-for-human) of the issues that live windows name, from the shared open list; only a number missing
    from it is read on its own, live, before its window is closed. None = GitHub unreadable."""
    if not nums: return set(), set(), set()
    open_ = open_issue_labels()
    if open_ is None: return None
    labels, closed = {n: open_[n] for n in nums if n in open_}, set()
    for n in nums - set(open_):
        rc, out = R.gh("issue", "view", str(n), "--json", "number,state,labels")
        if rc: return None
        i = json.loads(out)
        labels[n] = [l["name"] for l in i["labels"]]
        if i["state"] == "CLOSED": closed.add(n)
    return closed, {n for n, ls in labels.items() if NL.held(ls)}, {n for n, ls in labels.items() if "ready-for-human" in ls}

def cleanup(ts):
    nums = {int(m.group(1)) for t in ts if t.get("state") == "live" for m in [re.match(r"^(?:issue|review|run|intake)-(\d+)", t.get("name") or "")] if m}
    known = window_issues(nums)
    if known is None: return
    closed, blocked, human = known
    rows, now, stale, old = [], time.time(), set(), set()
    for t in ts:
        name = t.get("name") or ""
        if not FINISHED_RE.match(name): continue
        if t.get("state") == "live" and t.get("status") in ("done", "idle"):
            q = now - quiet_since.setdefault(name, now)
            if q >= IDLE_MIN * 60: stale.add(name)
            if q >= PARKED_MIN * 60: old.add(name)
        else: quiet_since.pop(name, None)
        if t.get("state") == "live" and not re.match(r"^(issue|review|run|intake)-\d+", name): continue   # never touch live watchdog etc.
        mk = "VERDICT:" if name.startswith("review-") else "RESULT:"
        idle = t.get("state") == "live" and t.get("status") in ("done", "idle")
        intake = t.get("state") == "live" and name.startswith("intake-")
        tail = screen_tail(name, 40) if idle or intake else ""      # #6591: one read of the screen, only when it can matter
        marker = idle and bool(R.find_marker(tail, mk))
        waiting = intake and R.waiting_now(t.get("status"), tail)
        rows.append({**t, "name": name, "marker": marker, "waiting": waiting})
    nums = {int(m.group(1)) for t in rows for m in [re.match(r"^\w+-(\d+)", t["name"])] if m}
    busy = {n for n in nums if R.FileLock(f"issue-{n}").held_by_other()}
    for name in leftovers(rows, closed, blocked, human, stale, busy, old, review_passed(nums)):
        # act on the ADDRESS of the matching row, never the bare name: a finished terminal can share its
        # name with a new live one, and `hc kill <name>` would hit the live one.
        for t in rows:
            if t["name"] != name or not t.get("address"): continue
            if t.get("state") == "live": R.hc("kill", t["address"], timeout=30)
            R.hc("rm", t["address"], timeout=30)
            log(f"closed window {name} ({t['address']}, was {t.get('state')})")

# ---------- Finished terminal sweep, independent of GitHub ----------
SWEEP_RE = re.compile(r"^(run|issue|review|resolve|question)-")   # run-pass-* too; never control windows
SWEEP_MIN = 5
SWEEP_OTHER_MIN = 60
SWEEP_SEEN = R.RUNS / "sweep_seen.json"   # address -> first time seen finished; on disk, so a reload of this file keeps it

def _load_seen():
    try: return json.loads(SWEEP_SEEN.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def _save_seen(seen):
    try: R.RUNS.mkdir(parents=True, exist_ok=True); SWEEP_SEEN.write_text(json.dumps(seen), encoding="utf-8")
    except OSError: pass

def finished_old(ts, seen, now, min_age=SWEEP_MIN):
    """Return finished non-control terminals after 5 minutes for lanes or 60 for other programs. Updates seen."""
    import recover
    out, fin = [], set()
    for t in ts:
        a, name = t.get("address"), t.get("name") or ""
        if not a or t.get("state") not in recover.FINISHED or recover.control_role(t): continue
        age = min_age if SWEEP_RE.match(name) else SWEEP_OTHER_MIN
        fin.add(a)
        t0 = t["finished_ms"] / 1000 if t.get("finished_ms") else seen.setdefault(a, now)   # herdr's own finish time when given
        if now - t0 >= age * 60: out.append((name, a))
    for a in [a for a in seen if a not in fin]: seen.pop(a)
    return out

def sweep_tick(ts, now=None, seen=None, hc=None, say=None):
    """#492: rm (by address) the expired finished terminals; one log line with the count, none when 0. -> count."""
    disk = seen is None
    seen = _load_seen() if disk else seen
    hc, say = hc or R.hc, say or log
    gone = [(n, a) for n, a in finished_old(ts, seen, now or time.time()) if hc("rm", a, timeout=30)[0] == 0]
    for _, a in gone: seen.pop(a, None)
    if disk: _save_seen(seen)
    if gone: say(f"sweep: removed {len(gone)} finished terminal(s) past their grace period: " + " ".join(n or a for n, a in gone[:20]))
    return len(gone)

CONTROL_RECHECK_S = 60   # #935: a role missing on the first look is looked at again after this long, inside the same call (not one tick later)

def check_control(ts, now=None, sleep=None, reread=None, recheck=False):
    """#140: a finished control terminal is removed (by address) and started again, same command as recover.
    #935: a control role with NO terminal (tab closed by hand) is started after 2 checks in a row. One start per role per tick, and a role
    just started counts as present for 10 min. Nothing starts while recover runs, while frozen, or when `hc ls` gave no rows (stale view)."""
    import recover, freeze
    now = now or time.time()
    if not ts or freeze.is_frozen(R.RUNS) or not _here("control"): return      # #5323: a role that another machine holds is not missing here
    try:
        if R.FileLock("recover").held_by_other(): return
    except Exception: pass
    f = R.RUNS / "control_state.json"
    state = read_state(f)
    import inspector_off; off = inspector_off.away()      # #6835: silent on purpose: never started here
    plan, state = recover.control_plan(state, ts, now, off=off)
    rows = ts
    if not plan and recover.missing_control(ts, off) and (recheck or reread is not None):
        (sleep or time.sleep)(CONTROL_RECHECK_S)      # #935: tick length made 'two checks' ~5 min; the 2nd check is one `hc ls` after the grace
        ts2 = (reread or (lambda: (R.hc_json("ls", "--all", "--json") or {}).get("terminals", [])))()
        if ts2: plan, state = recover.control_plan(state, ts2, now + CONTROL_RECHECK_S, off=off); rows = ts2
    try: f.write_text(json.dumps(state), encoding="utf-8")
    except OSError: pass
    import control_health as CH
    for name, addrs, why in plan:
        if R.CFG.get("control_health", True) and not CH.restart_gate(name, time.time(), lambda t: _tg(t)): __import__("hygiene_flags").acted("control_health", key=f"pause-{name}-{int(time.time() // 1800)}"); continue   # #890: 3 restarts in 30 min -> one message, pause 30 min
        old = recover._try(lambda: recover._outgoing(R, name, next((t for t in rows if t.get("address") in addrs), None)), log, f"archive: {name}")      # #3572: the dead session, read before the start
        stuck, alive = [], []
        for a in addrs:
            if why == "finished": R.hc("rm", a, timeout=30)
            else:
                r = recover.clear_tab(lambda *x: R.hc(*x, timeout=30), a)   # #1206: kill a live shell tab (re-read first), check it is gone
                if r is None: alive.append(a)
                elif not r: stuck.append(a)
        if alive:                                     # #1206: the tab is a live claude after all: no kill, no start
            log(f"{name}: tab {', '.join(alive)} is live claude, left alone (not started)"); continue
        rc = recover.start_control(R, name)
        word = "had finished" if why == "finished" else "was closed (no tab)"
        log(f"{name} {word}: restarted (rc {rc})")
        try: import journal_events; journal_events.on_restart(R.RUNS, "control", name, rc, "finished" if why == "finished" else "closed")      # #2895: a control session restart in the factory journal
        except Exception: pass
        if rc != 0:                                   # #1206: a failed start reaches the owner channel, not only the log
            alarm("CONTROL-START-FAILED", name, f"WATCHDOG: could not start {name} (rc {rc}): {getattr(recover.start_control, 'last_out', '') or 'no output'}"
                  + (f"; old tab {', '.join(stuck)} could not be removed" if stuck else ""))
        if rc == 0 and name != "orchestrator": alarm("RESTARTED", name, f"WATCHDOG: {name} {word}; restarted it", info=True)
        if rc == 0 and old: recover._try(lambda: recover._archive_old(R, name, old), log, f"archive: {name}")      # #3572: archive_old checks the successor is live

def control_mismatch_tick(ts):
    """#1208: a control tab whose remote-control name or first prompt names another role than the tab (inspector work in the tab named inbox) -> ONE alarm line per tab, no owner question. Read-only."""
    import recover
    for tr, cr, addr in recover.tab_mismatches(ts):
        alarm("CONTROL-MISMATCH", tr, recover.mismatch_line(tr, cr, addr))

_orphan = {"last": 0.0}
def orphan_tick(rts):
    """#1209: an in-progress issue whose run died (a PC reboot) but whose lane PR is open is handed to the lanes poller again at the right step (runner.orphan_resumes),
    before any new work; a runner pass is started to bring the poller up. Every pickup is a line in this log. rts = run_rows (live windows + the poller's lanes)."""
    import ghcache, freeze
    if freeze.is_frozen(R.RUNS) or time.time() - _orphan["last"] < 120: return
    _orphan["last"] = time.time()
    c = ghcache.view()
    if not c: return
    issues = [{**i, "labels": [l["name"] if isinstance(l, dict) else l for l in i.get("labels", [])]} for i in c.get("open") or []]
    if not any("in-progress" in i["labels"] for i in issues): return
    live = {int(m[1]) for t in rts if t.get("state") == "live" and (m := re.fullmatch(r"run-(\d+)", t.get("name") or ""))}
    f = R.RUNS / "orphans_seen.json"
    seen = read_state(f)
    import lanes
    comments = {i["number"]: i.get("comments") for i in issues}
    unreadable = False
    whole = {i["number"]: i["comments"] for i in issues if "comments" in i and not i.get("comments_cut")}
    refused = None
    def live_lookup(n):               # #5857: GitHub refuses (budget): the other issues do not each wait for their own three tries; they are asked in the next run
        nonlocal refused
        if refused: raise refused
        try: return R.resume_lookup(n)
        except R.remote.ReadRefused as e: refused = e; raise
    def lookup(n):                    # #4172: the PR from the loop's snapshot (was find_pr + pr view per issue, 46-66 s a run); unreadable snapshot = the old live lookup
        nonlocal unreadable
        pj = _SNAP_UNKNOWN if unreadable else _orphan_pr(n, comments.get(n))
        if pj is _SNAP_UNKNOWN:
            unreadable = True         # #4587: a failed read is never kept, so asking again read the whole list once more for EVERY in-progress issue
        if pj is _SNAP_UNKNOWN or pj is _PR_UNREAD: return live_lookup(n)
        return R.resume_info(n, pj, issue_comments=whole.get(n)) if pj else None
    got = R.orphan_resumes(issues, live, lookup, lambda i: lanes.queue(R.RUNS, i), lambda m: (log(m), R.log_line(f"{R.now()} {m}")), seen, time.time(),
                           locked=lambda n: R.FileLock(f"issue-{n}").held_by_other(), tell=tell)
    try: f.write_text(json.dumps(seen), encoding="utf-8")
    except OSError: pass
    if got and not R.FileLock("pass").held_by_other():
        orch = R.hc_json("get", "orchestrator", "--json").get("address", "")
        rc, out = R.run(R.pass_cmd(f"run-pass-{int(time.time()) % 100000}", orch), timeout=60)   # the pass starts the poller for the queued issues (run_pass: lanes.queued -> spawn_lanes)
        log(f"orphan pickup {', '.join(f'#{n} at {st}' for n, st in got)} -> runner pass started (rc {rc})")

def _tg(text):
    import owner_push; return owner_push.send(text)

def control_tick(ts):
    """#890: heartbeat on the live control sessions (orchestrator/inbox/inspector/executor): error, approval, frozen -> owner push + a note. Read-only."""
    import control_health as CH, inspector_off, recover
    off = inspector_off.away()
    if off: ts = [t for t in ts if recover.control_role(t) not in off]      # #6835
    def get(addr): return R.hc_json("get", addr, "--json") or {}
    def note(role, text): R.hc("send", role, text, timeout=30)
    CH.tick(ts, CH.IO(get=get, read=lambda a, n: R.hc("read", a, "--lines", str(n), timeout=30)[1], tell=note, tg=_tg, log=log, alarm=lambda role, t: alarm("CONTROL", role, t)), time.time(), R.CFG)

_handoff_mem = {}
def handoff_tick(ts):
    """#924: refresh a control session whose context is long (transcript tokens), only when idle and the owner is quiet. One role per tick."""
    import handoff, recover, usage_entities as UE, freeze
    if not _here("control"): ts = [t for t in ts if not recover.control_role(t)]      # #5323: no restart is decided for a session whose log is on the machine that holds it
    if any(handoff.owner_task_tabs(ts)) and not _here("owner_tasks"): ts = [t for t in ts if not str(t.get("name")).startswith("owner-task-")]
    import inspector_off; off = inspector_off.away()      # #6835: a silent inspector is not refreshed
    live = {}
    for t in ts:
        r = recover.control_role(t) if t.get("state") == "live" else None
        if r and t.get("address") and r not in live and r not in off: live[r] = t["address"]
    try: sessions = json.loads((R.RUNS / "control_sessions.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): sessions = {}
    mc = R.CFG.get("main_checkout", str(R.ROOT))
    def busy(role, state, addr, screen):
        q = ""
        if role == "executor":
            try: q = Path(R.CFG.get("executor_queue", "")).read_text(encoding="utf-8")
            except OSError: pass
        return recover.busy_reason(role, state, q, screen, R.CFG.get("handoff_busy_patterns", recover.DEFAULT_BUSY_PATTERNS))
    def screen_of(addr): return R.hc("read", addr, "--lines", "40", timeout=30)[1]
    def tell_role(to, text): R.hc("send", to, text, timeout=30)
    def send_enter(addr, text):      # #1383: HANDOFF NOW to a busy role (by address; the inspector by name)
        out = R.hc("send", addr, text, timeout=30)[1]
        if not str(out).startswith("queued"): R.hc("keys", addr, "enter", timeout=30)      # #5286: nothing typed = no Enter (it would send the owner's half-written line)
    def logboth(m): log(m); handoff._log(R.RUNS, m)
    def red(role, text):          # #1213: a control session stays over the limit / unreadable: alarm + a Hebrew owner push (hourly at most, handoff.py); the send result is logged, a failed send alarms loudly
        handoff.over_alarm(role, text, lambda t: _send_to("orchestrator" if role == "inspector" else "inspector", t), logboth)      # #3350: agents only, never the owner
    import codex_role, role_switch
    role_switch.refresh(R.CFG)
    handoff.tick(dict(moved=lambda role: codex_role.moved(role, R.CFG, R.RUNS), alarm=red, adopt=lambda role, sid, cwd: recover.record_session(R.RUNS, role, sid, cwd), roles=[r for r in recover.CONTROL if r not in off], live=live, cfg=R.CFG, now=time.time(), sessions=sessions, root=UE.projects_root(),
        cwd=lambda role: recover.control_argv(role, mc, "", model_dir=None)[0], known=UE.known_prompts(), classify=UE.classify,
        get=lambda a: R.hc_json("get", a, "--json") or {}, read=screen_of, busy=busy, frozen=freeze.is_frozen(R.RUNS),
        locked=R.FileLock("recover").held_by_other(), refresh=lambda role, force=False, **kw: recover.refresh_role(R, role, force=force, nowait=True, **kw), pending=lambda: recover.pending_roles(R.RUNS / "handoff.json", time.time()), tell=tell_role, orch_alarm=lambda role, t: alarm("HANDOFF", role, t), tg=_tg,
        send=send_enter, handoff_now=lambda role: recover.handoff_now_text(role, str(R.HERE / "handoff.py"), str(R.RUNS / "roles")),   # #1383
        log=logboth, state_file=R.RUNS / "handoff.json", mem=_handoff_mem))
    import owner_task as OT, worker_place
    OT.context_pass(ts, time.time(), send_enter, logboth, lambda t: _send_to("orchestrator", t))      # #5015: a failed restart: ONE alarm, agents only
    if _here("owner_tasks"): worker_place.look_all(R.RUNS, time.time())      # #5325: the workers on other machines (none: no call)

def wakeup_tick(ts):
    """#1751: log the orchestrator wake-ups that ended with no tool call (wakeups.py); the daily usage line shows the last 24 h. Read-only."""
    import wakeups, handoff, recover, usage_entities as UE
    d = next((t for t in ts if t.get("state") == "live" and recover.control_role(t) == "orchestrator"), None)
    if not d: return
    try: sessions = json.loads((R.RUNS / "control_sessions.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): sessions = {}
    mc = R.CFG.get("main_checkout", str(R.ROOT)); now = time.time()
    tp = handoff.find_transcript("orchestrator", sessions, UE.projects_root(), recover.control_argv("orchestrator", mc, "", model_dir=None)[0], now, UE.known_prompts(), UE.classify)
    if not tp: return
    g = R.hc_json("get", d.get("address") or "orchestrator", "--json") or {}
    stt = g.get("status") if isinstance(g.get("status"), dict) else {"state": g.get("status")}
    n = wakeups.tick(tp, (stt.get("state") or "") in ("done", "idle"), now, R.RUNS)
    if n: log(f"wake-ups: {n} empty orchestrator wake-up(s) counted")

def answer_alarm(rule, subject, text, raise_alarm=None):
    """#3205: alerts.raise_alarm with the silent role treated as unreachable (owner push + the inspector, never only a note to the silent role itself). Never to Slack (#5270). -> the alarm route."""
    import alerts
    with _alarm_lock: out = (raise_alarm or alerts.raise_alarm)(rule, subject, text, tell=_send_orch, orch_state="silent")
    log(f"alarm {rule} {subject}: {out}: " + text[:160])
    return out

def jobq_kick():
    """#5283: from the fast pass (every 20 s): the queue's beat (file.py and msg.py queue only while it is fresh) and one drain in its own thread."""
    import jobq
    jobq.beat(R.RUNS); fast_bg("link_tick", link_tick); fast_bg("jobq_tick", jobq_tick)

def link_tick():
    """#5322: messages to and from the other machines of the settings (link.py); with one machine nothing happens."""
    import link
    for l in link.tick(R.RUNS): log("link: " + l)

def jobq_tick():
    """#5283: post the queued writes in order; a job that fails twice (or was interrupted) is one ALARM to the orchestrator, sent at once."""
    import jobq, msg
    got = jobq.drain(lambda j: jobq.post(j, R.RUNS), lambda j: msg.send("watchdog", "orchestrator", "ALARM", jobq.alarm_text(j))["rc"] == 0, runs=R.RUNS)
    if got: log(f"jobq: posted {', '.join(got)}")

def msg_tick(ts=None, send=None, now=None):
    """#3344: an ASK/TASK sent with msg.py that has no ANSWER/RESULT with its id after 30 min -> ONE alarm line to its sender (msg.tick). Replaces answer_tick (#3205)."""
    import msg
    def alarm(sender, mid, text):
        if not sender: return True        # nobody to tell (no old record has this: msg.py needs a sender)
        return (send or msg.send)("watchdog", sender, "ALARM", text)      # {"rc": 0} = delivered; anything else is retried at the next tick (msg.tick)
    got = msg.tick(R.RUNS, alarm, now=now)
    for mid in got: log(f"msg {mid}: no reply after 30 min, named in the alarm to its sender")
    import inspector_queue      # #5286: queued lines the inspector does not read -> ONE alarm to the orchestrator
    inspector_queue.tick(R.RUNS, lambda t: (send or msg.send)("watchdog", "orchestrator", "ALARM", t)["rc"] == 0, now=now)
    return got

def qwin_tick(ts):
    if not BO.due("qwin"): return                        # #842: a failing job waits 2, 4, 8 ... 60 min
    import qwin; importlib.reload(qwin)
    try: qwin.tick(ts)   # #220/#875: finishes a chat answer whose final marker is missing (no page, no window, no push)
    except Exception: BO.failed("qwin", alert=tell); raise
    BO.ok("qwin", alert=tell)

def console_tick():
    """#872: mirror owner questions/notices to the console (D1); shadow unless console_answers = true."""
    if not BO.due("console"): return
    import console_mirror; importlib.reload(console_mirror)
    failed = console_mirror.tick()
    (BO.failed if failed else BO.ok)("console", alert=tell)
    topic_push("console", "mirror failing, will retry" if failed else "mirror working", "warn" if failed else "ok")   # #1362: the board's Console topic

def topic_push(tid, status, tone="plain", owner=False):
    """#1362: feed one board topic (tools/herdr/factory-board/board_topics.py). Never raises; a feed that stops arriving shows as stale on the board."""
    try:
        d = str(R.ROOT / "tools" / "herdr" / "factory-board")
        if d not in sys.path: sys.path.insert(0, d)
        import board_topics; board_topics.push(R.RUNS, tid, status, tone, owner=owner)
    except Exception: pass

def console_msgs_tick(c=None, msgs=None):
    """#887: console messages the owner confirmed -> inbox / inspector (shadow unless console_msgs = true), issue numbers back, projects list."""
    import console; importlib.reload(console)   # no BO.due wait: a failed send is retried next tick (backoff only gives the one alert)
    (BO.failed if console.tick(alarm=alarm, c=c, msgs=msgs) else BO.ok)("console_msgs", alert=tell)

def rows_braked():
    """#6442 the database rows brake is on (d1_meter_tick switches it on and it ends at the 00:00 UTC reset)."""
    return bool(__import__("d1_meter_tick").rows_brake_until())

def topics_tick():
    """#949: the console topics table + the from-X-to-Y view, rebuilt from the gh cache by a plain script (no model); one REST search only after a new merge."""
    if rows_braked(): return      # #6442 a database job: it waits for the daily reset
    import topics; importlib.reload(topics)
    (BO.failed if topics.tick() else BO.ok)("topics", alert=tell)

def console_messages_read(c, msgs):
    """Deliver the messages from the command poll independently of the console views."""
    bg_step("console_msgs_tick", console_msgs_tick, c, msgs)

def console_now_tick():
    """#880: the 'עכשיו' / 'משימות' json pushed to the console, and the owner's 'שליטה' commands pulled (a plain script, no model)."""
    import console_now; importlib.reload(console_now)
    (BO.failed if console_now.tick(on_messages=console_messages_read) else BO.ok)("console_now", alert=tell)

def console_views_tick():
    """#2803: console_now_tick then journal_view_tick (it reads that tick's saved model), together in ONE background step.
    #4980: first the cards answered on this PC leave the console at once (console_mirror.close_answered: one POST per answered card, no read)."""
    t0, c0, took = time.monotonic(), time.thread_time(), {}
    try:
        for part, fn in (("close", console_close_tick), ("now", console_now_tick), ("journal", journal_view_tick)):
            t = time.monotonic()
            try: fn()
            finally: took[part] = time.monotonic() - t
    finally:      # #6378: one line per run, fast ones too: the median over ALL runs is read from watchdog.log. cpu far under the run time = it waited (network, or other threads)
        log(f"console views run {time.monotonic() - t0:.1f} s, cpu {time.thread_time() - c0:.1f} s ({', '.join(f'{k} {v:.1f}' for k, v in took.items())})")

def console_close_tick():
    """#4980: push on answer (see console_mirror.close_answered); a failure is logged there and close_gone closes it on the next mirror pass."""
    try:
        import console_mirror; console_mirror.close_answered()
    except Exception as e: log(f"console close_answered: {type(e).__name__}: {e}")

def console_views_kick():
    """#4980: the 20 s fast pass keeps answered cards and views current. console_now pulls commands and messages about once a minute."""
    fast_bg("console_views_tick", console_views_tick)

def console_state_tick():
    """#888: the status card 'מה קורה': one small json per project from the gh cache pushed to the console (a plain script, no model)."""
    if rows_braked(): return      # #6442 a database job: it waits for the daily reset
    import console_state; importlib.reload(console_state)
    (BO.failed if console_state.tick() else BO.ok)("console_state", alert=tell)

def journal_view_tick():
    """#2760: the Factory journal view (events + next-24-hours forecast) pushed to the console as project `journal` (a plain script, no model, local files only)."""
    if rows_braked(): return      # #6442 a database job: it waits for the daily reset
    import journal_view; importlib.reload(journal_view)
    (BO.failed if journal_view.tick() else BO.ok)("journal_view", alert=tell)

def _gov_catchup():
    rc, out = _gh_read("issue", "list", "--state", "open", "--limit", "5000", "--json", "number,labels,createdAt,updatedAt,title,body")
    if not rc: refresh_governor([{**i, "labels": [l["name"] for l in i["labels"]]} for i in json.loads(out)])   # gov_stale is true after a pc_down

def pc_down_tick():
    """Record the heartbeat gap, notify the orchestrator and catch up the affected checks."""
    PD.start_beater()   # #3651: a thread keeps the stamp fresh while a slow step runs
    gap = PD.check()
    if not gap: return
    log(f"{PD.gap_event()}: " + PD.line(*gap))
    tell(PD.note(gap))
    for name, fn in (("governor", _gov_catchup), ("console_state", console_state_tick), ("stuck", lambda: stuck_tick(windows() or []))):
        try: fn()
        except Exception as e: log(f"{PD.gap_event()} catch-up {name} failed: {e!r}")

def journal_merges_tick():
    """#2895: every merge GitHub made becomes an event of the factory journal (one cached read of the merged PRs every 10 min, local write only); the first run also backfills."""
    import journal_merges; importlib.reload(journal_merges)
    journal_merges.tick()

def login_probe_tick():
    """#2749: a revoked cloud login: probe every 5 min, the first success ends the cloud pause."""
    import login_watch; importlib.reload(login_watch)
    login_watch.tick(log=log)

def alive_tick():
    """#5336: ask each server of [alive.machines] (PC settings) if it reports and its logins work; ONE alarm per change. No machine = nothing."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "move"))
    import alive; importlib.reload(alive)
    alive.tick(R.CFG, alarm=lambda rule, subject, text: alarm(rule, subject, text, every=0), state=R.RUNS / alive.STATE)

def backup_tick():
    """#5321: starts the daily encrypted backup to Google Drive (its own process, #6017), its ONE owner to-do item while not connected, and the alarm when none was checked for 26 h."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backup"))
    try:
        import backup, drive; importlib.reload(backup); importlib.reload(drive)      # drive takes names from backup, so backup first (#5260)
        drive.tick(state=R.RUNS / drive.STATE, alarm=lambda rule, subject, text: alarm(rule, subject, text, every=0), log=log)
    except Exception as e: log(f"backup_tick: {type(e).__name__}: {e}")

def server_tick():
    """#5520: a hardened factory server checks itself every 15 min (tools/move/selfcheck.py); ONE alarm per problem. Elsewhere it does nothing."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "move"))
    import selfcheck; importlib.reload(selfcheck)
    selfcheck.tick(lambda rule, subject, text: alarm(rule, subject, text, every=0), runs=R.RUNS, cfg=R.CFG, log=log)

def todo_tick():
    """#895: owner to-do list: done checks per repo, 'עשיתי' taps, daily reminder, Sunday round. Bounded like every tick call."""
    if not BO.due("todo"): return
    import owner_todo; importlib.reload(owner_todo)
    if owner_todo.tick(): BO.failed("todo", alert=tell, reason=owner_todo.fail_reason())   # #3949: the alarm names the failed call and its HTTP status
    else: BO.ok("todo", alert=tell)
    try: import dot_do; importlib.reload(dot_do); dot_do.tick()   # #3715: the result line of a Dot DO worker goes to its thread (no record = no call)
    except Exception as e: log(f"dot_do tick: {e}")
    try: import script_gate; script_gate.retry_pending()   # #2674: owner cards that failed (console 503) are retried until they exist
    except Exception as e: log(f"script_gate retry_pending: {e}")
    import owner_action; importlib.reload(owner_action)   # #1667: a merged PR that leaves an owner step -> a card + one notice
    (BO.failed if owner_action.tick() else BO.ok)("owner_action", alert=tell)
    import owner_apply; importlib.reload(owner_apply)   # #2025: allow-listed owner scripts run by themselves once the owner approved the list
    try: owner_apply.tick(todo=owner_apply._todo); BO.ok("owner_apply", alert=tell)
    except subprocess.TimeoutExpired as e: BO.failed("owner_apply", alert=tell)

def console_probe_tick():
    """#2642: console probe at 02:05 and 03:00 Israel (hourly until 200 twice) + hourly D1 rows_read alarm; one push line each (console_probe.py, no model)."""
    import console_probe; importlib.reload(console_probe); console_probe.tick(log=log)

def disk_tick():
    """#1863: free-disk check (diskwatch.py, no model): warning line, ONE owner alarm below disk_alarm_gb, stop-lanes below disk_stop_gb."""
    import diskwatch; diskwatch.tick(cfg=R.CFG, log=log)

def wtclean_tick():
    """#5251: once a day, LIST the stale `wt-*` folders in the log; deletes nothing (owner-q:97f5d4078e75: no --apply here)."""
    stamp, day = R.RUNS / "wt_clean.day", time.strftime("%Y-%m-%d")
    try:
        if stamp.read_text(encoding="utf-8") == day: return
    except OSError: pass
    stamp.parent.mkdir(parents=True, exist_ok=True); stamp.write_text(day, encoding="utf-8")
    try:
        sys.path.append(str(Path(__file__).resolve().parents[1]))
        import wt_clean
        wt_clean.main(["--checkout", str(R.ROOT)], out=lambda t: log(f"wt_clean: {t}"))
    except Exception as e: log(f"wt_clean tick: {e!r}")   # its own thread: an uncaught error would leave no line in this log

def resume_tick():
    for n in R.resume_answered(): log(f"#{n}: owner answered the cloud question -> unparked, the next pass resumes its session (#135)")

def observer_tick():
    import observer; observer.run_if_due()      # acting observer (observer.py)

def ai_observer_tick():
    import ai_observer; ai_observer.run_if_due(tell, log)   # #203: hourly AI check (thread; its never-two guard survives a reload)

def nightly_tick():
    import nightly   # #219 (its never-two guard survives a reload, #345)
    nightly.retro_if_due(tell, log)
    nightly.batch_tick(lambda t: R.hc("send", "inbox", t, timeout=30)[0], log)
    nightly.prune_if_due(log)   # #304
    nightly.followup_prune_if_due(log)   # #4312: rolling follow-up findings older than 7 days are dropped
    nightly.playlog_if_due(log)   # #641: yesterday's play events -> ~/.oren/playlog/<day>.json (private)
    nightly.worktrees_if_due(log)   # #326: helper worktrees whose branch is pushed and merged/closed
    nightly.night_report_if_due(tell, log)   # #282
    import backlog_upkeep; backlog_upkeep.tick(time.time(), lambda who, t: R.hc('send', who, t, timeout=30)[0], alarm, log)   # #3293: daily backlog upkeep
    import tool_update; tool_update.tick(time.time(), tool_update.Sys(), alarm, log)   # #4144: daily Claude Code + Codex update
    import starts_per_pr; starts_per_pr.tick(log)   # #1825: once a day, usage line + starts per merged PR on the daily retro issue
    import owner_merge_audit; owner_merge_audit.tick(time.time(), alarm, log)   # #6493: once a day, merged PRs that were the owner's and have no answer of his
    import usage_review; usage_review.tick(tell, log, alarm)   # #1483: weekly usage review (one Opus agent), first run 3 Dec
    import site_grades; site_grades.run_if_due(tell, alarm, log)   # #6188: weekly model grades of the site (off until its author's OK)
    import reviewer_eval; reviewer_eval.tick(alarm)   # #6629: only sends a waiting REVIEWER-EVAL alarm; a run is started by hand

def parked_tick():
    """#282, once an hour: orphaned batch members / due polish lists get ready-for-agent; parked later/manual -> the orchestrator. #6814: new batches every 10 min."""
    import parked
    parked.tick(tell=tell, log=log, alarm=alarm)
    parked.batch_tick(log=log)

_rcwatch = {"last": 0.0}
def run_cap_tick():
    """#3674: every 5 min: an open task over its run cap, or in-progress with no state change for stall_park_hours (6), or with a park flag whose
    blocked label was never added (#3388), goes through the at-cap flow (blocked + one diagnosis issue + one planner; a second failure parks it for good)."""
    import run_cap
    if time.time() - _rcwatch["last"] < 300: return
    _rcwatch["last"] = time.time()
    rc, out = _gh_read("issue", "list", "--state", "open", "--limit", "5000", "--json", "number,labels,updatedAt,body")   # #4692: shared REST list
    if rc != 0: return
    try: issues = [{"number": i["number"], "labels": [l.get("name") for l in i.get("labels") or []], "updatedAt": i.get("updatedAt"), "body": i.get("body")} for i in json.loads(out or "[]")]
    except (ValueError, KeyError, TypeError): return
    done = run_cap.watchdog_tick(issues, time.time(), **R.cap_adapters())
    if done: log(f"#3674 run cap: parked {', '.join('#%d' % n for n in done)} (blocked + diagnosis + planner; no alarm)")

def issues_stuck_tick():
    """#280: no issue sits without a live state; owner questions re-pushed at 4 h, the 24 h rule."""
    import stuck
    stuck.tick(tell=_stuck_tell, log=log)

def _stuck_tell(text):
    """#2885: the STUCK ISSUES list goes into the 3 h alarm digest (no wake); the other lines of stuck.tick (owner question auto-answer) stay at once."""
    if text.startswith("STUCK ISSUES"): return alarm("STUCK-LIST", "", text)
    return tell(text)
def privacy_tick(now=None, cache=None, gh=None):
    """#783, every 10 min: no names file -> ONE warning a day; else issues/PRs touched in the last 30 min (ghcache read, no extra calls)
    whose title, body or new/edited comment holds the kid's name are rewritten through the scrub (cloud sessions write with their own gh)."""
    import scrub, ghcache
    now = now or time.time()
    try: scrub.require()
    except RuntimeError: scrub.warn_once(now, say=tell); return 0     # #876: loud, one alarm per hour (a day before)
    if not scrub.sweep_due(now): return 0
    gh = gh or R.gh
    def title(kind, n, text): return gh(kind, "edit", str(n), "--title", text)[0] == 0
    def comment(cid, text): return gh("api", "-X", "PATCH", f"repos/{R.REPO}/issues/comments/{cid}", "-f", f"body={text}")[0] == 0
    def body(kind, n, text): return gh(kind, "edit", str(n), "--body", text)[0] == 0      # #1568
    cache = cache if cache is not None else ghcache.view()
    n = scrub.sweep(cache, title, comment, now, edit_body=body)
    game = (cache or {}).get("game") if ghcache.GAME else None
    if game:      # #5925: the game repo's PRs are swept too, edited in that repo
        def g_title(kind, num, text): return gh("api", "-X", "PATCH", f"repos/{ghcache.GAME}/issues/{num}", "-f", f"title={text}")[0] == 0
        def g_comment(cid, text): return gh("api", "-X", "PATCH", f"repos/{ghcache.GAME}/issues/comments/{cid}", "-f", f"body={text}")[0] == 0
        def g_body(kind, num, text): return gh("api", "-X", "PATCH", f"repos/{ghcache.GAME}/issues/{num}", "-f", f"body={text}")[0] == 0
        n += scrub.sweep(game, g_title, g_comment, now, edit_body=g_body)
    scrub.add_fixes(n)
    if n: log(f"privacy sweep: fixed {n} title/body/comment(s)")
    return n

DUE_SLOW_S = 5     # #4971: a part of due_tick slower than this is named in the log (the step budget is 20 s)

def due_tick(gh=None, now=None):
    """#241, every 10 min: post the due receipt and dispatch to the role that has work.
    #4971: ONE GitHub read per pass (open issues with comments, due.read_open), shared by due.tick and task_trigger.tick (it used to list
    every issue, open and closed, again); each part's time is logged when slow, so a slow call is named."""
    import due, task_trigger, p0_watch, time as _t
    now = now or _t.time()
    if gh is None: gh = R.gh
    times = {}
    def part(name, fn):
        t0 = _t.monotonic()
        try: return fn()
        finally: times[name] = _t.monotonic() - t0
    tt_due = now - _task_trigger_at[0] >= task_trigger.EVERY_S
    issues = part("read", lambda: due.read_open(gh)) if (due.due_now(now) or tt_due) else False
    def remind(rule, subject, text):
        alarm(rule, subject, text)

    part("due", lambda: due.tick(gh=gh, remind=remind, log=log, now=now, issues=issues))
    if tt_due:      # #4352: watched groups / 'Due-task: executor' -> one TASK to the executor (PC)
        _task_trigger_at[0] = now
        try: part("task_trigger", lambda: task_trigger.tick(gh=gh, now=now, issues=issues))
        except Exception as e: log(f"task_trigger: {e!r}")
    if now - _p0_watch_at[0] >= p0_watch.EVERY_S:      # #4371: an open P0 with no worker for 2 h -> one alarm with the reason
        _p0_watch_at[0] = now
        try: part("p0_watch", p0_watch.tick)
        except Exception as e: log(f"p0_watch: {e!r}")
    slow = {k: v for k, v in times.items() if v > DUE_SLOW_S}
    if slow: log("due_tick slow parts: " + ", ".join(f"{k} {v:.1f} s" for k, v in sorted(slow.items(), key=lambda kv: -kv[1])))

_task_trigger_at = [0]
_p0_watch_at = [0]

def canary_tick():
    import canary; canary.tick(say=lambda t: alarm("CANARY", "", t), log=lambda m: log("canary: " + m))   # #330

def pc_tick(ts):
    import pcload, alerts; pcload.tick(ts, log=log, notify=alerts._console_notice,   # #293/#1144: console only, never a session, never kills
                                       watch=lambda s, now: overload_watch(s, now, pcload.term_pids(ts)))

def desks_tick():
    import desks; desks.run_if_due(log)   # #306: cloud inbox + ask sessions, pinned links + live status (thread; its never-two lock survives a reload)

# ---------- #5847: the memory safeguard and the overload alarm ----------
MAX_RSS_MB = int(R.CFG.get("watchdog_max_rss_mb", 800))
POLLER_MAX_RSS_MB = int(R.CFG.get("poller_max_rss_mb", 600))
HEAVY_TICKS = 2
_heavy = globals().get("_heavy") or {"ticks": 0}
_over_st = globals().get("_over_st") or {}

def _restart_times():
    try: return [float(t) for t in json.loads((R.RUNS / "mem_restarts.json").read_text(encoding="utf-8"))]
    except (OSError, ValueError, TypeError): return []

def restarts_today(now=None):
    day = lambda t: time.strftime("%Y-%m-%d", time.localtime(t))
    return sum(day(t) == day(now or time.time()) for t in _restart_times())

def overload_watch(sample, now, terms=None):
    """One pcload sample -> at most one OVERLOAD alarm an hour."""
    import pcload
    _abandon_times[:] = [t for t in _abandon_times if t > now - 3600]
    load = os.getloadavg()[0] if hasattr(os, "getloadavg") else None
    text = pcload.overload(sample.get("procs") or [], _over_st, now, load, os.cpu_count() or 1, len(_abandon_times), restarts_today(now),
                           os.getpid(), {"watchdog": MAX_RSS_MB, "poller": POLLER_MAX_RSS_MB}, terms)
    if text: alarm("OVERLOAD", "server", text, every=60)

def memory_tick(rss=None):
    """Between two ticks: over MAX_RSS_MB HEAVY_TICKS times in a row, and nobody holds the merge lock -> exit 3 (beatcheck restarts the loop,
    the same way as for a hung step). -> True when it exits."""
    import procs
    rss = procs.rss_mb() if rss is None else rss
    if not rss or rss <= MAX_RSS_MB: _heavy["ticks"] = 0; return False
    _heavy["ticks"] += 1
    if _heavy["ticks"] < HEAVY_TICKS or lock_state()[2]: return False
    now = time.time()
    try: AW.write_text(R.RUNS / "mem_restarts.json", json.dumps([t for t in _restart_times() if t > now - 2 * 86400] + [now]))
    except OSError: pass
    log(f"watchdog holds {rss:.0f} MB (limit {MAX_RSS_MB} MB) for {_heavy['ticks']} ticks: exit, beatcheck restarts it (#5847)")
    try: alarm("OVERLOAD", "server", f"WATCHDOG (#5847): the watchdog restarts itself: {rss:.0f} MB (limit {MAX_RSS_MB} MB). Watchdog memory restarts: {restarts_today(now)} today. Who must act: the orchestrator.", every=60)
    except Exception as e: log(f"overload alarm failed: {e!r}")
    _exit(3)
    return True

# ---------- #304: network errors retry next tick, alarm only after NET_ALARM in a row ----------
NET_ALARM = 3
NET_RE = re.compile(r"could not resolve host|unable to access|failed to connect|connection (?:timed out|refused|reset)|"
                    r"network is unreachable|temporary failure in name resolution|TimeoutExpired|timed out", re.I)
_net = {}   # key -> network errors in a row

def is_net_error(msg):
    """Pure: True when a message looks like a passing network/timeout error."""
    return bool(NET_RE.search(msg or ""))

def net_streak(streaks, key, msg):
    """(#304) -> (errors in a row, alarm now?). A network error counts up (alarm exactly at NET_ALARM); anything else resets."""
    streaks[key] = streaks.get(key, 0) + 1 if is_net_error(msg) else 0
    return streaks[key], streaks[key] == NET_ALARM

def net_alarm(what, msg):
    text = f"network error {NET_ALARM} in a row ({what}): {msg[:200]}"
    log(text); alarm("NET", what, "WATCHDOG: " + text)

SYNC_MIN = int(R.CFG.get("sync_minutes", 1))     # #1877: every tick
_sync = {"last": 0.0, "msg": ""}

def import_check():
    """#5689: import the code now in the checkout in a child process, as a new watchdog would -> "" or the last error line."""
    rc, out = R.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import watchdog, mainsync", str(R.HERE)], cwd=str(R.MAIN_CHECKOUT), timeout=60)
    return "" if rc == 0 else (out.strip().splitlines() or [f"rc {rc}"])[-1][:200]

def restart_self():
    """#1877: start the new watchdog on the code now in the checkout, after freeing the lock; True when it was started (the caller exits).
    #5689: new code that does not import is not started: one alarm, this process stays.
    The child gets no BOOT_ENV (it would keep the OLD boot head and restart every 5 min); the lock is taken back if the spawn fails."""
    import mainsync
    __import__("testguard").popen("watchdog.restart_self")   # #2802: before the lock is freed
    if err := import_check():
        log(f"restart (#1877) refused, the new code does not import: {err}")
        alarm("SYNC", "restart-import", f"WATCHDOG (#5689): the new code on main does not import ({err}). No restart: the old watchdog keeps running. Fix main.")
        return False
    lock = R.FileLock("watchdog", note="watchdog loop")
    try:
        lock.__exit__()
        try: (R.RUNS / "watchdog_self_restart.json").write_text(json.dumps({"at": time.time()}), encoding="utf-8")   # #2047: the bridge watch does not count the bridge's death from this as a crash
        except OSError: pass
        env = {k: v for k, v in os.environ.items() if k != mainsync.BOOT_ENV}
        posix = os.name != "nt"
        restarts = (R.RUNS / "watchdog_restart.err").open("a+b") if posix else contextlib.nullcontext()
        with restarts as err_log:
            kw = {}
            if posix:      # #5515: survive the terminal hangup and keep only the recent restart diagnostics
                keep = 1024 ** 2
                if err_log.tell() > keep:
                    err_log.seek(-keep, os.SEEK_END)
                    tail = err_log.read(keep)
                    err_log.truncate(0)
                    err_log.write(tail)
                    err_log.flush()
                kw = dict(start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err_log)
            subprocess.Popen([R.pythonw(), str(R.HERE / "watchdog.py")], cwd=str(R.MAIN_CHECKOUT), close_fds=True, env=env, creationflags=R.no_window(), **kw)
        try: import journal_events; journal_events.on_restart(R.RUNS, "watchdog", "watchdog", 0, "new code on main")      # #2895
        except Exception: pass
        return True
    except Exception as e:
        log(f"restart (#1877) failed: {e!r}")
        try: lock.__enter__()
        except Exception: pass
        return False

def sync_tick():
    """Every SYNC_MIN minutes fast-forward the main checkout; log changes of state only. Network errors: retried next tick (#304).
    #326 (mainsync.py): every tick queued reload sends go to idle sessions; after each sync the behind/skip alarm (orchestrator +
    inspector, names the dirty files) and, after a pull, /reload-plugins and re-read messages are queued."""
    import mainsync
    mainsync.deliver_tick(log)
    if time.time() - _sync["last"] < SYNC_MIN * 60: return
    _sync["last"] = time.time()
    info = {}
    msg = R.sync_main(info=info)
    mainsync.after_sync(info, time.time(), say=lambda t: alarm("SYNC", "", t), log=log)
    game = R.CFG.get("game_checkout")                      # #793: the GAME checkout cloud starts use as cwd is kept current the same way
    if game:
        ginfo = {}; R.sync_main(info=ginfo, checkout=game)
        mainsync.after_game(ginfo, time.time(), say=lambda t: alarm("SYNC", "", t), log=log, path=game)
    if mainsync.code_tick(time.time(), say=lambda t: alarm("SYNC", "code", t), log=log, restart=restart_self): _exit(0)   # #1877: on the new code now
    k, net_now = net_streak(_net, "sync", msg)
    if k:
        _sync["last"] = 0.0
        if net_now: net_alarm("sync", msg)
        return
    if msg and msg != _sync["msg"]: log(msg)
    _sync["msg"] = msg

_moff = {"last": 0.0}
def mirror_tick():
    """#854: GAME follows INFRA main (tools/split/mirror.py). Off while `game_checkout` is not set in config.toml; one alarm per problem.
    #6495: off or more than 24 h behind while #796 is open -> the alarm MIRROR-OFF (checked every 10 min)."""
    game = R.CFG.get("game_checkout")
    sys.path.insert(0, str(R.ROOT / "tools" / "split"))
    import mirror
    src = R.CFG.get("main_checkout", str(R.ROOT))
    if time.time() - _moff["last"] >= 600:
        _moff["last"] = time.time()
        mirror.off_alarm(src, game, lambda: R.issue_state_live(796) != "CLOSED", lambda t: alarm("MIRROR-OFF", "", t))
    if not game: return
    out = mirror.tick(src, game,say=lambda t: alarm(mirror.rule_of(t), "", t))   # #3780: a pause is the instant rule MIRROR-PAUSED
    if out not in ("nothing to mirror", "stopped", "paused"): log("mirror: " + out)

def deploy_watch_tick():
    """#815: `Deploy failed` and the tour bug of INFRA's and GAME's deploys, opened in INFRA from the cached commit statuses (no extra call)."""
    import deploy_watch; importlib.reload(deploy_watch); deploy_watch.tick(log=log)

PR_QUIET_MIN, FREE_MIN, ALARM_EVERY_MIN = 60, 15, 60   # #117 idle alarm
_alarm = {"last": 0.0, "sent": {}}

def _age_min(iso, now):
    try: return (now - calendar.timegm(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S"))) / 60   # GitHub times are UTC
    except (TypeError, ValueError): return 0

def blocked_task_line(issues, prs=(), held=None, parked=()):
    """Summarize open dependencies and holds reported by the picker."""
    import blocker_hygiene as BH
    import auto_wait
    import doublework
    import runner_samefile
    import stats

    by = {i["number"]: i for i in issues}
    edges = BH.live_edges(by)
    reasons = {}
    for kind, label in (("same_file", "same file"), ("pr_wait", "waiting PR"),
                        ("owner", "waiting PR"), ("approver", "waiting PR")):
        for n in (held or {}).get(kind, ()):
            reasons[n] = label
    pr_by_issue = {stats.pr_issue(p): p["number"] for p in prs}
    going = runner_samefile.working_only(issues) if (held or {}).get("same_file") else []
    orders = doublework.ready_orders(issues) if (held or {}).get("same_file") else []
    counts, details, unnamed = {}, [], []
    for n, i in sorted(by.items()):
        labels = set(i["labels"])
        if n in parked or labels & {"later", "in-progress"}:
            continue
        if edges[n]:
            kind = "blocked by task"
            detail = "behind " + ", ".join(f"#{b}" for b in edges[n])
        else:
            line = next((ln for ln in (i.get("body") or "").splitlines() if auto_wait.LINE.match(ln)), "")
            if ": same file " in line:
                kind, detail = "same file", line.removeprefix("Waits for ").removesuffix(" (auto)")
                detail = "behind " + detail
            elif line in (auto_wait.OWN_PR, auto_wait.MERGE) or reasons.get(n) == "waiting PR":
                kind = detail = "waiting PR"
                if n in pr_by_issue:
                    detail = f"waiting for PR #{pr_by_issue[n]}"
            elif reasons.get(n) == "same file":
                kind = "same file"
                detail = doublework.overlap_why(n, i.get("body"), going)
                if not detail and "owner-order" not in labels:
                    detail = doublework.overlap_why(n, i.get("body"), orders, one=True)
                detail = detail or kind
            elif "blocked" in labels:
                kind = detail = "waiting for the owner" if "ready-for-human" in labels else "no named reason"
                if line:
                    kind, detail = "other hold", line.removesuffix(" (auto)")
                elif kind == "no named reason" and BH.has_reason(i):
                    kind = detail = "hold recorded on task"
            else:
                continue
        counts[kind] = counts.get(kind, 0) + 1
        (unnamed if kind == "no named reason" else details).append(f"#{n} {detail}")
    details = unnamed + details      # #5714: a task with no named reason is never cut off the shown five
    if not details:
        return None
    totals = ", ".join(f"{count} {kind}" for kind, count in sorted(counts.items()))
    shown = ", ".join(details[:5])
    if len(details) > 5:
        shown += f", and {len(details) - 5} more"
    return f"{len(details)} blocked tasks ({totals}) | {shown}"


def idle_alarms(issues, prs, now, free_since, max_parallel, finish=(0, 0), off=(), owner_wait=(), parked=(), held=None):
    """Pure (#117): -> list of (key, text). issues: open, labels as names; prs: open (number, title, updatedAt);
    free_since = epoch when 'free lane + startable work' was first seen (None = not now);
    finish = (finished, started) by the runner in 24 h (stats.finish_rate, #148); parked = blocked issues whose PR the owner holds with 'not now' (#3952)."""
    out = []
    done, started = finish
    if started and done / started < 0.5:
        out.append(("finish", f"runner finished on its own only {done} of {started} issues in 24 h ({100 * done / started:.0f}%, goal 80%)"))
    import lane_count; running = len(lane_count.working(issues, lambda n: n in off))   # #2329: a run past its PR open holds no lane; #3062: the one lane definition
    if free_since is not None and now - free_since >= FREE_MIN * 60:
        out.append(("free", f"{max_parallel - running} lane(s) free for {int((now - free_since) / 60)} min while work is ready"))
    import due, stats
    dues = {i["number"]: due.due_of(i.get("body")) for i in issues}
    for p in prs:
        m = _age_min(p.get("updatedAt"), now)
        d = dues.get(stats.pr_issue(p)) if p.get("isDraft") else None
        if d and d[1] > now: continue                # #6848: a draft held until its task's Due: time; the due reminder wakes then
        if p["number"] in owner_wait: continue      # #2855: only the owner's merge-OK is missing (card made, mergegap's 2 h line covers it): nothing for an agent
        if m >= PR_QUIET_MIN: out.append((f"pr{p['number']}", f"PR #{p['number']} has not moved for {int(m)} min ({p.get('title', '')[:50]})"))
    blocked = blocked_task_line(issues, prs, held, parked)
    if blocked:
        out.append(("blocked", blocked))
    return out

def cloud_stuck_alarms(rows, now, stuck_hours):
    """Pure (#136): -> list of (key, text) for cloud lanes (remote.cloud() rows) with no comment/commit for stuck_hours."""
    out = []
    for c in rows:
        m = _age_min(c.get("last"), now)
        if c.get("last") and m >= stuck_hours * 60:
            out.append((f"cl{c['n']}", f"cloud lane #{c['n']} has had no activity for {m / 60:.1f} h (stuck_hours {stuck_hours:g}; state {c.get('state', '?')})"))
    return out

IDLE_LOG = R.RUNS / "idle_lanes.jsonl"

def record_idle(now, running, allowed, ready, path=None):
    """#2329: one sample per alarm pass (10 min): idle lanes = free lanes while ready work exists. dot_reads.throughput sums them (status: idle lane-hours)."""
    try:
        with open(path or IDLE_LOG, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"ts": now, "idle": max(0, min(allowed - running, ready))}) + "\n")
    except OSError as e: log(f"idle sample not saved: {e!r}")

def asked_issues(questions):
    """Pure (#3022): -> {issue numbers} that have an OPEN owner question (OQ.open_list rows: the asking window, or a gates marker). They wait for the owner."""
    out = set()
    for q in questions or []:
        for w in (q.get("window"), q.get("source")):
            m = re.search(r"(?:issue|review|intake|remote|owner-task|run|lane|worker)-(\d+)$|^#(\d+)$", w or "")
            if m: out.add(int(m[1] or m[2]))
        out |= {int(d) for d in (re.sub(r"\D", "", str(g)) for g in q.get("gates") or []) if d}
    return out

def asked_prs(prs, asked):
    """Pure (#3022): -> {PR numbers} whose issue has an open owner question (no IDLE alarm: only the owner's answer moves it)."""
    import stats
    return {p["number"] for p in prs if stats.pr_issue(p) in asked}

def owner_wait_prs(prs, state=None):
    """#2855: see stats.owner_wait_prs (state .runs/mergegap.json)."""
    import stats
    return stats.owner_wait_prs(prs, state if state is not None else read_state(R.RUNS / "mergegap.json", {}))

def free_lane_since(runs, free, now):
    """Keep the original free-lane observation across watchdog restarts."""
    import atomic_io

    path = runs / "free_lane_alarm.json"
    state = read_state(path, {})
    previous = state.get("since") if isinstance(state, dict) else None
    since = (previous if isinstance(previous, (int, float)) and previous <= now else now) if free else None
    if since != previous:
        try:
            atomic_io.write_text(path, json.dumps({"since": since}))
        except OSError as e:
            log(f"free lane clock not saved: {e!r}")
    return since


def alarms_once(now=None):
    now = now or time.time()
    rc, out = _gh_read("issue", "list", "--state", "open", "--limit", "5000", "--json", "number,labels,createdAt,updatedAt,title,body")
    rc2, out2 = _gh_read("pr", "list", "--state", "open", "--json", "number,title,updatedAt,headRefOid,headRefName,body,isDraft")
    if rc or rc2: return None
    issues = [{**i, "labels": [l["name"] for l in i["labels"]]} for i in json.loads(out)]
    issues, _ = R.gate(issues)                      # #186: issues the runner refuses are not startable work
    import lane_count; off = {n for n in lane_count.working(issues) if R.off_lane(n)}   # #2329: lanes count runs, not PRs waiting
    prs = json.loads(out2)
    running = len(lane_count.counted(issues, R.RUNS, now, prs))
    allowed = R.total_lanes()
    free = running < allowed and bool(R.select([i for i in issues if i["number"] not in R.due_skip(issues)], allowed, off=off, open_nums=R.pending_nums(issues)))
    record_idle(now, running, allowed, R.ready_count(issues))
    free_since = free_lane_since(R.RUNS, free, now)
    try:
        import remote; cloud = remote.cloud(now=now)
    except Exception as e:
        log(f"cloud lanes unreadable: {e!r}"); cloud = []
    import stats
    st = read_state(R.RUNS / "mergegap.json", {})
    fn = stats.finish_numbers(stats.read_events(R.RUNS / "stats.jsonl"), now, prs, st)    # #148, #2829: the dashboard's numbers
    finish = (fn["finished"], fn["started"])
    _alarm["finish"] = finish                                                     # #376: pick_alarms compares the rate
    try: asked = asked_issues(OQ.open_list())
    except Exception as e: log(f"pr asked: {e!r}"); asked = set()
    no = stats.owner_no_prs(prs, st)
    parked = {stats.pr_issue(p) for p in prs if p["number"] in no}
    held = (lane_count.read_working(R.RUNS, now) or {}).get("held")
    return idle_alarms(issues, prs, now, free_since, allowed, finish, off, stats.owner_wait_prs(prs, st) | no | asked_prs(prs, asked), parked, held) + cloud_stuck_alarms(cloud, now, float(R.CFG.get("stuck_hours", 2)))

FINISH_EVERY_H, FINISH_DROP = 6, 5   # #376: finish-rate alarm at most once per 6 h, sooner only if the rate drops 5+ points
def read_state(path, default=None):
    """#2566: the one reader of the small on-disk state files of the watchdog ticks (a missing or torn file = the default)."""
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {} if default is None else default

FINISH_STATE = R.RUNS / "finish_alarm.json"   # on disk: a watchdog restart must not resend it

def load_finish_state(path=None):
    try: return json.loads(Path(path or FINISH_STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def save_finish_state(st, path=None):
    try: Path(path or FINISH_STATE).write_text(json.dumps(st), encoding="utf-8")
    except OSError as e: log(f"finish alarm state not saved: {e!r}")

def pick_alarms(al, sent, fin, finish, now):
    """Pure (#376): -> (texts to send, new sent, new fin). Every alarm is keyed by kind/PR (hourly); the 'finish' alarm
    (its text changes every pass) also needs FINISH_EVERY_H since the last one or a drop of FINISH_DROP+ points (fin = {ts, pct})."""
    sent, fin, new = dict(sent), dict(fin), []
    done, started = finish
    pct = 100 * done / started if started else 0
    for k, t in al:
        if k == "finish":
            if fin and now - fin.get("ts", 0) < FINISH_EVERY_H * 3600 and fin.get("pct", 0) - pct < FINISH_DROP: continue
            fin = {"ts": now, "pct": pct}
        elif now - sent.get(k, 0) < ALARM_EVERY_MIN * 60: continue
        else: sent[k] = now
        new.append(t)
    return new, sent, fin

_ghstale = {}
def woke_at():
    """#5548: the end of the last PC sleep (0 = none). No idle clock starts before it: a slept hour is not an idle hour."""
    return PD.last_end(PD.load(R.RUNS))

def with_hand(live, now=None):
    """#5548: a live idle tuple (ready, busy, lanes, ...) with the hand-started runs added to busy: they fill the cap, so the idle alarms must see them (the lane line does not). Never raises."""
    if not live: return live
    try:
        import ghcache, lane_count
        issues = [{**i, "labels": [l["name"] for l in i.get("labels", [])]} for i in (ghcache.view() or {}).get("open") or []]
        n = len(lane_count.hand_started(issues, lane_count.stale_owner(R.RUNS, time.time() if now is None else now)))
    except Exception as e:
        log(f"hand runs unreadable: {e!r}"); return live
    return (live[0], live[1] + n, *live[2:])

def gh_stale_tick(now=None):
    """#3643: gh cache older than 15 min while the watchdog is alive -> ONE alarm per episode naming the last refresh error; it also says the STARVE check is blind meanwhile. True when stale. Never raises."""
    try:
        import ghcache; now = time.time() if now is None else now
        c = ghcache.view()
        if not c: return False      # no cache file at all: nothing to be stale (fresh install / tests)
        msg = ghcache.stale_alarm(_ghstale, c.get("ts", 0), now, ghcache.last_error())
        if msg:
            job = BO.load().get("gh-cache") or {}      # #5523: a failing refresh has its own alarm (GH-CACHE-FAILING): one fault, one alarm
            if not job.get("alerted"):
                if job and now - job.get("since", now) < _gh_quiet() * 60 + 300: _ghstale.clear(); return True      # it is about to speak; asked again next minute
                alarm("STARVE", "cache-stale", msg + " · STARVE and lane counts cannot read the cache (cache stale)")
        return bool(_ghstale)
    except Exception as e: log(f"gh stale tick failed: {e!r}"); return False

def idle_tick(now=None):
    """#2438, #3373: THE one idle alarm (idle_kind.check, kind A): running lanes < allowed while startable work waits 10 min -> ONE alarm per episode (orchestrator) with the reason. Never raises."""
    try:      # #5056: every pick refused for 30+ min: name the rule per pick (deduped by the alarm path; its own step, before the counts can return)
        t = __import__("reason").refused_alarm(R.RUNS, now)
        if t: alarm("ALL-PICKS-REFUSED", "runner", t)
    except Exception as e: log(f"all-refused check failed: {e!r}")
    try:
        import idle_kind; now = time.time() if now is None else now
        if gh_stale_tick(): return      # #3643: stale cache = the check cannot count; the stale alarm names the cause
        d = with_hand(live_idle_full(), now)
        if not d: return
        ready, busy = d[0], d[1]
        names = d[4] if len(d) > 4 else []
        code, refused = __import__("reason").saved(R.RUNS, now)
        if code == "START-GATE":      # #5263: ready_hold.split does not know the start gate's clock hold: those are not startable
            gated = set(names) & set(refused); names = [n for n in names if n not in gated]; ready -= len(gated)
        busy = max(busy, len(__import__("lane_count").started_recent(R.RUNS, now)))      # #3626: a run that just started counts as working (its start event), before the lock / label show it
        try: why = "GitHub reads limited" if __import__("ghcache").is_limited("app", now) else ""
        except Exception: why = ""
        rs = R.refusal_state()      # #2543: the issue of the last refused cloud start is the one blocking
        cause = __import__("reason").alarm_why(R.RUNS, why or str(rs.get("error", ""))[:120] * R.remote_paused(rs, now), startable=names or None)
        cause = "; ".join(x for x in (__import__("pass_times").stuck_step(R.RUNS), cause) if x)      # #5527: a slow or killed pass is named
        f = R.RUNS / "idle_alarm.json"; st = read_state(f, {})      # #5527: the clock is on disk: a reload or restart does not start it again
        msg = idle_kind.check(st, busy, R.governor_now(now)["lanes"], ready, now, cause, names=names, blocking=rs.get("issue") if R.remote_paused(rs, now) else None, last_start=now if __import__("lane_count").recent_start(R.RUNS, now) else None, full_at=max(__import__("lane_count").full_at(R.RUNS) or 0, woke_at()))
        try: f.write_text(json.dumps(st), encoding="utf-8")
        except OSError as e: log(f"idle clock not saved: {e!r}")
        if msg:
            alarm("STARVE", "lanes", msg)
    except Exception as e: log(f"idle tick failed: {e!r}")

_nightly = {}
def nightly_ci_tick(now=None):
    """#2453: a failed nightly CI run (phone twins, bench, weekly infra) -> ONE alarm to the orchestrator. Never raises.
    #6465: the date-bound tests its moved-clock jobs name get their tasks (tools/file.py, state .runs/nightly_dated.json)."""
    try:
        import nightly_ci_watch
        def get(path):
            rc, out = R.run(["gh", "api", f"repos/{R.REPO}/{path}"], timeout=60)
            try: return json.loads(out) if rc == 0 else None
            except ValueError: return None
        def say(t): alarm("NIGHTLY-CI", "tests-nightly", t)
        def file(title, body, labels):
            import main_red
            r = subprocess.run(main_red.file_cmd(title, body, labels, root=R.ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, creationflags=R.no_window())
            return main_red.issue_number(r.stdout) if r.returncode == 0 else None
        nightly_ci_watch.tick(_nightly, get, say, now, file=file, state_file=R.RUNS / "nightly_dated.json")
    except Exception as e: log(f"nightly ci tick failed: {e!r}")

def skeptic_tick():
    """#4344 2A/2C: the skeptic (ONE call for the new issues of a tick, an owner order its own call; lands off) and the start gate's one HYGIENE alarm. Its own step, so the
    60 s call never delays the alarms. Both alarms go to the inspector (HYGIENE), never the owner; a dead model or a dead step delays no task (start_gate.py ends every hold by the clock)."""
    now = time.time()
    try:
        import skeptic, hygiene_hooks
        skeptic.tick(now, R.RUNS, comment=lambda n, t: R.gh("issue", "comment", str(n), "--body", t), send=lambda subj, t: alarm("HYGIENE", subj, t), log=log)
        hygiene_hooks.gate_tick(now, R.RUNS, send=lambda t: alarm("HYGIENE", "start-gate", t))
    except Exception as e: log(f"skeptic tick failed: {e!r}")

def hygiene_flags_on(name, want=None):
    try:
        import hygiene_flags; st = hygiene_flags.state(name); return st == want if want else st != "off"
    except Exception: return False

def groom_question(now):
    """#4345 3D: the groomer's one question for today's summary (at most 1 a day, 5 a week), only while the groomer is on."""
    if not hygiene_flags_on("groom", "on"): return None
    import owner_classes; return owner_classes.question_for_today(now, R.RUNS)

def groom_weekly(now):
    if not hygiene_flags_on("groom", "on"): return None
    import owner_classes; return owner_classes.weekly_line(now, R.RUNS)

def groom_tick():
    """#4345 Build 3: the AI cleaner (lands off: flag `groom`). Its runs take minutes (two read-only Opus sessions), so they run in a background thread and never
    two at once (bg_run); the step itself returns at once. Alarms (HYGIENE) go to the orchestrator and the inspector, never the owner."""
    import hygiene_flags
    if hygiene_flags.state("groom") == "off": return
    def work():
        try:
            import groom; groom.tick(time.time(), R.RUNS, alarm=lambda subj, t: alarm("HYGIENE", subj, t), log=log, failed_alarm=lambda n, t: alarm("GROOM-FAILED", n, t))
        except Exception as e: log(f"groom tick failed: {e!r}")
    bg_run("groom", work)

def alarm_tick():
    """Every 10 min: idle alarms to the orchestrator (+ watchdog.log); the same alarm at most once an hour (finish: #376)."""
    now = time.time()
    idle_tick(now)
    nightly_ci_tick(now)
    try: import creator; creator.tick(now, R.RUNS, send=lambda t: alarm("CREATOR-SCORE", "daily", t))   # #4315: the daily creator score, one alarm to the inspector
    except Exception as e: log(f"creator score tick failed: {e!r}")
    try: import world_map; world_map.tick(now, R.RUNS, send=lambda t: alarm("HYGIENE", "world-map", t), log=log)   # #4343: the world map once an hour; older than 26 h = one HYGIENE alarm (inspector only); never raises
    except Exception as e: log(f"world map tick failed: {e!r}")
    try: import intake_cap; intake_cap.tick(now, R.RUNS, send=lambda subj, t: alarm("HYGIENE", subj, t))   # #4343 1D: hourly new-task counts, one HYGIENE alarm a day each, to the inspector
    except Exception as e: log(f"intake cap tick failed: {e!r}")
    try: import hygiene_summary, world_map; hygiene_summary.tick(now, R.RUNS, waste=lambda: world_map.summary_waste(now, R.RUNS), alarm=lambda t: alarm("HYGIENE", "daily", t), question=lambda: groom_question(now), weekly=lambda: groom_weekly(now))   # #4343 1E: the one daily owner summary at 07:45; none by 09:00 = one HYGIENE alarm; #4345 3D: the groomer's one question and weekly line
    except Exception as e: log(f"hygiene summary tick failed: {e!r}")
    try:      # #4607: a 0-lane pause that outlasts its end is an alarm
        import gov_rules; gv = json.loads((R.RUNS / "governor.json").read_text(encoding="utf-8")); t = gov_rules.overrun(gv, gov_rules.load(R.RUNS), now)
        if t: alarm("IDLE", "pause-overrun", "IDLE ALARM (watchdog): " + t)
    except (OSError, ValueError): pass
    except Exception as e: log(f"pause overrun check failed: {e!r}")
    if now - _alarm["last"] < 600: return
    _alarm["last"] = now
    al = alarms_once(now) or []
    fin = load_finish_state()
    new, _alarm["sent"], fin2 = pick_alarms(al, _alarm["sent"], fin, _alarm.get("finish", (0, 0)), now)
    if fin2 != fin: save_finish_state(fin2)
    if new:
        kinds = dict((a[1], a[0]) for a in al if isinstance(a, tuple))
        for t in new:       # #2748: one alarm per kind (its own key), so an earlier stuck-PR alarm never hides a free-lanes alarm
            k = kinds.get(t, "lanes")
            alarm("IDLE-FREE" if k == "free" else "IDLE", k, "IDLE ALARM (watchdog): " + t)

KEEP = ()   # #345: empty; the never-two guards (observer/ai_observer/nightly `_running`, desks `_busy`) survive a reload

def local_modules(here=None):
    """#300: names of the loaded modules that live in tools/runner (except watchdog itself / __main__)."""
    here = Path(here or HERE).resolve(); out = []
    for n, m in list(sys.modules.items()):
        f = getattr(m, "__file__", None)
        if n in ("__main__", "watchdog") or not f: continue
        try:
            if Path(f).resolve().parent == here: out.append(n)
        except OSError: pass
    return sorted(out)

_IMPORTS = {}      # #5068: path -> ((mtime, size), answer): only a changed file is parsed again (all 229 took about 8 s at every reload)

def _imports(path):
    """-> (top, late): the module names a file imports at its top level, and only inside functions. #5068: only the first kind must be loaded before the file itself."""
    import ast
    try:
        st = Path(path).stat(); key = (st.st_mtime_ns, st.st_size); old = _IMPORTS.get(str(path))
        if old and old[0] == key: return old[1]
        tree = ast.parse(Path(path).read_text(encoding="utf-8", errors="replace"))
    except (OSError, SyntaxError, ValueError): return set(), set()
    def names(node): return ({x.name.split(".")[0] for x in node.names} if isinstance(node, ast.Import) else
                             {node.module.split(".")[0]} if isinstance(node, ast.ImportFrom) and node.module and not node.level else set())
    top, every, todo = set(), set(), [(tree, True)]
    while todo:
        node, outer = todo.pop(); found = names(node); every |= found
        if outer: top |= found
        outer = outer and not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
        todo += [(c, outer) for c in ast.iter_child_nodes(node)]
    _IMPORTS[str(path)] = (key, (top, every - top))
    return top, every - top

def dep_order(names, here=None):
    """#300: names sorted so a module comes after the local modules it imports. #5068: a top-level import always comes first; an import inside a function comes first too, unless that module itself
    needs one that is still waiting (a cycle). Before, both kinds counted the same: a new runner.py ran about 45 s with the old ghcache.py while the other modules were reloaded."""
    here, names, done, seen, open_ = Path(here or HERE), list(names), [], set(), set()
    known = set(names); deps = {n: [sorted((k & known) - {n}) for k in _imports(here / f"{n}.py")] for n in names}
    def needs(n):
        out, todo = set(), [n]
        while todo:
            for d in deps[todo.pop()][0]:
                if d not in out: out.add(d); todo.append(d)
        return out
    need = {n: needs(n) for n in names}
    def visit(n):
        if n in seen: return
        seen.add(n); open_.add(n)
        for d in deps[n][0]: visit(d)
        for d in deps[n][1]:
            if not need[d] & open_: visit(d)
        open_.discard(n); done.append(n)
    for n in names: visit(n)
    return done

def reload_all(log, here=None, keep=KEEP):
    """#300: reload every loaded tools/runner module (not `keep`) in dependency order. Raises on a failed reload
    (the caller keeps the old stamps, so the next tick retries). -> the names reloaded."""
    order = [n for n in dep_order(local_modules(here), here) if n not in keep]
    for n in order:
        t = _mtime(sys.modules[n])                    # read before the reload: a write during it is seen next tick
        importlib.reload(sys.modules[n]); sys.modules[n]._loaded_mtime = t
    if order: log("reloaded " + ", ".join(f"{n}.py" for n in order))
    return order

def _mtime(m):
    try: return Path(m.__file__).stat().st_mtime
    except (OSError, TypeError, AttributeError): return None

# #5690: the time of the previous fresh() pass (before the first: when this process first loaded the watchdog). On `sys`, so it survives reload_self
# (also the first one, where a __main__ loop imports a new 'watchdog' module).
_fresh_at = sys.__dict__.setdefault("_runner_fresh_at", {"t": time.time()})

def fresh(log, here=None, keep=KEEP):
    """#300 (reopened): at the start of EVERY tick: a loaded tools/runner module older than its file -> reload_all. In the tick, not only in loop(): a running loop()
    never picks up its own new code, so a watchdog started before a fix kept stale stats/remote forever. #5690: a module seen for the first time is only stamped,
    unless its file changed after the previous pass (then it may hold the old code). -> the names reloaded."""
    prev, _fresh_at["t"], stale = _fresh_at["t"], time.time(), False
    for n in local_modules(here):
        if n in keep: continue
        m = sys.modules[n]; t = _mtime(m)
        if not hasattr(m, "_loaded_mtime"): m._loaded_mtime = None if (t or 0) > prev else t   # None stays stale until a reload works
        stale |= m._loaded_mtime != t
    return reload_all(log, here, keep) if stale else []

def stamps(here=None):
    """#300: mtime of every .py in tools/runner (a merge touches several at once)."""
    out = {}
    for f in Path(here or HERE).glob("*.py"):
        try: out[f.name] = f.stat().st_mtime
        except OSError: pass
    return out

def reload_self(W):
    """Load the newest watchdog.py (main() runs as __main__ the first time). #127: import_module returns a CACHED
    'watchdog' (stale) when anything imported it before, so an already-loaded copy is always reloaded."""
    m = sys.modules.get("watchdog")
    return importlib.reload(m) if m is not None else importlib.import_module("watchdog")

def parse_args(argv):
    """#229: unknown flags (and --help) end here, before the loop."""
    p = argparse.ArgumentParser(prog="watchdog.py", description="Oren runner watchdog: checks windows, lanes and alarms every minute.")
    p.add_argument("--once", action="store_true", help="one pass, then exit (the fast steps, lane count and board, run only in the endless loop, #3747)")
    p.add_argument("--lock", action="store_true", help="who holds the merge lock, then exit")
    p.add_argument("--alarms-once", action="store_true", help="print idle/stuck alarms, then exit")
    p.add_argument("--dry-run", action="store_true", help=argparse.SUPPRESS)
    return p.parse_args(argv)

def main():
    a = parse_args(sys.argv[1:])
    if a.lock:                 # #181: who holds the merge lock, why, for how long
        sys.stdout.reconfigure(encoding="utf-8")
        _, info, alive = lock_state()
        if not info: print("merge lock: free"); return
        pid, note, since = info
        print(f"merge lock: held by {note or 'unknown step'} (pid {pid}, {'alive' if alive else 'DEAD'}) for {int((time.time() - since) / 60)} min")
        w = green_waiting(); print("green PRs waiting: " + (", ".join(f"#{n}" for n in w) if w else "none")); return
    if a.alarms_once:          # #117: one command: is anything idle or stuck?
        sys.stdout.reconfigure(encoding="utf-8")
        al = alarms_once()
        print("could not read GitHub" if al is None else "\n".join(t for _, t in al) or "nothing idle or stuck"); return
    if freeze.moved(R.RUNS): print(freeze.why_off(R.RUNS)); return      # #5326
    try: lock = R.FileLock("watchdog", note="watchdog loop").__enter__()   # #229: one live loop only
    except R.Blocked:
        print(f"watchdog already running (pid {(R.FileLock('watchdog').info() or ('?',))[0]}); not starting a second loop", file=sys.stderr); sys.exit(1)
    import procs
    procs.long_running(R.RUNS)      # #5847: before any thread
    try: loop(a.once)
    finally: lock.__exit__()

def loop(once):
    log("watchdog started")
    import mainsync
    os.environ[mainsync.BOOT_ENV] = mainsync.boot_head()   # #1877: the checkout head this process's code is from
    W = sys.modules[__name__]
    st, seen = stamps(), set()                # #345: the per-file stamps of the LAST clean reload
    if not once: start_fast()                 # #3747: lane count and board on their own thread, whatever a slow step does
    while True:
        if freeze.moved(R.RUNS): log(freeze.why_off(R.RUNS)); return      # #5326
        try:
            now = stamps()
            if now != st:                     # #300: a merged fix (any tools/runner file): reload ALL, in dependency order, then watchdog.py
                try:
                    parts = []                    # #1974: one log line for the whole reload (the modules + watchdog.py)
                    reload_all(parts.append)
                    old = getattr(W, "SRC_HASH", None)
                    W = reload_self(W)
                    if getattr(W, "SRC_HASH", None) != old: parts.append("reloaded watchdog.py")   # #127: only when its own functions really changed
                    if parts: log("reloaded " + ", ".join(x.removeprefix("reloaded ") for x in parts))
                    st = now                      # only after a clean reload: a failed one is retried next tick
                except Exception as e:            # #5689: a broken merged file never stops the ticks (and the beat): the old code goes on
                    if repr(e) not in seen: seen.add(repr(e)); log(f"reload failed, the old code goes on: {e!r}")
            W.turn()
            if not once: W.memory_tick()      # #5847: between ticks
            _net["tick"] = 0
        except AttributeError as e:           # #345: log once; no forced reload (that looped every tick); a real file change reloads
            if repr(e) not in seen: seen.add(repr(e)); log(f"error: {e!r}")
        except Exception as e:
            k, net_now = net_streak(_net, "tick", repr(e))   # #304: a passing network/timeout error: quiet until NET_ALARM in a row
            if net_now: net_alarm("tick", f"error: {e!r}")
            elif not k: log(f"error: {e!r}")
        if once: return
        time.sleep(EVERY)

STEP_ERR_EVERY_S = 3600
_step_err = {}     # (step name, error text) -> last time logged (#445)

# #1268: while .runs/frozen exists these steps start no model run (review, conflict fix, intake, desk keep-alive, canary, observers, resume)
# and send no stopped / idle / underuse alarm (the freeze stopped the work on purpose). `runner.py --unfreeze` removes the flag = the switch back.
FROZEN_SKIP = frozenset(("check_intake", "conflicts_tick", "desks_tick", "canary_tick", "review_gap_tick", "resume_tick", "observer_tick",
                         "ai_observer_tick", "nightly_tick", "alarm_tick", "usage_alarm_tick", "gov_agent_tick", "owner_run_tick", "ramp_check_tick", "findwork_tick", "week_fill_tick", "stuck_tick", "net_due_tick", "orch_idle_tick", "mergegap_tick", "skeptic_tick", "groom_tick", "stuck_ladder_tick"))

# #1871: the watchdog hung 4 times with no log line (beat stale 6-10 min). Every step now runs in a worker thread with a HARD time limit:
# over the limit it is abandoned (ONE log line), the loop goes on and the beat keeps moving. watchdog.step ("<name> <epoch>") names the step that is
# running (beatcheck's stale line reads it); a step over STEP_SLOW_S logs 'step X took N s'. Limits are under beatcheck's 5 min stale line.
STEP_LIMIT_S = int(R.CFG.get("watchdog_step_timeout_seconds", 120))
STEP_LIMITS = {n: 240 for n in ("conflicts_tick", "review_gap_tick", "canary_tick", "desks_tick", "resume_tick", "orphan_tick", "ghcache_tick", "sos_tick", "mergegap_tick", "health_tick", "alive_tick", "server_tick", "check_lanes")}   # start cloud sessions / read the whole cache; #3109: sos_tick reads PR/session state per ready issue (stall_refuse), 90 s in #2803, over the 120 s default about every 6 min; #5402: check_lanes reads up to 2 x LANE_READ_BUDGET_S and, cut off at 120 s, started no pass
STEP_SLOW_S = 5
SOFT_BUDGET_STEPS = ("sos_tick", "conflicts_tick", "review_gap_tick", "console_views_tick", "mergegap_tick", "todo_tick", "ci_gate_tick", "merge_ok_sweep_tick", "check_lanes", "issues_stuck_tick", "due_tick")   # #3632 (#4971: due_tick): the ticks that went over budget reading GitHub live
ABANDON_ALARM_N = 3    # #3855: this many abandons of one step in a row raise ONE alarm (mergegap_tick was cut off 33 times a day, unseen)
_abandon_n = {}
# a step still running this long after it started (well above beatcheck's 5 min stale line) is hung for good: the loop exits with
# watchdog.step naming it and the beat stops, so beatcheck restarts the loop (which clears the hang) and names the step in its stale line
STEP_HUNG_EXIT_S = int(R.CFG.get("watchdog_step_hung_exit_seconds", 900))
# #2803: one loop took ~500 s (todo_tick 80-120 s, sos_tick 90 s, check_lanes 75-90 s), so every-minute data was minutes old.
# These steps run in their own thread (bg_step: never twice at once, the loop does not wait); _times = each step's last duration.
BG_STEPS = frozenset(("check_lanes", "console_views_tick", "health_tick", "alive_tick", "server_tick", "main_red_tick"))   # todo_tick and sos_tick run in the tail groups (TAIL_GROUPS)
LOOP_LIMIT_S = 120
_times, _bg = {}, {}
_gh_counts = {}   # #3949: step name -> {'gh': real gh calls, 'memo': memo hits} of its last run
_main_times = {}   # #3949: the steps the MAIN loop ran (not the tail groups, bg or fast threads: the loop does not wait for those)
_abandoned = {}    # step name -> (its still running thread, start epoch) (a step is never started twice at once)
_exit = os._exit   # tests inject a fake
# #5847: abandoned steps keep running and slow the next ones: with MAX_LIVE_STEPS step threads live, a step is left out of this tick.
# Never LIVE_PR_STEPS, FEED_STEPS or the fast pass; a step left out MAX_STEP_SKIPS times in a row runs the next time, whatever the count.
MAX_LIVE_STEPS = int(R.CFG.get("watchdog_max_live_steps", 4))
MAX_STEP_SKIPS = 5
FEED_STEPS = frozenset(("windows", "all_windows", "run_rows", "ghcache_tick", "pc_down_tick", "health_tick"))   # never left out: later steps read their answer (no windows = every run looks gone), the one GitHub reader, the PC-off heartbeat; #6045: the health job (5 skips outlast beatcheck's 15 min HEALTH JOB SILENT line)
_skips = {}
_start_lock = globals().get("_start_lock") or threading.Lock()   # count and start as one: the threads of the tail groups ask at once
_abandon_times = globals().get("_abandon_times") or []           # #5847: when a step was abandoned (the overload alarm)

def live_steps():
    return sum(1 for t in threading.enumerate() if getattr(t, "step_run", None) and t.is_alive())

def _abandon(name, run):
    """#1871: the step of this run is over its limit: cancel its further commands, keep its thread on record, one log line, count it."""
    limit = run["limit"]
    run["cancel"].set()
    _abandoned[name] = (run["thread"], run["started"])
    _abandon_times.append(time.time())
    _record_time(name, float(limit))       # #3153: an abandoned step costs its whole limit (the old duration went stale)
    _gh_counts[name] = dict(run["counts"])
    log(f"step {name} abandoned after {limit} s (gh calls {run['counts'].get('gh', 0)}, memo hits {run['counts'].get('memo', 0)}; still running; the loop goes on); {R.ghcache.slow_text(run['waits'], took=time.monotonic() - run['t0'])}")
    _abandon_n[name] = _abandon_n.get(name, 0) + 1
    if _abandon_n[name] == ABANDON_ALARM_N:
        alarm("STEP-ABANDON", name, f"WATCHDOG (#3855): step {name} was abandoned at its {limit} s limit {ABANDON_ALARM_N} runs in a row; its work is not done (raise its STEP_LIMITS entry or find the slow call). Who must act: the orchestrator.")

def sweep_bg_steps(now=None):
    """#5847: a background step runs in its own ONE thread (bg_step), so no waiter enforces its limit: turn() and the fast pass call this.
    The runs are found on the live threads, so a code reload loses none. It never moves the loop's beat (#3747)."""
    now = now or time.time()
    for t in threading.enumerate():
        run = getattr(t, "step_run", None)
        if not run or not run["inline"] or not t.is_alive(): continue
        name = run["name"]
        with _start_lock:
            if run["done"]: continue
            first = not run["abandoned"] and time.monotonic() - run["t0"] >= run["limit"]
            if first: run["abandoned"] = True
        if first: _abandon(name, run)
        elif run["abandoned"]:
            if now - run["started"] >= STEP_HUNG_EXIT_S:
                log(f"step {name} hung {int((now - run['started']) / 60)} min; exiting so beatcheck restarts the loop")
                try: (R.RUNS / "watchdog.step").write_text(f"{name} {int(run['started'])}", encoding="utf-8")
                except OSError: pass
                _exit(3)
            else:
                key = (name, "still running")
                if now - _step_err.get(key, -STEP_ERR_EVERY_S) >= STEP_ERR_EVERY_S:
                    _step_err[key] = now; log(f"step {name} is still running from an abandoned run; skipped")

def _beat_write(text=None):
    """liveness: the beat (an int, read by the dashboard, health and beatcheck) + the running step's name in watchdog.step. Never raises."""
    try:  # atomic: a reader never sees a truncated, empty beat
        _b = R.RUNS / "watchdog.beat"
        AW.write_text(_b, str(int(time.time())))
    except OSError: pass
    if text is not None:
        try: (R.RUNS / "watchdog.step").write_text(text, encoding="utf-8")
        except OSError: pass

_in_tick = {"on": False}
@contextlib.contextmanager
def _between_steps():
    """#2817: the between-steps board write is on only inside a tick, also when the tick is interrupted."""
    _in_tick["on"] = True
    try: yield
    finally: _in_tick["on"] = False

def _on_main_loop():
    """#3949: True when the calling thread is the main loop (tail groups and bg steps run on tick-bg-*, the fast pass on FAST_THREAD)."""
    n = threading.current_thread().name
    return not n.startswith((FAST_THREAD, "tick-bg-", "tick-step-"))   # #4980: FAST_THREAD prefix = the fast pass and the steps it starts (fast_bg)

_times_at = {}
def _record_time(name, secs):
    _times[name] = secs; _times_at[name] = time.time()
    if _on_main_loop(): _main_times[name] = secs

def step(name, fn, *a, now=None, limit=None, **k):
    """#445: run one tick step; an exception is logged once per error text per hour and the tick goes on. -> fn's value or None.
    #1268: a step in FROZEN_SKIP does nothing while the runner is frozen.
    #1871: the step runs in a worker thread (tick_mode inside it) and is abandoned after its limit (STEP_LIMITS / STEP_LIMIT_S).
    #5847: on a thread started for this one step (bg_run, fast_bg set inline_step) it runs right there, and sweep_bg_steps enforces the limit."""
    cur = threading.current_thread()
    inline = getattr(cur, "inline_step", None) == name
    if inline: del cur.inline_step
    if name in FROZEN_SKIP and freeze.is_frozen(R.RUNS): return None
    if name in private_jobs.STEPS and private_jobs.skip(R.CFG, log): return None   # #5516: a server's factory reads no play log
    fast = threading.current_thread().name.startswith(FAST_THREAD)   # #4980: also a step the fast pass started in its own thread (fast_bg); #3747: the fast pass never moves the loop's beat (a stuck main loop must still show). The old between-steps board write (#2786) is gone: the fast thread is the only board writer
    beat = (lambda *_: None) if fast else _beat_write
    now = now or time.time()
    old, started = _abandoned.get(name) or (None, None)
    if old is not None:
        if old.is_alive():
            if now - started >= STEP_HUNG_EXIT_S:
                log(f"step {name} hung {int((now - started) / 60)} min; exiting so beatcheck restarts the loop")   # no beat from here on
                try: (R.RUNS / "watchdog.step").write_text(f"{name} {int(started)}", encoding="utf-8")
                except OSError: pass
                _exit(3)
                return None
            key = (name, "still running")
            if now - _step_err.get(key, -STEP_ERR_EVERY_S) >= STEP_ERR_EVERY_S:
                _step_err[key] = now; log(f"step {name} is still running from an abandoned run; skipped")
            return None
        _abandoned.pop(name, None)
    limit = limit or STEP_LIMITS.get(name, STEP_LIMIT_S)
    box, down, cap = {}, bool(getattr(R.ghcache._TICK, "gh_down", False)), R.ghcache.tick_cap()   # the thread-local tick cap is copied into the worker
    call_mix = {} if name in LIVE_PR_STEPS else None
    counts = {}                     # #3949: this step's real gh calls ('gh') and answers from the tick memo ('memo')
    waits = R.ghcache.new_waits()   # #5068: the timed calls of this step (ghcache.waiting); its 'took' / 'abandoned' line names the slowest and (#5638) the time per kind
    nomemo = name in NOMEMO_STEPS
    cancel = threading.Event()      # #3669: set when the step is abandoned: the thread then starts no further command (it used to go on for minutes, up to the 15 min hung exit)
    soft = budget_of(name) if name in SOFT_BUDGET_STEPS else None   # #3632: gh reads of these steps end at the step budget (skip, no sleep), not at the abandon limit
    def work():
        R.ghcache._TICK.cancel = cancel
        R.ghcache._TICK.call_mix = call_mix
        R.ghcache._TICK.count = counts; R.ghcache._TICK.nomemo = nomemo; R.ghcache._TICK.waits = waits
        R.ghcache._TICK.soft = bool(soft)     # #3632: only these steps get the quiet quick-budget skip in runner.run
        with (R.ghcache.quick(soft) if soft else contextlib.nullcontext()), R.tick_mode(cap), (R.ghcache.live_prs() if name in LIVE_PR_STEPS else pr_list.reusing(PR_HEAVY_REUSE_S)):
            R.ghcache._TICK.gh_down = down                      # one gh timeout in the tick: the later steps' gh calls fail at once (#365)
            try: box["v"] = fn(*a, **k)
            except BaseException as e: box["e"] = e
            finally: box["down"] = bool(getattr(R.ghcache._TICK, "gh_down", False))
    t0, started = time.monotonic(), time.time(); beat(f"{name} {int(started)}")
    t = cur if inline else threading.Thread(target=work, name=f"tick-step-{name}", daemon=True)
    run = dict(name=name, thread=t, started=started, t0=t0, limit=limit, cancel=cancel, counts=counts, waits=waits, inline=inline, done=False, abandoned=False)
    with _start_lock:
        full = not (fast or name in LIVE_PR_STEPS or name in FEED_STEPS) and _skips.get(name, 0) < MAX_STEP_SKIPS and live_steps() >= MAX_LIVE_STEPS
        if not full:
            _skips.pop(name, None); t.step_run = run
            if not inline: t.start()
    if full:
        _skips[name] = _skips.get(name, 0) + 1
        key = (name, "too many live")
        if now - _step_err.get(key, -STEP_ERR_EVERY_S) >= STEP_ERR_EVERY_S:
            _step_err[key] = now; log(f"step {name} skipped: {live_steps()} step threads are still running (limit {MAX_LIVE_STEPS}, #5847)")
        beat("")
        return None
    if inline:
        work()
        with _start_lock: run["done"] = True
        del cur.step_run
        if run["abandoned"]: return None   # sweep_bg_steps recorded it
    else: t.join(limit)
    took = time.monotonic() - t0
    if not inline and t.is_alive():
        _abandon(name, run)
        beat("")
        return None
    beat("")
    _abandon_n.pop(name, None)
    if box.get("down"): R.ghcache._TICK.gh_down = True
    _record_time(name, round(took, 1)); _gh_counts[name] = dict(counts)
    mix = "" if not call_mix else "; gh endpoints: " + ", ".join(
        f"{endpoint} {n}" for endpoint, n in sorted(call_mix.items(), key=lambda item: (-item[1], item[0]))[:6])
    if took > STEP_SLOW_S:
        log(f"step {name} took {took:.0f} s (gh calls {counts.get('gh', 0)}, memo hits {counts.get('memo', 0)}); {R.ghcache.slow_text(waits, took=took)}{mix}")
    e = box.get("e")
    if e is None:
        try: import crash_issue; crash_issue.ok(name)      # #1827 (4): a step that ran fine starts its crash count again
        except Exception: pass
        return box.get("v")
    if not isinstance(e, Exception): raise e
    return _step_failed(name, e, now)

# ---------- #3747: the fast pass ----------
# One loop took 491 s (conflicts_tick 240 s, sos_tick 240 s), so working.json (the lane count) and board.json were minutes old. The two steps that keep them
# fresh run on their own thread, every FAST_EVERY_S, whatever the main loop and the tail groups are doing.
FAST_THREAD = "tick-fast"
FAST_EVERY_S = 20           # lane_count_tick and board_tick throttle themselves to 55 / 60 s
_fast = globals().get("_fast") or {"thread": None, "stop": threading.Event()}   # survives reload_self (the module's globals are kept)

def fast_pass():
    """#3747: run the fast steps once, each through step() (its own limit; an error is logged once per hour and the next one still runs)."""
    sweep_bg_steps()
    if "here" not in _place: _place["here"] = _here("control")
    if _place["here"]: start_pass_lock()      # #5374: from here, so a watchdog that only reloaded its code gets the thread too, and a dead one comes back
    for name, fn in globals()["FAST_STEPS"]:
        if _place["here"] or name == "jobq_kick": step(name, fn)      # #5323: without the control block only the messages

def _fast_module():
    """#3747: the module whose code the fast pass runs. The watchdog boots as __main__; reload_self loads a separate 'watchdog' module, so once it exists it is the newer code."""
    return sys.modules.get("watchdog") or sys.modules[__name__]

def _fast_loop(stop):
    while not stop.is_set():
        try: _fast_module().fast_pass()      # the newest loaded code
        except Exception as e: log(f"fast pass error: {e!r}")
        stop.wait(FAST_EVERY_S)

def start_fast():
    """#3747: start the fast thread (never a second one). Idempotent."""
    t = _fast["thread"]
    if t is not None and t.is_alive(): return t
    _fast["stop"] = threading.Event()
    t = threading.Thread(target=_fast_loop, args=(_fast["stop"],), name=FAST_THREAD, daemon=True); _fast["thread"] = t; t.start()
    return t

def stop_fast(timeout=5):
    _fast["stop"].set()
    t = _fast["thread"]
    if t is not None: t.join(timeout)

# #5374: pass_lock_tick was one step of a tail group and ran 11-29 min apart behind slow steps. It has its own thread, so no other step can delay it.
PASS_LOCK_THREAD = f"{FAST_THREAD}-pass-lock"   # FAST_THREAD prefix: its step never moves the loop's beat
PASS_LOCK_EVERY_S = 30

def _pass_lock_loop():
    while True:
        try: m = _fast_module(); m.step("pass_lock_tick", m.pass_lock_tick)      # the newest loaded code
        except Exception as e: log(f"pass lock check error: {e!r}")
        time.sleep(PASS_LOCK_EVERY_S)

def start_pass_lock():
    """#5374: start the pass-lock thread. Found by its name, not a module global: __main__ and the reloaded 'watchdog' module must not start one each."""
    if any(t.name == PASS_LOCK_THREAD for t in threading.enumerate()): return
    threading.Thread(target=_pass_lock_loop, name=PASS_LOCK_THREAD, daemon=True).start()

def temp_override_tick(now=None, here=None):
    """#5858: end the temporary config.local.toml overrides that are past their end time (localcfg.temp_tick; a file under .runs, so a restart loses nothing).
    The keys with a record are read again into this process's settings, so a new or an ended override counts without a restart."""
    import localcfg
    here = here or HERE
    keys = localcfg.temp_tick(now or time.time(), here, R.RUNS, tell, alarm=lambda subject, text: alarm("TEMP-OVERRIDE", subject, text))
    if not keys: return
    new = __import__("providers").for_machine(localcfg.load(here))
    for k in keys:
        if k in new: R.CFG[k] = new[k]
        else: R.CFG.pop(k, None)

def owner_q_steps(ts):
    """#4587: the two owner-question steps on ONE background thread, one after the other: they work on the same state and must never run beside each other. Each keeps its own step() limit, log line and alarms."""
    step("answers_tick", lambda: OQ.answers_tick(tell, alarm=lambda t: alarm("OWNER-ANSWER", "late", t)))
    step("qwin_tick", qwin_tick, ts)

def _bg_alive(name):
    t = _bg.get(name)
    return t is not None and t.is_alive()

def bg_step(name, fn, *a, **k):
    """#2803: start step(name, fn) in its own thread and return at once; a run still going is not started again."""
    return bg_run(name, step, name, fn, *a, **k)

def fast_bg(name, fn):
    """#4980: like bg_step, from the fast pass: the thread is named after the fast thread, so its step never moves the loop's beat (#3747: a stuck main loop must still show)."""
    if _bg_alive(name): return None
    t = threading.Thread(target=step, args=(name, fn), name=f"{FAST_THREAD}-bg-{name}", daemon=True)
    t.inline_step = name
    _bg[name] = t; t.start()
    return None

def bg_run(name, fn, *a, **k):
    """#2803: start fn in a plain daemon thread (no step() wrapper: no step limit, no hung exit) guarded by _bg."""
    if _bg_alive(name): return None
    t = threading.Thread(target=fn, args=a, kwargs=k, name=f"tick-bg-{name}", daemon=True)
    if fn is step: t.inline_step = a[0]
    _bg[name] = t; t.start()
    return None

def join_bg(timeout=30):
    """#2803: wait for the background steps (tests)."""
    for t in list(_bg.values()): t.join(timeout)

def slowest(n=5, times=None):
    """#3949: the slowest steps of the MAIN loop (the loop does not wait for the tail groups, bg steps or the fast pass)."""
    return sorted((_main_times if times is None else times).items(), key=lambda kv: -kv[1])[:n]

def slowest_elsewhere(n=3):
    """#3949: the slowest steps that ran off the main loop (reported apart, never as the cause of a slow loop)."""
    return slowest(n, {k: v for k, v in _times.items() if k not in _main_times and time.time() - _times_at.get(k, 0) < 600})   # recent runs only

def loop_alarm(seconds):
    """#2803: a main loop over LOOP_LIMIT_S alarms (hourly at most) and names the slowest steps. #4587: EVERY pass writes one 'loop took' line, so the share of passes under the limit can be read from watchdog.log."""
    if seconds <= LOOP_LIMIT_S: return log(f"loop took {seconds:.0f} s (limit {LOOP_LIMIT_S} s)")
    top = ", ".join(f"{n} {v:.0f} s" for n, v in slowest(3))
    ob = ", ".join(f"{n} {v:.0f} s (budget {budget_of(n)} s)" for n, v in over_budget()[:3])
    other = ", ".join(f"{n} {v:.0f} s" for n, v in slowest_elsewhere(3))   # #3949: tail / bg / fast steps, apart
    log(f"loop took {seconds:.0f} s (limit {LOOP_LIMIT_S} s); slowest steps: {top}" + (f"; not in the loop: {other}" if other else ""))   # #3669: every slow loop is in watchdog.log (the live check reads an hour of it); the alarm below is hourly at most
    return alarm("loop-slow", "", f"WATCHDOG (#2803): one loop took {seconds:.0f} s (limit {LOOP_LIMIT_S} s); slowest steps: {top}" + (f"; not in the loop: {other}" if other else "") + (f"; over budget: {ob}" if ob else ""), info=True, every=60)

def _step_failed(name, e, now):
    """#445: a failed step is logged once per error text per hour. -> None"""
    import pcload; pcload.local_failure(repr(e))   # #1144: a memory / timeout failure is local work failing
    key = (name, repr(e))
    if now - _step_err.get(key, -STEP_ERR_EVERY_S) >= STEP_ERR_EVERY_S:
        _step_err[key] = now; log(f"step {name} failed: {e!r}")
    try:                                                   # #1827 (4): the 3rd crash in a row files ONE worker issue (the filing runs in its own thread inside record())
        import crash_issue; crash_issue.record(name, e, now, log=log)
    except Exception: pass
    return None

def _here(group):
    """#5323: does this machine hold the role group (placement.py)? With one machine always."""
    import placement; return not placement.why_not(group, R.RUNS)

_place = globals().get("_place") or {}      # {"here": this machine holds the control block}; kept across a reload
def turn():
    """#5323: a full tick only on the machine that holds the control block. Any other one looks at no role and no task: it carries the messages (fast_pass),
    starts its Codex fixes, if it holds Codex, and looks after the owner-task workers (their check, stuck ladder and context restart), if it holds them."""
    sweep_bg_steps()
    here = _here("control")
    if _place.get("here") is not here:
        if not here: log("the control block is not held here (python3 tools/runner/placement.py says why): messages only")
        elif "here" in _place: log("this machine holds the control block again: full ticks")
        _place["here"] = here
    if here: return tick()
    with R.tick_mode():
        _beat_write("")
        step("codex_fix_tick", lambda: __import__("codex_auto").run_tick())
        if not _here("owner_tasks"): return
        step("ghcache_tick", ghcache_tick)      # owner_task_tick reads the workers from the cache
        step("owner_task_tick", owner_task_tick)
        step("stuck_ladder_tick", lambda: stuck_ladder_tick(workers_only=True))      # #6061: after owner_task_tick, whose worker list it reads
        bg_step("handoff_tick", handoff_tick, step("windows", windows) or [])      # it leaves the control roles out by itself

def tick():
    """One watchdog pass (main() calls it on the newest loaded copy of this file). #365: every call inside is bounded (R.tick_mode).
    #445: every step runs through step(), so one failing step never skips the later ones.
    #1224 H13: the pass duration is written as ONE number (.runs/health/tick.json), the scorecard's Watchdog loop time; it never raises."""
    t0 = time.time()
    _main_times.clear()   # #3949: this loop's own steps only
    _pr_snap_reset()    # #3153: the loop's one open-PR snapshot starts empty
    with R.tick_mode(), _between_steps():
        _beat_write("")   # #171: liveness for the dashboard (#1871: + watchdog.step names the running step)
        step("pc_down_tick", pc_down_tick)    # #3564: heartbeat + PC-off detection first, so every later step sees the gap: liveness for the dashboard (#1871: + watchdog.step names the running step)
        step("codex_fix_tick", lambda: __import__("codex_auto").run_tick())   # #4156: a Codex PR with a review FIX, failed check, tester FAIL or conflict is fixed by itself (within the plan limits)
        try: fresh(log)                      # #300: never run a step against a module older than its file (main thread, as in loop())
        except Exception as e: _step_failed("fresh", e, time.time())
        step("temp_override_tick", temp_override_tick)   # #5858: before every step that reads the settings
        step("ghcache_tick", ghcache_tick)   # #329: the ONE GitHub reader (every reader below uses its cache)
        ts = step("windows", windows) or []
        step("check_windows", check_windows, ts)
        step("notes_flush", lambda: __import__("notes").flush(_send_orch))   # #1216
        step("alarm_digest_flush", alarm_digest_flush)   # #1334
        bg_run("owner_q", owner_q_steps, ts)   # #4587: answers + qwin off the main loop (30 of 31 slow passes waited for them)
        step("console_tick", console_tick)
        bg_step("topics_tick", topics_tick)  # #949, #4587: off the main loop (20-83 s)
        step("console_state_tick", console_state_tick)  # #888
        if not _fast["thread"] or not _fast["thread"].is_alive():
            bg_step("console_views_tick", console_views_tick)  # #880 + #2760 also run in --once mode
        step("journal_merges_tick", journal_merges_tick)  # #2895
        step("resume_tick", resume_tick)
        step("fixlock_sweep", lambda: __import__("fixlock").sweep())   # #3137: a lock whose cloud session never started is dropped
        step("disk_tick", disk_tick)            # #1863
        bg_run("wtclean_tick", wtclean_tick)   # #5251: own thread (walking big folders takes long); once a day inside; lists only
        step("console_probe_tick", console_probe_tick)   # #2642
        bg_step("check_lanes", check_lanes, ts)   # #2803
        bg_step("alive_tick", alive_tick)   # #5336: own thread every loop (an ssh can wait 60 s)
        bg_step("server_tick", server_tick)   # #5520
        bg_step("main_red_tick", main_red_tick)   # #6555: a cut-off run of main is rerun within 5 minutes (2 min gate inside)
        bg_run("backup_tick", backup_tick)   # #5321: own thread, no step limit (the size of the to-do item walks all files); #6017: the daily upload is its own process
        bg_step("health_tick", health_tick)   # #4783: own thread every loop (5 min gate inside); in a tail group it ran once per 18-23 min pass and health.beat went stale
        step("check_intake", check_intake, ts)
        step("lean_start_report", lambda: __import__("lean_start").report_tick(R.gh))   # #5717: one comment 48 h after
        all_ts = (step("all_windows", R.hc_json, "ls", "--all", "--json") or {}).get("terminals", []) or ts
        step("check_control", check_control, all_ts, recheck=True)
        step("control_mismatch_tick", control_mismatch_tick, all_ts)  # #1208
        step("control_tick", control_tick, ts)  # #890
        bg_step("handoff_tick", handoff_tick, all_ts)  # #924, #3949: many 30 s hc calls: off the main loop (it held it for 120 s)
        step("wakeup_tick", wakeup_tick, all_ts)  # #1751
        step("msg_tick", msg_tick, all_ts)  # #3344 (replaces the first-line check answer_tick of #3205)
        step("cleanup", cleanup, all_ts)
        rts = step("run_rows", run_rows, ts) or ts   # #289: + the ONE poller's cloud lanes as virtual run-<n> rows
        step("orphan_tick", orphan_tick, rts)  # #1209
        step("sweep_tick", sweep_tick, all_ts)  # #492
        step("privacy_tick", privacy_tick)      # #783
        step("reap_tick", reap_tick, ts)       # #248 (a virtual run ends itself when its issue closes)
        step("stuck_tick", stuck_tick, rts)
        step("net_due_tick", net_due_tick, rts) # #364
        step("conflicts_tick", conflicts_tick, rts)  # #262
        step("pc_tick", pc_tick, ts)                # #293
        _tail_ctx["rts"] = rts
        run_tail()   # #2803: the long tail runs in parallel background groups
        _pass_drop()   # #5036: no snapshot is kept across passes
    try: import health_score; health_score.write_tick(time.time() - t0, steps=slowest(8))      # #1224 H13: the loop time (steps never raise: step() isolates them)
    except Exception: pass
    try: loop_alarm(time.time() - t0)
    except Exception: pass

# ---------- #262: a green/approved PR that conflicts with main gets a resolve run by itself ----------
def resolve_start(a, launch=None):
    """#289: one resolve round = a CLOUD session on the PR's branch (remote.launch: returns at once, no local worker or worktree).
    Window resolve-<n> only lives while `claude --cloud` creates the session; conflicts.py waits RESOLVE_WAIT_MIN per round.
    #1376: a GAME PR (a["repo"]) starts in the GAME checkout with a prompt for the GAME repo; no GAME checkout = no start (the round does not count)."""
    import remote
    launch = launch or remote.launch
    repo = a.get("repo") or ""
    cwd, err = R.resolve_cwd(repo) if repo else (R.CFG.get("main_checkout", str(R.ROOT)), "")
    if err:
        a["why"] = err
        return False
    model, effort = R.resolver_pick(a["round"])      # #5108
    with R.starts.for_pr(a.get("pr"), repo or R.REPO):      # #5885: counted on the head of the PR it resolves
        s = launch(a["n"], R.remote_resolve_prompt(a["n"], [], a["branch"], repo=repo), cwd, name=f"resolve-{a['n']}", model=model, effort=effort)
    if s.get("ok"): R.stat(a["n"], "", "resolve", by="watchdog", cause="conflict", round=a["round"], where="remote", model=model, effort=effort)
    else: a["why"] = s.get("error") or "no error text"    # #3808: conflicts.tick names it in one line, once
    return bool(s.get("ok"))

def mech_first(a):
    """#5281: before a resolve run, the mechanical main merge (no model): a conflict only in the list files is solved by script and pushed.
    -> True when it pushed (no resolve run). INFRA PRs only (the list files are INFRA's); any failure -> the resolver, as before."""
    if a.get("repo"): return False
    try: rc, _, new = R.mech_update(a["pr"], a["branch"], **R.urgent_kw(a.get("n")))
    except Exception as e:
        log(f"#5281 PR #{a['pr']}: mechanical merge failed ({type(e).__name__}: {e}), to the resolver")
        return False
    return not rc and bool(new)

def conflicts_tick(ts):
    import conflicts
    long = R.ci_queue_why()      # read once per tick, here (check_lanes then finds it cached)
    def held(n): return bool(long and not R.ci_urgent(n))      # #5915: a resolve run merges main into a PR: none while the CI queue is long; #6427: but for an urgent task
    def start(a):
        if mech_first(a): return True
        ok = resolve_start(a)
        if ok: log(f"#262 PR #{a['pr']}{' in ' + a['repo'] if a.get('repo') else ''} conflicts with main: cloud resolve round {a['round']} started")
        return ok
    import remote, repos
    def snap(rp=remote.REPO):
        if rp != remote.REPO or _pass_snap(): prs = _pass_prs(rp)      # #5036: the pass's one PR snapshot
        else:
            rc, out = _pl_read(conflicts.FIELDS + ",files")            # #3632: no usable cache: the loop's one full list, not an own list + one view per PR
            prs = json.loads(out) if rc == 0 else None
        for p in prs or []:                                  # older comments are read only when they alone can say whether a conflicting PR passed
            if conflicts.is_dirty(p) and not p.get("isDraft") and p.get("autoMergeRequest") is None and not conflicts.last_verdict(p): _fill_comments(p, rp)
        return prs
    is_pr = conflicts.pr_numbers(R.gh, R.RUNS / "pr_numbers.json")
    def find(n):
        cached = _pass_snap()
        prs = {rp: _pass_prs(rp) for rp in repos.both(remote.REPO)} if cached else {}
        if not prs or None in prs.values(): return (None, None, None) if is_pr(n) else remote.pr_where(n, run=R.run)     # #5196: a mentioned PR number is no issue: no lookup
        issue = next((i for i in cached["issues"] if i["number"] == n), {})
        hit = R.bulk_find_pr(n, prs, issue.get("comments"), list(prs))
        return (hit[0]["number"], hit[0].get("headRefName"), hit[1]) if hit else (None, None, None)
    def main_sha():
        rc, out = R.run(["git", "rev-parse", "main"], cwd=R.CFG.get("main_checkout", str(R.ROOT)))   # the local main, fast-forwarded by the main sync (no network call)
        return out.strip() if rc == 0 else ""
    conflicts.tick(conflicts.busy(ts), review_passed, R.gh, start, tell, R.RUNS / "conflicts.json", game=R.repos.GAME or None, read_prs=snap, note=log, find=find, main=main_sha, read_game=lambda: snap(R.repos.GAME), held=held)   # #1376; #3807: main_sha = a refused resolve run is asked again when the PR head or main moves; #3808: note = one line why a dirty PR gets no resolve run: GAME PRs too

def name_redo_tick():
    """#2660: a PR with a red name-check gets a comment and a cloud redo on a fresh branch (name_redo.py); one pass per tick, within the hour."""
    import name_redo, remote
    for rp in [remote.REPO] + ([R.repos.GAME] if R.repos.GAME and R.repos.GAME != remote.REPO else []):      # #6801: the game repo's PRs too
        with R.in_repo(rp):
            def start(p, br, prompt):
                cwd, err = R.pr_checkout()
                if err:
                    log(f"#6801 name redo of PR #{p['number']}: {err}")
                    return False
                model, effort = R.floors("redo", "sonnet")      # #5108: the same diff replayed: Sonnet medium
                s = remote.launch(p["number"], R.pr_prefix(name_redo.issue_of(p)) + prompt, cwd, name=f"redo-pr{p['number']}", model=model, effort=effort)
                return bool(s.get("ok"))
            state = "name_redo.json" if rp == remote.REPO else f"name_redo-{rp.split('/')[-1]}.json"      # one PR number, two repos, two states
            name_redo.tick(R.gh, start, R.RUNS / state, log=log)

# ---------- #248: backstop: a lane is never held for a closed issue or a silent run ----------
REAP_GRACE_MIN, STUCK_AGAIN_MIN = 10, 30
closed_seen = {}   # issue number -> first time seen CLOSED (grace for the deploy)
_stuck = {}        # run number -> {"m": dir mtime at the first alarm, "at": alarm time, "again": reported twice}

def lock_holder_issue(info):
    """Issue number in the merge lock note ('#12 CI merge'), or None."""
    m = re.match(r"#(\d+)", (info[1] if info else "") or "")
    return int(m.group(1)) if m else None

def reap_runs(ts, closed_since, now, lock_holder, grace_min=REAP_GRACE_MIN):
    """Pure (#248): -> [(address, n)] of LIVE run-<n> windows whose issue was seen CLOSED for >= grace_min and that do not hold the merge lock.
    closed_since = {issue: first time seen closed}."""
    out = []
    for t in ts:
        m = re.match(r"^run-(\d+)$", t.get("name") or "")
        if not m or t.get("state") != "live" or not t.get("address"): continue
        n = int(m.group(1))
        if n == lock_holder or n not in closed_since: continue
        if now - closed_since[n] >= grace_min * 60: out.append((t["address"], n))
    return out

def reap_tick(ts, now=None, gh=None, hc=None, say=None, holder=None):
    """Kill (by ADDRESS) run windows of issues closed for the grace time; drop in-progress. A gh error reaps nothing.
    #6691: only the issues of live run windows are asked: the shared open list, then one read per number missing from it (a CLOSED answer is kept), and a live one before the kill."""
    now, listing, gh, hc, say = now or time.time(), gh or _gh_read, gh or R.gh, hc or R.hc, say or tell
    nums = {int(m.group(1)) for t in ts if t.get("state") == "live" for m in [re.match(r"^run-(\d+)$", t.get("name") or "")] if m}
    open_ = set()
    if nums:
        rc, out = listing("issue", "list", "--state", "open", "--limit", "5000", "--json", "number,labels,body")
        if rc: return []
        try: open_ = {i["number"] for i in json.loads(out)}
        except (ValueError, KeyError, TypeError): return []
    def is_closed(n):
        rc, out = gh("issue", "view", str(n), "--json", "state")
        try: return True if not rc and json.loads(out)["state"] == "CLOSED" else None      # None is not kept
        except (ValueError, KeyError, TypeError): return None
    closed = {n for n in nums - open_ if reused(("closed", n), "not open", lambda: is_closed(n))[0]}
    for n in closed: closed_seen.setdefault(n, now)
    for n in [n for n in closed_seen if n not in closed]: closed_seen.pop(n)
    if holder is None: holder = lock_holder_issue(lock_state()[1])
    done = []
    for addr, n in reap_runs(ts, closed_seen, now, holder):
        if not is_closed(n):      # reopened, or unreadable: keep the window
            _reuse.pop(("closed", n), None); closed_seen.pop(n, None); continue
        hc("kill", addr, timeout=30)
        gh("issue", "edit", str(n), "--remove-label", "in-progress")
        log(f"#248 reaped run-{n} ({addr}): issue #{n} closed for {int((now - closed_seen[n]) / 60)}+ min, lane freed")
        say(f"WATCHDOG (#248): closed run-{n} (issue #{n} is closed, the lane was held for nothing)")
        done.append((addr, n))
    return done

NET_EVERY_S = 300
_netq = {"at": 0.0}

def net_tick(ts, now=None, gh=None, hc=None, say=None, events=None, find_pr=None):
    """#364 safety net: a live run-<n> that waits on its first worker (stats phase start, #1259) while its PR has been quiet
    R.NET_QUIET_MIN+ min with no VERDICT -> kill the run window, store 'resume at review' (#264 path) and give the issue
    back to the queue (the next pass starts the review, no new worker). Once per PR head. -> [n]."""
    import stats
    now, gh, hc, say = now or time.time(), gh or R.gh, hc or R.hc, say or tell
    events = stats.read_events(R.RUNS / "stats.jsonl") if events is None else events
    snap = find_pr is None            # #4172: the real tick finds the PR in the loop's snapshot (was find_pr + pr view per live run, 36-61 s); a test injects its own reads
    find_pr = find_pr or R.find_pr
    comments = {}
    if snap:
        try: comments = {i["number"]: i.get("comments") for i in (_pass_snap() or {}).get("issues") or (ghcache_load() or {}).get("open") or []}      # ghcache.load never raises; only a bad row shape can
        except (KeyError, TypeError, AttributeError): comments = {}
    done, unreadable = [], False
    for t in ts:
        m = re.match(r"^run-(\d+)$", t.get("name") or "")
        if not m or t.get("state") != "live" or not (t.get("address") or t.get("virtual")): continue
        n = int(m.group(1))
        phase = R.run_phase(events, n)
        if phase != "start": continue      # #4587: net_due ends only a first worker (#1259): no PR read for the other runs
        pj = _snap_pr(n, comments.get(n), read=_pass_prs) if snap and not unreadable else _SNAP_UNKNOWN
        unreadable = unreadable or (snap and pj is _SNAP_UNKNOWN)      # #4587: a failed list read is never kept: asking again read the whole list once more for EVERY run
        if pj is _SNAP_UNKNOWN:
            pr = find_pr(n)
            if not pr: continue
            rc, out = gh("pr", "view", str(pr), "--json", "number,state,isDraft,mergeable,headRefOid,createdAt,commits,comments")
            try: pj = json.loads(out) if rc == 0 else {}
            except ValueError: continue
        elif not pj: continue
        else: pr = pj["number"]
        if not R.net_due(pj, phase, now): continue
        mark = R.RUNS / str(n) / "net_head"
        try:
            if mark.read_text(encoding="utf-8").strip() == pj.get("headRefOid", ""): continue
        except OSError: pass
        if pj.get("comments_cut"):                    # #5036: a verdict may be among the comments the cache left out: read them before ending a run
            rp = next((r for r, l in ((_pass_snap() or {}).get("prs") or {}).items() if pj in l), R.remote.REPO)
            if not (_fill_comments(pj, rp) and R.net_due(pj, phase, now)): continue
        if t.get("virtual"):
            import lanes; lanes.stop(R.RUNS, n)       # #289: a lane of the ONE poller: its wait loop ends the run
        else: hc("kill", t["address"], timeout=30)
        R.set_resume(n, "review")
        mark.write_text(pj.get("headRefOid", ""), encoding="utf-8")
        gh("issue", "edit", str(n), "--remove-label", "in-progress", "--add-label", "ready-for-agent")
        gh("issue", "comment", str(n), "--body", f"Runner (watchdog #364): PR #{pr} quiet {R.NET_QUIET_MIN}+ min with no VERDICT while the run "
           "still waited on its worker; the run is ended and the next pass resumes at review (no new worker).")
        log(f"#364 run-{n}: PR #{pr} quiet, no VERDICT -> resume at review")
        say(f"WATCHDOG (#364): run-{n} waited on a quiet PR #{pr}; resumed at review")
        done.append(n)
    return done

def net_due_tick(ts, now=None):
    now = now or time.time()
    if now - _netq["at"] < NET_EVERY_S: return []
    _netq["at"] = now
    return net_tick(ts, now)

def run_mtime(n):
    """Newest change in .runs/<n> (the dir and its files); None when there is no such dir."""
    d = R.RUNS / str(n)
    try: return max([d.stat().st_mtime] + [f.stat().st_mtime for f in d.iterdir()])
    except OSError: return None

def stuck_runs(ts, mtimes, now, stuck_hours, st, held=None, gaps=()):
    """Pure (#248): -> (alarms [(n, text)], stuck_lanes [n]). First alarm when .runs/<n> is unchanged for stuck_hours; if it is STILL
    unchanged STUCK_AGAIN_MIN later: reported again once, and counted as a stuck lane (until it moves or the window is gone).
    #521: held = issue numbers still labelled in-progress (None = unknown): a run whose issue lost it was requeued -> dropped."""
    live = {int(m.group(1)) for t in ts if t.get("state") == "live" for m in [re.match(r"^run-(\d+)$", t.get("name") or "")] if m}
    if held is not None: live &= set(held)
    for n in [n for n in st if n not in live]: st.pop(n)
    alarms = []
    age = lambda t: PD.up_age(t, now, gaps)      # #3564: the PC-off hours do not count
    for n in sorted(live):
        mt = mtimes.get(n)
        if mt is None or age(mt) < stuck_hours * 3600: st.pop(n, None); continue
        s = st.get(n)
        if not s or s["m"] != mt:
            st[n] = {"m": mt, "at": now, "again": False}
            alarms.append((n, f"run-{n} has not changed for {age(mt) / 3600:.1f} h (stuck_hours {stuck_hours:g}). Run: `hc read run-{n}`"))
        elif not s["again"] and age(s["at"]) >= STUCK_AGAIN_MIN * 60:
            s["again"] = True
            alarms.append((n, f"run-{n} is STILL stuck {int(age(s['at']) / 60)} min after the first alarm: counted as a stuck lane. Run: `hc read run-{n}`"))
    return alarms, sorted(n for n, s in st.items() if s["again"])

def in_progress_nums():
    """#521: open issues labelled in-progress (from the gh cache); None when GitHub can't be read (then nothing is dropped)."""
    return open_numbers_with_label("in-progress")

def open_issue_labels():
    """#5068: {open issue number: [label names]} from the ONE shared open-issue list (_gh_read: REST, ETag, a 304 is free). None when GitHub can't be read. #6529: with the task's merge gate (label_names)."""
    rc, out = _gh_read("issue", "list", "--state", "open", "--limit", "5000", "--json", "number,labels,body")
    try:
        if rc: return None
        return {int(i["number"]): MO.label_names(i) for i in json.loads(out or "[]")}
    except (ValueError, KeyError, TypeError, AttributeError): return None

def open_numbers_with_label(label):
    """#4692: the numbers of the open issues with this label, cut from the ONE shared open-issue list (_gh_read: REST, ETag, a 304 is free) instead of
    a GraphQL `gh issue list --label` of its own per reader. None when GitHub can't be read."""
    m = open_issue_labels()
    return None if m is None else {n for n, names in m.items() if label in names}

def held_numbers():
    """#6594: the open issues with `blocked` or one of its states (no_lane.HELD), from ONE read of the same shared list."""
    return {n for n, names in (open_issue_labels() or {}).items() if NL.HELD & set(names)}

def stuck_tick(ts, now=None):
    now = now or time.time()
    nums = [int(m.group(1)) for t in ts if t.get("state") == "live" for m in [re.match(r"^run-(\d+)$", t.get("name") or "")] if m]
    held = in_progress_nums() if nums else None
    alarms, lanes = stuck_runs(ts, {n: run_mtime(n) for n in nums}, now, float(R.CFG.get("stuck_hours", 2)), _stuck, held, gaps=PD.load())
    for n, text in alarms: log("#248 " + text)
    for n, t in alarms:
        status = _stuck[n]["again"]
        subject = f"run-{n}-counted" if status else f"run-{n}"
        alarm("STUCK", subject, f"STUCK RUN (watchdog #248): {t}", info=status)
    try: (R.RUNS / "stuck_lanes.json").write_text(json.dumps(lanes), encoding="utf-8")
    except OSError: pass

# ---------- #181: merge lock watch ----------
LOCK_WARN_MIN, LOCK_REPEAT_MIN = 20, 30
_lock = {"sent": 0.0, "key": None}

def lock_alarm(info, alive, now, waiting=()):
    """Pure: -> ('clear', text) when the holder is dead, ('alarm', text) when held > LOCK_WARN_MIN, else None.
    info = (pid, note, since) from FileLock.info(); waiting = green open PR numbers."""
    if not info: return None
    pid, note, since = info
    mins = int((now - since) / 60)
    who = f"{note or 'unknown step'} (pid {pid})"
    if not alive:
        return ("clear", f"merge lock held by a dead process: {who}, {mins} min; removed")
    if mins >= LOCK_WARN_MIN:
        w = f"; green PRs waiting: #{', #'.join(map(str, waiting))}" if waiting else ""
        return ("alarm", f"MERGE LOCK held {mins} min by {who}{w}. Check that step; nothing slow belongs inside the lock (#181)")
    return None

def green_waiting():
    rc, out = _pl_read("number,isDraft,statusCheckRollup")
    if rc: return []
    ok = lambda p: p.get("statusCheckRollup") and merge_rules.rollup_green(p["statusCheckRollup"])
    return [p["number"] for p in json.loads(out) if not p.get("isDraft") and ok(p)]

def lock_state(now=None):
    lk = R.FileLock("integrate"); info = lk.info()
    return lk, info, (bool(info) and R.pid_alive(info[0]))

# ---------- #225: watch the checker (an idle orchestrator while work waits) ----------
ORCH_WAIT_MIN = 10
PR_ACTION_RECHECK_S = 3600
OWNER_ONLY = ("owner-merge", "no-automerge")   # #542: only the owner merges these PRs -> never a review nudge

def _labels(p):
    return {l.get("name") if isinstance(l, dict) else l for l in p.get("labels") or []}

def reviewed_pass(p):
    """Pure (#1708): the PR has a `VERDICT: PASS...` comment newer than its head commit (ISO times compare as text). Needs `comments` and `commits`."""
    commits = p.get("commits") or []
    head = (commits[-1].get("committedDate") or "") if commits else ""
    return any("VERDICT: PASS" in (c.get("body") or "") and (c.get("createdAt") or "") >= head for c in p.get("comments") or [])

def reviewed_fix(p):
    """Pure (#3065): the PR has a `VERDICT: FIX...` comment newer than its head commit: nothing to review until a new head comes."""
    commits = p.get("commits") or []
    head = (commits[-1].get("committedDate") or "") if commits else ""
    return any("VERDICT: FIX" in (c.get("body") or "") and (c.get("createdAt") or "") >= head for c in p.get("comments") or [])

def pass_waits_for_owner(p, issue_labels):
    """Pure (#2002): a PR with a PASS on its current head that only the owner can merge (Tier R by label, issue label or path).
    Cause of the x14 alarm: runner.effective_labels returns BEFORE its path check when one issue label read fails (None), and the
    watchdog's `except: pass` then dropped the PR from the Tier R set. Here the path and the PR's own label are judged first,
    and an unreadable issue label counts as 'waits for the owner' (one quiet tick, never an alarm to the orchestrator)."""
    if _labels(p) & set(OWNER_ONLY) or any(R.tier_r_path(f.get("path", "")) for f in p.get("files") or []): return True
    try:
        for n in R.pr_issues(p.get("body")):
            names = issue_labels(n)
            if names is None: return True
            if set(names) & set(OWNER_ONLY): return True
    except Exception: return True
    return False

NUDGED_HEADS = R.RUNS / "orch_nudged_heads.json"   # keep the action and its follow-up across watchdog restarts

def waiting_reviews(prs, now, tier_r=frozenset(), queued_fix=frozenset()):
    """Pure: open non-draft PRs, all checks green, no auto-merge yet, open >= ORCH_WAIT_MIN -> [numbers] (they wait for a review).
    #1708: a Tier R PR (label, or its number in `tier_r`: Tier R by issue label or path) with a PASS on its current head waits for the owner, not a review."""
    out = []
    for p in prs:
        if p.get("isDraft") or p.get("autoMergeRequest") is not None or _labels(p) & set(OWNER_ONLY): continue
        if p["number"] in tier_r and reviewed_pass(p): continue
        if reviewed_fix(p): continue                    # #3065: a FIX verdict on the current head: it waits for a fix (waiting_fixes), not a review
        checks = p.get("statusCheckRollup") or []
        if not checks or not merge_rules.rollup_green(checks): continue
        t = _age_min(p.get("updatedAt") or p.get("createdAt"), now)
        if t >= ORCH_WAIT_MIN: out.append(p["number"])
    return sorted(out)

def waiting_fixes(prs, now, queued_fix=frozenset()):
    """Pure (#3065): open non-draft green PRs with a FIX verdict on the current head and NO queued fix (no resume record) -> [numbers]."""
    out = []
    for p in prs:
        if p.get("isDraft") or p.get("autoMergeRequest") is not None or _labels(p) & set(OWNER_ONLY) or not reviewed_fix(p) or p["number"] in queued_fix: continue
        checks = p.get("statusCheckRollup") or []
        if not checks or not merge_rules.rollup_green(checks): continue
        if _age_min(p.get("updatedAt") or p.get("createdAt"), now) >= ORCH_WAIT_MIN: out.append(p["number"])
    return sorted(out)

def queued_fix_prs(prs):
    """#3065: PR numbers whose issue has a stored resume step (the runner queued the fix)."""
    out = set()
    for p in prs:
        n = _gap_issue(p)
        if n is not None and (R.RUNS / str(n) / "resume").exists(): out.add(p["number"])
    return out

MERGE_OK_SWEEP_GAP_S = 300      # #2959 (PR #545): the open-PR read of the sweep runs at most this often, not every tick
_sweep_last = [0.0]
def sweep_due(last, now, gap=MERGE_OK_SWEEP_GAP_S):
    """Pure: True when the merge-OK sweep may read the open PRs again."""
    return now - last >= gap

SWEEP_FALLBACK_READS = 3
def merge_ok_sweep_tick():
    """#1769: a Tier R PR whose head moved has no lane hold any more: post its merge-OK card from here (once per head, ensure_item de-dups)."""
    if os.environ.get("OREN_TEST") == "1": return                  # #2157: a test run never makes the real gh read (runner.real_gh_blocked raised RuntimeError: the step crashed every pass)
    if not sweep_due(_sweep_last[0], time.time()): return
    _sweep_last[0] = time.time()
    with pr_list.scanning():
        rc, out = _pl_read("number,title,labels,isDraft,mergeable,headRefOid,body,statusCheckRollup,commits,comments,files,baseRefName")
    if rc: return
    by = {}                                                        # #3632: the issue labels of ALL PRs from ONE issue list (it was one `issue view` per PR: 40 PRs = 40 reads)
    rc2, out2 = _gh_read("issue", "list", "--state", "open", "--limit", "5000", "--json", "number,labels,body")   # #4692: shared REST list; #6529: the body says a task's merge gate
    try: by = {i["number"]: MO.label_names(i) for i in json.loads(out2 or "[]")} if rc2 == 0 else {}
    except (ValueError, KeyError, TypeError, AttributeError): by = {}
    fallback = [0]
    def labels_of(n):
        if n in by: return by[n]
        fallback[0] += 1                                           # an issue not in the open list (closed): a few single reads per pass, then it is read next pass
        return R.ISSUE_LABELS(n) if fallback[0] <= SWEEP_FALLBACK_READS else None
    with R.ghcache.live_prs():
        for n in R.merge_ok_sweep(json.loads(out), issue_labels=labels_of):
            log(f"#1769: merge-OK card asked for PR #{n}")

def merge_ok_open(prs, questions):
    """Pure (#542, 1 Dec): -> {PR numbers} that have an OPEN merge-OK question for exactly their current head (headRefOid).
    Reviewed and tested, only the owner's answer moves it: not 'waiting for review', no #225 nudge (owner-merge label or not)."""
    heads = {p["number"]: p.get("headRefOid") for p in prs}
    out = set()
    for q in questions or []:
        for txt in (q.get("text"), q.get("en")):
            for m in MO.MARK_RE.finditer(txt or ""):
                if heads.get(int(m[1])) == m[2]: out.add(int(m[1]))
    return out

def held_prs(prs, parked, passed):
    """Pure (#1165): -> {PR numbers} held on a gate: the PR or its issue is labelled blocked, and the issue's current run has a review PASS.
    Reviewed and tested, only the owner can move it: not 'waiting for review', no #225 nudge. The dashboard lists it as Blocked."""
    out = set()
    for p in prs:
        n = _gap_issue(p)
        if n is not None and n in passed and (n in parked or NL.held(_labels(p))): out.add(p["number"])
    return out

def blocked_prs(prs, parked):
    """Pure (#5216): -> {PR numbers} whose issue or the PR itself is labelled blocked: it waits for something no review gives, with or without a PASS."""
    return {p["number"] for p in prs if NL.held(_labels(p)) or _gap_issue(p) in parked}

def owner_rejected_prs(prs, nums):
    """#5216: -> {PR numbers} among `nums` whose current head has an approver OWNER-ONLY REJECT: its own, or an older head's with only main merged since (#4962).
    Only the owner can move it: no review does. The comments come from the list snapshot when it holds them all. Any doubt = not held."""
    import approver, severity
    by = {p["number"]: p for p in prs}
    out = set()
    for n in nums:
        p = by.get(n) or {}
        sha, i = p.get("headRefOid") or "", _gap_issue(p) if p else None
        issues = [i] if i is not None else []
        try:
            if not sha: continue
            cs = p.get("comments")
            cs = cs if isinstance(cs, list) and len(cs) < COMMENTS_PAGE else None
            code = R._approver_code(n, sha, issues)
            if not code:
                if R._approver_reject_carried(n, sha, issues, cs=cs): out.add(n)
                continue
            if cs is None: cs = R._pr_comments(n)
            if cs and approver.approval_state(n, sha, cs, code, R._trusted) == "rejected" and severity.owner_card((approver.approver_comment(code, cs, R._trusted) or {}).get("body") or ""):
                out.add(n)
        except Exception as e: log(f"owner reject read of PR #{n}: {e!r}")
    return out

def run_owned(prs, ts, parked=frozenset(), locked=frozenset()):
    """Pure (#471): -> {PR numbers} whose issue has a LIVE run-<n> window that is not parked (issue labelled blocked).
    Such a PR is the runner's (it reviews and merges it): the #225 nudge must not send the orchestrator to it (race #464/#245/#302).
    PR -> issue: branch lane/<n>, or the body says Fixes/Closes/Refs #n (cloud claude/* branches)."""
    import remote
    live = {int(m.group(1)) for t in ts if t.get("state") == "live" for m in [re.match(r"^run-(\d+)$", t.get("name") or "")] if m}
    live |= set(locked)                                  # #765: cloud runs have no run-<n> window: a held issue-<n>.lock is a live run too
    live -= set(parked)
    out = set()
    for p in prs:
        m = re.match(r"^lane/(\d+)$", p.get("headRefName") or "")
        if (m and int(m.group(1)) in live) or any(remote.fixes(p.get("body"), n, R.cur_repo()) for n in live): out.add(p["number"])      # #6801: a bare #n in a game PR is a game number
    return out

def locked_issues():
    """#765: issue numbers whose issue-<n>.lock is held by a live pid (the shared lanes poller holds them for cloud runs)."""
    out = set()
    for f in R.RUNS.glob("issue-*.lock"):
        m = re.match(r"^issue-(\d+)\.lock$", f.name)
        if m and R.FileLock(f"issue-{m.group(1)}").held_by_other(): out.add(int(m.group(1)))
    return out

def review_running(prs, ts):
    """Pure (#4290): -> {PR numbers} whose issue has a LIVE review-<n> window: that review is already running, the orchestrator has nothing to add (no idle nudge)."""
    live = {int(m.group(1)) for t in ts if t.get("state") == "live" for m in [re.match(r"^review-(\d+)$", t.get("name") or "")] if m}
    import remote
    out = set()
    for p in prs:
        n = _gap_issue(p)
        if n is not None and n in live: out.add(p["number"])
        elif any(remote.fixes(p.get("body"), i) for i in live): out.add(p["number"])
    return out

def gate_held(prs, rows):
    """Pure (#3952): -> {PR numbers} whose CURRENT head the merge guard refused for a CLOSED or unreadable owner gate (rows = mergegap's snapshot, no gh call): neither a review nor a merge can move them."""
    heads = {p["number"]: p.get("headRefOid") for p in prs}
    return {r["pr"] for r in rows if str(r.get("reason", "")).startswith("merge refused: ") and heads.get(r.get("pr")) == r.get("sha")
            and (R.GATE_WAIT_RE.search(r["reason"]) or "cannot read the owner gate" in r["reason"])}

def nudge_list(prs, now, tier_r, owned=frozenset(), held=frozenset(), carded=frozenset(), review_running=frozenset()):
    """Pure (#4290): the PRs worth waking the orchestrator for: waiting for a review, minus those only a run, the owner, a card or a running review can move."""
    skip = set(owned) | set(held) | set(carded) | set(review_running)
    return [n for n in waiting_reviews(prs, now, tier_r) if n not in skip]

COMMENTS_PAGE = 100      # `gh pr list` gives at most this many comments of a PR: a list this long may be cut short

def approver_rejected_prs(prs, waiting, reader=None):
    """Pure-ish (#3662): -> {PR numbers} among `waiting` with a review PASS on the CURRENT head AND an approver REJECT for exactly that head.
    They wait for the owner / a rebase (e.g. stacked on another PR), not for a second review. The verdict is read only for such a PR that has an
    approver run of ours for its head (no gh call for the others). `reader(pr, sha, issues) -> 'rejected'|...`; any failure = not rejected (as before)."""
    by = {p["number"]: p for p in prs}
    def _snap_reader(pr, sha, issues):
        """#5068: the PR's comments are already in the list snapshot (reviewed_pass reads the same ones): `_approver_stuck` gets them primed instead of a `gh pr view` per PR.
        A list of COMMENTS_PAGE or more may be cut short: that PR is read live as before."""
        cs = (by.get(pr) or {}).get("comments")
        with MO.pass_reads():
            if isinstance(cs, list) and len(cs) < COMMENTS_PAGE: MO.prime_field(pr, "comments", {"comments": cs})
            return R._approver_stuck(pr, sha, issues)
    reader = reader or _snap_reader
    out = set()
    for n in waiting:
        p = by.get(n) or {}
        sha = p.get("headRefOid") or ""
        if not sha or not reviewed_pass(p): continue
        try:
            i = _gap_issue(p)
            issues = [i] if i is not None else []
            if not R._approver_code(n, sha, issues): continue          # no approver run for this head: nothing to read
            if reader(n, sha, issues) == "rejected": out.add(n)
        except Exception: continue
    return out

ISSUE_LABEL_LIVE_MAX = 5   # #5068: at most this many single `issue view` reads per run for an issue the open list does not hold (closed); the rest is unknown (= waits for the owner) until a later run reads it
ISSUE_LABEL_KEEP_S = 3600  # #5068: a live read is kept this long over the runs, so the next runs reach the issues past the cap (else the same ones stay unknown for ever)
_issue_labels_kept = {}    # issue -> (read at, labels)

def _issue_labels_reader(read_list=None, read_one=None, live_max=ISSUE_LABEL_LIVE_MAX, kept=_issue_labels_kept):
    """#5068: -> labels_of(n) for pass_waits_for_owner: the label names of issue n from ONE open-issue list read (made on the first ask), so the number of gh calls
    does not grow with the PRs (it was one `gh issue view` per issue of every PASSed PR: 68 calls, 107 s, step abandoned). An issue not in that list (closed, or the list
    unreadable) is read live once and kept ISSUE_LABEL_KEEP_S, at most `live_max` new ones per run; further ones answer None = unknown (never 'no labels')."""
    read_list = read_list or open_issue_labels
    read_one = read_one or (lambda n: R.ISSUE_LABELS(n, log))
    box = {}; live = [0]
    def labels_of(n):
        if "m" not in box: box["m"] = read_list()
        if box["m"] is not None and n in box["m"]: return box["m"][n]
        old = kept.get(n)
        if old and 0 <= time.time() - old[0] < ISSUE_LABEL_KEEP_S: return old[1]
        live[0] += 1
        if live[0] > live_max: return None
        got = read_one(n)
        if got is not None: kept[n] = (time.time(), got)      # a failed read is never kept
        return got
    return labels_of

def orch_idle_tick(now=None, ts=None):
    if _bg_alive("waiting_pr_actions"): return
    clock = time.time if now is None else lambda: now
    at = clock()
    rc, out = _pl_read("number,title,labels,isDraft,autoMergeRequest,statusCheckRollup,updatedAt,createdAt,headRefName,headRefOid,body,commits,comments,files")
    if rc: return
    prs = json.loads(out)
    ts = windows() if ts is None else ts
    locked = locked_issues()
    nums = {n for n in map(_gap_issue, prs) if n is not None}
    try: passed = review_passed(nums, ever=True)                       # #1165: auto-resume starts a new run: an earlier PASS still counts
    except Exception: passed = None
    parked = set()
    live_run = any(t.get("state") == "live" and re.match(r"^run-\d+$", t.get("name") or "") for t in ts)
    if locked or live_run or nums:       # #2633: skip the gh call only when nothing needs `parked` (run_owned, held_prs #1165, blocked_prs #5216)
        parked = held_numbers()   # #4692: from the shared list
    owned = run_owned(prs, ts, parked, locked)   # #471: a live run reviews/merges its own PR
    try: held = held_prs(prs, parked, passed)
    except Exception: held = set()
    try:      # #3952: his 'not now', or a closed / unreadable owner gate: not 'waiting for review'
        import stats
        held = held | stats.owner_no_prs(prs, read_state(R.RUNS / "mergegap.json", {})) | gate_held(prs, read_state(R.RUNS / "mergegap_prs.json", {}).get("rows") or [])
    except Exception as e: log(f"nudge owner hold: {e!r}")
    try: carded = merge_ok_open(prs, OQ.open_list())                    # #542: an open merge-OK question = waits for the owner, not for a review
    except Exception: carded = set()
    labels_of = _issue_labels_reader()                                                                                  # #5068: ONE reader for all PRs: the labels come from the one open-issue list, not an `issue view` per PR
    tier_r = {p["number"] for p in prs if reviewed_pass(p) and pass_waits_for_owner(p, labels_of)}   # #1708, #2002
    blocked = blocked_prs(prs, parked)
    reviewing = review_running(prs, ts)
    waiting = nudge_list(prs, at, tier_r, owned, held | blocked, carded, reviewing)   # #4290: a review already running is not nudged
    rej = approver_rejected_prs(prs, waiting)                                              # #3662: PASS + approver REJECT on this head: waits for the owner/rebase, not a review
    waiting = [n for n in waiting if n not in rej]
    qf = queued_fix_prs(prs)
    fixing = [n for n in waiting_fixes(prs, at, qf) if n not in owned | held | blocked | carded | reviewing]
    waiting += [n for n in fixing if n not in waiting]
    owner_no = owner_rejected_prs(prs, [p["number"] for p in prs if not p.get("isDraft")])      # #5216
    waiting = sorted(n for n in waiting if n not in owner_no); fixing = [n for n in fixing if n not in owner_no]
    try: (R.RUNS / "held_prs.json").write_text(json.dumps({"at": time.time(), "prs": {str(n): why for why, ns in (("task blocked", blocked), ("approver: owner only", owner_no)) for n in sorted(ns)}}), encoding="utf-8")
    except OSError: pass
    by_pr = {p["number"]: p for p in prs}
    candidates = {}
    for n in waiting:
        p = by_pr[n]
        phase = "fix" if n in fixing else "merge" if reviewed_pass(p) else "review"
        candidates[str(n)] = [p.get("headRefOid") or "", phase]
    # The guarded commands can take minutes. Keep one batch in flight outside the tick.
    heads = {str(n): p.get("headRefOid") or "" for n, p in by_pr.items()}
    bg_run("waiting_pr_actions", waiting_pr_actions, candidates, heads, at, clock)

def waiting_pr_actions(candidates, heads, at, clock):
    import alarm_do
    old = read_state(NUDGED_HEADS)
    if not isinstance(old, dict): old = {}
    # A running review or fix can take a PR out of the wait list temporarily.
    seen = {n: entry for n, entry in old.items()
            if isinstance(entry, list) and len(entry) == 3 and heads.get(n) == entry[0]}
    wake = {"WAITING-REVIEW": {}, "WAITING-FIX": {}}
    io = alarm_do.Factory()
    for n, key in candidates.items():
        rule = "WAITING-FIX" if key[1] == "fix" else "WAITING-REVIEW"
        entry = seen.get(n)
        if entry and entry[:2] == key:
            deadline = entry[2]
            if isinstance(deadline, (float, int)) and at >= deadline:
                wake[rule][n] = f"PR #{n}: still waiting an hour after the watchdog action"
                deadline = None
        else:
            started = clock()
            line, acted = alarm_do.pr_action(int(n), io)
            log(f"{rule} watchdog action: {line}")
            deadline = None if acted is False else started + PR_ACTION_RECHECK_S   # nothing to start (None) is looked at again too
            if acted is False:
                wake[rule][n] = line
        seen[n] = [*key, deadline]

    for rule, lines in wake.items():
        if lines:
            alarm(rule, "prs-" + "-".join(lines), "WATCHDOG (#225): " + "; ".join(lines.values()))
    if seen != old:
        try: AW.write_text(NUDGED_HEADS, json.dumps(seen))
        except OSError as e: log(f"waiting PR actions: could not save state: {e}")

# ---------- #1093: a green PR gets its review at once; the merge lock is for the merge step only ----------
REVIEW_GAP_MIN = 5
REVIEW_GAP_SEEN = R.RUNS / "review_gap.json"   # {PR number: head sha reviewed}; on disk, so reload_self (module re-run) keeps it

def _gap_issue(p):
    """Issue number of PR p: lane/<n>, else the number its body names with remote.fixes (#792 ref rules); None when neither."""
    import remote
    m = re.match(r"^lane/(\d+)$", p.get("headRefName") or "")
    if m: return int(m.group(1))
    return next((int(n) for n in dict.fromkeys(re.findall(r"#(\d+)", p.get("body") or "")) if remote.fixes(p.get("body"), n, R.cur_repo())), None)

_PASS_VERDICT = re.compile(r"VERDICT:\W{0,4}PASS\b")     # PASS and PASS-NOTES (#4914)

def unreviewed_green(prs, now, owned=frozenset(), minutes=REVIEW_GAP_MIN, logged=None, early=frozenset()):
    """Pure (#1093): open non-draft PRs, all checks green, no auto-merge, no VERDICT comment newer than the head commit, quiet for
    `minutes`+, not owned by a live run -> [(PR number, issue number or None, head sha)].
    #4914: with `logged(pr, head)` a newest PASS / PASS-NOTES verdict counts only when review_log has a row for that exact head (a local sub-agent
    review is not logged, the #2644 rule cannot count it, so the logged cloud review starts); FIX verdicts and an unknown head count as before.
    #6440: a PR number in `early` (express) gets its FIRST review when it opens: no wait for green checks or quiet time, a live run does not stop it (the claim
    stops a second review); a failed check or a draft still does. The merge needs the green checks and the PASS on the same head, as always."""
    out = []
    for p in prs:
        now_ = p["number"] in early and not any("VERDICT:" in (c.get("body") or "") for c in p.get("comments") or []) and not precheck.failed_names(p)
        if p.get("isDraft") or p.get("autoMergeRequest") is not None or _labels(p) & set(OWNER_ONLY) or p["number"] in owned and not now_: continue
        checks = p.get("statusCheckRollup") or []
        if not now_ and (not checks or not merge_rules.rollup_green(checks)): continue
        commits = p.get("commits") or []
        head = (commits[-1].get("committedDate") or "") if commits else ""
        verdicts = [(c.get("createdAt") or "", c.get("body") or "") for c in p.get("comments") or [] if "VERDICT:" in (c.get("body") or "")]
        last = max(verdicts) if verdicts else None
        unlogged = bool(last and logged and p.get("headRefOid") and _PASS_VERDICT.search(last[1]) and not logged(p["number"], p["headRefOid"]))
        if last and last[0] >= head and not unlogged: continue                # reviewed (ISO times compare as text)
        if not now_ and _age_min(p.get("updatedAt") or p.get("createdAt"), now) < minutes: continue
        out.append((p["number"], _gap_issue(p), p.get("headRefOid") or ""))
    return out

def review_gap_tick(now=None, ts=None, launch=None, seen_path=None):
    """#1093: every green PR with no review within REVIEW_GAP_MIN min gets ONE alarm and ONE cloud review per head, taking no lock.
    The review starts with remote.launch (returns at once, window review-<n>; never the 180 s wait of remote.start inside the tick)."""
    import remote
    now = now or time.time()
    launch = launch or remote.launch
    path = seen_path or REVIEW_GAP_SEEN
    try:                                                                      # #4720: FIRST, before the slow whole-PR-list read: settle only the PRs with a pending hand start (one small read each)
        import hand_review
        stamps = {}      # #6591: a new comment or head moves updatedAt: an unchanged pending PR / issue is not read again
        def _stamp(kind, n):
            if kind == "pr" and R.cur_repo() != remote.REPO: return None      # #6801: the shared stamp list is the factory's: a game PR is read each time
            if kind not in stamps: stamps[kind] = open_rows(kind, "number,updatedAt,headRefOid" if kind == "pr" else "number,labels,updatedAt")
            r = stamps[kind].get(n)
            if r is None and stamps[kind]: return "not open"      # #6691: a merged / closed one with a start still pending was read again every pass
            return (r.get("updatedAt"), r.get("headRefOid")) if r and r.get("updatedAt") else None
        def _one(n):
            def read():
                rc, out = R.gh("pr", "view", str(n), "--json", "comments,headRefOid")
                if rc: return None
                d = json.loads(out); return d.get("comments"), d.get("headRefOid")
            return reused(("settle pr", R.cur_repo(), n), _stamp("pr", n), read)[0]
        def _notes(n):
            def read():
                rc, out = R.gh("issue", "view", str(n), "--json", "comments")
                return None if rc else json.loads(out).get("comments")
            return reused(("settle issue", n), _stamp("issue", n), read)[0] or []
        k = hand_review.settle_pending(_one, runs=R.RUNS, issue_read=_notes)
        if k: log(f"#4720 review log: {k} verdict(s) of a cloud review start logged before the PR list read")
    except Exception as e: log(f"#4720 review log settle failed: {e!r}")
    for rp in [remote.REPO] + ([R.repos.GAME] if R.repos.GAME and R.repos.GAME != remote.REPO else []):      # #6801: the game repo's PRs too
        with R.in_repo(rp): _review_gap_repo(rp, now, ts, launch, path)

def _review_gap_repo(rp, now, ts, launch, path):
    """review_gap_tick for the open PRs of repo rp (this thread's PR repo is rp): listed there, started in its checkout. A mark of another repo than the
    factory's is 'repo#number', so one number in two repos never mixes."""
    import remote
    home = rp == remote.REPO
    mark = (lambda pr: str(pr)) if home else (lambda pr: f"{rp}#{pr}")
    if home:
        try:
            with pr_list.scanning():
                rc, out = _pl_read("number,isDraft,labels,autoMergeRequest,statusCheckRollup,updatedAt,createdAt,headRefName,headRefOid,body,comments,commits")
        except RuntimeError as e:
            if os.environ.get("OREN_TEST") == "1" and "#1161" in str(e): return   # #2153: a test run never makes the real gh read (runner.real_gh_blocked raised: the step crashed every pass); a test with a fake gh still runs
            raise
        if rc: return
        prs = json.loads(out)
    else:
        try: prs = _snap_repo(rp)
        except RuntimeError as e:
            if os.environ.get("OREN_TEST") == "1" and "#1161" in str(e): return
            raise
        if prs is None: return
    parked = held_numbers()   # #4692: from the shared list
    owned = run_owned(prs, windows() if ts is None else ts, parked, locked_issues())
    try:                                                                      # #3647: a verdict of a hand / gap / late-lane review start is logged (model + effort of the start), whenever its comment came
        import hand_review
        for p in prs:
            if hand_review.settle(p["number"], p.get("comments") or [], head_now=p.get("headRefOid") or "", runs=R.RUNS): log(f"#3647 review log: PR #{p['number']} verdict of a cloud review start logged")
    except Exception as e: log(f"#3647 review log settle failed: {e!r}")
    seen = read_state(path)
    import review_log
    express = open_numbers_with_label("express") or set()      # #6440: an express PR's first review starts when it opens (once per PR: not in `seen` yet)
    early = {p["number"] for p in prs if mark(p["number"]) not in seen and _gap_issue(p) not in parked and ("express" in _labels(p) or _gap_issue(p) in express)}
    todo = [g for g in unreviewed_green(prs, now, owned, logged=lambda pr, h: review_log.logged(pr, h, R.RUNS), early=early) if seen.get(mark(g[0])) != g[2]]      # #4914: an unlogged PASS is no review
    by_pr = {p["number"]: p for p in prs}
    mine = {}      # review of 5082: the heads THIS pass marked; the save re-reads the file and adds only these, so a clear the stuck ladder made meanwhile (stuck_wire.fix_round) is not undone
    cwd, no_checkout = R.pr_checkout()      # #6801: the checkout of this repo
    name = str if home else (lambda pr: f"{rp.split('/')[-1]}-{pr}")
    for pr, n, sha in todo:
        if no_checkout:      # one line, nothing marked or claimed: asked again when the checkout is there
            alarm("REVIEW-GAP", f"checkout-{rp.split('/')[-1]}", f"WATCHDOG (#6801): no review start for PRs of {rp}: {no_checkout}")
            break
        seen[mark(pr)] = mine[mark(pr)] = sha
        import small_review
        small, source = small_review.prepare(R, n, pr, sha)
        why = small_review.carry(R, pr, sha, source)
        if not why and small.get("scope") != "delta":
            why = R.skip_model_run(pr, sha)
        if why:                                # #4611: only clean merges of main on an Opus-PASSed head (or this head already has its PASS): no cloud review, no alarm
            small_review.log_skip(pr, sha, n, small, why, R.RUNS)
            log(f"#4611 review gap: PR #{pr} head {sha[:7]}: {why}: no review (the PASS carries)")
            continue
        if review_log.pass_on_head(pr, sha, R.RUNS):                          # #3902: this head's latest logged review verdict is a PASS (#3494): no second review
            small_review.log_skip(pr, sha, n, small, "same-head", R.RUNS)
            log(f"#3902 review gap: PR #{pr} head {sha[:7]}: PASS in the review log: no review"); continue
        tk = R.review_start(n, pr, sha, "gap", **small_review.claim_options(small))      # #3494/#5578: one claim per PR and diff, before the start
        if tk[0] == "held":                         # another start's review of this diff runs: asked again next pass (its PASS is then carried to this head)
            seen.pop(mark(pr), None); mine.pop(mark(pr), None)
            log(f"#3494 review gap: PR #{pr} head {sha[:7]}: a review of this diff is already claimed: no second review"); continue
        if tk[0] == "pass":
            small_review.log_skip(pr, sha, n, small, "same-diff", R.RUNS)
            log(f"#5578 review gap: PR #{pr} head {sha[:7]}: PASS for the same diff: no review"); continue
        free = lambda: __import__("review_claim").release(R.RUNS, pr, tk[1], "gap")
        if n:
            plan = {k: v for k, v in R.review_plan(_labels(by_pr.get(pr, {})), "", R.pr_diff(pr)).items() if k in ("model", "effort")}      # #3647: the start passes model + effort (the log row says what ran); #4339: the review effort rule
            plan.update(small)
            try:
                with R.starts.for_pr(pr, rp):                    # #5885: counted on the head of the PR under review
                    s = launch(n, R.remote_review_prompt(n, pr, "", plan), cwd, name=f"review-{n}", model=plan["model"], effort=plan["effort"], take_as=f"review-{n}-pr{pr}")
            except BaseException:
                free(); raise      # #6546: a cancelled start leaves no claim
            if s.get("ok"): R.hand_review_note(pr, sha, n, plan, "gap")
            else: free()      # #3494: nothing started: the claim is free
            res = f"started (window review-{n})" if s.get("ok") else f"cloud start failed: {s.get('error', '?')}"
            if not s.get("ok"): retain_event("review_start_failed", f"review-gap|{pr}|{sha}", {"pr": pr, "head": sha[:7], "reason": "start_failed"})   # #3513
        else:
            free()
            res = "no issue number for the PR"
            retain_event("review_start_failed", f"review-gap|{pr}|{sha}", {"pr": pr, "head": sha[:7], "reason": "no_issue"})   # #3513
        if pr in early:
            if n and not s.get("ok"): seen.pop(mark(pr), None); mine.pop(mark(pr), None)      # a failed early start is tried again
            log(f"#6440 express PR #{pr}: first review with its checks: {res}"); continue
        alarm("REVIEW-GAP", f"pr-{name(pr)}", f"WATCHDOG (#1093): green PR #{pr}{'' if home else ' of ' + rp} had no logged review after {REVIEW_GAP_MIN} min (a PASS not in review_log does not count, #4914); cloud review: {res}")
    open_marks = {mark(p["number"]) for p in prs}
    ours = (lambda k: "#" not in k) if home else (lambda k: k.startswith(rp + "#"))
    seen = {k: v for k, v in {**read_state(path), **mine}.items() if not ours(k) or k in open_marks}      # closed PRs of this repo drop out; the other repo's marks stay
    try: path.parent.mkdir(parents=True, exist_ok=True); path.write_text(json.dumps(seen), encoding="utf-8")
    except OSError: pass

MAIN_ONLY_CARRY_SEEN = R.RUNS / "main_only_carry.json"   # {PR number: head sha tried}

def main_only_carry_tick(seen_path=None):
    """#4633: every open non-draft PR whose head is only clean merges of main on an Opus-PASSed head gets its carry row HERE, with no lane, start or model:
    not filtered by green checks, a parked issue (blocked+manual), a live run or the week brake (a held pick). One try per head (state on disk).
    R.skip_model_run writes the row (review_log.carry); the merge card path reads it."""
    path = seen_path or MAIN_ONLY_CARRY_SEEN
    rc, out = _pl_read("number,isDraft,headRefName,headRefOid,body")
    if rc: return
    def save(seen):
        try: path.parent.mkdir(parents=True, exist_ok=True); path.write_text(json.dumps(seen), encoding="utf-8")
        except OSError: pass
    import review_cut
    review_cut.carry_new_heads(json.loads(out), read_state(path), R.skip_model_run, save, R.step_cancelled, log)

def merge_gap_note(rule, subject, text, *a, **k):
    """#5068 (owner: one alarm for one fault): MERGE-GAP no longer alarms. A green, reviewed, unmerged PR has ONE alarm, the stuck ladder's STUCK-ITEM; this keeps the line in the log and the text of the
    gate that holds the PR (.runs/mergegap_why.json {subject: text}) so that alarm can name it. The merge actions of mergegap and merge_ok stay as they were."""
    log(f"merge gap (log only, #5068) {subject}: " + str(text)[:300])
    try:
        p = R.RUNS / "mergegap_why.json"
        try: d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError): d = {}
        d = d if isinstance(d, dict) else {}; d[str(subject)] = {"text": " ".join(str(text).split())[:300], "at": time.time()}      # review of 5082: with its time, so a later head never shows an older head's gate
        p.write_text(json.dumps(dict(list(d.items())[-100:])), encoding="utf-8")
    except OSError: pass
    return "log"

_mergegap = {"last": 0.0}
def mergegap_tick(now=None):
    """#1472: every 5 min, a PR with review PASS (+ TEST: PASS where needed), green checks and no conflict that waited 30+ min is merged
    (merge.merge_pr: the runner's own guard, nothing loosened; P0 first), or its blocker is named in ONE MERGE-GAP alarm per head.
    #6801: the factory repo's PRs and the game repo's, each with its own state files (one PR number exists in both)."""
    import remote
    now = now or time.time()
    if now - _mergegap["last"] < 300: return
    _mergegap["last"] = now
    import mergegap, merge; importlib.reload(mergegap)
    def live_merge(*a, **k):      # #4422: the step reuses one read per PR (tick memo); the merge itself reads live, then the flag is restored
        prev = getattr(R.ghcache._TICK, "nomemo", False); R.ghcache._TICK.nomemo = True
        try: return merge.merge_pr(*a, **k)
        finally: R.ghcache._TICK.nomemo = prev
    R.ghcache.memo_clear()      # #4422: this run's reads start fresh (no answer from an earlier step's memo)
    for rp in [remote.REPO] + ([R.repos.GAME] if R.repos.GAME and R.repos.GAME != remote.REPO else []):
        with R.in_repo(rp): _mergegap_repo(mergegap, rp, live_merge, now)

def _mergegap_repo(mergegap, rp, live_merge, now):
    """mergegap_tick for the open PRs of repo rp (this thread's PR repo is rp: the guard, the diff, the merge and the card all go there). Another repo
    than the factory's: its own state and snapshot files, its repo named in the gate text, and no number-only 'not now' lookup."""
    import remote
    home = rp == remote.REPO
    name = rp.split("/")[-1]
    def snap():
        if not home:
            try: return _snap_repo(rp)
            except RuntimeError as e:
                if os.environ.get("OREN_TEST") == "1" and "#1161" in str(e): return None      # #2153: a test run never makes the real gh read
                raise
        rc, out = _pl_read(mergegap.FIELDS)      # #3632: the loop's one PR snapshot
        return json.loads(out) if rc == 0 else None
    note = merge_gap_note if home else (lambda rule, subject, text, *a, **k: merge_gap_note(rule, f"{name}-{subject}", f"[{rp}] {text}"))
    rows = mergegap.tick(R.gh, live_merge, note, R.RUNS / ("mergegap.json" if home else f"mergegap-{name}.json"), now=now, read_prs=snap, log=log,   # #862
                         refusal=None if home else (lambda pr: None))
    if rows: log(f"#1472 merge gap{'' if home else ' of ' + rp}: {len(rows)} PR(s) due: " + ", ".join(f"#{r['pr']}{' P0' if r['p0'] else ''}{' held:' + r['held'] if r['held'] else ''}" for r in rows))

def lock_tick(now=None):
    now = now or time.time()
    lk, info, alive = lock_state()
    if not info: _lock["key"] = None; return
    if not alive:
        a = lock_alarm(info, False, now)
        lk.path.unlink(missing_ok=True); log(a[1]); return
    if (now - info[2]) / 60 < LOCK_WARN_MIN: return
    key = (info[0], info[1])
    if _lock["key"] == key and now - _lock["sent"] < LOCK_REPEAT_MIN * 60: return
    a = lock_alarm(info, True, now, green_waiting())
    _lock.update(sent=now, key=key); alarm("LOCK", "merge", a[1])

def pass_lock_decision(info, alive, now, max_min):
    """Pure (#1067): -> 'ok' | 'clear' (holder dead) | 'end' (alive, held more than max_min)."""
    if not info: return "ok"
    if not alive: return "clear"
    return "end" if (now - info[2]) / 60 > max_min else "ok"

def _kill_pid(pid):
    if not __import__("procs").stop(pid, tree=True): raise OSError("the stop was refused or the process is gone")      # #5318

def pass_lock_tick(now=None, kill=None, say=None):
    """#1067: a pass holding pass.lock longer than `pass_lock_max_min` (config, 10; e.g. waiting on a GitHub rate limit, #911) is ended here:
    the process is killed, the lock removed, one log line + one PASS-LOCK alarm. #5527: the same for its housekeeping (house.lock). No Claude session needed.
    -> 'ok' | 'ended' | 'cleared'."""
    got = [_end_hung_pass(name, now or time.time(), kill, say) for name in ("pass", "house")]
    return next((d for d in ("ended", "cleared") if d in got), "ok")

def _end_hung_pass(name, now, kill, say):
    limit = float(R.CFG.get("pass_lock_max_min", 10))
    lk = R.FileLock(name)
    def look(): info = lk.info(); return info, pass_lock_decision(info, bool(info) and R.pid_alive(info[0]), now, limit)
    if look()[1] == "ok": return "ok"
    try:
        with R.FileLock("pass_end", note="pass_lock_tick"):      # #5374: one check ends a pass; a parallel one leaves it alone
            info, d = look()                                     # again: the other check may have just ended it
            if d == "ok": return "ok"
            if d == "end":
                try: (kill or _kill_pid)(info[0])
                except Exception as e: log(f"pass (pid {info[0]}) not killed: {e!r}")
            if lk.info() == info: lk.path.unlink(missing_ok=True)      # not the lock of a new pass that already took over
    except R.Blocked: return "ok"
    if d == "clear": log(f"{name} lock held by a dead process: removed"); return "cleared"
    msg = f"PASS-LOCK: the runner pass (pid {info[0]}) held {name}.lock {int((now - info[2]) / 60)} min (limit {R.CFG.get('pass_lock_max_min', 10)}); the watchdog ended it and removed the lock"
    log(msg); (say or alarm)("PASS-LOCK", "", msg)
    return "ended"

_GH_BUSY = threading.Event()
GH_RETRY_MAX_S = 300     # #3546
GH_SLOW_S = 300          # #3459: a refresh that has run this long (no error, just slow) is cut: a second read starts, so the cache never ages while GitHub answers
_GH_TRY = {"at": 0.0}
_GH_RUN = {"at": 0.0, "gen": 0}      # #3459: when the running refresh started; its generation (a cut thread must not free the newer read's lock)

def _GH_END(gen):
    """#3459: a refresh thread ends: frees the lock only when it is still the current read."""
    if gen == _GH_RUN["gen"]: _GH_BUSY.clear()

def gh_refresh_failed(err, now=None):
    """#3459: a refresh failed. A rate-limit answer backs off as before (2, 4 ... 60 min); anything else (an HTML answer, cut-off JSON, a connection error, a
    locked cache file) is transient: the next try in 30 s, 60 s, then at most every 2 min. ONE failing alert, one recovered (quiet_min), not per try."""
    import ghcache
    text = str(err)
    log(f"gh cache refresh failed: {text}"[:300]); ghcache.note_error(text)
    BO.failed("gh-cache", now, alert=gh_alert, quiet_min=_gh_quiet(), transient=not ghcache.rate_limited(text))      # old cache stays; readers fall back to gh when it is stale

def ghcache_tick(start=None, now=None):
    """#329: refresh .runs/gh_cache.json (one batched GraphQL query) in a thread: a slow or rate-limited GitHub never holds the tick.
    Never two at once (#3459: unless the running one has been silent for GH_SLOW_S: it is cut and its cause logged); skipped when the cache is younger than 50 s."""
    import ghcache
    now = time.time() if now is None else now
    try: ghcache.purge_rate_limited()                                   # #1240: heals sessions that call gh directly
    except Exception as e: log(f"gh cache purge: {e!r}"[:200])
    c = ghcache.view()
    if _GH_BUSY.is_set():
        busy = now - _GH_RUN["at"]
        if busy < GH_SLOW_S: return False
        live = dict(ghcache.LIVE); call = live.get("call") or "no call running"
        cause = f"SLOW cut: refresh busy {busy:.0f}s, in `{call}`" + (f" for {now - live['at']:.0f}s" if live.get("at") else "")
        log(f"gh cache refresh slow, no error: {cause}"[:300]); ghcache.note_refresh(now, "-", int(now - (c or {}).get("ts", now)), cause)
        _GH_RUN["gen"] += 1; _GH_BUSY.clear()
    # #842 backoff; #3546: but never longer than GH_RETRY_MAX_S between tries (the 60 min backoff left the console's data 90 min old)
    if (c and now - c.get("ts", 0) < 50) or not (BO.due("gh-cache", now) or now - _GH_TRY["at"] >= GH_RETRY_MAX_S): return False
    _GH_TRY["at"] = now; _GH_RUN["at"] = now; gen = _GH_RUN["gen"]
    _GH_BUSY.set()
    def work():
        owner = (lambda cmd: R.run(cmd, env={ghauth.OWNER: "1"}, timeout=120)) if ghauth.app_cfg(R.CFG) else None   # #363: owner budget too
        try:
            import ghwebhook
            try: ghwebhook.pull()                                       # #1110: events from our own receiver; never raises
            except Exception as e: log(f"gh webhook pull: {e!r}"[:200])
            cc = ghcache.view()
            if not ghwebhook.should_refresh(time.time() - (cc or {}).get("ts", 0)): BO.ok("gh-cache", alert=gh_alert, quiet_min=_gh_quiet()); return   # live feed, nothing new
            ghcache.refresh(lambda cmd: R.run(cmd, timeout=120), run_owner=owner); ghwebhook.refreshed(); BO.ok("gh-cache", alert=gh_alert, quiet_min=_gh_quiet())
        except Exception as e: gh_refresh_failed(e)
        finally: _GH_END(gen)
    (start or (lambda f: threading.Thread(target=f, daemon=True).start()))(work)
    return True

def garden_tick():
    """#187, once a week: the test gardener (its own process; it opens/updates ONE 'Test trim proposal' issue, never deletes a test)."""
    if R.DRY: return
    sys.path.insert(0, str(HERE.parent))
    import test_garden
    try:
        if test_garden.run_if_due(R.RUNS / "garden.last"): log("test gardener started (weekly, #187)")
    except OSError as e: log(f"test gardener could not start: {e!r} (next try in a week; run python3 tools/test_garden.py by hand)")

def frozen_sample_tick():
    """#1269: while frozen, one usage sample every 10 min (freeze.sample_usage); `freeze_usage_sample = false` in config.toml turns it off."""
    freeze.sample_usage(R.RUNS, time.time(), enabled=bool(R.CFG.get("freeze_usage_sample", True)))

_pace = {"last": 0.0}
def pace_tick():
    """#1337: every minute the daily pace state (.runs/pace.json: behind / ahead / far ahead, the alert clock) from usage.json + usage_hist.jsonl; the runner's
    governor_pass applies it. Owner push when the week is on course to pass its limit. Never freezes anything. Off: usage_pace_daily = 0."""
    if time.time() - _pace["last"] < 60: return
    _pace["last"] = time.time()
    import pace, usage_monitor, owner_push; importlib.reload(pace)
    try: usage = json.loads((R.RUNS / "usage.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): usage = None
    wk, reset = pace.week_of(usage)
    now = time.time()
    import usage_split
    pace.tick(now, wk, reset, usage_monitor.jsonl("usage_hist.jsonl", now - 7 * 86400), R.CFG, owner_push.send, runs=R.RUNS, log=log,      # #6455: samples back to the week's last drop
              split=usage_split.sentence(usage_split.load(R.RUNS)))      # #1306

def orphan_alarm(ws, terms, runs, alarm_fn):
    """#4031: alarm each finished owner-task tab outside the registry ONCE (owner_task.orphan_tabs); the names already said live in runs/owner_task_orphans.json.
    Test: test_4870_round3_watch.py (#4870)."""
    import owner_task as OT
    of = Path(runs) / "owner_task_orphans.json"
    try: seen = json.loads(of.read_text(encoding="utf-8"))
    except (OSError, ValueError): seen = []
    texts, seen2 = OT.orphan_tabs(ws, terms, seen if isinstance(seen, list) else [])
    for t in texts: alarm_fn("OWNER-WORKER-ORPHAN", "#" + t.split("#", 1)[1].split(" ", 1)[0], t)
    if seen2 != seen: of.write_text(json.dumps(seen2), encoding="utf-8")

_otask = {"last": 0.0}
def owner_task_tick():
    """#2654 every minute: owner workers (#2649): state line / panel rows / alarms (parked, stale, idle) into .runs/owner_task.json, the tracker's real tokens + week % into
    .runs/owner_task.log, the governor warning (once per crossing, alarm OWNER-WORKER-BURN). Only warns; no lane is changed."""
    now = time.time()
    if now - _otask["last"] < 60: return
    _otask["last"] = now
    import owner_task as OT, usage_monitor, usage_entities; importlib.reload(OT)
    ts = windows()
    live = {t["name"]: t for t in ts if t.get("state") == "live" and t.get("name")}
    held = _here("owner_tasks")
    terms = OT.idle_terms(live, R.RUNS, now) if ts else None      # herdr unreadable: the idle clocks stay
    if not held: terms = None      # #5323: held by another machine: their tabs are not here, so nothing is said about them
    import worker_place as WP; looks = WP.looks(R.RUNS, now) if held else {}      # #5325: what the other machines said about our workers there
    import startup; gh = startup._cache()      # the shared fresh gh cache (None when stale: the last known workers stay)
    before = OT._load(R.RUNS).get("workers") or []
    ws = OT.mark_resumed(OT.workers_of(gh, R.RUNS)) if gh else before
    try: OT.fill_usage(usage_entities.load())
    except Exception as e: log(f"owner_task usage: {e!r}")
    try: usage = json.loads((R.RUNS / "usage.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): usage = None
    try: ws = OT.mark_waiting(ws, asked_issues(OQ.open_list()))      # #3022: an open owner question = waiting for the owner, no idle alarm
    except Exception as e: log(f"owner_task asked: {e!r}")
    ws = OT.mark_away(ws, looks, now)
    al = OT.reconcile(ws, terms, now, looks=looks) if gh else []
    ws = OT.mark_gone(ws, terms, before, looks)      # #5068: after reconcile (its stale alarm stays): no screen shows a worker without a tab as running
    if gh and (terms or looks):      # #2887: finished workers close their own tab (no PR, or `manual`: the runner never ends them)
        try: OT.close_finished(ws, terms, _seam_run(30), term_adapter.CMD, time.strftime("%Y-%m-%d %H:%M"), window=lambda n: OT.window(n, now), looks=looks, close_away=lambda name, n: WP.close(name, n, R.RUNS))
        except Exception as e: log(f"owner_task close: {e!r}")
        try: orphan_alarm(ws, terms, R.RUNS, alarm)      # #4031: a finished owner-task tab outside the registry: close_finished never sees it (PC load); named ONCE
        except Exception as e: log(f"owner_task orphans: {e!r}")
    # #5068 f: an idle worker with open items is told to go on, then restarted from its progress file, then ONE alarm: stuck_ladder_tick owns it (one actor)
    # alarm() dedupes by rule+subject (alerts.py), so raising parked/stale/idle every minute is one alarm per repeat window
    OT.governor_tick(now, usage, usage_monitor.jsonl("usage_hist.jsonl", now - 86400), R.RUNS, alarm, workers=ws, alarms=al)
    for a in al: alarm("OWNER-WORKER-" + a["kind"].upper(), f"#{a['issue']}", a["text"])

_gova = {"last": 0.0}
def gov_agent_tick():
    """#2875: every 5 min: a governor-agent hook fired (gov_agent.HOOKS) -> start its short run in its own process; ONE alarm when it stays silent."""
    if time.time() - _gova["last"] < 300: return
    _gova["last"] = time.time()
    import gov_agent; importlib.reload(gov_agent)
    gov_agent.tick(time.time(), cfg=R.CFG, alarm=alarm, log=log)

_usage = {"last": 0.0}
def usage_tick():
    """#708: every 30 min the per-entity usage table (.runs/usage_by_entity.json) + ENTITY alarms (watchdog tell + owner push, once per entity per 3 h)."""
    if time.time() - _usage["last"] < 1800: return
    _usage["last"] = time.time()
    import usage_entities; importlib.reload(usage_entities); usage_entities.tick(tell, log, alarm=alarm, terminals=windows())
    import usage_monitor; importlib.reload(usage_monitor); usage_monitor.tick(tell, log, alarm=alarm)      # #1227: hook records, daily page, red alarm
    import skill_usage; importlib.reload(skill_usage); skill_usage.tick(alarm=alarm, log=log)      # #1597: a worker/reviewer ended without a required skill
    import startup; importlib.reload(startup); startup.tick(alarm, log)      # #1322: start-up file over its cap = alarm; closed-issue notes -> archive
    import usage_report; importlib.reload(usage_report); usage_report.tick(tell, enabled=bool(R.CFG.get("usage_report", True)))   # #1333: one daily line, report only (also while frozen)

def _open_issues():
    """#3273: open issues (label names) from a fresh gh cache, None when unreadable: the in-progress fallback of the lane count."""
    try:
        import ghcache; c = ghcache.view()
        if not c or ghcache.freshness(max_age=600)[0] != "ok": return None
        return [{**i, "labels": [l["name"] for l in i.get("labels", [])]} for i in c.get("open") or []]
    except Exception: return None

def live_idle_data():
    """#1067: (ready issues, busy lanes now, lanes) from the gh cache and the lane config; None when GitHub cannot be read. Never a pass output line.
    Always the 3-tuple: idle_tick, ramp_check, use_it and findwork unpack exactly 3 (#2724 round 2)."""
    d = live_idle_full()
    return d[:3] if d else None

def live_idle_full():
    """#2724: live_idle_data + a 4th value {owner, core}: ready issues that cannot start, by holder (usage_alarms, findwork_tick read it); #5263: + a 5th, the startable numbers (idle_tick names them)."""
    try:
        import ghcache
        c = ghcache.view()
        if not c or ghcache.freshness(max_age=600)[0] != "ok": return None      # #3273: a stale cache (same 600 s limit as lane_count_tick) is no reading: stay quiet
        issues, _ = R.gate([{**i, "labels": [l["name"] for l in i.get("labels", [])]} for i in c.get("open") or []])
        import lane_count; busy = len(lane_count.counted(issues, R.RUNS, time.time(), c.get("prs")))      # #3422: the one count (same as the lane line, startup state and the start gate)
        import ready_hold      # #2724: ready issues held by the owner's merge-OK or the core limit are not work ready (the alarm must not blame the governor for them)
        sp = ready_hold.split(issues, c.get("prs"), R.core_limit_now(), R.core_held(), runner=R, game_prs=ready_hold.game_prs(c))      # the live core limit (#903), not the slot ceiling MAX_CORE
        return len(sp["startable"]), busy, R.total_lanes(), {"owner": len(sp["owner"]), "core": len(sp["core"]), "factory": len(sp.get("factory", []))}, list(sp["startable"])      # #6839: issue counts only, never PR counts (usage_alarms sums them)
    except Exception as e:
        log(f"live idle data unreadable: {e!r}"); return None

_hs = globals().get("_hs") or {"at": 0.0}
def _hand_sweep(lane_count, now=None, comments_of=None):
    """#4124: a cloud session that got a message by hand counts as working until its RESULT; every 5 min (and only while such a mark exists) read the marked issues' comments
    (REST, one read each) and drop the mark whose RESULT line is out. Never raises (unreadable = keeps counting until HAND_SEND_S)."""
    now = now or time.time()
    try:
        if now - _hs["at"] < 300 or not lane_count.hand_sends(R.RUNS, now): return []
        _hs["at"] = now
        import remote
        def cm(n):
            rc, out = remote.rest1(remote.sh, "issue", "view", n, "--repo", remote.REPO, "--json", "comments")
            return json.loads(out).get("comments", []) if rc == 0 else None
        gone = lane_count.sweep_hand_sends(R.RUNS, now, _kept_notes(comments_of or cm))
        if gone: log("#4124 hand-sent cloud sessions ended (RESULT out): " + ", ".join(f"#{n}" for n in gone))
        return gone
    except Exception as e: log(f"#4124 hand-send sweep failed: {e!r}"); return []

def _kept_notes(read):
    """#6691: the comments reader of the two sweeps: a task whose updatedAt did not move is not read again (a new RESULT comment moves it)."""
    box = {}
    def f(n):
        if not box:
            try: box["rows"] = open_rows("issue", "number,labels,updatedAt")
            except RuntimeError: box["rows"] = {}      # a test with no fake gh: read
        return reused(("notes", n), box["rows"].get(n, {}).get("updatedAt"), lambda: read(n))[0]
    return f

_fs = globals().get("_fs") or {"at": 0.0}
def _fix_lock_sweep(lane_count, now=None, comments_of=None):
    """#4704: a started fix lock whose session posted RESULT after the lock time holds no lane (head unmoved too); every tick while a lock file exists. Never raises."""
    now = now or time.time()
    try:
        if now - _fs["at"] < 60 or not list((Path(R.RUNS) / "fixlock").glob("*.json")): return []
        _fs["at"] = now
        import remote
        def cm(n):
            rc, out = remote.rest1(remote.sh, "issue", "view", n, "--repo", remote.REPO, "--json", "comments")
            return json.loads(out).get("comments", []) if rc == 0 else None
        gone = lane_count.sweep_fix_locks(R.RUNS, now, _kept_notes(comments_of or cm))
        if gone: log("#4704 fix rounds ended (RESULT out): " + ", ".join(f"#{n}" for n in gone))
        return gone
    except Exception as e: log(f"#4704 fix-lock sweep failed: {e!r}"); return []

def lane_count_tick():
    """#2597: every minute: ONE log line (working N, allowed M, limiting factor, ready) and the under-use / over-cap warning + clear (lane_count.py). Own step (#445)."""
    import lane_count; importlib.reload(lane_count)
    try:
        import ghcache; c = ghcache.view() if ghcache.freshness(max_age=600)[0] == "ok" else None
        issues = [{**i, "labels": [l["name"] for l in i.get("labels", [])]} for i in c.get("open") or []] if c else None
    except Exception: issues = None
    _hand_sweep(lane_count); _fix_lock_sweep(lane_count)
    def ready_split(iss):      # #6691: the split asks GitHub per ready task: computed again when a task, a PR or a core slot changes, at latest after 5 min
        cache = {'open': iss, 'prs': (c or {}).get('prs'), 'game': (c or {}).get('game')}
        prs = (cache['prs'] or []) + ((cache['game'] or {}).get('prs') or [])
        stamp = None if any(not i.get("updatedAt") for i in iss) else (
            tuple((i["number"], i["updatedAt"], tuple(i["labels"])) for i in iss),
            tuple((p.get("number"), p.get("headRefOid"), p.get("updatedAt"), p.get("isDraft"), p.get("state")) for p in prs), R.core_held())
        return reused(("ready split",), stamp, lambda: __import__('health').ready_split(cache, R), PR_WAIT_REUSE_S)[0]
    heads =lane_count.pr_heads((c or {}).get("prs")) if issues is not None else None      # #2977: None = the PR list is unknown (the lock age decides). #2711: a fix lock for an older PR head is a finished round
    lane_count.tick(time.time(), issues, R.RUNS, log, lambda rule, subject, text: alarm(rule, subject, "ALARM (lanes): " + text, every=0),
                    off_lane=R.off_lane, canary_slot=R.CANARY_SLOT > 0, express_limit=int(R.CFG.get("express_lanes", 0)), fast_limit=int(R.FAST_LANES), heads=heads, ready_split=ready_split,
                    paused=lambda: R.pause_why(R.refusal_state(), time.time()),
                    open_prs=None if not c else len([p for p in c.get("prs") or [] if p.get("state", "OPEN") == "OPEN"]))      # #3402: the sample's PR count; #3334: a cloud refusal pause is its own limiting factor; the runner's own lane rule (#910, #1219, #2461)

_bchk = globals().get("_bchk") or {}      # survives reload_self
def board_check_tick():
    """#5068: every 10 min every number and row of the board against its source (board_check.py, local files only); ONE alarm to the inspector while a mismatch lasts."""
    import board_check as BC; importlib.reload(BC)
    BC.tick(R.RUNS, _bchk, alarm)

_ta = globals().get("_ta") or {"keys": ""}   # survives reload_self (a reload must not tell the same stale tiles again)
def tile_age_tick():
    """#3602: a panel tile whose source is older than its limit raises ONE alarm per change of the stale set (the tile itself keeps the last value and says its age)."""
    sys.path.insert(0, str(R.ROOT / "tools" / "herdr" / "factory-board")) if str(R.ROOT / "tools" / "herdr" / "factory-board") not in sys.path else None
    import board; importlib.reload(board)
    try: b = json.loads((R.RUNS / "board.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return
    stale = board.stale_tiles(b, time.time()); keys = ",".join(k for k, _ in stale)
    if keys == _ta["keys"]: return
    _ta["keys"] = keys
    if stale: alarm("TILE-STALE", "tiles", "WATCHDOG (#3602): panel tiles with a source older than its limit: " + ", ".join(f"{k} ({int(a / 60)} min)" for k, a in stale) + ". The tiles show the last value with its age.", info=True, every=60)

_ualarm = {"last": 0.0}
def usage_alarm_tick():
    """#710: every 5 min the usage alarms (UNDERUSE, IDLE, BEHIND, OVERUSE, STALE, PLAN CHANGED): watchdog tell + owner push, once per rule per 3 h."""
    if time.time() - _ualarm["last"] < 300: return
    _ualarm["last"] = time.time()
    import usage_alarms; importlib.reload(usage_alarms); usage_alarms.tick(tell, log, alarm=alarm, live=with_hand(live_idle_full()))

_orun = {"last": 0.0}
def owner_run_tick():
    """#2547: every 10 min: an owner script pending over 2 h in tools/owner_scripts/registry/ -> ONE alarm (alerts.py: orchestrator live, else the inspector)."""
    if time.time() - _orun["last"] < 600: return
    _orun["last"] = time.time()
    # #3259: tools/ is only ever ADDED to sys.path, never taken away: the tail steps run in 4 threads and Python walks the live list while
    # importing, so a removal here made another thread's first `import shlex` skip the stdlib entries ("No module named 'shlex'")
    if str(HERE.parent) not in sys.path: sys.path.insert(0, str(HERE.parent))
    import owner_run; importlib.reload(owner_run); owner_run.alarm_tick(alarm)

_ramp = {"last": 0.0}
def ramp_check_tick():
    """#2250: every minute: 10-30 min after the usage week reset, ready issues >= 5 and fewer than half the lanes busy -> ONE alarm (orchestrator + inspector, never the owner) naming the cause."""
    if time.time() - _ramp["last"] < 60: return
    _ramp["last"] = time.time()
    import ramp_check; importlib.reload(ramp_check)
    gv = json.loads((R.RUNS / "governor.json").read_text(encoding="utf-8")) if (R.RUNS / "governor.json").exists() else {}
    def say(cause, text):
        for who in ("orchestrator", "inspector"):
            try: R.hc("send", who, "ALARM (ramp): " + text, timeout=30)
            except Exception as e: log(f"ramp alarm to {who} failed: {e!r}")
        log("alarm ramp: " + text[:160])
    ramp_check.run(time.time(), gv, live_idle_data(), say)

_etrial = {"last": 0.0}
def effort_trial_tick():
    """#4788: every 10 min: the effort-medium trial of the orchestrator and inbox; 48 h after its start ONE line (KEEP / REVERT) to the orchestrator and the inspector (effort_trial.py)."""
    if time.time() - _etrial["last"] < 600: return
    _etrial["last"] = time.time()
    import effort_trial as ET, eta, alerts, stats, recover; importlib.reload(ET)
    st, msg = ET.step(time.time(), ET.load(), ET.medium_now(recover.control_models(R)), list(eta.merged_events(stats.read_events(R.RUNS / "stats.jsonl")).values()),
                      alerts.load().get("counts") or {}, alerts.load().get("acted") or {})
    ET.save(st)
    for who in (("orchestrator", "inspector") if msg else ()):
        try: R.hc("send", who, "ALARM (effort-trial): " + msg, timeout=30)
        except Exception as e: log(f"effort trial line to {who} failed: {e!r}")
    if msg: log("effort trial: " + msg[:200])

_ruletrial = {"last": 0.0}
def rule_trial_tick():
    """#5907: every 10 min: the monthly trial "is this rule still needed" (rule_trial.py): one low-risk rule off for 7 days, then back on or a task to delete it."""
    if R.DRY or time.time() - _ruletrial["last"] < 600: return
    _ruletrial["last"] = time.time()
    import rule_trial as RT; importlib.reload(RT)
    def file_task(title, body):
        rc, out = R.run([sys.executable, str(Path(R.__file__).resolve().parents[1] / "file.py"), "issue", "--wait", "--project", "infra", "--title", title, "--body", body,
                         "--label", "P2", "--label", "ready-for-agent", "--label", "area:factory", "--creator", "health"], timeout=120)
        if rc and "duplicate of" not in (out or ""): log(f"rule trial: task not filed: {(out or '')[-200:]}"); return False
        return True
    def say(line):
        try: R.hc("send", "orchestrator", line, timeout=30)
        except Exception as e: log(f"rule trial line to orchestrator failed: {e!r}")
        log(line[:200])
    RT.tick(time.time(), R.RUNS, file_task, say)

_rtrial = {"last": 0.0}
def review_trial_tick():
    """#5615: every 10 min: the one-context review trial: 48 h after its start the odd / even comparison on #5615 (review_trial.py). A worse odd half switched the trial off: an alarm; anything else is a note."""
    if time.time() - _rtrial["last"] < 600: return
    _rtrial["last"] = time.time()
    import review_trial as RT; importlib.reload(RT)
    if res := RT.tick(time.time(), R.RUNS, R.CFG, lambda n, text: R.gh("issue", "comment", str(n), "--body", text)[0] == 0):
        if res.off: alarm("REVIEW-TRIAL", "review_one_context", res.text)
        else: tell(res.text)

_move = {"last": 0.0}
def move_check_tick():
    """#5111: every 10 min: 48 h after the model aliases moved to 5.6, ONE message (KEEP / PIN BACK) to the orchestrator and the inspector (move_check.py). Changes no model."""
    if time.time() - _move["last"] < 600: return
    _move["last"] = time.time()
    import move_check as MC, stats, usage_monitor; importlib.reload(MC)
    def send(who, msg):
        rc, out = R.hc("send", who, "ALARM (model-move): " + msg, timeout=30)
        if rc: raise RuntimeError(f"model move check: send to {who} failed: {out[:100]}")
        log(f"model move check sent to {who}: {msg[:200]}")
    now = time.time()
    MC.run(now, stats.read_events(R.RUNS / "stats.jsonl"), usage_monitor.jsonl("usage_hist.jsonl", runs=R.RUNS), R.RUNS, send)

_useit = {"last": 0.0, "st": {}}
_urep = {"st": {}}
def usage_repair_tick(usage, now):
    """#3749: the usage read repairs itself. Judged by checked_at (usage_repair.read_at_of), never read_at: stale over 30 min -> write .runs/usage_reread.request
    (the panel reader honours it), at most 3 asks 5 min apart, then ONE alarm USAGE-READ-STUCK; a fresh read clears it. Called by use_it_tick (own step, #445)."""
    import usage_repair as UR; importlib.reload(UR)
    action, st = UR.step(usage if usage else None, now, _urep["st"])
    _urep["st"] = st
    if action == "retry": UR.ask(R.RUNS, now, st); log(f"usage read stale: re-read asked ({st.get('asks')}/{UR.ASKS})")
    elif action == "alarm": alarm("USAGE-READ-STUCK", "usage", "ALARM: " + UR.why(st) + "; asked the reader 3 times, still no new read")
    return action
_cig = {"last": 0.0, "hour": 0, "idle": None}
CI_GATE_GET_S = 20
_ah_told = set()                                                   # #4232: (PR, head sha) already alarmed for "no suite while others run"

_ci_commit_dates = {}  # immutable committer timestamps, keyed by head SHA


def ci_gate_tick():
    """#2358: every 5 min the CI/merge-backlog signals (.runs/ci_signals.json; the runner's governor reads them), the alarms (cap older than 6 h, lanes far
    below allowed with ready work) and, hourly, one line: lanes running, allowed, reason. Own step (#445)."""
    if time.time() - _cig["last"] < 300: return
    _cig["last"] = now = time.time()
    import ci_gate, stats; importlib.reload(ci_gate)
    def rj(n):
        try: return json.loads((R.RUNS / n).read_text(encoding="utf-8"))
        except (OSError, ValueError): return {}
    ov, gv = rj("override.json"), rj("governor.json")
    def get(path):
        rc, out = R.run(["gh", "api", f"repos/{R.REPO}/{path}"], timeout=CI_GATE_GET_S)       # #3632: 4 reads in a row; at 60 s each a slow GitHub took the whole 240 s
        try: return json.loads(out) if rc == 0 else None
        except ValueError: return None
    try:                                                           # #2856: no Actions check suite / startup_failure -> one alarm, state for the runner's CI wait
        import actions_health as AH
        def open_prs():
            with R.ghcache.live_prs():
                return pr_list.read(lambda *args: R.gh(*args, timeout=CI_GATE_GET_S),
                                    "number,headRefOid,mergeable,updatedAt", limit=30)
        r = AH.read_full(now, get, open_prs=open_prs, commit_dates=_ci_commit_dates)
        ns, sf, ok, st, hd = r["no_suite"], r["startup"], r["others_ok"], r["started"], r["heads"]
        AH.write_state(ns, sf, now, R.RUNS, ok, st, hd)
        txt = AH.alarm_text(ns, sf, ok, st, hd)
        if txt and ns and not sf and st:                           # #4232: one head with no suite while other runs start: its own line, once per head
            if not _ah_told: _ah_told.update(AH.load_told(R.RUNS))     # #4349: after a restart the told heads come back from the file
            new = AH.new_heads(ns, hd, _ah_told); AH.save_told(_ah_told, R.RUNS)
            if new: alarm("ACTIONS-DOWN", "github", "ALARM (CI): " + AH.alarm_text(new, sf, ok, st, hd))
        elif txt: alarm("ACTIONS-DOWN", "github", "ALARM (CI): " + txt)
    except Exception as e: log(f"actions health check failed: {e!r}")
    sig = ci_gate.read(now, get, stats.read_events(R.RUNS / "stats.jsonl")[-3000:], ov.get("until_merged") or [])
    if sig.get("ok"): (R.RUNS / "ci_signals.json").write_text(json.dumps(sig), encoding="utf-8")
    live = live_idle_data()
    import governor as GL
    try: GL.tick(now, R.RUNS, {**__import__("lane_count").running_for_governor(R.RUNS, now, live[1] if live else 0, _open_issues()), "working": (__import__("lane_count").read_working(R.RUNS, now) or {}).get("n")})      # #2414: at least one governor.log line every 5 min
    except Exception as e: log(f"governor log tick failed: {e!r}")
    try: __import__("state_packet").write(__import__("state_packet").collect(R.RUNS))      # #4357: ONE stamped state packet for the control roles
    except Exception as e: log(f"state packet failed: {e!r}")
    try:                                                           # #2461: running above allowed (+ extra express lanes in use) for 15 min -> one alarm with the list
        last = [x for x in GL.read(R.RUNS) if x.get("kind") == "tick"][-1]
        labels = last.get("running_labels") or []
        extra = GL.extra_in_use(last.get("types"), int(R.CFG.get("express_lanes", 0))) + R.budget_zero.extra_running(last["running"], R.budget_zero.held(gv, now))      # #3501: runs already going finish during a budget 0
        extra = max(extra, __import__("lane_count").stale_extra(R.RUNS, labels, gv, extra))      # #5590: and during a stale usage reading
        txt, _cig["over"] = GL.over_alarm(last["allowed"], last["running"], labels, extra, _cig.get("over"), now)
        if txt: alarm("GOVERNOR-OVER-ALLOWED", "governor", "ALARM (governor): " + txt)
    except IndexError: pass
    except Exception as e: log(f"over-allowed check failed: {e!r}")
    running, allowed = __import__("lane_count").running_for_governor(R.RUNS, now, live[1] if live else 0, _open_issues())["n"], int(gv.get("lanes") or 0)   # #2614
    far = bool(live) and live[0] and allowed - running >= ci_gate.FAR_BELOW
    _cig["idle"] = max(_cig["idle"] or now, woke_at()) if far else None      # #5548
    for rule, text in ci_gate.alarms(ov, running, allowed, live[0] if live else 0, _cig["idle"], now, GL.obeyed(ov, gv=gv)):
        alarm(rule, "governor", "ALARM (governor): " + text)
    if now // 3600 != _cig["hour"]:
        _cig["hour"] = now // 3600
        log("governor hourly: " + (GL.hourly(now, R.RUNS) or ci_gate.hourly_line(running, allowed, str(gv.get("why", ""))[:200])))     # #2414: from the governor log

def use_it_tick():
    """#2282: every minute: while 'use it or lose it' holds (use_it.py) a skipped pass is retried within 60 s (owner login for its GitHub reads), and ONE alarm when
    lanes > 3, ready > 5 and busy = 0 for over 10 min (names the usage read age). Reads .runs/governor.json + usage.json; own step (#445)."""
    if time.time() - _useit["last"] < 60: return
    _useit["last"] = now = time.time()
    import use_it; importlib.reload(use_it)
    def rj(n):
        try: return json.loads((R.RUNS / n).read_text(encoding="utf-8"))
        except (OSError, ValueError): return {}
    gv, usage, live = rj("governor.json"), rj("usage.json"), live_idle_data()
    import usage_repair as UR
    read_at = UR.read_at_of(usage)     # #3749: checked_at (the reader's last good read), an older file: its write time; never read_at
    usage_repair_tick(usage, now)
    st = _useit["st"]
    if live and use_it.window(gv, now, live[0], R.CFG):
        try: (R.RUNS / "use_it_owner.json").write_text(json.dumps({"until": now + 120}), encoding="utf-8")
        except OSError: pass
    def retry():
        if R.FileLock("pass").held_by_other(): return    # BLUE (#2282): a pass is alive, do not start a second one
        log("use it or lose it: retrying the pass")
        R.spawn_out([])
    is_new, st = use_it.new_read(read_at, st, now)       # a new usage read: act at once (the tick runs every 60 s, so within 2 min)
    _useit["st"] = use_it.retry_tick(now, gv, live, st, retry, R.CFG, new_read=is_new)
    if _useit["st"].get("idle0_since"): _useit["st"]["idle0_since"] = max(_useit["st"]["idle0_since"], woke_at())      # #5548
    _useit["st"] = use_it.idle_tick(now, gv, with_hand(live, now), read_at, _useit["st"], lambda rule, text: alarm(rule, "idle", "ALARM (use it or lose it): " + text))

_tgwatch = {"last": 0.0}
def ticket_groom_tick():
    """#2783: once a day at ticket_groom_hour (config, 5; 0 = off) check every open ticket and fix the reversible gaps (ticket_groom.py, no model). The report line goes to the
    orchestrator; if the day's run did not happen by hour + 2 the run is forced once, then the alarm GROOM-FAILED (groom_health.py, #5068 b) fires. Own step (#445)."""
    if time.time() - _tgwatch["last"] < 120: return
    _tgwatch["last"] = time.time()
    import ticket_groom as TGR; importlib.reload(TGR)
    hour = int(R.CFG.get("ticket_groom_hour", TGR.HOUR))
    def file_issue(title, body):
        return R.run([sys.executable, str(Path(R.__file__).resolve().parents[1] / "file.py"), "issue", "--wait", "--project", "infra", "--title", title, "--body", body,
                      "--label", "P2", "--label", "needs-triage", "--creator", "groom"], timeout=120)
    TGR.tick(time.time(), R.RUNS, R.gh, file_issue, tell, hour=hour, log=log)
    import groom_health as GH      # #5068 (b): failed (state error) or missed (hour + 2) -> ONE forced re-run, then ONE alarm GROOM-FAILED to the inspector (it replaces TICKET-GROOM-MISSED)
    def rerun(name): TGR.tick(time.time(), R.RUNS, R.gh, file_issue, tell, hour=hour, log=log, force=True); return GH.ticket_state(time.time(), TGR._load(R.RUNS), hour)
    GH.step(time.time(), ["ticket_groom"], lambda n: GH.ticket_state(time.time(), TGR._load(R.RUNS), hour), rerun, lambda n, t: alarm("GROOM-FAILED", n, t), R.RUNS, log, how="forced run, no model")

def _guard_changed_at():
    """#6593: the time of the newest change of the command guard on main (sync_tick keeps the main checkout on main); 0 = not known."""
    rc, out = R.run(["git", "-C", str(R.MAIN_CHECKOUT), "log", "-1", "--format=%ct", "--", ".claude/hooks/guard.py"], timeout=30)
    return int(out.strip()) if rc == 0 and out.strip().isdigit() else 0

def _wait_check_start(numbers):
    """#6593: the second check is a model call, so it runs beside the tick (groom.wait_check reads which tasks are overdue)."""
    log(f"inbox waits: no decision in 24 h for {' '.join(f'#{n}' for n in numbers)}: the second check starts")
    subprocess.Popen([R.pythonw(), str(R.HERE / "groom.py"), "waits"], cwd=str(R.MAIN_CHECKOUT), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, close_fds=True, creationflags=R.no_window())

def _wait_live(n):
    """#6798: the live labels of a task and whether lane/<n> has a non-draft open PR (either code repo), for groom.inbox_waits. None = a read failed."""
    try:
        rc, out = R.gh("issue", "view", str(n), "--json", "labels")
        if rc: return None
        labels = {x["name"] for x in json.loads(out)["labels"]}
        open_pr = False
        for repo in filter(None, dict.fromkeys((R.REPO, R.repos.GAME))):
            rc, out = R.gh("api", f"repos/{repo}/pulls?head={repo.split('/')[0]}:lane/{n}&state=open")
            if rc: return None
            open_pr = open_pr or any(not p.get("draft") for p in json.loads(out))
    except (ValueError, KeyError, TypeError):
        return None
    return {"labels": labels, "open_pr": open_pr}

def blockers_tick():
    """Remove closed blockers using the shared cache and live checks before edits."""
    import blocker_hygiene as BH, startup, stuck_wire, tempfile; importlib.reload(BH)
    c = startup._cache(); full = bool(c and c.get("open_complete"))
    if R.DRY: return
    path = R.RUNS / "working.json"
    try:
        stat = path.stat()
        stamp = stat.st_ino, stat.st_mtime_ns, stat.st_size
    except OSError:
        stamp = None
    w, _ = reused(("blockers working", path), stamp, lambda: read_state(path) or None)
    stamps = {i["number"]: i.get("updatedAt") for i in (c or {}).get("open") or []}      # not in the open list = no stamp = read live
    kept, lived = set(), set()      # #6591: kept = answered from an earlier pass: no edit is made from those; lived = read live in this pass
    def changed(n): _reuse.pop(("blockers", n), None)      # written in this pass: the next read is live
    def read(n):
        def live():
            rc, out = R.gh("issue", "view", str(n), "--json", "state,body,labels,title,comments,author,updatedAt")
            try: return json.loads(out) if rc == 0 else None
            except ValueError: return None
        value, old = reused(("blockers", n), stamps.get(n), live)
        if not old: lived.add(n); kept.discard(n)
        elif n not in lived: kept.add(n)
        return value
    def stale(n):      # an edit is wanted: drop the kept read, the next pass reads live and edits
        if n not in kept: return False
        changed(n)
        return True
    def write(n, body):
        if stale(n): return False
        changed(n)
        with tempfile.TemporaryDirectory(prefix="blockers-") as d:      # #5068: the folder goes with the edit
            f = Path(d) / "body.md"; f.write_text(body, encoding="utf-8", newline="\n")
            return R.gh("issue", "edit", str(n), "--body-file", str(f))[0] == 0
    closed = ()
    if full:
        bodies = tuple(i.get("body") for i in c["open"])
        named, _ = reused(("blocker references",), bodies, lambda: {b for body in bodies for b in BH.in_line(body)})
        closed = named - {i["number"] for i in c["open"]}
    r = BH.tick(time.time(), R.RUNS, c["open"] if full else None, closed, w,
                read, write, lambda n, t: changed(n) or R.gh("issue", "comment", str(n), "--body", t), log)
    if r is not None and full:
        try:
            import codex_task, groom, world_map
            path = R.RUNS / "inbox_waits.json"
            state = groom._read(path, {})
            try:
                now = time.time()
                trusted, _ = BH.with_readings(c)
                groom.observe_wait_reholds(now, trusted, state, trusted=R.trust.ok)
                try:
                    auto_wait_pass(c, read, log, cards=stuck_wire.cards_now(now), wait_state=state, stale=stale, changed=changed)
                except Exception as e:
                    log(f"auto-wait: failed: {type(e).__name__}: {e}")
                claims = R.RUNS / "codex"
                open_pr = {n for _, pr in world_map.all_prs(c) if pr.get("state") == "OPEN"
                           for n in groom.pr_names(pr)}
                snapshot = [{**i, "open_pr": i["number"] in open_pr} for i in trusted]
                moved = groom._read(R.RUNS / groom.STATE, {}).get("board", {}).get("due", {})      # #6593: moves the board rules already counted
                groom.inbox_waits(now, snapshot, state, lambda t: _send_to("inbox", t), log,
                                  trusted=R.trust.ok, running=codex_task.active_hands(claims, R.pid_alive),
                                  tell=lambda t: _send_to("orchestrator", t), guard_changed=_guard_changed_at(),
                                  moved_before={n: v.get("moves", 0) for n, v in moved.items()}, decide=_wait_check_start, live=_wait_live)
                if any(claims.glob("hand-*.json")) or any(claims.glob("approved-*.json")):
                    env = codex_task.Env()
                    with contextlib.suppress(codex_task.B.Busy), codex_task.L.one_at_a_time(env.system):
                        codex_task.reconcile_hands(env, c, R.pid_alive)
            finally:
                groom._write(path, state)
        except Exception as e: log(f"inbox waits: {e!r}")
    if r is not None: tree_pass(c, log)
    if full:                                                  # #5068 (i): what is raised in the queue because other tasks wait on it: one log line per change
        try: import unblock_priority as UP; importlib.reload(UP); UP.tick(time.time(), R.RUNS, c["open"], log, cards=asked_issues(OQ.open_list()))      # review of 5086: a task with an open owner question waits on the owner: never raised
        except Exception as e: log(f"priority raise log failed: {e!r:.160}")      # it is a log only: the blockers rule above must not go into back-off with it

def auto_wait_pass(c, read, log, *, cards=frozenset(), wait_state=None, stale=lambda n: False, changed=lambda n: None):
    """#5830: a ready task that cannot start (its file is taken, or an open 'Blocked by') reads as blocked and names what it waits for; auto_wait.py marks and unmarks it."""
    import auto_wait as AW, ready_hold, runner_samefile, tempfile, wait_labels as WL; importlib.reload(AW); importlib.reload(WL)
    found, unknown = WL.recall(c, R.RUNS, lambda n: WL.merge_time(R, n), time.time())      # #6594: a merge older than the 100-PR cache
    issues, _ = AW.BH.with_readings(c, found, unknown)
    releases = (wait_state or {}).get("releases", {})
    prs, game = c.get("prs"), ready_hold.game_prs(c)
    issues = [
        {**i, "labels": sorted(AW.BH.names(i)),
         **({"last_merge": None} if prs is None else {}),
         **({"last_release": releases[str(i["number"])].get("at")} if str(i["number"]) in releases else {})}
        for i in issues
    ]
    active_prs = ready_hold.open_pr_issues(prs) | ready_hold.open_pr_issues(game)
    now = time.time()

    def judge(n, issue):
        if wait_state is not None:
            wait_state.setdefault("comment_review", {})[str(n)] = AW.hold_review(issue)

    def record_release(n):
        if wait_state is not None:
            wait_state.setdefault("releases", {})[str(n)] = {"at": int(now), "reheld": False}

    def edit(n, add, remove, body, *, dependency=False):
        if stale(n): return False      # #6591
        if R.starts.releases_confirmed(n, add, remove): return False      # #5575: a confirmed park is never lifted
        changed(n)
        args = ["issue", "edit", str(n)] + [x for a in add for x in ("--add-label", a)] + [x for a in remove for x in ("--remove-label", a)]
        if AW.MARK in add: R.gh("label", "create", AW.MARK, "--color", "F9D0C4", "--description", "waits by itself: the runner sets and removes it (#5830)", "--force")
        for a in add:
            if a in WL.COLORS: R.gh("label", "create", a, "--color", WL.COLORS[a], "--description", WL.ABOUT[a], "--force")      # #6594
        if body is None: return R.gh(*args)[0] == 0
        # Keep the dependency line as retry evidence until the label change lands.
        labels_released = False
        if dependency and remove:
            if R.gh(*args)[0] != 0: return False
            labels_released = bool(NL.held(remove) or set(remove) & AW.DEPENDENCY_HOLDS)
            if labels_released:
                loops.mark_decided(n, runs=R.RUNS, event="unblocked")
            args = ["issue", "edit", str(n)]
        body_written = False
        try:
            with tempfile.TemporaryDirectory(prefix="autowait-") as d:
                f = Path(d) / "body.md"; f.write_text(body, encoding="utf-8", newline="\n")
                body_written = R.gh(*args, "--body-file", str(f))[0] == 0
            return body_written
        finally:
            if labels_released and not body_written:
                record_release(n)
    import loops
    released = set()
    if prs is not None:
        known_closed = {b for i in issues for b in AW.BH.in_line(i.get("body"))} - {i["number"] for i in issues}
        released = set(AW.release_waits(
            [i for i in issues if R.trust.ok(i)], read,
            lambda n, add, remove, body: edit(n, add, remove, body, dependency=True), known_closed, now,
            cards=cards, prs=active_prs | {i["number"] for i in issues if i["reading_only"]},
            guarded=lambda n: R.guard_refused(n) or R.starts.hit(n),
            log=log, trusted=R.trust.ok, judge=judge, record_release=record_release,
        ))
    once = R.RUNS / WL.UNDO
    if prs is not None and c.get("open_complete") and not once.exists():      # #6594: the one relabel of the open tasks, with its undo file
        WL.once([i for i in issues if i["number"] not in released], read, edit, R.RUNS, active_prs, say=lambda t: log(f"wait labels, first pass: {t}"))
        if not once.exists(): once.write_text("[]", encoding="utf-8")
    held = AW.holds(issues, R, prs, game, resumes=runner_samefile._resumes)
    # #5597: the pick's own owner-order list: only orders that can start (Acceptance, ready_issues, no start check against them) keep their files
    seen, pace_far = AW.view(issues), R.starts.governor(R.RUNS).get("pace_far")
    ready = R.ready_issues(R.gate(seen)[0], R.pending_nums(seen))
    no_start = {n for n, line in held.items() if line != AW.CORE} | {i["number"] for i in ready if R.run_cap.refused(i["number"], i["labels"])}
    import pace, fast_path
    hold = (lambda labels: not (pace.urgent(labels) or fast_path.urgent(labels))) if pace_far else None
    pending = R.pending_nums(issues)
    marked = AW.tick([i for i in issues if i["number"] not in released], read, edit, going=R.files_going(issues), with_pr=None if prs is None else active_prs,
            pending=pending, resumes=runner_samefile._resumes, blockers=R.blockers, log=log,
            orders=runner_samefile.waiting_orders(ready, no_start, hold), held=held, owned=R.starts.hit, judge=judge, record_release=record_release,
            allow_release=lambda i: (
                not (set(R.blockers(AW.strip(i.get("body")))) - pending)
                and not AW.protected(i)
                and not R.guard_refused(i["number"])
                and not loops.retry_stopped(i["number"])
                and cards is not None and i["number"] not in cards
            ))
    if prs is not None and c.get("open_complete"):      # #6594: a held task that names no open task gets its own label
        WL.tick(issues, read, edit, active_prs, skip=released | set(marked), log=log)
        import due      # #6722: after the labels; a fresh list view is the next pass's (each edit is decided on a live read)
        def card(n, title):
            if cards is None: raise OSError("the open cards are not known")
            if n in cards: return      # he already has one
            due._ask(f"#{n}", f"QUESTION: משימה #{n} עצורה כי חסרה הרשאה ({title[:60]}). לשנות את ההרשאה, או לא?")
        try: WL.stuck_pass(issues, read, edit, lambda t: _send_to("orchestrator", t), card, R.RUNS,
                           prs=list(prs) + list(game or []), log=log, skip=released | set(marked))
        except Exception as e: log(f"stuck pass failed: {type(e).__name__}: {e}")
        def restart(i):
            """#6812: the one automatic restart of a technical failure, inside every cap of today. True = done, False = a rule refuses it, None = not now."""
            n, L, k = i["number"], AW.BH.names(i), R._count(i["number"], "resumes")
            if i.get("merge_unknown"): return None      # merged or not cannot be told now: never a new worker on merged code
            if n in cards or "last_merge" in i or NL.no_lane(L) or L & {"later", "parked-final", "auto-wait"}: return False
            if k >= R.AUTO_RESUMES or R.guard_refused(n) or R.starts.hit(n) or R.starts.confirmed(n) or loops.retry_stopped(n) or R.run_cap.refused(n, L - NL.HELD): return False
            if n in active_prs:      # the runner's own resume of an open PR, with its own gates and count
                return bool(R.auto_resume([{"number": n, "labels": sorted(L), "body": i["body"]}], R.resume_lookup_safe, R.set_labels,
                                          lambda m, b: R.gh("issue", "comment", str(m), "--body", b), R.tell_orchestrator)) or None
            if not edit(n, ["ready-for-agent"], sorted(L & (NL.HELD | {"needs-orchestrator"})), None): return None      # no mark_decided: a restart is no decision (rule 11 keeps its count)
            f = R._resume_file(n, "resumes"); f.parent.mkdir(parents=True, exist_ok=True); f.write_text(str(k + 1))
            WL.stop_over(n, R.RUNS)
            R.gh("issue", "comment", str(n), "--body", f"Runner (#6812): technical failure, started again once (automatic restart {k + 1}/{R.AUTO_RESUMES}).")
            return True
        if WL.stops_on(R.CFG):
            try: WL.stop_pass(issues, read, edit, lambda t: _send_to("orchestrator", t), restart, R.RUNS, cards=cards, capped=R.starts.hit, confirmed=R.starts.confirmed,
                              log=log, skip=released | set(marked))
            except Exception as e: log(f"stop pass failed: {type(e).__name__}: {e}")

def tree_pass(c, log):
    """#5068 h: the same pass judges the whole task tree (tree_check.py, one classifier; blocker_hygiene's reading and clean() are reused): every open issue in exactly one class, the faults, the state file the
    board and the stuck ladder (rule `tree`, the self-heal and the ONE alarm per fault class) read. No step of its own, no new GitHub read except a live look at a blocker number the cache cannot place (5 per pass)."""
    import tree_check as TC, stuck_wire as SW, codex_task; importlib.reload(TC)
    def state_of(n):      # the REST issues API answers for a PR number too; a failed read concludes nothing
        return TC.read_state(*R.gh("api", f"repos/{R.REPO}/issues/{n}", "--jq", ".state"))
    now = time.time()
    try: TC.tick(now, R.RUNS, c, SW.cards_now(now), state_of, SW.first_seen_since(R.RUNS), log=log, claimed=codex_task.active_hands(R.RUNS / "codex", R.pid_alive))      # #6798
    except Exception as e: log(f"tree: check failed: {type(e).__name__}: {e}")
    if not R.DRY:      # #5344: every open non-task carries the one label
        try: TC.mark((c or {}).get("open"), R.gh, R.REPO, log=log)
        except Exception as e: log(f"tree: marking failed: {type(e).__name__}: {e}")

_stuckl = {"last": 0.0, "idle": {}}
def stuck_ladder_tick(workers_only=False):
    """#5068 area f: every minute ONE deterministic check of the [stuck] table of config.toml (stuck_ladder.py): an item stuck longer than its limit is unblocked by an automatic action first (at most
    2 per item, one line on the item), and only when that did not help ONE alarm STUCK-ITEM to the inspector. Facts from the gh cache and state files (stuck_wire.py), no model call. Own step (#445).
    workers_only (#6061): this machine holds the owner-task workers but not the control block: only the rules about its worker tabs; every other rule is the control machine's."""
    now = time.time()
    if R.DRY or now - _stuckl["last"] < 60: return
    _stuckl["last"] = now
    import types, stuck_ladder as SL, stuck_wire as SW; importlib.reload(SL); importlib.reload(SW)
    W = types.SimpleNamespace(R=R, log=log, tell=tell, asked_issues=asked_issues, mem=_stuckl)      # mem: kept across passes (stuck_wire.tree_fix's per-issue tries)
    def resolve(key):
        try: import journal_events as E; E.incident_resolve(None, f"STUCK-ITEM|{key}", "solved", now)
        except Exception: pass
    SL.tick(now, R.RUNS, SL.build_facts(SW.sources(W, now, _stuckl, workers_only), now), SL.rules_of(R.CFG), SW.acts(W, now), lambda key, text: alarm("STUCK-ITEM", key, text), resolve,
            SW.note_on_item(W), lambda f, text: _send_orch(text), log, stop=R.step_cancelled)

_fwatch = {"last": 0.0}
def findwork_tick():
    """#2005: every 5 min: UNDERUSE / IDLE / BEHIND with fewer ready issues than free lanes, or credit spend under 70% of the needed daily spend -> ONE grooming issue
    (tools/file.py) + ONE owner push saying what was queued, at most once per 3 h (findwork.py). It only queues work: no lane or cap is changed. Own step (#445)."""
    if time.time() - _fwatch["last"] < 300: return
    _fwatch["last"] = time.time()
    import findwork as FW, credit_pace, credit_jobs, owner_push; importlib.reload(FW)
    try: alarms = json.loads((R.RUNS / "usage_alarms.json").read_text(encoding="utf-8")).get("active") or []
    except (OSError, ValueError): alarms = []
    def file_issue(title, body):
        R.gh("label", "create", "groom", "--color", "C5DEF5", "--description", "groom creator kind (#4314)", "--force")   # a missing label fails the filing
        return R.run([sys.executable, str(Path(R.__file__).resolve().parents[1] / "file.py"), "issue", "--wait", "--project", "infra", "--title", title, "--body", body,
                      "--label", "P2", "--label", "ready-for-agent", "--label", "groom", "--creator", "groom"], timeout=120)   # #4314: kind label for the creator score
    def start_credit_job():
        import credit_lane
        return credit_jobs.tick(R.CFG, R.RUNS, time.time(), pace_status="behind", prs_waiting=0, lane_state=credit_lane.sample(R.CFG, R.RUNS, time.time()).get("state"))
    import ghcache
    groom_open = any(str(i.get("title", "")).startswith("Find work: groom") for i in (ghcache.view() or {}).get("open") or [])
    full = live_idle_full()      # #3294: the 4th value says how many ready issues the owner cards hold (0 startable because of them = refill the backlog)
    r = FW.tick(time.time(), R.RUNS, R.CFG, owner_push.send, file_issue, alarms, full[:3] if full else None, credit_pace.compute(R.CFG, R.RUNS, time.time()), start_credit_job, log=log, groom_open=groom_open,
                owner_held=int(full[3].get("owner", 0)) if full else 0)
    if r: log(f"findwork_tick: queued ({'; '.join(r['why'])})")

_dwatch = {"last": 0.0}
def diag_close_tick():
    """#4476: every 10 min: an open `Diagnosis:` issue whose planner run posted `RESULT: DONE <answer>` is closed with one comment (diag_close.py); reopening keeps it open. Own step (#445)."""
    if time.time() - _dwatch["last"] < 600: return
    _dwatch["last"] = time.time()
    import diag_close as DC; importlib.reload(DC)
    rc, out = R.gh("issue", "list", "--state", "open", "--search", "Diagnosis: in:title", "--limit", "1000", "--json", "number,title,comments")
    if rc: return
    try: issues = [{**i, "comments": [c.get("body", "") for c in i.get("comments") or []]} for i in json.loads(out or "[]")]
    except ValueError: return
    def close(n, note): R.gh("issue", "close", str(n), "--comment", note)
    done = DC.sweep(issues, close)
    if done: log(f"diag_close_tick: closed answered diagnosis issue(s) {done}")

_bwatch = {"last": 0.0}
def budget_watch_tick():
    """#1105: every 5 min the GitHub budget level -> owner push once per event (level entered, stall over 10 min), a P1 issue for the next
    unbuilt fix when a stall repeats after fixes 1-6, and the weekly health line (silent push, once per 7 days).
    #6817: the owner login past half its hour -> one message an hour to the orchestrator."""
    if time.time() - _bwatch["last"] < 300: return
    _bwatch["last"] = time.time()
    import ghcache, budget_watch as BW, owner_push; importlib.reload(BW)
    c = ghcache.view() or {}
    def file_issue(title, body):
        rc, out = R.run([sys.executable, str(Path(R.__file__).resolve().parents[1] / "file.py"), "issue", "--wait", "--project", "infra", "--title", title, "--body", body + ("" if "## Acceptance" in body else "\n\n## Acceptance\n- The cause is found and fixed, and the alarm is quiet on the next check."),
                         "--label", "P1", "--label", "ready-for-agent", "--creator", "health"], timeout=120)      # #4655: no --creator alarm (that path files not-ready and folds repeats; this P1 is ready at once); #4916: health, a script filer names its creator
        log(f"gh budget issue filed rc={rc}: {out[-200:]}")
    now = time.time()
    BW.tick(now, owner_push.send, file_issue, [i.get("number") for i in c.get("closed") or []], log)
    BW.login_tick(now, lambda t: _send_to("orchestrator", t), log, R.RUNS)      # #6817: the owner login past half its hour
    st = BW._load(R.RUNS)
    if now - st.get("week_at", 0) >= 7 * 86400:
        if st.get("week_at"): owner_push.send(BW.week_line(st, BW._rate_lines(R.RUNS), now), silent=True)
        st = BW._load(R.RUNS); st["week_at"] = now
        try: (R.RUNS / BW.STATE).write_text(json.dumps(st), encoding="utf-8")
        except OSError: pass

def gh_copy_tick():
    """Every 5 min: the public copy of tasks, PRs and comments that cloud sessions read instead of GitHub (ghcopy.py); App identity only."""
    import ghcopy; ghcopy.tick(log)

_palarm = {"last": 0.0}
def progress_signals(cache, busy, lanes):
    """#891: the facts cause() needs; read only when an alarm goes out (one gh call for main's checks, nothing else)."""
    import canary, freeze
    now = time.time()
    import progress_alarm as PA
    try: _gv = json.loads((R.RUNS / "governor.json").read_text(encoding="utf-8"))   # read once (#4432): hold and auto_limit0 share it
    except (OSError, ValueError): _gv = None
    hold = R.gov_hold(_gv, now) if _gv is not None else None   # #1491: 0 lanes on purpose -> the real rule + the expected resume time
    _gv = _gv or {}
    s = {"auto_limit0": PA.auto_limit0(_gv), "gov_hold": hold, "stop": canary.gov_stop(), "frozen": freeze.is_frozen(R.RUNS), "all_busy": lanes > 0 and busy >= lanes,
         "tester_wait": PA.waiting_testers(R.RUNS)}      # #1396: runs that wait for their tester
    try: s["beat_age_s"] = now - int((R.RUNS / "watchdog.beat").read_text(encoding="utf-8"))
    except (OSError, ValueError): s["beat_age_s"] = None
    s["control_bad"] = any((R.hc_json("get", w, "--json") or {}).get("state") != "live" for w in ("orchestrator", "inspector") if w not in __import__("inspector_off").away())
    rc, out = R.run(["gh", "api", f"repos/{R.REPO}/commits/{R.CFG.get('branch', 'main')}/check-runs?per_page=100"])
    try: s["main_red"] = rc == 0 and any(c.get("conclusion") in ("failure", "timed_out") for c in json.loads(out).get("check_runs", []))
    except ValueError: s["main_red"] = False
    _, info, alive = lock_state(); s["lock_min"] = (now - info[2]) / 60 if info and alive else 0
    pcts = [round(100 * r[0] / r[1]) for k in ("rate", "rate_owner") for r in (cache.get(k) or {}).values() if r and r[1]]
    s["budget_pct"] = min(pcts) if pcts else None
    return s

def _progress_send(m):
    """#2885: the no-progress alarm wakes the orchestrator only (it can act; the inspector copy only woke a second agent)."""
    return R.hc("send", "orchestrator", m, timeout=30)

def progress_alarm_tick():
    """#891: every 5 min, from the gh cache: no merge/PR/commit/close/RESULT for progress_alarm_min while work is ready -> owner push (Hebrew) + orchestrator. #6449: 0 ready with open work -> one ringing line per stop."""
    if time.time() - _palarm["last"] < 300: return
    _palarm["last"] = time.time()
    import ghcache, progress_alarm as PA, stats, owner_push; importlib.reload(PA)
    c = ghcache.view()
    if not c: return
    issues, _ = R.gate([{**i, "labels": [l["name"] for l in i.get("labels", [])]} for i in c.get("open") or []])
    ready, busy = PA.startable_count(issues, c.get("prs"), R, R.core_limit_now(), R.core_held()), len(__import__("lane_count").working(issues))      # #3062
    PA.tick(time.time(), c, stats.read_events(R.RUNS / "stats.jsonl"), ready, busy, lambda: progress_signals(c, busy, R.total_lanes()),
            owner_push.send, _progress_send, log, frozen=freeze.is_frozen(R.RUNS),   # #1278; #2885: one owner of the alarm, no copy to the inspector
            ring=owner_push.ring, open_work=PA.open_work(issues))      # #6449: 0 ready with open work: one ringing line per stop

_stall = {"last": 0.0}
def stall_alarm_tick():
    """#3226: every 5 min, from the gh cache: nothing merged for 4 h while a green reviewed PR waits (reason per PR), or a P0 with no ready-for-agent / lane label for 2 h -> ONE
    alarm to the orchestrator (never the owner). Own step (#445)."""
    if time.time() - _stall["last"] < 300: return
    _stall["last"] = time.time()
    import ghcache, stall_alarm as SA, merge_ok, owner_q; importlib.reload(SA)
    c = ghcache.view()
    if not c: return
    try: cards = [merge_ok.mark_of(q.get("text")) or merge_ok.mark_of(q.get("en")) for q in owner_q.open_list() or [] if isinstance(q, dict)]
    except Exception: cards = []
    SA.tick(time.time(), c, _progress_send, log, owner_prs=[m[0] for m in cards if m], frozen=freeze.is_frozen(R.RUNS), held_prs=owner_held(c.get("prs")))

def owner_held(prs):
    """#3991: the open PRs whose head the owner answered 'no' / 'not now' (stats.owner_no_prs: local records, no gh call): nothing to unblock. One bad PR is skipped.
    Test: test_4870_round3_watch.py (#4870)."""
    import stats
    open_ = [p for p in prs or [] if p.get("state") == "OPEN"]
    held = stats.owner_no_prs(open_, read_state(R.RUNS / "mergegap.json", {}))
    return [p["number"] for p in open_ if p.get("number") in held]

_wfill = {"last": 0.0}
def week_fill_tick():
    """Every five minutes, check inbox stock and the existing week forecast alarm."""
    if R.DRY or time.time() - _wfill["last"] < 300: return
    _wfill["last"] = time.time()
    import ghcache, forecast, gov_rules, progress_alarm as PA, week_fill as WF; importlib.reload(WF)
    c = ghcache.view()
    if not c: return
    now = time.time()
    try: gv = json.loads((R.RUNS / "governor.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return
    target = float(R.CFG.get("auto_week_goal", 99)) - gov_rules.param("reserve", float(R.CFG.get("auto_week_reserve", 3)), now, R.RUNS)
    fc = forecast.view(gv.get("week_pct"), gv.get("week_reset"), now, gv.get("rates"), target, gv.get("owner_kept") or 0.0)
    issues, _ = R.gate(R.untrusted_not_ready([{**i, "labels": sorted(R.BH.names(i))} for i in c.get("open") or []]))
    startable = PA.startable_count(issues, c.get("prs"), R, R.core_limit_now(), R.core_held())
    allowed = R.governor_now(now)["lanes"]
    try: hold = R.gov_hold(gv, now)
    except Exception: hold = None
    why = f"the governor holds 0 lanes on purpose (rule {hold.get('rule') or 'governor'}), resume {hold.get('resume') or 'when the budget allows'}" if hold else ""
    def alarm_out(t): alarm("WEEK-FILL", "forecast", t, info=True)
    st = WF.load(R.RUNS)
    held = R.budget_zero.held(gv, now)
    fresh = now - (c.get("ts") or 0) <= 300
    observed = startable if fresh and c.get("open_complete") and c.get("prs") is not None else None
    WF.reading(st, c.get("ts"), observed, allowed, held)
    WF.save(st, R.RUNS)      # #6534: before promote(): value_gate.short() reads it, also in the file.py it starts
    try:
        import file as F
        WF.promote(now, F.gh, state=st, runs=R.RUNS, blocked=R.guard_refused, log=log)
    except Exception as e: log(f"week fill: parked entries not promoted: {e!r}")
    WF.stock_tick(now, observed, allowed, st, lambda t: _send_to("inbox", t), held=held, log=log)
    WF.tick(now, fc, startable, allowed, st, None, alarm_out, why=why, log=log, held=held)
    WF.save(st, R.RUNS)

_mission = {"last": 0.0}
def mission_tick():
    """#2019: every 5 min the live status line per owner topic (.runs/mission.json), the 60-min stall step (#2021: starts the topic's next ready issue as express + ONE line to the orchestrator; progress line per merge; no route = ONE line to the orchestrator, #5668) and the daily owner line. Own step (#445)."""
    if time.time() - _mission["last"] < 300: return
    _mission["last"] = time.time()
    import ghcache, mission as MI, owner_push, eta as ETA, stats, credit_pace; importlib.reload(MI)
    c = ghcache.view()
    if not c: return
    now = time.time()
    def todo(key, text): alarm("MISSION", text[:60], text + " The orchestrator files his card with its KEEP kind (owner_todo.py add --keep --waits), or does it.")      # #5668: a stalled step has no KEEP kind by itself, so it is not an owner card
    def eta_text(n):
        issues = {i["number"]: {**i, "state": "OPEN"} for i in c.get("open") or []}
        issues.update({i["number"]: {**i, "state": "CLOSED"} for i in c.get("closed") or [] if i["number"] not in issues})
        r = ETA.eta(n, issues, stats.read_events(), now, lanes=ETA.allowed_lanes()); return ETA.format_eta(r, now).split(": ", 1)[-1]
    try: credit = credit_pace.compute(R.CFG, R.RUNS, now)
    except Exception: credit = None
    f = str(R.RUNS / "mission.json"); st = MI.load_state(f)
    MI.tick(c, now, st, lambda t: alarm("MISSION", t[:60], t), owner_push.send, todo, eta_text, credit, topics=MI.topics(R.CFG), start=lambda n: R.set_labels(n, add=["express"]))   # #2021: express start; #3356: through alerts.py (orchestrator, the inspector only as its fallback)
    MI.save_state(st, f)

_goal = {"last": 0.0}
def goal_tick():
    """#2601: every 5 min the progress line of every open owner goal (.runs/goals.json: N of M children done), ONE alarm to the orchestrator when no child moved for 60 min (or a new goal is not split), and the close + ONE plain owner message when all children are closed and the done test passes. Own step (#445)."""
    if time.time() - _goal["last"] < 300: return
    _goal["last"] = time.time()
    import ghcache, goal as GL, owner_push; importlib.reload(GL)
    c = ghcache.view()
    if not c: return
    f = str(R.RUNS / "goals.json"); st = GL.load_state(f)
    close, tell_owner = GL.callbacks(R.gh, owner_push.send)             # they raise on a failed close / unsent message, so tick retries
    GL.tick(c, time.time(), st, lambda n, t: alarm("GOAL", f"#{n}", t), tell_owner, close)
    GL.save_state(st, f)

def _allowed_or_none():
    """#4361: the governor's allowed lanes, None when governor.json is missing or unreadable (then no lane rule is applied)."""
    import lane_count; gv = _gov_file()
    return lane_count.allowed_of(gv) if gv else None

def owner_order_tick():
    """#1860: an owner order (label owner-order) open over 2 h and not in a normal wait (#3237) -> ONE batched message to the orchestrator (never the owner); state in .runs/owner_order_alarm.json.
    #5597: an order past the ETA given to the owner (.runs/eta.jsonl) -> the orchestrator AND one short note to the owner. Own step (#445)."""
    import ghcache, owner_order as OO; importlib.reload(OO)
    c = ghcache.view()
    if not c: return
    f = str(R.RUNS / OO.STATE); st = OO.load_state(f)
    now = time.time()
    import merge_ok
    def asked(pr, head):      # #6691: a card on record reads the question comments (and archives): once per 5 min per head
        card = (OQ._state().get("merge_ok") or {}).get(f"{pr}:{head}")
        return reused(("asked", pr, head), "card" if card else None, lambda: merge_ok.recorded(pr, head), PR_WAIT_REUSE_S)[0]
    stamps = {i.get("number"): i.get("updatedAt") for i in c.get("open") or []}
    def merged(n):      # #6691: the live merged-PR search of a task that waits for its live check: again when the task changes, at latest after 5 min
        return reused(("merged", n), stamps.get(n), lambda: OO.merged_live(n), PR_WAIT_REUSE_S)[0]
    done = OO.alarm_tick(OO.orders(c), now, st, lambda w, t: _send_to(w, t), states=OO.reportable(c, now, allowed=_allowed_or_none(), asked=asked, merged=merged))      # #5369
    if done: OO.save_state(st, f); log(f"owner_order_tick: alarm for {', '.join('#' + str(n) for n in done)}")
    import eta, owner_push
    def note(text):
        if not owner_push.send(text): raise OSError("owner note not sent")
    late = OO.late_tick(c, eta.read_log(R.RUNS / "eta.jsonl"), now, st, lambda t: _send_to("orchestrator", t), note)
    if late: OO.save_state(st, f); log(f"owner_order_tick: past the given ETA: {', '.join('#' + str(n) for n in late)}")

def startable_tick():
    """#4687: an open P0/P1 issue that the runner would never pick (no ready-for-agent) with no blocker, no manual label and no open PR for over 2 h -> ONE line to the orchestrator per issue per day (never the owner); state .runs/startable_alarm.json. Own step (#445)."""
    import ghcache, startable as ST; importlib.reload(ST)
    c = ghcache.view()
    if not c: return
    f = str(R.RUNS / ST.STATE); st = ST.load_state(f)
    done = ST.alarm_tick(ST.invisible(c, time.time()), time.time(), st, lambda t: _send_to("orchestrator", t))
    if done: ST.save_state(st, f); log(f"startable_tick: alarm for {', '.join('#' + str(n) for n in done)}")

def ask_ledger_tick():
    """#2602: an owner ask with no issue and no answer after 10 min -> ONE alarm to the orchestrator (ids and counts only); the ledger is in the private folder. Own step (#445)."""
    import ask_ledger; importlib.reload(ask_ledger)
    done = ask_ledger.tick(_send_to)
    if done: log(f"ask_ledger_tick: alarm for {', '.join(done)}")

def main_red_tick():
    """#1177: main red for more than 30 min -> ONE P0 issue (tools/file.py); green again -> closed. #6555: a cut-off `tests` run of main is run again once, then one alarm.
    Gate + state inside main_red.py. Own thread every loop (BG_STEPS): the tail groups come round too seldom for the 5 minutes of #6555."""
    import main_red; importlib.reload(main_red)
    r = main_red.run(R, log, alarm=lambda sha, text: alarm("MAIN-CUT", sha, "ALARM (main tests cut off): " + text))
    if r in ("filed", "closed"): log(f"main_red_tick: {r}")

def gap_check_tick():
    """#3731: makes sure the governor gap check (gap_check.py) runs: it checks every 5 min in its OWN daemon thread (a slow watchdog loop cannot delay it); this step only starts the thread
    once and again if it died. An alert goes through the one alarm door; the night (23-07 Israel) sends it silent (no phone push). Own step (#445)."""
    import gap_check
    if os.environ.get("OREN_TEST") == "1": return
    if gap_check.start_thread(R, log, lambda text, push: alarm("GAP-CHECK", "governor", "ALARM (governor gap): " + text, info=not push, every=0)):
        log("gap_check_tick: gap check thread started")

def main_idle_tick():
    """#2328: main's head has no finished tests run after main_idle_min -> ONE alarm (Slack dot, no owner mention + orchestrator). Own step (#445)."""
    import main_idle; importlib.reload(main_idle)
    r = main_idle.run(R, log, lambda t: alarm("MAIN-IDLE", "tests", t))
    if r == "alarmed": log("main_idle_tick: alarmed")

_sos = {"last": 0}
_sos_dates = globals().get("_sos_dates") or {}   # #4587: a commit date never changes: kept across reload_self (a reload used to read every head's date again)
_sos_git = {"at": 0.0, "heads": None}; _SOS_GIT_TTL = 300   # #3632: the branch heads of the stall alarm, refreshed every 5 min

def _sos_read_dates(shas):
    """#4587: the commit dates of `shas` into _sos_dates with ONE `git log` (commits not in the local repo are left out). -> the shas still unknown."""
    want = sorted({s for s in shas if s not in _sos_dates})
    if not want: return []
    rc, out = R.remote.git_run(["log", "--no-walk", "--ignore-missing", "--format=%H%x09%cI", *want], timeout=20)
    for line in out.splitlines() if rc == 0 else []:
        sha, _, d = line.partition("\t")
        if d.strip(): _sos_dates[sha] = d.strip()
    return [s for s in want if s not in _sos_dates]
def _snap_repo(rp):
    """#3153, #4587: the loop's ONE open-PR snapshot of repo rp (one REST read per repo with exactly one --repo (R.gh would add a second, cur_repo: both lists = INFRA), then one plain gh call).
    The conflict check (conflicts_tick, main loop, GAME PRs) reads it first; the stall alarm (sos_tick, a tail thread after `_in_tick` is off) takes that one."""
    def one(*a):                                  # exactly one --repo (pr_list adds it); REST first, then one plain gh call
        rc, out = R.remote.rest1(R.run, *a)
        return (rc, out) if rc == 0 else R.run(["gh", *a])
    key = "" if rp == R.remote.REPO else rp
    done = _pr_snap_done(key)
    if done is not None: return done                # #4587: conflicts_tick (main loop) already read it this loop: the tail's stall alarm takes that one
    return _pr_snap(key, one, repo=rp)      # #3274: a refused (too large) read retries on the small form; None = unreadable; #3153: one read per repo per loop, shared with the other PR steps

def _snap_recent(rp):
    """#4172: the stall alarm's PR list of repo rp: this loop's finished snapshot, else the newest good one up to SNAP_KEEP_S old, else a read (_snap_repo).
    sos_tick runs in a tail thread; once the next loop had reset the box it read the whole list with every heavy field itself (one `gh pr view` per open PR: 125-240 s)."""
    key = "" if rp == R.remote.REPO else rp
    done = _pr_snap_done(key)
    if done is not None: return done
    with _pr_snap_lock: last = _pr_snap_last.get(key)
    if last and 0 <= time.time() - last[0] <= SNAP_KEEP_S: return last[1]
    return _pass_prs(rp)      # #5036: conflicts_tick no longer keeps a full list each loop: the cache snapshot before a heavy read of its own

_SNAP_UNKNOWN = object()
def _snap_pr(n, comments=None, read=None):
    """#4172: issue n's open PR (a dict with PR_SNAP_FIELDS) from the loop's ONE open-PR snapshot of each repo (R.bulk_find_pr: the find_pr rule), None = no open PR,
    _SNAP_UNKNOWN = a repo's list is unreadable (the caller keeps its old live lookup: unknown is never 'no PR'). comments = the issue's comments (the RESULT line rule)."""
    import repos
    prs = {}
    for rp in repos.both(R.remote.REPO):
        prs[rp] = (read or _snap_repo)(rp)
        if prs[rp] is None: return _SNAP_UNKNOWN
    hit = R.bulk_find_pr(n, prs, comments, list(prs))
    return hit[0] if hit else None

_PR_UNREAD = object()
RESUME_FIELDS = "number,state,isDraft,mergeable,headRefName,headRefOid,baseRefName,commits,comments,statusCheckRollup,labels"   # what runner.resume_info reads
def _orphan_pr(n, comments=None):
    """#4587: issue n's open PR for orphan_tick, reading ONLY that PR: it is found in the pass snapshot (the gh cache), then read once. The list of every open PR with
    its heavy fields cost ~5 calls a PR on the main loop. A full list this loop already read is used as it is. None = no open PR, _SNAP_UNKNOWN = a repo's list is
    unreadable, _PR_UNREAD = this one PR is."""
    import repos
    prs = {}
    for rp in repos.both(R.remote.REPO):
        prs[rp] = _pass_prs(rp)
        if prs[rp] is None: return _SNAP_UNKNOWN
    hit = R.bulk_find_pr(n, prs, comments, list(prs))
    if not hit: return None
    pj, rp = hit
    if pj in (_pr_snap_done("" if rp == R.remote.REPO else rp) or []): return pj
    return _pr_read(pj["number"], rp, RESUME_FIELDS) or _PR_UNREAD

def _bulk_refuse(issues):
    """#3153: stall_refuse from bulk reads (open PRs of each repo, one REST read per repo with exactly one --repo (R.gh would add a second, cur_repo: both lists = INFRA), one ls-remote, one fetch when a head is unknown locally): the calls do not grow with the ready count."""
    import repos
    prs = {}
    for rp in repos.both(R.remote.REPO):
        prs[rp] = _snap_recent(rp)       # #4172: the newest good snapshot, not an own heavy read
        out = ""
        if prs[rp] is None:                           # a failed read is no 'no PRs': every issue stays out of this tick (refuse_unreadable), like the per-issue ReadRefused
            err = R.remote.ReadRefused(f"GitHub read refused: pr list {rp}: {(out or 'no answer').strip()[:100]}")
            def refused(n, err=err): raise err
            return refused
    now = time.time()
    if now - _sos_git["at"] < _SOS_GIT_TTL and _sos_git["heads"] is not None: heads = _sos_git["heads"]      # #3632: ls-remote + fetch are network calls (60 s each when GitHub is slow); the stall alarm needs heads minutes fresh, not seconds
    else:
        ok = True      # #3912: only a successful ls-remote is cached; a failed one is asked again next pass
        try: heads = [(r.removeprefix("refs/heads/"), sha) for r, sha in R.remote.branch_heads("", git=lambda a: R.remote.git_run(a, timeout=20))]
        except OSError: heads, ok = [], False
        mine = [sha for h, sha in heads if h.startswith(("lane/", "claude/github-issue-"))]
        if _sos_read_dates(mine): R.remote.git_run(["fetch", "--no-tags", "--quiet", "origin"], timeout=20)    # one fetch per refresh, never per issue
        if ok: _sos_git.update(at=now, heads=heads)
    _sos_read_dates(sha for h, sha in heads if h.startswith(("lane/", "claude/github-issue-")))      # #4587: one call for all heads (cached heads and a fetched one included)
    return R.stall_refuse_bulk(issues, prs, heads, lambda sha: _sos_dates.get(sha, ""))

def ghcache_load():
    import ghcache; return ghcache.view()

def _sos_issues():
    """#4638: the open issues (with their last comments) for the stall alarm, from the gh cache the ghcache_tick keeps fresh. The old live `gh issue list --limit 5000 ... comments`
    ran every 2 min and was the slow call (240 s): the cache refused it whenever one issue had more than 20 comments (comments_cut), so it went live. The alarm needs only the
    last comments (a live cloud session), so a cut list is fine here. A missing or incomplete cache = ONE live read as before. -> list, or None when unreadable."""
    c = ghcache_load()
    if c and c.get("open_complete") and c.get("open") is not None:
        return [{k: i.get(k) for k in ("number", "labels", "createdAt", "updatedAt", "title", "body", "author", "comments")} for i in c["open"]]
    rc, out = _gh_read("issue", "list", "--state", "open", "--limit", "5000", "--json", "number,labels,createdAt,updatedAt,title,body,author,comments")
    return None if rc else json.loads(out)

def sos_tick(rts, now=None):
    """#2595: stalled factory = SOS (sos.py): a standing task to the orchestrator every 10 min until a lane runs and an issue started; a poller older than the code is restarted here (killed only when idle). Every 2 min. Own step (#445)."""
    now = now or time.time()
    if freeze.is_frozen(R.RUNS) or now - _sos["last"] < 120: return
    _sos["last"] = now
    import sos; importlib.reload(sos)
    sf = R.RUNS / "sos.json"
    sos.poller_tick(now, sos.World(0, 0, R.RUNS, R.pid_alive, _send_orch, log), sf)      # #5758: first, it needs no GitHub read
    ex = {f"run-{n}" for n in __import__("provider_run").extras(R.RUNS)}      # #5098: a run of another provider does not hide an idle Claude lane
    tabs = [t["name"] for t in rts if (t.get("name") or "").startswith("run-") and t.get("state") == "live" and not t["name"].startswith("run-pass") and t["name"] not in ex]
    import lane_count; wk = lane_count.read_working(R.RUNS, now)       # #2750: the one working count (None = stale / unknown)
    lanes, _ids = sos.lane_view(tabs, wk, lambda n: lane_count.finished(R.RUNS, n))
    mt = sos.mismatch(_sos.setdefault("mm", {}), len([t for t in tabs if not re.match(r"run-(\d+)", t) or not lane_count.finished(R.RUNS, int(re.match(r"run-(\d+)", t).group(1)))]), wk["n"] if wk else None, now)
    if mt: log(mt)
    issues = _sos_issues()      # #4638: from the gh cache (no live 5000-issue read); live only when the cache is missing or incomplete
    if issues is None:                               # unreadable: nothing changes, but the row says so
        sos.log_tick(R.RUNS, sos.tick_row(now, tabs, lanes, None, None, "github-unreadable", {}, "")); return
    if lanes is None:                                  # #2750: lane count unknown (stale cache, no tab): no verdict, the idle timer neither starts nor resets
        sos.log_tick(R.RUNS, sos.tick_row(now, tabs, None, None, None, "lanes-unknown", {}, "")); return
    issues = [{**i, "labels": [l["name"] for l in i["labels"]]} for i in issues]
    c = R.stall_counts(issues, refuse_unreadable(_bulk_refuse(issues)))     # #3153: PRs, branches and sessions read ONCE (not per ready issue); #2729: the same start filters as run_pass (PR waits, fresh work); #2740: raw ready + the runner's own refusal
    c["refusal"] = __import__("reason").refine(R.RUNS, c["refusal"])      # #2747: no live code -> the reason the last pass saved
    _gv = _gov_file()
    c = R.budget_zero.quiet_counts(c, R.budget_zero.held(_gv, now) or bool(sos.day_limit_hold(_gv)) or sos.weekly_stop_hold(_gv, now))      # #3501: the workers wait on purpose (week budget): no stall, no SOS; #4031: the day limit (0 lanes, room used) too
    r = sos.tick(now, sos.World(lanes, c["ready"], R.RUNS, R.pid_alive, _send_orch, log, c["raw"], c["refusal"]), sf)
    try: st = json.loads(sf.read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    sos.held_tick(now, c.get("held") or {}, lanes, c["raw"], c["ready"], R.RUNS / "sos_held.json", _send_orch)     # #2746: held-only backlog = one notice with the holders, no SOS
    sos.log_tick(R.RUNS, sos.tick_row(now, tabs, lanes, c["raw"], c["ready"], c["refusal"], st, st.get("blocker", "")))
    if r in ("raised", "cleared"): log(f"sos_tick: {r}")

def pool_wait_tick():
    """#2468: job wait p90 over pool_wait_p90_min for pool_wait_for_min -> ONE alarm (Slack dot, no owner mention + orchestrator). Own step (#445)."""
    import pool_wait; importlib.reload(pool_wait)
    r = pool_wait.run(R, log, lambda t: alarm("POOL-WAIT", "runners", t))
    if r == "alarm": log("pool_wait_tick: alarmed")

def live_check_tick():
    """#1827 (2): the live build equals the build the last deploy made, and the voice step reported (live_check.py; reads the cached deploy statuses + one page GET per 10 min; one LIVE-BUILD alarm per problem+sha)."""
    import live_check, ghcache; importlib.reload(live_check)
    live_check.tick(ghcache.view(), live_check.fetch_live, alarm, R.RUNS / "live_check.json", log=log, note=retain_event)     # #3513: one journal record per mismatch
    if os.environ.get("OREN_TEST") != "1":
        import voice_health
        voice_health.tick(R.RUNS / voice_health.FILE, alarm)

_red_stale = {"last": 0}
def red_stale_tick(now=None):
    """#1827 (a): a PR with a RED head and no new commit for 6 h goes back to a worker at `fix` (once), then is closed for a re-split after 6 h more (red_stale.py). Every 10 min."""
    import freeze
    now = now or time.time()
    if freeze.is_frozen(R.RUNS) or now - _red_stale["last"] < 600: return
    _red_stale["last"] = now
    import red_stale; importlib.reload(red_stale)
    prs = pr_list.read(R.gh, red_stale.FIELDS)      # #3274: a refused (too large) read retries on the small form; None = unreadable
    if prs is None: return
    got = red_stale.tick(prs, now, red_stale.real_io(R.gh, log, tell), R.RUNS / "red_stale.json")
    if any(k == "picked" for _, k in got) and not R.FileLock("pass").held_by_other():       # the pass brings the lanes poller up for the queued issue (as orphan_tick does)
        orch = R.hc_json("get", "orchestrator", "--json").get("address", "")
        rc, out = R.run(R.pass_cmd(f"run-pass-{int(time.time()) % 100000}", orch), timeout=60)
        log(f"red_stale: picked up {', '.join('PR #' + str(n) for n, k in got if k == 'picked')} -> runner pass started (rc {rc})")

def health_tick():
    """#1222 (H1, #1068): one health pass (metrics only, 5 min gate inside). Own step so a failing health pass never skips the others (#445)."""
    import health; importlib.reload(health)
    health.tick()
    import health_act; importlib.reload(health_act)       # #1223 (H5-H8): red alarm, healing ladder, card, daily line; works on the state health.tick just wrote
    health_act.run(alarm=alarm)

def d1_meter_tick():
    """#2623: D1 rows_read meter, #5818 rows written too (read-only token, hourly gate inside, one alarm per level per day through alarm()); no token = one named `unknown` line a day. ZERO tokens."""
    import d1_meter_tick as DT; importlib.reload(DT)
    r = DT.tick(alarm=alarm)
    if not r.get("ok") and not r.get("skipped"): log(f"d1_meter_tick: {r.get('error', 'failed')}")
    try: DT.size_tick(alarm=alarm)      # #5789: once a day, 80 percent of one database's 500 MB
    except Exception as e: log(f"d1_size: {type(e).__name__}")
    try: DT.hourly()      # #3419: one rows_read line per hour in the private data folder
    except Exception as e: log(f"d1_hourly: {type(e).__name__}")

def game_health_canary_tick():
    """#3151: one automated canary session a day from the fixed test device (the probes-arriving signal of the P1 check). Once a day inside; no cookie = ONE log line a day."""
    if os.environ.get("OREN_TEST") == "1": return                  # a test run never posts to the live site (a failed send also turned the tools CI red)
    import game_canary as CA; importlib.reload(CA)
    msgs = []
    rc = CA.run(out=msgs.append)
    if rc == 3: log("game_health_canary: no test-device cookie")
    elif rc: log("game_health_canary: send failed")

def play_jobs_tick():
    """#5698: a server whose play-data timers are not on = one alarm a day (the play-log steps above are skipped there)."""
    private_jobs.tick(R.CFG, alarm)
    private_jobs.saves_tick(R.CFG, alarm)

def game_health_tick():
    """#1069 (G3, G6, G11): game health, 5 min gate inside. The engine reads play data and writes only the private folder + the weekly page row; the ladder (game_health_act) then files neutral issues from ids only. Own step (#445)."""
    if rows_braked(): return      # #6442 a database job: it waits for the daily reset
    import game_health_tick as GT; importlib.reload(GT)
    r = GT.tick()
    if not r.get("ok") and not r.get("skipped"): log(f"game_health_tick: {r.get('error', 'failed')}")
    if r.get("ok"):   # #1069 (G11): the red alarm, the healing ladder and the neutral issues work on the ids the engine just wrote (no play data)
        import game_health_act as GA; importlib.reload(GA)
        a = GA.run(alarm=alarm)
        if not a.get("ok") and not a.get("skipped"): log(f"game_health_act: {a.get('error', 'failed')}")

_ghw = {}
def game_health_weekly_tick():
    """#1069 (G12) / #1851: the weekly game health: a PC run on Sunday 20:30 Israel, the report goes to the private drop only; ids line told to the orchestrator; no report by Monday 12:00 = ONE alarm. Own step (#445)."""
    import game_health_weekly as GW, alerts; importlib.reload(GW)
    f = R.RUNS / "game_health_weekly.json"      # done_slot, last_drop and the alarm week survive a watchdog restart
    if not _ghw:
        _ghw.update(read_state(f))
    def launch(fn): threading.Thread(target=fn, daemon=True).start()   # the headless run takes minutes, never on the watchdog thread
    def save():                                  # #3076: also from the run thread (start and end), so a restart starts no repeat run
        try: f.write_text(json.dumps(_ghw), encoding="utf-8")
        except OSError: pass
    r = GW.tick(time.time(), _ghw, lambda rule, subject, text: alerts.raise_alarm(rule, subject, text), _send_orch, launch=launch, log=log, save=save)
    if r != "gate": save()

_gr = {}
def game_retro_tick():
    """#2108 / #2434: the nightly game retro: a PC run at 23:30 Israel, the report goes to the private drop only; idle alarm 24 h after the last report. Own step (#445)."""
    import game_retro as GR, health_act, alerts; importlib.reload(GR)
    f = R.RUNS / "game_retro.json"
    if not _gr:
        _gr.update(read_state(f))
    def launch(fn): threading.Thread(target=fn, daemon=True).start()   # #2434: the headless run takes minutes, never on the watchdog thread
    def save():                                  # #3076: also from the run thread (start and end), so a restart starts no repeat run
        try: f.write_text(json.dumps(_gr), encoding="utf-8")
        except OSError: pass
    r = GR.tick(time.time(), _gr, health_act._gh_rest, R.REPO, lambda rule, subject, text: alerts.raise_alarm(rule, subject, text), launch=launch, log=log, save=save)
    if r != "gate": save()

_rr = {}
def report_registry_tick():
    """#2435: every report in reports.toml has a producer and a consumer proof; a miss = ONE alarm per report and period (alerts.raise_alarm, never an owner question). Own step (#445)."""
    import report_registry as RG, health_act, alerts; importlib.reload(RG)
    f = R.RUNS / "report_registry.json"
    if not _rr:
        _rr.update(read_state(f))
    r = RG.tick(time.time(), _rr, health_act._gh_rest, R.REPO, lambda rule, subject, text: alerts.raise_alarm(rule, subject, text), runs=R.RUNS, log=log)
    if r != "gate":
        try: f.write_text(json.dumps(_rr), encoding="utf-8")
        except OSError: pass

_ow = {}
def owner_weekly_tick():
    """#1084: the ONE weekly owner page (system health, game health, play-report link, what fixed itself) pushed to the console as project `weekly`. Plain script, no model, no GitHub. Own step (#445)."""
    import owner_weekly as OW; importlib.reload(OW)
    r = OW.tick(time.time(), st=_ow)
    if r in ("pushed", "same"):
        try: (R.RUNS / "owner_weekly.json").write_text(json.dumps({"at": time.time()}), encoding="utf-8")      # #2435 producer proof
        except OSError: pass
    if r == "failed": log("owner_weekly_tick: push failed, retried next tick")

_slack = {"last": 0.0}
def _self_restart_at():
    """#2047: epoch of the watchdog's last self-restart (None when unknown)."""
    try: return float(json.loads((R.RUNS / "watchdog_self_restart.json").read_text(encoding="utf-8"))["at"])
    except (OSError, ValueError, KeyError, TypeError): return None

def slack_bridge_tick():
    """#1831: every 30 s keep the Slack bridge process alive: heartbeat older than a limit -> restart it; down / idle -> ONE alarm to the
    orchestrator (never the owner). Off with config [slack] enabled = false, or until the tokens exist (slack_bridge.conf_here): then it stops
    before any file walk or git log (#5696), and `health.py --text` says that Slack is off on this machine."""
    if time.time() - _slack["last"] < 30: return
    _slack["last"] = time.time()
    import slack_bridge as SB, slack_io as SI; importlib.reload(SB); importlib.reload(SI)
    sp = R.RUNS / "slack_bridge_watch.json"
    st = read_state(sp)
    if SB.conf_here(R.CFG) is None:
        if st:
            try: sp.write_text("{}", encoding="utf-8")      # what was noted while it was on (down, restarts) is over
            except OSError: pass
        return
    beat = SI.read_beat()
    def restart(): SI.stop(beat); log(f"slack bridge: restart rc={SI.start()}")
    def code_ts(files):   # #2008: commit time of the newest main commit touching these files (#3369: own set = at once, the rest = once a day)
        try:
            if not files: return None
            with R.ghcache.waiting("git log"): out = subprocess.run(["git", "-C", str(R.ROOT), "log", "-1", "--format=%ct", "--", *files], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20, creationflags=R.no_window()).stdout.strip()
            return float(out) if out else None
        except (OSError, ValueError, subprocess.SubprocessError): return None
    before = st.get("code_restart")
    SB.watch(time.time(), beat, st, lambda t: (log("slack bridge alarm: " + t[:120]), _send_orch(t)), restart,
             code_ts=code_ts(SB.own_files(R.ROOT)), other_ts=code_ts(SB.other_files(R.ROOT)), hour=time.localtime().tm_hour, self_restart=_self_restart_at())
    if st.get("code_restart") != before: log("slack bridge: old code, a newer main commit touches its files -> restarted (#2008)")
    try:   # #3368: one alarm to the orchestrator when a `*:failed` flag repeats; cap the flags log at 1 MB
        import slack_flags_watch as SFW
        fa = st.setdefault("flag_alarm", {})
        SFW.alarms(SI.FLAGS, time.time(), fa, lambda t: (log("slack flag alarm: " + t[:120]), _send_orch(t)))
        SFW.rotate(SI.FLAGS, time.time())
    except Exception as e: log(f"slack flags watch failed: {e}")
    try: sp.write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass

_imod = {"last": 0.0}
def _open_todos():
    """#3726: the open owner to-do steps as the last owner_todo tick saw them; None = unknown (none saved, or older than 20 min)."""
    try:
        import owner_todo
        return owner_todo.open_snapshot(time.time())
    except Exception: return None

def _console_listed():
    """#3726: the questions the console's Needs-you list shows, from the last good mirror pass; None = unknown (no pass yet, an old or a failed one, no console config)."""
    try:
        import console_mirror
        return console_mirror.listed_snapshot(time.time())
    except Exception: return None

_imod_lock = globals().get("_imod_lock") or threading.Lock()   # #4980: the slow write and the fast needs-you refresh never overwrite each other's fields

def fresh_card_tick():
    """#5060: a new merge-OK card is on the needs-you list within 2 minutes. A GitHub read (once a minute, 5 min apart after two failed ones in a row): needs_you_tick starts it in the background."""
    import console_mirror; console_mirror.fresh_pass()

def merged_todo_tick():
    """#5060: a merged PR closes its merge-click to-do within 2 minutes. A GitHub read (once a minute): needs_you_tick starts it in the background."""
    import owner_todo; owner_todo.merge_pass()

def needs_you_tick():
    """#4980: every fast pass, the needs-you part of inspector_mod.json (the console's listed cards + the open to-do steps) is rewritten from local files, so an answered
    or merged card leaves the needs-you tile and the console within a minute. The slow tail pass (inspector_mod_tick, 12-14 min) still writes the rest."""
    import modcache
    fast_bg("fresh_card_tick", fresh_card_tick)      # #5060: it reads GitHub, so never in this thread
    fast_bg("merged_todo_tick", merged_todo_tick)    # #5060: the same
    with _imod_lock: modcache.refresh(R.RUNS / "inspector_mod.json", time.time(), _console_listed(), modcache.todos_of(_open_todos()))

def inspector_mod_tick():
    """#948: every 2 min write .runs/inspector_mod.json (open owner questions, PRs waiting for the owner's OK) from the gh cache for the
    inspector's status line; the mod itself never calls gh (#911)."""
    if time.time() - _imod["last"] < 120: return
    _imod["last"] = time.time()
    import ghcache, modcache, owner_q
    c = ghcache.view()
    if not c: return
    try: qs = owner_q.open_list()
    except Exception: qs = None
    prs = c.get("prs") or []
    nums = {n for n in (modcache._issue(p) for p in prs) if n}
    waiting = modcache.waiting_for_owner(prs, review_passed(nums))
    with _imod_lock: modcache.write(R.RUNS / "inspector_mod.json", time.time(), None if qs is None else len(qs), waiting, qs=modcache.qs_of(qs), todos=modcache.todos_of(_open_todos()), console_qs=_console_listed())   # #1233: the board's questions; #3726: + the open to-do steps (one needs-you list)

def _windows_or_none():
    try: return windows()
    except Exception: return None   # #1802: no herdr window list = the board counts locks and lanes.json only

_bd = {"last": 0.0}
def nocard_send(text):
    """#5056: the missing owner cards are made first, then the alarm says what was done per issue."""
    import nocard_fix
    said = nocard_fix.handle(text)
    R.ghcache._TICK.cancel = None      # #5300: past its step limit this step may run no command: the card reads stay cut off, the alarm itself must still go
    if said: alarm("WAITS-NO-CARD", "board", said)      # #5953: '' = every card is held for the daily round

def names_alarm_send(text):
    """#2413: issue/PR titles missing from the board snapshot for over 30 min: the normal alarm path (deduped)."""
    if text.startswith("WAITS-NO-CARD"):      # #3727: for the orchestrator only; #5056: the cards are made first, the alarm says what was done per issue
        import alerts
        if alerts.due("WAITS-NO-CARD", "board"): fast_bg("nocard_fix", lambda: nocard_send(text))      # it reads GitHub: at most once per 15 min (the alarm's own clock), never in the fast thread
        return
    rule = "SPLIT-MISMATCH" if text.startswith("SPLIT MISMATCH") else "NAMES-MISSING"   # #2416: the board's split check uses the same path
    alarm(rule, "board", text)      # repeats follow the alert_repeat_minutes dedupe
def board_tick():
    """#1119: every minute (from the fast thread, #3747: the only writer; no longer between the other steps, #2786) write .runs/board.json (the factory herdr board reads only this file) from the local .runs files; no network."""
    if time.time() - _bd["last"] < 60: return
    _bd["last"] = time.time()
    sys.path.insert(0, str(R.ROOT / "tools" / "herdr" / "factory-board"))
    import board, importlib; importlib.reload(board)   # #1233: a watchdog started before a board.py update runs the new writer (reload_all covers tools/runner only)
    import owner_push
    board.write(R.RUNS, R.RUNS / "board.json", None, R.pid_alive, owner_push.send, windows=_windows_or_none(), alarm=names_alarm_send, view_log=log)   # #1362: a topic fed with --owner reaches him once per change, without asking. # #1233: held issue locks count as running tasks (cloud work has no lanes.json)

_merges = {"last": 0.0}
def merges_tick():
    """#851: every 5 min, from the gh cache: one `merged` event in stats.jsonl per merged PR of the last 7 days that has none yet (auto-merge, by hand)."""
    if time.time() - _merges["last"] < 300: return
    _merges["last"] = time.time()
    import stats, ghcache; importlib.reload(stats)
    c = ghcache.view()
    if not c: return
    new = stats.record_merges(c.get("prs") or [], days=7)
    if new: log(f"stats: {len(new)} merged event(s) recorded for PRs the runner did not merge: " + ", ".join(f"#{e['issue']} ({e['by']})" for e in new))

_ilimit = {"last": 0.0}
def interaction_limit_tick():
    """#829: hourly, read each public repo's interaction-limits expiry; alarm 14 days before (daily) or at once when gone."""
    if time.time() - _ilimit["last"] < 3600: return
    _ilimit["last"] = time.time()
    import interaction_limit; importlib.reload(interaction_limit); interaction_limit.tick(tell, log)

_xcap = {"last": 0.0}
def express_cap_tick():
    """#2475: every 10 min, express runs over X (express_lanes, #6440) go back to normal (comment, no owner question); over X for 2 h -> alarm; one daily line in the log."""
    if time.time() - _xcap["last"] < 600: return
    _xcap["last"] = time.time()
    import express_cap as X; importlib.reload(X)
    def down(n, c):
        R.gh("issue", "edit", str(n), "--remove-label", X.EXPRESS); R.gh("issue", "comment", str(n), "--body", c)
    X.tick(X._running(), downgrade=down, show_alarm=lambda t: alarm("SHOWSTOPPER", t[:40], t), alarm=lambda t: alarm("EXPRESS", "share", t), daily=lambda l: log("express daily: " + l))

_racc = {"last": 0.0}
def repo_access_tick():
    """#795: hourly, every plan repo reachable by the App, the Claude app and the cloud environment? One alarm per repo and change."""
    if time.time() - _racc["last"] < 3600: return
    _racc["last"] = time.time()
    import repo_access; importlib.reload(repo_access); repo_access.tick(tell, log)

_cwatch = {"last": 0.0}
def cutover_watch_tick():
    """#1380: hourly, the 24 hour watch after the cutover (#797): a failed item restarts the 24 hours and sends ONE alarm; idle until the flip starts it."""
    if time.time() - _cwatch["last"] < 3600: return
    _cwatch["last"] = time.time()
    import cutover_watch; importlib.reload(cutover_watch); cutover_watch.tick(tell, log)

_tr = {"last": 0.0}
def three_repos_tick():
    """#2011: every 10 min, the repo move (skill three-repos): a ready move issue that nobody started for 60 min -> ONE alarm per issue and hour (alerts.py dedupes). No model call."""
    if time.time() - _tr["last"] < 600: return
    _tr["last"] = time.time()
    import three_repos; importlib.reload(three_repos); three_repos.tick(alarm)

_gol = {"last": 0.0}
def deploy_go_tick():
    """#3364: hourly, the GO line before the deploy flip (tools/split/go_line.py): records GO / NO-GO since when; GO for 8 h with 3 mirrored merges -> ONE owner question (never while NO-GO, never a second). No model call."""
    if time.time() - _gol["last"] < 3600: return
    _gol["last"] = time.time()
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "split"))
        import go_line, cutover_watch, deploy_flip, mirror, repos, owner_q
        src = Path(R.ROOT) if hasattr(R, "ROOT") else Path(__file__).resolve().parent.parent.parent
        game = Path(R.CFG.get("game_checkout") or "")
        lag0 = (lambda: deploy_flip.mirror_lag0(src, game)) if str(game) not in ("", ".") and game.exists() else (lambda: False)
        go_line.tick(repos.INFRA, repos.GAME, lag0, deploy_flip.default_run, cutover_watch.run_check, owner_q.post,
                     lambda: any(q.get("window") == go_line.WINDOW for q in owner_q.open_list() or []), alarm=alarm)
    except Exception as e: log(f"deploy_go_tick: {e!r}")

_credw = {"last": 0.0}
def credit_watch_tick():
    """#1773: every 10 min, the credit review lane (#1460): two unread live reviews in a row, or no live review for 24 h while PRs were reviewed, #1952: five credit runs in a row ended error, or no credit spend for 6 h while work is due -> ONE owner alarm each; #5699: credit left this cycle and the lane off or idle here -> ONE per cycle. No model call."""
    if time.time() - _credw["last"] < 600: return
    _credw["last"] = time.time()
    import credit_watch, ghcache, owner_push, calendar; importlib.reload(credit_watch)
    def reviewed(since):
        closed = (ghcache.view() or {}).get("closed") or []
        return sum(1 for i in closed if (i.get("closedAt") or "")[:19] >= time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(since)))
    def behind():
        import credit_pace; return credit_pace.compute(R.CFG, R.RUNS, time.time()).get("status") == "behind"
    credit_watch.tick(time.time(), owner_push.send, R.CFG, runs=R.RUNS, reviewed=reviewed, log=log, behind=behind, phone=owner_push.phone_push)
    credit_watch.snapshot_tick(time.time(), owner_push.send, runs=R.RUNS, log=log)      # #1951: stale hand snapshot of the balance

def roy_push_tick():
    """#2281: every new open owner question is pushed to Roy as one FACTORY CONFIRM with a decision brief (roy_push.py); an unpushed card over 10 min raises one alarm."""
    import roy_push; importlib.reload(roy_push)
    if roy_push.tick() == -2: raise RuntimeError("roy push failed (see roy_push.log)")   # step() logs it once per hour (#445); GitHub unreadable (-1) is retried next tick

def trends_tick():
    """#155: hourly patterns over 24 h (repeated BLOCKED reasons, finish/fix rates); reloaded so merged fixes apply."""
    import trends; importlib.reload(trends); trends.tick(tell, log)

# ---------- #2803 (reopen): ~90 tail steps in one sequence added up to 200-300 s per loop ----------
_tail_ctx = {"rts": []}
TAIL_N = 4   # groups; each runs its steps one after the other in its own thread, never twice at once

def _tail_steps():
    rts = _tail_ctx["rts"]
    return list((("observer_tick", observer_tick), ("ai_observer_tick", ai_observer_tick), ("nightly_tick", nightly_tick),
                         ("parked_tick", parked_tick), ("due_tick", due_tick), ("garden_tick", garden_tick),   # #282 #241 #187
                         ("issues_stuck_tick", issues_stuck_tick), ("run_cap_tick", run_cap_tick), ("desks_tick", desks_tick), ("canary_tick", canary_tick),   # #280 #330
                         ("sync_tick", sync_tick), ("todo_tick", todo_tick), ("login_probe_tick", login_probe_tick), ("mirror_tick", mirror_tick), ("deploy_watch_tick", deploy_watch_tick), ("alarm_tick", alarm_tick), ("trends_tick", trends_tick), ("roy_push_tick", roy_push_tick), ("usage_tick", usage_tick), ("frozen_sample_tick", frozen_sample_tick), ("pace_tick", pace_tick), ("owner_task_tick", owner_task_tick), ("usage_alarm_tick", usage_alarm_tick), ("gov_agent_tick", gov_agent_tick), ("owner_run_tick", owner_run_tick), ("ramp_check_tick", ramp_check_tick), ("effort_trial_tick", effort_trial_tick), ("review_trial_tick", review_trial_tick), ("rule_trial_tick", rule_trial_tick), ("move_check_tick", move_check_tick), ("use_it_tick", use_it_tick), ("ci_gate_tick", ci_gate_tick), ("findwork_tick", findwork_tick), ("diag_close_tick", diag_close_tick), ("ticket_groom_tick", ticket_groom_tick), ("blockers_tick", blockers_tick), ("stuck_ladder_tick", stuck_ladder_tick), ("budget_watch_tick", budget_watch_tick), ("progress_alarm_tick", progress_alarm_tick), ("week_fill_tick", week_fill_tick), ("mission_tick", mission_tick), ("goal_tick", goal_tick), ("owner_order_tick", owner_order_tick), ("startable_tick", startable_tick), ("ask_ledger_tick", ask_ledger_tick), ("merges_tick", merges_tick), ("inspector_mod_tick", inspector_mod_tick), ("interaction_limit_tick", interaction_limit_tick), ("express_cap_tick", express_cap_tick), ("repo_access_tick", repo_access_tick), ("cutover_watch_tick", cutover_watch_tick), ("three_repos_tick", three_repos_tick), ("deploy_go_tick", deploy_go_tick), ("credit_watch_tick", credit_watch_tick), ("main_idle_tick", main_idle_tick), ("gap_check_tick", gap_check_tick), ("sos_tick", lambda: sos_tick(rts)), ("pool_wait_tick", pool_wait_tick), ("game_health_tick", game_health_tick), ("game_health_canary_tick", game_health_canary_tick), ("d1_meter_tick", d1_meter_tick), ("game_health_weekly_tick", game_health_weekly_tick), ("game_retro_tick", game_retro_tick), ("play_jobs_tick", play_jobs_tick), ("report_registry_tick", report_registry_tick), ("owner_weekly_tick", owner_weekly_tick), ("slack_bridge_tick", slack_bridge_tick),
                         ("lock_tick", lock_tick), ("review_gap_tick", review_gap_tick), ("main_only_carry_tick", main_only_carry_tick), ("merge_ok_sweep_tick", merge_ok_sweep_tick), ("orch_idle_tick", orch_idle_tick), ("mergegap_tick", mergegap_tick),
                         ("stall_alarm_tick", stall_alarm_tick), ("live_check_tick", live_check_tick), ("red_stale_tick", red_stale_tick), ("name_redo_tick", name_redo_tick), ("skeptic_tick", skeptic_tick), ("groom_tick", groom_tick), ("gh_copy_tick", gh_copy_tick)))

def _split_tail():
    steps = _tail_steps(); return [steps[i::TAIL_N] for i in range(TAIL_N)]
TAIL_GROUPS = _split_tail()

def _run_group(i):
    for name, fn in _split_tail()[i]: step(name, fn)

def run_tail():
    """#2803: start each tail group in its own thread (a group still running is not started again); the main loop does not wait."""
    for i in range(TAIL_N): bg_run(f"tail_{i}", _run_group, i)   # plain threads: only the inner steps have limits

# #2803: per-step time budget (step_budget.json, checked in CI by test_loop_time.py)
try: _BUDGET = json.loads((Path(__file__).parent / "step_budget.json").read_text(encoding="utf-8"))
except Exception: _BUDGET = {"default_s": 20, "steps": {}}
def budget_of(name): return _BUDGET.get("steps", {}).get(name, _BUDGET["default_s"])
def over_budget(): return sorted(((n, v) for n, v in _times.items() if v > budget_of(n)), key=lambda kv: -kv[1])

FAST_STEPS = (("lane_count_tick", lane_count_tick), ("needs_you_tick", needs_you_tick), ("board_tick", board_tick), ("tile_age_tick", tile_age_tick), ("board_check_tick", board_check_tick), ("console_views_kick", console_views_kick), ("jobq_kick", jobq_kick))   # #3747, #3748; #4980: needs_you before the board reads it

if __name__ == "__main__":
    __import__("israel_time").use_il_clock()      # #5688
    main()
