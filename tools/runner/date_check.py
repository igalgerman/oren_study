"""#4486 rule 33: a "check it after a date" task becomes a script. Only where pass or fail is CLEAR.
A task body that carries two lines is converted:
    Check after: 2027-01-20
    Pass when: python3 tools/runner/test_x.py --flag        (a command of this repo: python3 tools/<path>.py [plain args]; exit 0 = pass)
and optionally `Judge: yes` (exit 3 = "needs judgement": only then an AI is asked). Without a `Pass when:` line the pass/fail is not clear and the task stays a task.
register(ctx, runs): records the clear ones in `.runs/date_checks.json` (script, zero tokens). run_due(now, runs, run_cmd, ask): on the date (Israel day) the command runs ONCE:
exit 0 = pass (the groomer then proposes the close, evidence type `check`, through the proposer + reviewer pair); any other exit = fail (apply_fail opens the task with what is wrong:
a comment with the output tail, `later` off, `ready-for-agent` on, a closed task reopened); exit 3 = unclear (`Judge: yes` -> the AI answers pass or fail; else nothing closes and the
result stays `unclear`). The AI is never asked for a clear pass or a clear fail. The command output tail is scrubbed and cut to 600 characters (no play data: the commands are repo tools).
Only trusted-author tasks and read-only checks (test_*.py, never owner_scripts) are taken (finding 1). A fail keeps `opened: false` until apply_fail went through (retried each tick).
Test: tools/runner/test_board_rules.py."""
import datetime, json, re, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

STATE = "date_checks.json"
DATE_RE = re.compile(r"(?im)^\W*check[- ]after:?\s*(\d{4}-\d{2}-\d{2})\b")
PASS_RE = re.compile(r"(?im)^\W*pass when:?\s*(.+?)\s*$")
JUDGE_RE = re.compile(r"(?im)^\W*judge:?\s*(?:yes|true)\b")
SAFE_TOKEN = re.compile(r"^[\w./=:,@+-]+$")
TIMEOUT_S = 120
JUDGE_RC = 3

CHECK_TOOLS = ()                   # read-only check tools that are not test_*.py (a short list, each one named here by its path)
def read_only(path):
    """#4486 finding 1: only a test or a listed check tool runs from a task; never tools/owner_scripts/ (those go through script_gate, #2422)."""
    parts = path.split("/")
    if "owner_scripts" in parts or path.startswith("tools/owner_scripts"): return False
    return parts[-1].startswith("test_") or path in CHECK_TOOLS

def parse(body):
    """-> {date, cmd [argv], judge} or None (no date, no command, a command that is not a plain repo tool, a bad date)."""
    d, p = DATE_RE.search(body or ""), PASS_RE.search(body or "")
    if not d or not p: return None
    try: datetime.date.fromisoformat(d[1])
    except ValueError: return None
    cmd = p[1].strip().strip("`").split()
    if len(cmd) < 2 or cmd[0] != "python3" or not all(SAFE_TOKEN.match(t) for t in cmd): return None
    if not (cmd[1].startswith("tools/") and cmd[1].endswith(".py")) or ".." in cmd[1] or not read_only(cmd[1]): return None
    return {"date": d[1], "cmd": cmd, "judge": bool(JUDGE_RE.search(body or ""))}

def _path(runs): return Path(runs) / STATE
def load(runs):
    try:
        d = json.loads(_path(runs).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}
def _save(runs, d):
    try: _path(runs).parent.mkdir(parents=True, exist_ok=True); _path(runs).write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    except OSError: pass

def register(ctx, runs):
    """Record every open task of a trusted author (trust.ok: the owner or the App bot, #800; the repo is public) with a clear check. -> how many were newly recorded or changed.
    A recorded check that already ran is kept as it is."""
    import trust
    st, n_new = load(runs), 0
    for n in ctx["open"]:
        i = ctx["issues"].get(n) or {}
        if not trust.ok(i): continue
        spec = parse(i.get("body"))
        if not spec: continue
        old = st.get(str(n))
        if old and old.get("date") == spec["date"] and old.get("cmd") == spec["cmd"]: continue
        st[str(n)] = {**spec, "result": None}; n_new += 1
    if n_new: _save(runs, st)
    return n_new

def default_run(cmd, timeout):
    import runner as R
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, cwd=str(R.MAIN_CHECKOUT), creationflags=R.no_window())
    return p.returncode, (p.stdout or "") + (p.stderr or "")

def _tail(out):
    try: import scrub; out = scrub.scrub(out)
    except Exception: pass
    return " ".join(str(out or "").split())[-600:]

def run_due(now, runs, run_cmd=None, ask=None):
    """-> the results of this call [{issue, date, result: pass|fail|unclear, detail}]. Each check runs once, on or after its date (Israel day)."""
    import israel_time as T
    run_cmd = run_cmd or default_run
    today = T.now_il(now).strftime("%Y-%m-%d"); st, out = load(runs), []
    for k, e in sorted(st.items(), key=lambda kv: int(kv[0])):
        if e.get("result") is not None or str(e.get("date")) > today: continue
        try: rc, text = run_cmd(list(e["cmd"]), TIMEOUT_S)
        except Exception as ex: rc, text = 1, f"the check could not run: {ex!r}"
        if rc == 0: res = "pass"
        elif rc == JUDGE_RC and e.get("judge") and ask:
            a = str(ask(f"Check of task #{k} (after {e['date']}) needs judgement. Output:\n{_tail(text)}\nAnswer PASS or FAIL.") or "").strip().lower()
            res = "pass" if a.startswith("pass") else "fail" if a.startswith("fail") else "unclear"
        elif rc == JUDGE_RC: res = "unclear"
        else: res = "fail"
        e.update({"result": res, "ts": now, "detail": _tail(text), "opened": res != "fail"}); out.append({"issue": int(k), "date": e["date"], "result": res, "detail": e["detail"]})
    if out: _save(runs, st)
    return out

def unopened(runs):
    """Failed checks whose task was not opened yet (log mode, a gh write that failed): retried on every tick until apply_fail works."""
    return [{"issue": int(k), "date": e["date"], "result": "fail", "detail": e.get("detail") or ""} for k, e in sorted(load(runs).items(), key=lambda kv: int(kv[0]))
            if e.get("result") == "fail" and e.get("opened") is False]

def mark_opened(runs, n):
    st = load(runs)
    if str(n) in st: st[str(n)]["opened"] = True; _save(runs, st)

def passed(ctx, n, ref):
    e = (ctx.get("date_checks") or {}).get(str(n)) or {}
    return e.get("result") == "pass" and str(e.get("date")) == str(ref)

def apply_fail(res, gh):
    """A failed check opens the task with what is wrong. -> True when the writes went through."""
    n = res["issue"]
    rc, out = gh(["issue", "view", str(n), "--json", "state,labels"])
    if rc: return False
    try: cur = json.loads(out)
    except ValueError: return False
    labs = [l.get("name") if isinstance(l, dict) else l for l in cur.get("labels") or []]
    if cur.get("state") != "OPEN" and gh(["issue", "reopen", str(n)])[0]: return False
    if "later" in labs and gh(["issue", "edit", str(n), "--remove-label", "later"])[0]: return False
    if gh(["issue", "edit", str(n), "--add-label", "ready-for-agent"])[0]: return False
    return gh(["issue", "comment", str(n), "--body", f"(groomer) The check after {res['date']} FAILED, so this task is open again. What is wrong: {res['detail']}"])[0] == 0
