"""#4352 task trigger: the watchdog starts an executor task by itself (owner order 16 Dec: one report when all asked tasks are done).
- tools/runner/task_watch.json names watched groups of issues. The last issue of a group closes -> ONE TASK (partial report) to the executor;
  all groups closed -> ONE TASK for the final report only (no partial in the same pass; a partial never lists an issue an earlier report covered).
- #5203 reports need nobody in between: the executor writes a private file (report_path), nothing sends it (#5270: no report to Slack), and the executor
  closes the task to "watchdog". No TASK asks for a relay through the inspector or for a NEEDS YOU line. Only a report the owner asked for goes on: the final one (his order of 16 Dec) and an issue with
  the line 'Report-to: owner'. Its TASK is closed by ONE `OWNER REPORT:` RESULT to the inspector, who tells him in his chat; not delivered = the task stays open and the msg.py alarm comes.
- An open issue with a 'Due:' line and a line 'Due-task: executor' -> ONE TASK to the executor when the time has passed (next pass if the PC was off).
  #5068: an issue labelled `hand` (no_lane.HAND: an agent outside the lanes works on it) with a 'Due:' line is the same without the extra line: before the Due time it is WAITING (not idle), at the Due time
  the executor gets it (key due:<n>:<due>, the one message). A `hand` issue with NO Due line that is ready-for-agent, not blocked and has no owner worker tab: ONE TASK at a time (hand_pick: the next waits
  until the last one handed on is closed or HAND_HOLD_S passed, and HAND_GAP_S between two), key hand:<n>. An owner worker with a live tab (.runs/owner_task.json) gets nothing.
- Once per event: state .runs/task_trigger.json survives restarts. A failed send is retried each pass; not sent 2 h after the event -> ONE alarm TASK-TRIGGER-MISSED.
  A TASK with no RESULT is covered by the msg.py 30-minute alarm.
Runs from watchdog.due_tick (the PC watchdog, also while the cloud runner is fresh). Texts name issues only, never play data. Test: test_task_trigger.py"""
import atomic_io as AW
import json, os, re, sys, time
import no_lane as NL
import trust
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
EVERY_S = 600
MISSED_S = 2 * 3600
HAND_GAP_S, HAND_HOLD_S = 1800, 12 * 3600      # #5068: one hand issue at a time: 30 min between two, and the next waits for the last to close (12 h at most)
HAND_STOP = {"blocked", "in-progress", "needs-orchestrator", "ready-for-human", "needs-info", "owner-worker", "owner-now"}
DUE_ANY = re.compile(r"(?im)^[\s*_>-]*Due:?[*_]*:?\s+\d{4}-\d{2}-\d{2}")      # any Due line (the due path owns it: before the time it waits, at the time it is sent)
DUE_TASK_RE = re.compile(r"(?im)^[\s*_>-]*Due-task:?[*_]*:?\s+executor\b")
REPORT_OWNER_RE = re.compile(r"(?im)^[\s*_>-]*Report-to:?[*_]*:?\s+owner\b")      # #5203: the owner asked for this issue's report

def _runs(): return Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
def load_cfg(path=None):
    return json.loads((Path(path) if path else HERE / "task_watch.json").read_text(encoding="utf-8"))

def _load_state():
    try: d = json.loads((_runs() / "task_trigger.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    return d if isinstance(d, dict) else {}

def _save_state(st):
    p = _runs() / "task_trigger.json"; p.parent.mkdir(parents=True, exist_ok=True)
    AW.write_text(p, json.dumps(st))

def handles_due(issue):
    """Whether an issue's due work goes to the executor."""
    return bool(DUE_TASK_RE.search(issue.get("body") or "")) or NL.is_hand_work(issue.get("labels"))


def _send(to, text):
    import msg
    return msg.send("watchdog", to, "TASK", text).get("rc", 1)

def _alarm(rule, subject, text):
    import watchdog; watchdog.alarm(rule, subject, text)

def report_path(key, cfg):
    """The private file (never in the repo) for the report of one event key."""
    import playlog
    if key == "final": name = Path(cfg.get("final_report", "owner-done-1216.md")).name
    elif key.startswith("hand:"): name = f"hand-{key[5:]}.md"
    else: name = ("partial-" + key[6:] if key.startswith("group:") else "due-" + key.split(":")[1] + "-" + key.split(":")[2][:10]) + ".md"
    return playlog.HOME / "reports" / name.replace(" ", "-")

def _how(key, cfg, asked=False):
    """How the executor reports and closes the task. asked = the owner asked for this report (#5203)."""
    if asked:
        p = report_path(key, cfg)
        return (f" The owner asked for this report: write it to {p} (plain Hebrew), never to Slack (#5270). "
                f"Then close this task with ONE message, which the inspector tells him in his chat: python3 tools/runner/msg.py send inspector RESULT \"OWNER REPORT: <at most 3 lines, plain Hebrew>; file {p}\" --re <this task id>.")
    return (f" If there is a report for the owner, write it to {report_path(key, cfg)} (plain Hebrew); the file is the report: it is not sent anywhere, never to Slack (#5270). "
            "Then close this task: python3 tools/runner/msg.py send watchdog RESULT \"done\" --re <this task id>. "
            "Do not message the inspector, and do not ask anyone to relay it, unless the owner himself must act or answer.")

def _private_how(i):
    """#5945: how the executor hands over a private report; '' for a task that needs none."""
    if not NL.private_report(i.get("title"), i.get("body")): return ""
    import playlog
    n = i["number"]
    return (f" It needs a private report: write it to {playlog.HOME / 'reports' / f'private-{n}.md'}, nothing of it on GitHub, and tell the orchestrator where it is: "
            f"python3 tools/runner/msg.py send orchestrator RESULT \"REPORT #{n}: <the file>\" --re <this task id>. A code fix it needs is an issue of its own, with no private detail in it.")

def _report_how(i, key, cfg, quiet=True):
    """The report lines of one issue's task: private (#5945) and/or asked by the owner (#5203). quiet=False (hand task): no line when neither applies.
    Asked: the OWNER REPORT line goes first, so a failed send to the inspector is seen before another message with --re closes the task."""
    asked, private = bool(REPORT_OWNER_RE.search(i.get("body") or "")), _private_how(i)
    if asked: return _how(key, cfg, asked=True) + private
    return private + (_how(key, cfg) if quiet else "")

def _events(issues, cfg, now, done=(), open_only=False):
    """-> [(key, ready_epoch, text)] for every event that has happened (sent or not). done = keys already sent; text None = nothing new to report.
    open_only (#4971): `issues` are the open ones only (the watchdog's shared read): a group number not among them is closed."""
    state = {i["number"]: i.get("state", "OPEN") for i in issues}
    closed = (lambda n: n not in state) if open_only else (lambda n: state.get(n) == "CLOSED")
    groups = cfg.get("groups", {})
    ev, reported = [], {n for name, nums in groups.items() if f"group:{name}" in done for n in nums}
    all_done = bool(groups) and all(nums and all(closed(n) for n in nums) for nums in groups.values())
    for name, nums in groups.items():
        key = f"group:{name}"
        if not (nums and all(closed(n) for n in nums)) or key in done: continue
        new = [n for n in nums if n not in reported]; reported.update(nums)
        ev.append((key, None, None if all_done or not new else
                   f"Short PARTIAL report: the group '{name}' is closed (issues {', '.join('#%d' % n for n in new)}). "
                   "Per task one plain line: merged or closed, any quality issue. Only these issues, nothing already reported." + _how(key, cfg)))
    if all_done:
        ev.append(("final", None, "FINAL report: every watched group is closed. Per task one plain line, merged or closed, any quality issue." + _how("final", cfg, asked=True)))
    import due
    for i in issues:
        if i.get("state", "OPEN") != "OPEN" or not trust.ok(i) or not handles_due(i): continue      # #5068: a `hand` issue with a Due line needs no Due-task line
        d = due.due_of(i.get("body"))
        if d and d[1] <= now:
            key = f"due:{i['number']}:{d[0]}"
            why = "the label hand" if NL.is_hand_work(i.get("labels")) else "Due-task: executor"
            ev.append((key, d[1], f"Due time {d[0]} of #{i['number']} ({i.get('title', '')}) has passed and it is executor work ({why}). Do what the issue says." + _report_how(i, key, cfg)))
    return ev

def _live_workers(runs=None):
    """Issue numbers of owner workers with a live tab (.runs/owner_task.json, state not gone / resumed). Unreadable = none (the in-progress label still keeps most of them out)."""
    try: d = json.loads(((Path(runs) if runs else _runs()) / "owner_task.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return set()
    return {w["issue"] for w in (d.get("workers") or []) if isinstance(w, dict) and isinstance(w.get("issue"), int) and w.get("state") not in ("gone", "resumed")} if isinstance(d, dict) else set()

def taken(issues, runs=None):
    """The `hand` issues somebody works on: owner workers with a live tab, and the runs of another provider (#5098, provider_run.has_it)."""
    import provider_run
    from codex_task import active_hands
    from procs import alive

    codex = active_hands(Path(runs or _runs()) / "codex", alive)
    routed = {i["number"] for i in issues
              if NL.is_hand_work(i.get("labels")) and provider_run.has_it(i["number"], runs or _runs())}
    return _live_workers(runs) | codex | routed

def hand_pick(issues, st, now, workers=(), cfg=None):
    """#5068, pure: the ONE `hand` issue to hand the executor now, or None. Ready (ready-for-agent), open, no Due line (the due path owns those), none of HAND_STOP, no open Blocked-by, no live owner worker,
    not handed on before. One at a time: nothing while the last one handed on is still open (HAND_HOLD_S), and HAND_GAP_S since it. Order: priority P0..P3, then number. -> (issue, text) | None."""
    import blocker_hygiene as BH
    state = {i["number"]: i.get("state", "OPEN") for i in issues}
    sent = st.setdefault("hand", {})
    last = max(sent.values(), default=0)
    if now - last < HAND_GAP_S: return None
    if any(state.get(int(n)) == "OPEN" and now - t < HAND_HOLD_S for n, t in sent.items()): return None
    pri = lambda L: min([int(l[1]) for l in L if re.fullmatch(r"P[0-3]", l)] or [2])
    ok = []
    for i in issues:
        L = {l.get("name") if isinstance(l, dict) else l for l in i.get("labels") or []}
        n = i["number"]
        stop = HAND_STOP - {"owner-now"} if NL.private_report(i.get("title"), i.get("body")) else HAND_STOP      # #5945: owner-now does not keep a private report from the executor
        if i.get("state", "OPEN") != "OPEN" or not trust.ok(i) or NL.HAND not in L or "ready-for-agent" not in L or L & stop or str(n) in sent or n in set(workers): continue
        if DUE_ANY.search(i.get("body") or "") or any(state.get(b) == "OPEN" for b in BH.in_line(i.get("body")) if b != n): continue
        ok.append((pri(L), n, i.get("title", ""), i))
    if not ok: return None
    _, n, title, issue = min(ok, key=lambda t: t[:3])
    return n, (f"HAND task #{n} ({title}): it is labelled hand (an agent outside the lanes works on it) and nobody has it. Do what the issue says, then post the RESULT on the issue and close it when its Acceptance is met. "
               "One at a time: the next hand task is sent when this one is closed." + _report_how(issue, f"hand:{n}", cfg or {}, quiet=False))

def _pass_failed(st, alarm, now, reason):
    """#4370: the pass itself could not run (issue list unreadable, exception). Failing for 2 h -> ONE alarm TASK-TRIGGER-PASS-FAILED with the reason."""
    since = st.setdefault("fail_since", now)
    if now - since > MISSED_S and not st.get("fail_alarmed"):
        alarm("TASK-TRIGGER-PASS-FAILED", "pass", f"The task-trigger pass could not run for over 2 h: {str(reason)[:200]}. Due or finished tasks are not being sent; check gh and the watchdog.")
        st["fail_alarmed"] = True

def tick(gh=None, send=None, alarm=None, now=None, cfg=None, st=None, issues=False):
    """One pass -> [event keys sent now]; None when the pass failed. st=None: state on disk (the watchdog); a dict is used as is (tests).
    issues (#4971): the open issues the watchdog already read this pass (due.read_open; None = unreadable); left out -> one list of all issues."""
    send, alarm, now = send or _send, alarm or _alarm, now or time.time()
    disk = st is None; st = _load_state() if disk else st
    try:
        if gh is None: import runner as R; gh = R.gh
        cfg = cfg or load_cfg()
        res = _pass(gh, send, alarm, now, cfg, st, issues)
        if res is not None: st.pop("fail_since", None); st.pop("fail_alarmed", None)      # a good pass clears the failure state
        else: _pass_failed(st, alarm, now, st.pop("_why", "issue list unreadable"))
    except Exception as e:
        res = None; _pass_failed(st, alarm, now, repr(e))
    if disk: _save_state(st)
    return res

def _pass(gh, send, alarm, now, cfg, st, issues=False):
    if issues is None: st["_why"] = "shared open-issue list unreadable"; return None
    shared = issues is not False      # #4971: the watchdog's open issues (with labels); else one list of every issue
    if not shared:
        rc, out = gh("issue", "list", "--state", "all", "--limit", "5000", "--json", "number,state,title,body,labels,author")
        if rc: st["_why"] = f"gh issue list rc={rc}: {str(out)[:120]}"; return None
        issues = json.loads(out or "[]")
    sent, seen, done, ch = [], st.setdefault("seen", {}), st.setdefault("sent", {}), False
    for key, ready, text in _events(issues, cfg, now, done, open_only=shared):
        if key in done: continue
        if text is None: done[key] = now; continue      # covered by the final report or an earlier one
        if key not in seen: seen[key] = ready if ready is not None else now; ch = True
        if send("executor", text) == 0: done[key] = now; sent.append(key); ch = True; continue
        if now - seen[key] > MISSED_S and key not in st.setdefault("alarmed", []):
            alarm("TASK-TRIGGER-MISSED", key, f"The task for {key} was not sent to the executor within 2 h. Send it by hand (msg.py send executor TASK ...) and check the watchdog.")
            st["alarmed"].append(key); ch = True
    h = hand_pick(issues, st, now, taken(issues), cfg)        # #5068: a ready `hand` issue nobody has: the executor, one at a time
    if h and send("executor", h[1]) == 0: st["hand"][str(h[0])] = now; sent.append(f"hand:{h[0]}")
    return sent
