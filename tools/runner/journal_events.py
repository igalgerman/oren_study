#!/usr/bin/env python3
"""#2758 (epic 2756, part 2/5) Factory journal: the work lifecycle and the running workers, written to the ONE journal of factory_journal.py (#2757).
Pure code, no AI, no network, no gh, no D1: it reads files the runner already keeps (governor.json) and the counts the runner already computed, and writes the local
journal (so no D1 budget check applies here, #2623). Reuses the existing telemetry: it adds NO new poll, no new timer; it hangs on two calls that already run.

WHERE IT HANGS (both calls never raise into their caller):
  runner.stat(n, lane, event, ...)  -> on_stat(): the lifecycle of a task as journal events (source "runner")
        start -> work_started      (opens the next ATTEMPT of that task)
        waiting / parked / blocked / wait_save -> work_held (detail.reason = why, or "unknown" when the runner gave none)
        wait_resume -> work_resumed, worker_done -> work_finished, merged -> work_merged, ended -> work_ended
        every one has task=<issue> and detail.attempt (the n-th start of that task; 0 = intake, nothing started yet; "unknown" = the start was never seen: never guessed)
        and one correlation id per task (`task-<n>`), so the chain of one task is one filter.
  intake_trace.record(...)          -> intake(): work_intake (source "intake"), a request that became an issue (request id + label).
  lane_count.tick() (watchdog, every minute, ALREADY computes the working issues) -> record_workers() + record_lanes() (source "watchdog").

RUNNING WORKERS (record_workers): worker id `<local|cloud>-<task>[-a<attempt>]`, task id, attempt id, where (local or cloud), since / seen times. A worker appearing is a
`worker_up` event, one leaving a `worker_gone` event; a quiet minute writes NO event, it only refreshes `seen` in the state file `.runs/journal_state.json`.
workers_view(runs, now) is what the next parts read: state ok | stale (the list is older than 5 min: workers are NOT claimed as running) | unknown (poller down or no data:
an empty list then means unknown, not "nobody works"). One `workers_unknown` event when the list turns unknown, none while it stays so.

LANES (record_lanes): THREE separate values, never one derived from another:
  requested = what was asked: the owner's override (lanes N / fast = n_hi / save = 0.6 x n_week) else the governor's own formula figure (n_week, rounded); else unknown
  cap       = what is allowed: the governor's decision lanes (stop = 0), the same figure lane_count.allowed_of and the lane count line use
  actual    = how many workers really work now (the one count of lane_count.working)
each {value, state ok|stale|unknown, age_s}. A missing or unreadable governor.json = requested and cap UNKNOWN (value None, never 0); a governor decision older than 15 min =
STALE (last value kept, flagged); poller down = actual unknown. A `lanes_changed` event is written only when a value or a state changes.

INCIDENTS (#2759, part 3/5): incident_open(key, ...) / incident_action / incident_resolve write `incident_open`, `incident_owner`, `incident_action`, `incident_repeated`,
`incident_resolved` events under ONE correlation id `inc-<key>-<time>-<rand>`; the same key while open is a repeat (no second incident); state in journal_state.json "incidents".
Hooks: sos.tick (source "sos", owner orchestrator; actions task_sent / poller_killed / poller_restart_requested; resolved when SOS clears) and alerts.raise_alarm (source "alerts",
one action per REAL send; closed only as "quiet_24h" after a day without a repeat, swept on every incident_open, since alarms carry no clear signal; an open one shows no resolution, never an invented one).

MORE EVENTS (#2895, every one through `note`, never raises, neutral text only: ids, counts, short words, never a message text, a question text or an answer):
  review_done (review_log.record: every review, re-review and approver run: pr, head, kind, verdict, model, effort), test_result (stat test_pass / test_fail / test_skip),
  ci_result (the CI of a PR at the merge step: green / red / timeout / failed + the round), owner_question (owner_q.post: window, key), owner_answer (qwin.answer, #3399: ONE per recorded answer, detail {key, via}; owner_q.answers_tick:
  how many new reply comments, detail {count}), restarted (a control session, the watchdog or the poller restarted: what, name, rc), dot_request (dot_request.request: key, class, kind, result),
  message_sent / message_failed (runner.hc `send`: target + ok; failed = the message did not reach a live session, so it woke nothing), pr_merged (journal_merges.py: every
  PR GitHub merged, from GitHub itself) and work_merged also when GitHub or the owner merged it (runner `Ended` path, `on_merged`).

Nothing is ever filled in backwards: an unknown stays unknown until a real reading replaces it. Privacy (#786): ids, counts and a short reason only; the journal writer refuses
anything that looks like a prompt, credential or personal data, and a refused reason is stored as `withheld`.
  python3 tools/runner/journal_events.py workers|lanes|incidents   (prints the view as JSON, read only)
  python3 tools/runner/journal_events.py status | task <n>   (#3449: what the factory does now / what happened to task n; snapshot + journal only)
  python3 tools/runner/journal_events.py prs   (#3448: approved PRs not merged, one line each; reads only the merge-gap snapshot)"""
import atomic_io as AW
import json, os, sys, time, uuid
import pc_down as PD
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import factory_journal as J
from usage_monitor import RUN_ROLE      # #2051 the events that end a run
import run_facts as RF      # #4086
PLAN_KEYS = ("plan_week_before", "plan_week_after", "plan_5h_before", "plan_5h_after")      # the plan percent around a run
try: import fcntl
except ImportError: fcntl = None

WORKERS_STALE_S = 300            # a worker list older than this is stale (lane_count.WORKING_MAX_AGE_S)
LANES_STALE_S = 300              # the actual count
GOV_STALE_S = RF.GOV_STALE_S      # one number, defined in run_facts.py
STATE = "journal_state.json"
HOLDS = {"waiting": ("info", "why"), "parked": ("warn", "why"), "blocked": ("warn", "why"), "wait_save": ("info", "wait")}
LIFE = {"start": "work_started", "worker_done": "work_finished", "merged": "work_merged", "ended": "work_ended", "wait_resume": "work_resumed"}

def _runs(runs): return Path(runs) if runs else J.runs_dir()
def _task(n): return f"task-{n}"

# ---------------------------------------------------------------- the small state file (attempts, workers, lanes)
def _load(runs):
    try: d = json.loads((_runs(runs) / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return d if isinstance(d, dict) else {}

def _update(runs, fn):
    """Read-modify-write the state under an exclusive lock; fn(state) -> result. The journal append happens AFTER (never inside the lock)."""
    d = _runs(runs); d.mkdir(parents=True, exist_ok=True)
    fh = open(d / "journal_state.lock", "a+b")
    try:
        if fcntl: fcntl.flock(fh, fcntl.LOCK_EX)
        else:
            import msvcrt
            while True:
                try: fh.seek(0); msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1); break
                except OSError: time.sleep(0.05)
        st = _load(runs); out = fn(st)
        AW.write_text(d / STATE, json.dumps(st, separators=(",", ":")))
        return out
    finally: fh.close()

def _num(x): return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None

# ---------------------------------------------------------------- writing one event (a refused detail never breaks the caller)
def _emit(runs, source, event, severity="info", worker=None, task=None, detail=None, ts=None):
    """Append through the one writer. A Refused (looks private / too long) retries with the reason withheld, then with ids only; never raises."""
    detail = {k: v for k, v in (detail or {}).items()}
    for step in range(3):
        try:
            return J.append(source=source, event=event, severity=severity, worker=worker, task=task, correlation_id=_task(task) if task is not None else None,
                            detail=detail, ts=ts, runs=runs)
        except J.Refused:
            if step == 0 and "reason" in detail: detail["reason"] = "withheld"
            else: detail = {k: v for k, v in detail.items() if k in ("attempt", "reason")}
        except Exception: return None
    return None

def _short(v, n=60):
    if isinstance(v, bool) or v is None: return v
    if isinstance(v, (int, float)): return v
    return " ".join(str(v).split())[:n]

# ---------------------------------------------------------------- the lifecycle of a task
def on_stat(runs, n, lane, event, extra=None, now=None):
    """runner.stat() calls this for every stat event; only the lifecycle ones are journalled. Never raises."""
    try:
        if not isinstance(n, int) or isinstance(n, bool) or n <= 0: return None
        extra = extra or {}
        ts = time.time() if now is None else now
        if event in RUN_ROLE and extra.get("role"):      # #4086 one run_usage event per run line (stat() always adds the role): harness, model, effort and the usage of that run; unknown stays the word unknown
            att = _update(runs, lambda st: (st.get("attempts") or {}).get(str(n), "unknown"))
            _emit(runs, "runner", "run_usage", "info", task=n, ts=ts, detail={"attempt": att, "role": _short(extra["role"], 12), "harness": _short(extra.get("harness") or "unknown", 12),
                  "model": _short(extra.get("model") or "unknown", RF.MODEL_MAX), "effort": _short(extra.get("effort") or "unknown", 12), **RF.usage_fields(extra),
                  **{k: (_num(extra.get(k)) if _num(extra.get(k)) is not None else "unknown") for k in PLAN_KEYS}})
        if event in HOLDS:
            sev, key = HOLDS[event]
            why = _short(extra.get(key)) if extra.get(key) else ""
            reason = why if why else ("unknown" if event != "wait_save" else "unknown")
            if event == "wait_save" and why: reason = f"waits for {why}"[:60]
            att = _update(runs, lambda st: (st.get("attempts") or {}).get(str(n), "unknown"))
            return _emit(runs, "runner", "work_held", sev, task=n, ts=ts, detail={"attempt": att, "reason": reason, "step": event, "lane": _short(lane or "")})
        if event in ("test_pass", "test_fail", "test_skip"):
            att = _update(runs, lambda st: (st.get("attempts") or {}).get(str(n), "unknown"))
            return _emit(runs, "runner", "test_result", "warn" if event == "test_fail" else "info", task=n, ts=ts,
                         detail={"attempt": att, "result": event[5:], **({"level": _short(extra["level"], 8)} if extra.get("level") else {})})
        if event not in LIFE: return None
        if event == "start":
            def bump(st):
                a = st.setdefault("attempts", {}); a[str(n)] = int(a.get(str(n), 0)) + 1; return a[str(n)]
            att = _update(runs, bump)
        else: att = _update(runs, lambda st: (st.get("attempts") or {}).get(str(n), "unknown"))
        d = {"attempt": att}
        if lane: d["lane"] = _short(lane, 20)
        keys = {"start": ("where", "harness", "model", "effort", "cause"), "worker_done": ("where",), "merged": ("by", "lines", "files", "est"), "ended": ("cause",),
                "wait_resume": ("wait", "step")}[event]
        for k in keys:
            if extra.get(k) is not None: d[k] = _short(extra[k])
        return _emit(runs, "runner", LIFE[event], "info", task=n, ts=ts, detail=d)
    except Exception: return None

def note(runs, source, event, severity="info", task=None, worker=None, detail=None, ts=None):
    """ONE neutral event through the one writer (never raises; a refused detail is stored with ids only). task -> correlation id `task-<n>`. -> the event or None."""
    try:
        d = {k: _short(v, 100) for k, v in (detail or {}).items() if v is not None}
        return _emit(runs, source, event, severity, worker=worker, task=int(task) if isinstance(task, int) and not isinstance(task, bool) else None, detail=d or None,
                     ts=time.time() if ts is None else ts)
    except Exception: return None

ONCE_KEEP_S = 7 * 86400      # #3513: how long a note_once key is remembered (a failure still there a week later is written again)

def note_once(runs, source, event, key, detail=None, severity="info", ts=None):
    """#3513: ONE neutral event per `key` (a failure seen again on later loops adds nothing; state `once` in journal_state.json, kept ONCE_KEEP_S).
    For the removed alarms whose history is kept (REVIEW-GAP, LIVE-BUILD): nothing is sent, only this record. -> the event, or None (a repeat, or an error; never raises)."""
    try:
        now = time.time() if ts is None else ts
        def fn(st):
            once = {k: t for k, t in (st.get("once") or {}).items() if now - (_num(t) or 0) < ONCE_KEEP_S}
            new = str(key) not in once
            if new: once[str(key)] = now
            st["once"] = once
            return new
        if not _update(runs, fn): return None
        return note(runs, source, event, severity, detail=detail, ts=now)
    except Exception: return None

def on_review(runs, pr, head, model, effort, kind, verdict, now=None, task=None):
    """review_log.record -> a review (or re-review, or approver run) finished. verdict pass|notes|purple|fix|approve|reject|''."""
    sev = "warn" if verdict in ("fix", "reject") else "info"
    return note(runs, "review", "review_done", sev, task=task, detail={"pr": pr, "head": (head or "")[:12], "kind": kind, "verdict": verdict or "none", "model": model, "effort": effort}, ts=now)

def on_ci(runs, n, rc, rnd=None, now=None):
    """The CI of the PR of task n at the merge step: rc 0 green (merged), 6 red, 5 timeout / push rejected, 2 conflict, anything else failed."""
    res = {0: "green", 6: "red", 5: "timeout", 2: "conflict"}.get(rc, "failed")
    return note(runs, "runner", "ci_result", "info" if res == "green" else "warn", task=n, detail={"result": res, "rc": rc, "round": rnd}, ts=now)

def on_merged(runs, n, by="github", now=None):
    """A task whose PR was merged by GitHub itself (auto-merge) or by someone else: the runner never ran its own merge step (the `Ended` path)."""
    return on_stat(runs, n, "", "merged", {"by": by}, now=now)

def on_owner_question(runs, window, key=None, now=None):
    return note(runs, "owner_q", "owner_question", detail={"window": window, "key": key}, ts=now)

def on_owner_answer(runs, key, via, now=None):
    """#3399: ONE `owner_answer` event per recorded answer: the question key and the channel (console | chat-card | inspector-chat ...) only, never the answer text."""
    return note(runs, "owner_q", "owner_answer", detail={"key": key, "via": via or ""}, ts=now)

def on_owner_answers(runs, count, now=None):
    return note(runs, "owner_q", "owner_answer", detail={"count": count}, ts=now)

def on_restart(runs, what, name=None, rc=None, why=None, now=None):
    """A control session, the watchdog or the poller was restarted (rc != 0 = the start failed: error)."""
    return note(runs, "watchdog", "restarted", "error" if rc not in (None, 0) else "info", detail={"what": what, "name": name, "rc": rc, "why": why}, ts=now)

def on_poller(runs, what, pid, reason, now=None):
    """#3082 the lanes poller ended (what = exit) or was replaced by one on new code (what = replaced): ONE event with source `lanes`, the time and the reason."""
    return note(runs, "lanes", "poller_" + what, "info", detail={"pid": pid, "reason": reason}, ts=now)

def on_dot_request(runs, key, cls, kind, result, now=None):
    return note(runs, "dot", "dot_request", "warn" if result in ("blocked", "refused") else "info", detail={"key": key, "cls": cls, "kind": kind or "decision", "result": result}, ts=now)

def on_message(runs, target, rc, now=None):
    """runner.hc('send', target, ...): rc 0 = delivered to a live session; else the wake did not happen (the session is stopped or herdr did not answer)."""
    return note(runs, "messages", "message_sent" if rc == 0 else "message_failed", "info" if rc == 0 else "warn", detail={"target": target, "rc": rc}, ts=now)

def intake(runs, issue, request_id=None, label=None, now=None):
    """A request became an issue (intake_trace.record). Attempt 0 = nothing started yet. Never raises."""
    try:
        d = {"attempt": 0}
        if request_id: d["request"] = _short(request_id)
        if label: d["label"] = _short(label, 40)
        return _emit(runs, "intake", "work_intake", "info", task=int(issue), ts=time.time() if now is None else now, detail=d)
    except Exception: return None

# ---------------------------------------------------------------- running workers
def _worker_id(where, n, attempt): return f"{where}-{n}" + (f"-a{attempt}" if isinstance(attempt, int) else "")

def record_workers(runs, now, nums, cloud=(), now_known=True, queued=()):
    """The minute step (lane_count.tick): `nums` = the issue numbers of the working lanes, `cloud` = which of them are cloud workers; nums None / now_known False = the
    poller is down (unknown). Events only on a change; a quiet minute refreshes `seen`. Never raises."""
    try:
        todo = []
        def step(st):
            w = st.get("workers") if isinstance(st.get("workers"), dict) else {}
            items = w.get("items") if isinstance(w.get("items"), dict) else {}
            att = st.get("attempts") or {}
            if nums is None or not now_known:
                if w.get("known", False): todo.append(("workers_unknown", "warn", None, None, {}))
                st["workers"] = {"at": now, "known": False, "items": items}; return
            new = {}
            qs = set(queued or ())
            for n in nums:
                where = "cloud" if n in set(cloud or ()) else "local"; a = att.get(str(n), "unknown"); old = items.get(str(n)); q = n in qs     # #3082: a queued pick is not a running worker
                if old and old.get("where") == where and old.get("attempt") == a and bool(old.get("queued")) == q: new[str(n)] = {**old, "seen": now}; continue
                if old and not old.get("queued"): todo.append(("worker_gone", "info", n, old, {}))
                new[str(n)] = {"where": where, "attempt": a, "since": now, "seen": now, **({"queued": True} if q else {})}
                todo.append(("worker_queued" if q else "worker_up", "info", n, new[str(n)], {}))
            was_known = w.get("known", True)
            for k, old in items.items():          # a worker that left while the poller was down still ends: marked, no time guessed (#2758 review)
                if k not in new and old.get("queued"): continue          # a queued pick that left was never running: no worker_gone
                if k not in new: todo.append(("worker_gone", "info", int(k), old, {} if was_known else {"reason": "gone while unknown"}))
            st["workers"] = {"at": now, "known": True, "items": new}
        _update(runs, step)
        for ev, sev, n, it, more in todo:
            if n is None: _emit(runs, "watchdog", ev, sev, ts=now, detail={"reason": "poller down"}); continue
            _emit(runs, "watchdog", ev, sev, worker=_worker_id(it["where"], n, it["attempt"]), task=n, ts=now, detail={"where": it["where"], "attempt": it["attempt"], **more})
    except Exception: return None

def workers_view(runs, now=None):
    """-> {state ok|stale|unknown, age_s, workers:[{worker, task, attempt, where, since, seen_age_s, stale?}]}. Unknown = no data, damaged file or poller down."""
    now = time.time() if now is None else now
    try:
        w = _load(runs).get("workers")
        at = _num((w or {}).get("at"))
        if not isinstance(w, dict) or at is None: return {"state": "unknown", "age_s": None, "workers": []}
        age = max(0, int(now - at))
        if not w.get("known", False): return {"state": "unknown", "age_s": age, "workers": []}
        stale = age > WORKERS_STALE_S; out = []
        for k, it in sorted((w.get("items") or {}).items(), key=lambda kv: int(kv[0])):
            r = {"worker": _worker_id(it.get("where"), int(k), it.get("attempt")), "task": int(k), "attempt": it.get("attempt"), "where": it.get("where"),
                 "since": it.get("since"), "seen_age_s": max(0, int(now - (_num(it.get("seen")) or at)))}
            if it.get("queued"): r["queued"] = True
            if stale: r["stale"] = True
            out.append(r)
        return {"state": "stale" if stale else "ok", "age_s": age, "workers": out}
    except Exception: return {"state": "unknown", "age_s": None, "workers": []}

# ---------------------------------------------------------------- requested / cap / actual
def _gov(runs, now):
    """-> (governor dict or None, its time or None). None = missing or unreadable: unknown, never {} (that would read as cap 0)."""
    p = _runs(runs) / "governor.json"
    try:
        g = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(g, dict): return None, None
        at = _num(g.get("now"))
        return g, (at if at is not None else p.stat().st_mtime)
    except (OSError, ValueError): return None, None

def requested_of(g):
    """What was asked (None = unknown): the owner's override, else the governor's formula figure. Never negative (#2910: over the week's budget
    n_week is below 0, and the console refuses the whole push). Pure."""
    n = _asked(g)
    return None if n is None else max(0, n)

def _asked(g):
    o = g.get("override") if isinstance(g.get("override"), dict) else {}
    mode, nw, hi = o.get("mode"), _num(g.get("n_week")), _num(g.get("n_hi"))
    if mode == "lanes" and _num(o.get("n")) is not None: return int(o["n"])
    if mode == "fast" and hi is not None: return int(hi)
    if mode == "save" and nw is not None: return int(round(0.6 * nw))
    return int(round(nw)) if nw is not None else None

def _item(value, src_at, now, limit):
    if value is None or src_at is None: return {"value": None, "state": "unknown", "age_s": None, "src_at": None}
    age = max(0, int(now - src_at))
    return {"value": value, "state": "stale" if age > limit else "ok", "age_s": age, "src_at": src_at}

def record_lanes(runs, now, nums):
    """The minute step: requested, cap and actual as three separate values; `nums` None = actual unknown. One `lanes_changed` event when a value or state changes. Never raises."""
    try:
        g, gat = _gov(runs, now)
        req = _item(requested_of(g) if g else None, gat, now, GOV_STALE_S)
        if g is None or (not g.get("stop") and _num(g.get("lanes")) is None): capv = None
        else: capv = 0 if g.get("stop") else int(g["lanes"])
        cap = _item(capv, gat, now, GOV_STALE_S)
        act = _item(None if nums is None else len(nums), None if nums is None else now, now, LANES_STALE_S)
        rec = {"at": now, "requested": req, "cap": cap, "actual": act}
        changed = []
        def step(st):
            old = st.get("lanes") if isinstance(st.get("lanes"), dict) else {}
            sig = lambda r: [(r.get(k) or {}).get("value") for k in ("requested", "cap", "actual")] + [(r.get(k) or {}).get("state") for k in ("requested", "cap", "actual")]
            if sig(old) != sig(rec): changed.append(True)
            st["lanes"] = rec
        _update(runs, step)
        if changed:
            ok = all(rec[k]["state"] == "ok" for k in ("requested", "cap", "actual"))
            d = {}
            for k in ("requested", "cap", "actual"): d[k] = rec[k]["value"]; d[k + "_state"] = rec[k]["state"]
            _emit(runs, "watchdog", "lanes_changed", "info" if ok else "warn", ts=now, detail=d)
    except Exception: return None

def lanes_view(runs, now=None):
    """-> {at, requested, cap, actual}, each {value, state ok|stale|unknown, age_s}; a writer that stopped makes every known value stale."""
    now = time.time() if now is None else now
    unk = {"value": None, "state": "unknown", "age_s": None}
    try:
        l = _load(runs).get("lanes")
        if not isinstance(l, dict): return {"at": None, "requested": dict(unk), "cap": dict(unk), "actual": dict(unk)}
        out = {"at": l.get("at")}
        for k, lim in (("requested", GOV_STALE_S), ("cap", GOV_STALE_S), ("actual", LANES_STALE_S)):
            it = l.get(k) if isinstance(l.get(k), dict) else {}
            r = _item(it.get("value") if it.get("state") != "unknown" else None, _num(it.get("src_at")), now, lim); r.pop("src_at"); out[k] = r
        return out
    except Exception: return {"at": None, "requested": dict(unk), "cap": dict(unk), "actual": dict(unk)}

# ---------------------------------------------------------------- incidents and SOS (#2759)
QUIET_S = 86400                  # an alarm incident with no repeat for this long is closed as "quiet_24h" by the next alarm of its key

def _key(k):
    """A short id-safe key; a long one keeps its first 31 characters + a hash of the whole, so two long keys never merge."""
    import re, hashlib
    s = re.sub(r"[^A-Za-z0-9_.:#-]+", "-", str(k or "")).strip("-") or "x"
    return s if len(s) <= 40 else s[:31] + "-" + hashlib.sha1(str(k).encode("utf-8", "replace")).hexdigest()[:8]

CAUSES = ("merge", "restart", "lane_freed", "owner", "no_ready_work")      # #3082 what ended an incident; anything else is stored as `unknown`

def _closed(cur, resolution, ts, cause=None):
    """The ONE detail of an `incident_resolved` event (how it ended, WHAT ended it, how long it was open, how many repeats were recorded)."""
    return {"kind": cur["kind"], "resolution": _short(resolution, 60), "cause": cause if cause in CAUSES else "unknown", "open_min": int(max(0, ts - cur["opened"]) / 60), "repeats": cur.get("repeats", 0)}

def incident_open(runs, key, kind, source, owner, now, severity="warn", reason=None, rule=None, event_on_repeat=True):
    """An alarm or SOS fired. The SAME key while its incident is open is a repeat of it (one `incident_repeated` when `event_on_repeat`, never a second open). A new incident
    writes `incident_open` + `incident_owner`; every event of it carries one correlation id `inc-<key>-<time>-<rand>`. Alarm incidents have no clear end signal, so every call
    first closes each ALARM incident silent for QUIET_S as `quiet_24h`, stamped at its last alarm (nothing was heard since, no other cause is claimed): one-off subjects
    (`STUCK run-7`) never repeat and would stay open forever, and the state stays bounded. An SOS is closed only by incident_resolve. -> (correlation id, is_new) or None (never raises)."""
    try:
        k = _key(key); todo = []
        def step(st):
            inc = st.setdefault("incidents", {}); st.pop("incident_n", None)
            for kk, it in list(inc.items()):
                last = _num(it.get("last")) or _num(it.get("opened")) or now
                if it.get("kind") == "alarm" and now - last > QUIET_S:
                    inc.pop(kk); todo.append(("resolved", it, _closed(it, "quiet_24h", last), last))
            cur = inc.get(k)
            if cur:
                cur["last"] = now
                if event_on_repeat:
                    cur["repeats"] = int(cur.get("repeats") or 0) + 1; todo.append(("repeated", cur, {"repeats": cur["repeats"]}, now))
                return cur["cid"], False
            cid = f"inc-{k}-{int(now):x}-{uuid.uuid4().hex[:4]}"[:64]
            inc[k] = {"cid": cid, "kind": _short(kind, 20), "source": _short(source, 30), "owner": _short(owner, 30), "opened": now, "last": now, "repeats": 0}
            todo.append(("open", inc[k], {}, now)); return cid, True
        res = _update(runs, step)
        for what, it, more, ts in todo:
            if what == "resolved": _emit_inc(runs, it["source"], "incident_resolved", "info", it["cid"], ts, more); continue
            d = {"kind": it["kind"], **more}
            if what == "open":
                if reason: d["reason"] = _short(reason, 120)
                if rule: d["rule"] = _short(rule, 40)
                _emit_inc(runs, it["source"], "incident_open", severity, it["cid"], ts, d)
                _emit_inc(runs, it["source"], "incident_owner", "info", it["cid"], ts, {"kind": it["kind"], "owner": it["owner"]})
            else: _emit_inc(runs, it["source"], "incident_repeated", "info", it["cid"], ts, d)
        return res
    except Exception: return None

def _emit_inc(runs, source, event, severity, cid, ts, detail):
    """One incident event through the one writer; a refused detail is retried with the reason withheld, then with kind and owner only (3 tries); never raises."""
    for step in range(3):
        try: return J.append(source=source, event=event, severity=severity, correlation_id=cid, detail=detail, ts=ts, runs=runs)
        except J.Refused:
            if step == 0 and "reason" in detail: detail = {**detail, "reason": "withheld"}
            else: detail = {k: v for k, v in detail.items() if k in ("kind", "owner")}
        except Exception: return None
    return None

def incident_action(runs, key, action, now, detail=None):
    """An action taken for an OPEN incident (restart, task sent, alarm routed). Nothing is written for an incident that is not open. -> correlation id or None."""
    try:
        cur = (_load(runs).get("incidents") or {}).get(_key(key))
        if not isinstance(cur, dict): return None
        d = {"action": _short(action, 40), **{k: _short(v) for k, v in (detail or {}).items()}}
        _emit_inc(runs, cur["source"], "incident_action", "info", cur["cid"], now, d)
        return cur["cid"]
    except Exception: return None

def incident_resolve(runs, key, resolution, now, cause=None):
    """The incident is over (how: `resolution`). Writes `incident_resolved` with how long it was open and closes it. Nothing for an incident that is not open. -> correlation id or None."""
    try:
        k = _key(key); got = []
        def step(st):
            cur = (st.get("incidents") or {}).pop(k, None)
            if isinstance(cur, dict): got.append(cur)
        _update(runs, step)
        if not got: return None
        cur = got[0]
        _emit_inc(runs, cur["source"], "incident_resolved", "info", cur["cid"], now, _closed(cur, resolution, now, cause))
        return cur["cid"]
    except Exception: return None

def incidents_view(runs, now=None):
    """-> {open: [{key, correlation_id, kind, owner, source, opened, last_age_s, repeats}]}; only what was recorded (no resolution is guessed for an open one)."""
    now = time.time() if now is None else now
    try:
        out = []
        for k, it in sorted((_load(runs).get("incidents") or {}).items()):
            if isinstance(it, dict): out.append({"key": k, "correlation_id": it.get("cid"), "kind": it.get("kind"), "owner": it.get("owner"), "source": it.get("source"),
                                                 "opened": it.get("opened"), "last_age_s": max(0, int(now - (_num(it.get("last")) or now))), "repeats": it.get("repeats", 0)})
        return {"open": out}
    except Exception: return {"open": []}

# ---------------------------------------------------------------- #3402: one `sample` event every 5 minutes (the timeline of #3313 reads these, nothing else)
SAMPLE_FIELDS = ("workers", "allowed", "can_start", "waits_you", "open_blocked", "prs", "merged", "problems", "express", "owner")      # #6596: open_blocked = tasks with an open blocker; old samples' `blocked` (the label count) is never read
# #4104: express / owner = how many of `workers` are express (express, P0, fast-path) / the owner's own (owner-worker, owner-now, manual)
SAMPLE_WHY = {"poller down": "poller", "no ready work": "none ready", "cloud starts paused": "paused", "CI gate": "ci gate", "day limit used": "day limit", "lanes free, nothing started": "no start", "lanes free:": "partly idle", "governor": "governor"}      # #3373: "lanes free, nothing started" = idle_kind A (code "no start"): the governor allowed lanes, so it is never the word

WHY_WORDS = ("poller", "none ready", "paused", "ci gate", "day limit", "no start", "partly idle", "start refused", "hand workers", "budget zero", "pc load", "disk", "dead sessions", "pass stale")      # #5068: the words that ARE a reason (each has a text on the console, test_board_check.py); 'governor' and 'unknown' are none

def why_kind(why):
    """#3402: the plain limiting factor (lane_count.factor) as ONE short id; anything else = unknown.
    #5068: a free lane says WHICH cause its blocker names: a GitHub read that was refused is a GitHub read gap ("poller"), not "nothing started"."""
    w = str(why or "")
    if w.startswith("governor: budget zero"): return "budget zero"
    if w.startswith("lanes free"):
        if "GitHub read refused" in w: return "poller"
        if "hand-started worker" in w: return "hand workers"
        if " refused: " in w: return "start refused"
    for k, v in SAMPLE_WHY.items():
        if w.startswith(k): return v
    return "unknown"

PASS_WHY = {"NO-READY": "none ready", "CLOUD-PAUSE": "paused", "GH-REFUSED": "poller", "TIME-LIMIT": "no start", "NO-START": "no start", "PC-LOAD": "pc load", "DISK": "disk", "DEAD-SESSIONS": "dead sessions",
            "PR-WAIT": "start refused", "START-GATE": "start refused", "START-GUARD": "start refused", "STALE-SESSION": "start refused", "SAME-FILE": "start refused", "CORE-FULL": "start refused", "CI-QUEUE": "ci gate"}      # #5061 the runner pass's own reason code (reason.py) -> a word of WHY_WORDS

def why_of_pass(kind, runs, now):
    """#5061 a missing-worker sample whose lane factor names no cause ('governor', 'unknown') takes the reason the last runner pass saved (.runs/pass.json, reason.saved);
    no fresh pass at all is itself the cause ('pass stale'). Any other kind stays. Never raises."""
    if kind not in ("governor", "unknown"): return kind
    try:
        import reason
        code = reason.saved(runs, now)[0]
        if code in PASS_WHY: return PASS_WHY[code]
        age = reason.age_s(runs, now)
        return "pass stale" if age is None or age > reason.MAX_AGE_S else kind
    except Exception: return kind

def record_sample(runs, now, why="unknown", **vals):
    """#3402: ONE `sample` event: workers, allowed, can_start, waits_you, open_blocked, prs, merged (since the last sample), problems, why. A count that is not known is the word
    `unknown` (never the last value, never 0). Counts and one short id only. Never raises. -> the event or None."""
    d = {k: (v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else "unknown") for k, v in ((k, vals.get(k)) for k in SAMPLE_FIELDS)}
    d["why"] = _short(why, 20)
    return _emit(runs, "watchdog", "sample", "info", ts=now, detail=d)

def merged_between(runs, since, now):
    """#3402: PRs GitHub merged after `since` up to `now` (the journal's own pr_merged events)."""
    try: return len([e for e in J.read(since=since, runs=_runs(runs), event="pr_merged") if since < e["ts"] <= now])
    except Exception: return None

def buckets(runs, now, span_s, step_s):
    """#3402: the samples of the last span_s seconds in step_s buckets, oldest first, the newest bucket ends at `now`. One bucket = [most workers, allowed, can start, blocked,
    merges, problem flag 0|1, unknown flag 0|1, #3407 most waiting for you, the `why` word of the LAST sample]. A bucket with no sample is [None x6, 1] (PC off = no data;
    nothing is filled in backwards); a value that was unknown in every sample of the bucket is None; the unknown flag is 1 when any sample of the bucket had an unknown count."""
    n = int(span_s // step_s); last = int(now // step_s); first = last - n + 1
    acc = [{"w": [], "a": [], "r": [], "b": [], "m": [], "y": [], "why": None, "p": 0, "u": 0, "n": 0} for _ in range(n)]
    try: evs = J.read(since=first * step_s, until=(last + 1) * step_s, runs=_runs(runs), event="sample")
    except Exception: evs = []
    for e in evs:
        i = int(e["ts"] // step_s) - first
        if not 0 <= i < n: continue
        d = e.get("detail") or {}; a = acc[i]; a["n"] += 1
        for k, f in (("w", "workers"), ("a", "allowed"), ("r", "can_start"), ("b", "open_blocked"), ("m", "merged"), ("y", "waits_you")):
            v = d.get(f)
            if isinstance(v, int) and not isinstance(v, bool): a[k].append(v)
            else: a["u"] = 1
        if isinstance(d.get("why"), str) and d["why"]: a["why"] = d["why"][:20]            # #3407 events come oldest first: the last sample's word stays
        pr = d.get("problems")
        if isinstance(pr, int) and not isinstance(pr, bool): a["p"] = int(a["p"] or pr > 0)
        else: a["u"] = 1
    out = []
    for a in acc:
        if not a["n"]: out.append([None] * 6 + [1]); continue      # no sample: the short 7-value form (a whole week of them must stay small)
        out.append([max(a["w"]) if a["w"] else None, max(a["a"]) if a["a"] else None, max(a["r"]) if a["r"] else None, max(a["b"]) if a["b"] else None,
                    sum(a["m"]) if a["m"] else None, a["p"], a["u"], max(a["y"]) if a["y"] else None, a["why"]])
    return out

# ---------------------------------------------------------------- #3448: the approved PRs that are not merged (what the merge-gap tick saved)
PRS_STALE_S = 900                # a snapshot older than this is "unknown", never an empty list

def _clock(t):
    import israel_time; return israel_time.fmt(t)

def _wait(s):
    m = int(max(0, s) // 60)
    return f"{m // 60}h{m % 60:02d}" if m >= 60 else f"{m}min"

def prs_lines(runs=None, now=None):
    """The lines `prs` prints; reads ONLY .runs/mergegap_prs.json (written by mergegap.tick every 5 min), no GitHub call."""
    now = time.time() if now is None else now
    try: d = json.loads((_runs(runs) / "mergegap_prs.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): d = None
    at = _num(d.get("at")) if isinstance(d, dict) else None
    if at is None or not isinstance(d.get("rows"), list): return ["unknown (the merge-gap tick has saved nothing yet)"]
    if now - at > PRS_STALE_S: return [f"unknown since {_clock(at)} (the merge-gap tick saved nothing newer)"]
    rows = [r for r in d["rows"] if isinstance(r, dict)]
    if not rows: return [f"no approved PR is open (as of {_clock(at)})"]
    return [f"PR #{r.get('pr')} | issue #{r.get('n')} | waits {_wait(PD.up_age(_num(r.get('since')) or now, now, PD.load(runs)))} | {r.get('reason')} | acts: {r.get('who')}" for r in rows]

# ---- #3449: `status` = what the factory is doing now, `task <n>` = what happened to one task. Both read ONLY the #3397 snapshot (.runs/board.json), the journal and
# the merge-gap file: no GitHub call, no model, no own count (the numbers are the snapshot's).
STATUS_STALE_S = 900             # a snapshot older than this is "unknown since <time>"
PROBLEM_WINDOW_S = 2 * 3600
MERGE_WINDOW_S = 3 * 3600

def _snapshot(runs, now):
    """-> (board dict or None, the 'unknown ...' line when it is missing or old)."""
    try: d = json.loads((_runs(runs) / "board.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): d = None
    at = _num(d.get("at")) if isinstance(d, dict) else None
    if at is None: return None, "unknown: no factory snapshot yet (board.json is missing)"
    if now - at > STATUS_STALE_S: return None, f"unknown since {_clock(at)}: the factory snapshot is older than {STATUS_STALE_S // 60} min"
    return d, None

def _n(v): return "unknown" if v is None else v

def status_lines(runs=None, now=None):
    now = time.time() if now is None else now
    b, bad = _snapshot(runs, now)
    if b is None: return [bad]
    c = b.get("counts") or {}; w = (b.get("work") or {}).get("parts") or {}      # #5313: the parts; work.blocked itself is a plain count
    out = [f"factory at {_clock(b['at'])} (snapshot)",
           f"working {_n(c.get('working'))} / allowed {_n(c.get('allowed'))} / can start {_n(c.get('can_start'))}"]
    for t in b.get("tiles") or []:
        if isinstance(t, dict) and t.get("key") == "workers" and t.get("why"): out.append(f"why: {t['why']}")
    for k, label in (("blocked", "blocked"), ("waits_for_you", "waits for the owner")):
        p = w.get(k) or {}
        if p.get("n"):
            why = "; ".join(f"{r.get('why')} x{r.get('n')}" for r in (p.get("reasons") or [])[:3] if isinstance(r, dict))
            out.append(f"{label} {p['n']}" + (f": {why}" if why else ""))
            if k == "blocked":
                for it in (p.get("items") or [])[:2]:
                    if isinstance(it, dict): out.append(f"  #{it.get('n')}: {it.get('why')}")
    cr = b.get("credit") or {}
    out.append(f"credit lane: {cr.get('lane') or 'unknown'}" + (f" ({cr['why']})" if cr.get("why") else ""))
    probs = [i for i in incidents_view(runs, now)["open"] if i["last_age_s"] <= PROBLEM_WINDOW_S]
    out.append("open problems (last 2 h): " + ("; ".join(f"{i['key']} ({i['kind']}, owner {i['owner']}, {_wait(i['last_age_s'])} ago)" for i in probs[:3]) if probs else "none recorded"))
    wd = next((e for e in reversed(J.read(event="restarted", source="watchdog", runs=_runs(runs))) if (e.get("detail") or {}).get("what") == "watchdog"), None)
    pl = next(iter(sorted((e for ev in ("poller_replaced", "poller_exit") for e in J.read(event=ev, runs=_runs(runs))), key=lambda e: e["ts"], reverse=True)), None)
    out.append("last watchdog restart: " + (f"{_clock(wd['ts'])} ({(wd.get('detail') or {}).get('why')})" if wd else "none recorded"))
    out.append("last poller restart: " + (f"{_clock(pl['ts'])} ({pl['event'][7:]}: {(pl.get('detail') or {}).get('reason')})" if pl else "none recorded"))
    seen = set()
    for e in J.read(since=now - MERGE_WINDOW_S, runs=_runs(runs)):
        if e.get("event") in ("pr_merged", "work_merged"): seen.add(e.get("task") if e.get("task") is not None else (e.get("detail") or {}).get("pr"))
    out.append(f"merges in the last 3 h: {len(seen)}")
    return out[:15]

def task_lines(runs, n, now=None):
    """One line per event of task n (oldest first, Israel time), the reviews of its PR, and the last hold reason."""
    now = time.time() if now is None else now
    rd = _runs(runs)
    evs = J.read(task=n, runs=rd)
    prs = {int(e["detail"]["pr"]) for e in evs if isinstance((e.get("detail") or {}).get("pr"), int)}
    try:
        g = json.loads((rd / "mergegap_prs.json").read_text(encoding="utf-8"))
        prs |= {int(r["pr"]) for r in g.get("rows") or [] if isinstance(r, dict) and r.get("n") == n and isinstance(r.get("pr"), int)}
    except (OSError, ValueError, TypeError, AttributeError): pass
    seen = {id(e) for e in evs}
    evs = evs + [e for e in J.read(event="review_done", runs=rd) if (e.get("detail") or {}).get("pr") in prs and e.get("task") != n and id(e) not in seen]
    if not evs: return [f"unknown: the journal has no event for task #{n}"]
    evs.sort(key=lambda e: e["ts"])
    def txt(e):
        d = e.get("detail") or {}
        return " ".join(f"{k}={v}" for k, v in d.items())
    out = [f"{_clock(e['ts'])} {e.get('event')} {txt(e)}".rstrip() for e in evs]
    hold = next((e for e in reversed(evs) if e.get("event") == "work_held"), None)
    out.append("last hold reason: " + (str((hold.get("detail") or {}).get("reason")) if hold else "none recorded"))
    ru = [e.get("detail") or {} for e in evs if e.get("event") == "run_usage"]
    if ru:      # #4086 the sum of the runs that reported; the runs that did not are counted, never guessed
        t = RF.task_total(ru)
        out.append(f"usage total: input={t['input']} output={t['output']} cache_read={t['cache_read']} runs={t['runs']} unknown_runs={t['unknown_runs']}")
    return out[-40:]

def short_task(lines, k=9):
    """#5674: the newest k lines of task_lines, with a line that says how many are left out (`task <n> --full` prints all)."""
    return lines if len(lines) <= k else [f"({len(lines) - k} earlier lines: --full)"] + lines[-k:]

def main(argv=None):
    a = (argv if argv is not None else sys.argv[1:])
    if a[:1] == ["workers"]: print(json.dumps(workers_view(None), ensure_ascii=False)); return 0
    if a[:1] == ["lanes"]: print(json.dumps(lanes_view(None), ensure_ascii=False)); return 0
    if a[:1] == ["incidents"]: print(json.dumps(incidents_view(None), ensure_ascii=False)); return 0
    if a[:1] == ["prs"]: print("\n".join(prs_lines(None))); return 0
    if a[:1] == ["status"]: print("\n".join(status_lines(None))); return 0
    if a[:1] == ["task"] and len(a) in (2, 3) and a[1].isdigit() and a[2:] in ([], ["--full"]):
        ls = task_lines(None, int(a[1])); print("\n".join(ls if a[2:] else short_task(ls))); return 0
    if len(a) >= 3 and a[0] == "note":      # #3357: an agent's status/FYI line goes to the factory journal instead of waking the inspector: note <source> <text...>
        wait = "--wait" in a; a = [x for x in a if x != "--wait"]
        import jobq      # #5283: queued while the watchdog drains; a refusal is still told at once
        if not wait and jobq.alive():
            try: J.check_text("note", _short(" ".join(a[2:]), 100)); ok = bool(J.ID_RE.match(a[1]))
            except J.Refused: ok = False
            if not ok: print("refused (looks private or too long)"); return 1
            print("queued " + jobq.enqueue("note", {"source": a[1], "text": " ".join(a[2:])})); return 0
        e = note(None, a[1], "note", detail={"note": " ".join(a[2:])}); print("noted" if e else "refused (looks private or too long)"); return 0 if e else 1
    print("usage: journal_events.py workers|lanes|incidents|prs|status|task <n> [--full]|note <source> <text>", file=sys.stderr); return 2

if __name__ == "__main__": sys.exit(main())
