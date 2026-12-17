"""#1827 (4): an agent-owned script that keeps crashing goes to a worker lane by itself, as ONE issue. The watchdog runs its checks as steps
(watchdog.step); a step that raises is logged (once per error per hour, #445) but nobody was told to fix it. Now the 3rd crash in a row of the
same step files an issue through tools/file.py (P1 bug, pack lane, ready-for-agent: the runner starts it; the duplicate check there refuses an
exact twin); a success resets the count. #2487: crashes are grouped by exception type + crash site (file:line of the innermost frame): ONE issue per
group, the crashing steps listed inside it; a later crash of the group (another step) adds a comment to that issue, never a new issue; a new group
files a new issue. State: counts in memory (a reload restarts the count), the groups {issue, steps} in .runs/crash_issue.json (so a reload never files twice).
Privacy (#786): the issue names the step, the exception TYPE and the crash site (file:line, function) only, never the exception text (it may
hold play data). Never raises out of the watchdog."""
import json, os, re, subprocess, sys, threading, time, traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import alarm_issue as AI    # #3335: one comment per hour per issue; a new streak after a close names the old issue
import hygiene_flags as HF      # #4343 part 1B, row 9: flag `bug-reports` ("off" = today's behaviour)
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
NOWIN = 0x08000000 if os.name == "nt" else 0       # no console window flashes (#284, test_quiet)
FAILS = 3                       # crashes in a row before an issue
LABELS = ("P1", "bug", "ready-for-agent", "pack", "model:sonnet", "effort:high")
_lock = globals().get("_lock") or threading.Lock()   # record() runs in a background thread, ok() in the watchdog loop: the count is changed under this lock
_filing = globals().get("_filing") or set()
_counts = globals().get("_counts") or {}          # kept across a watchdog reload of this module (same trick as the other modules)

def sig(name, e):
    """#2487: the group of a crash = exception type + file:line of the innermost frame (never the step: 3 steps with one cause are one group)."""
    fr = traceback.extract_tb(e.__traceback__)
    return f"{type(e).__name__} @ {Path(fr[-1].filename).name}:{fr[-1].lineno}" if fr else f"{type(e).__name__} @ unknown"

def site(e):
    """The crash site of the exception: 'file.py:LINE in function' of the innermost frame, never the message."""
    fr = traceback.extract_tb(e.__traceback__)
    return f"{Path(fr[-1].filename).name}:{fr[-1].lineno} in {fr[-1].name}" if fr else "unknown"

def _load(path):
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def _save(path, st):
    try: Path(path).parent.mkdir(parents=True, exist_ok=True); Path(path).write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass

def ok(name, counts=None):
    """A step that ran fine: its crash count starts again."""
    with _lock: (counts if counts is not None else _counts).pop(name, None)

def title_of(name, e): return f"Watchdog step {name} keeps crashing: {type(e).__name__} at {sig(name, e).split(' @ ')[1]}"

def body_of(name, e, n):
    return (f"The watchdog step `{name}` raised `{type(e).__name__}` {n} times in a row (crash site: {site(e)}). Steps crashing here are listed below (a later one is added as a comment). Nothing else was told to fix it, so it is filed here "
            f"by the watchdog (#1827). The exception text is left out on purpose (it may hold play data).\n\n"
            f"Steps: `{name}`\n\n## Acceptance\n\n- [ ] 1. The cause of the crash at the site above is fixed (find it from the site and the step's code in tools/runner/watchdog.py).\n"
            f"- [ ] 2. A test in tools/runner/test_*.py fails before the fix and passes after it (the input that crashed the step).\n"
            f"- [ ] 3. tools CI green.\n\nOut of scope: other steps, new features.\n")

def file_cmd(title, body, labels):
    import main_red                                         # the ONE way to file (#956): tools/file.py, its duplicate check included
    return main_red.file_cmd(title, body, labels, root=HERE.parent.parent)

def real_comment(num, text):
    import runner as R                                      # gh writes go through R.gh (privacy scrub, #783)
    rc, _ = R.run(["gh", "api", "-X", "POST", f"repos/{R.REPO}/issues/{num}/comments", "-f", f"body={text}"])   # not R.gh: it adds --repo, which `gh api` refuses
    return rc == 0

def real_is_open(num):
    """#3335: is the group's issue still open? Unreadable or a test -> True (nothing new is filed on a guess)."""
    if os.environ.get("OREN_TEST") == "1": return True
    try:
        import runner as R
        rc, out = R.run(["gh", "api", f"repos/{R.REPO}/issues/{num}", "--jq", ".state"])
        return rc != 0 or out.strip() != "closed"
    except Exception: return True

def comment_of(name, n): return f"Steps crashing here: also `{name}` ({n} times in a row, same exception type and crash site) (#2487)."

def real_file(title, body, labels):
    if os.environ.get("OREN_TEST") == "1": return None   # (independent of the flag)   # #4343 row 9: a test never reaches the real filer (one test made 47 junk issues, #2148)
    import main_red
    r = subprocess.run(file_cmd(title, body, labels), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, creationflags=NOWIN)
    return main_red.issue_number(r.stdout) if r.returncode == 0 else None

def record(name, e, now=None, file=None, state_file=None, counts=None, log=None, comment=None, is_open=None):
    """One crash of step `name`. Counting is quick and happens in the caller's thread; only the FILING (a subprocess, up to 2 min) goes to a background
    thread when `file` is the real filer (so a tick never waits and no thread starts for a crash that files nothing). With an injected `file` (tests) it is
    synchronous. -> the issue number when this call filed one (synchronous mode), else None. Never raises."""
    try:
        now, counts, state_file = now or time.time(), counts if counts is not None else _counts, state_file or RUNS / "crash_issue.json"
        with _lock:
            counts[name] = counts.get(name, 0) + 1
            n_now = counts[name]
        if n_now < FAILS: return None
        if file is None and os.environ.get("OREN_TEST") == "1": return None   # #2148: a test crashes steps on purpose; it never reaches the real filer (it filed #2147-#2158)
        st = _load(state_file); key = sig(name, e)
        g = st.get(key)
        if isinstance(g, dict) and name in g.get("steps", []):      # this step is already listed in the group's issue
            if g.get("issue") and not g.get("closed") and now - g.get("chk", 0) >= 3600:      # #3335: once an hour: is that issue still open? closed + crashing again = a new streak
                g["chk"] = now
                if not (is_open or real_is_open)(g["issue"]): g["closed"] = True
                _save(state_file, st)
            if not g.get("closed"): return _count_repeat(g, st, now, state_file, log, comment, is_open)
        if file is None:
            with _lock:
                if key in _filing: return None                     # one filing at a time per crash
                _filing.add(key)
            threading.Thread(target=_file_now, args=(name, e, n_now, key, now, state_file, log, None, comment, is_open), daemon=True).start()
            return None
        return _file_now(name, e, n_now, key, now, state_file, log, file, comment, is_open)
    except Exception:
        return None

def _count_repeat(g, st, now, state_file, log, comment, is_open=None):
    """#4343 row 9: a repeat of a cause that already has its issue is a COUNT on it: counted in the state, ONE count comment per cause per day (never a comment per crash)."""
    if not HF.on("bug-reports") or not g.get("issue"): return None
    day = __import__("israel_time").day(now); g["more"] = int(g.get("more", 0)) + 1
    first = g.get("cday") != day
    if first: g["cday"] = day
    _save(state_file, st)
    if not first: return None
    text = f"Crash count (#4343): {g['more']} repeat(s) of this cause so far, last on {day}. One issue per cause; repeats are counted here."
    def post():
        if (comment or real_comment)(g["issue"], text):
            import hygiene_log; hygiene_log.log_action("fold", g["issue"], "crash_issue", f"repeat crash of the same cause counted (count {g['more']}), no new issue", {"comment_on": g["issue"]})
    if comment is None: threading.Thread(target=post, daemon=True).start()
    else: post()
    return None

REAL_CALL = re.compile(r"(?<![\w.]def )(?:\b\w+\.)?\b(real_file|real_comment)\s*\(")
FAKED = re.compile(r"\.(?:real_file|real_comment)\s*=|\bR\.run\s*=|\bR\.gh\s*=")

def real_filer_calls(text):
    """#4343 row 9, the CI check (test_creator_fixes.py runs it over every tools test): line numbers where a test source CALLS the real filer (real_file / real_comment)
    while it never replaces it (an assignment of real_file/real_comment, R.run or R.gh) -> a test that would write to GitHub. [] = clean."""
    if FAKED.search(text): return []
    return [n for n, l in enumerate(text.splitlines(), 1) if REAL_CALL.search(l) and not l.lstrip().startswith("#")]

def _file_now(name, e, n, key, now, state_file, log=None, file=None, comment=None, is_open=None):
    try:
        st = _load(state_file); g = st.get(key)
        prev = None
        if isinstance(g, dict) and g.get("issue"):
            if not g.get("closed") and (is_open or real_is_open)(g["issue"]):           # known group, its issue open: list this step in it (#3335: one comment per hour), no new issue
                if not AI.may_comment(st, g["issue"], now): return None   # held: no mark, the next crash comments (the step is added then)
                if not (comment or real_comment)(g["issue"], comment_of(name, n)): return None   # not commented: no mark, the next crash tries again
                g["steps"] = list(g.get("steps", [])) + [name]; _save(state_file, st)
                if log: log(f"step {name} crashes like #{g['issue']} -> commented (#2487)")
                return None
            prev = g["issue"]                                    # #3335: the cause's issue was closed and it came back: a new streak, a new issue that names the old one
        num = (file or real_file)(title_of(name, e), AI.follow_line(prev) + body_of(name, e, n), list(LABELS))
        if not num: return None                                  # not filed: no mark, the next crash tries again
        st = _load(state_file); st[key] = {"issue": num, "steps": [name], "t": now, "cday": __import__("israel_time").day(now)}; _save(state_file, st)   # #4343: cday = the filing day needs no count comment
        if log: log(f"step {name} keeps crashing -> filed #{num} (#1827)")
        return num
    except Exception:
        return None
    finally:
        with _lock: _filing.discard(key)
