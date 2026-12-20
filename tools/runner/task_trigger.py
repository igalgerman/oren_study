"""#4352 task trigger: the watchdog starts an executor task by itself (owner order 16 Dec: one report when all asked tasks are done).
- tools/runner/task_watch.json names watched groups of issues. The last issue of a group closes -> ONE TASK (partial report) to the executor;
  all groups closed -> ONE TASK for the final report (file named in the list, outside the public repo, delivered by the Dot route).
- An open issue with a 'Due:' line and a line 'Due-task: executor' -> ONE TASK to the executor when the time has passed (next pass if the PC was off).
- Once per event: state .runs/task_trigger.json survives restarts. A failed send is retried each pass; not sent 2 h after the event -> ONE alarm TASK-TRIGGER-MISSED.
  A TASK with no RESULT is covered by the msg.py 30-minute alarm.
Runs from watchdog.due_tick (the PC watchdog, also while the cloud runner is fresh). Texts name issues only, never play data. Test: test_task_trigger.py"""
import atomic_io as AW
import json, os, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
EVERY_S = 600
MISSED_S = 2 * 3600
DUE_TASK_RE = re.compile(r"(?im)^[\s*_>-]*Due-task:?[*_]*:?\s+executor\b")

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

def _send(to, text):
    import msg
    return msg.send("watchdog", to, "TASK", text).get("rc", 1)

def _alarm(rule, subject, text):
    import watchdog; watchdog.alarm(rule, subject, text)

def _events(issues, cfg, now, open_only=False):
    """-> [(key, ready_epoch, text)] for every event that has happened (sent or not).
    open_only (#4971): `issues` are the open ones only (the watchdog's shared read): a group number not among them is closed."""
    state = {i["number"]: i.get("state", "OPEN") for i in issues}
    closed = (lambda n: n not in state) if open_only else (lambda n: state.get(n) == "CLOSED")
    ev, all_done = [], bool(cfg.get("groups"))
    for name, nums in cfg.get("groups", {}).items():
        if nums and all(closed(n) for n in nums):
            ev.append((f"group:{name}", None, f"Short PARTIAL report for the owner: the group '{name}' is closed (issues {', '.join('#%d' % n for n in nums)}). "
                       "Per task one plain line: merged or closed, any quality issue. Plain Hebrew, via the Dot route."))
        else: all_done = False
    if all_done:
        rep = cfg.get("final_report", "reports/owner-done-1216.md")
        ev.append(("final", None, f"FINAL report: every watched group is closed. Write {rep} (outside the public repo): per task one plain line, merged or closed, "
                   "any quality issue. Deliver it by the Dot route. Plain Hebrew."))
    import due
    for i in issues:
        if i.get("state", "OPEN") != "OPEN" or not DUE_TASK_RE.search(i.get("body") or ""): continue
        d = due.due_of(i.get("body"))
        if d and d[1] <= now:
            ev.append((f"due:{i['number']}:{d[0]}", d[1], f"Due time {d[0]} of #{i['number']} ({i.get('title', '')}) has passed and it carries 'Due-task: executor'. Do what the issue says, "
                       "then report to the owner in plain Hebrew via the Dot route."))
    return ev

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
    if issues is False:
        rc, out = gh("issue", "list", "--state", "all", "--limit", "5000", "--json", "number,state,title,body")
        if rc: st["_why"] = f"gh issue list rc={rc}: {str(out)[:120]}"; return None
        evs = _events(json.loads(out or "[]"), cfg, now)
    else: evs = _events(issues, cfg, now, open_only=True)
    sent, seen, done, ch = [], st.setdefault("seen", {}), st.setdefault("sent", {}), False
    for key, ready, text in evs:
        if key in done: continue
        if key not in seen: seen[key] = ready if ready is not None else now; ch = True
        if send("executor", text) == 0: done[key] = now; sent.append(key); ch = True; continue
        if now - seen[key] > MISSED_S and key not in st.setdefault("alarmed", []):
            alarm("TASK-TRIGGER-MISSED", key, f"The task for {key} was not sent to the executor within 2 h. Send it by hand (msg.py send executor TASK ...) and check the watchdog.")
            st["alarmed"].append(key); ch = True
    return sent
