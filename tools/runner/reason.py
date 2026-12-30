"""#2747: the real reason a runner pass starts nothing, as a CODE saved with the pass (.runs/pass.json, via dot_snapshot.write_pass).
classify() is pure (first matching branch wins); saved()/alarm_why() read the saved code back for the stall alarms (idle_tick)."""
import json, time
from pathlib import Path
import no_lane as NL

MAX_AGE_S = 15 * 60      # #3136: a saved reason older than 15 min is not a reason (#3206: a little longer than the 10 min idle window, idle_kind.STARVE_MIN, so that alarm still reads it)

class PerThread:
    """#5300: a list or dict with one copy per thread: a pick pass in another thread (the stall alarm, the canary) never clears what this thread's pass recorded."""
    def __init__(self, make): self._make, self._local = make, __import__("threading").local()
    def _v(self):
        if not hasattr(self._local, "v"): self._local.v = self._make()
        return self._local.v
    def __getattr__(self, k): return getattr(self._v(), k)
    def __getitem__(self, k): return self._v()[k]
    def __setitem__(self, k, v): self._v()[k] = v
    def __delitem__(self, k): del self._v()[k]
    def __len__(self): return len(self._v())
    def __iter__(self): return iter(self._v())
    def __contains__(self, k): return k in self._v()
    def __eq__(self, other): return self._v() == other
    def __repr__(self): return repr(self._v())

def start_path(picked, dropped, results, step=""):
    """#3206: what emptied the pass's picks between pass_now and the start, as text ('' when nothing to say).
    picked = numbers pass_now chose; dropped = {issue: step} removed before the start (closed, open-pr, fresh-work, '<step>: GitHub read refused');
    results = [(issue, result)] of the starts."""
    bad = [f"#{n}:{r}" for n, r in results or [] if r != "started"]
    if bad: return "start failed: " + " ".join(bad)
    if dropped: return "; ".join(f"#{n} dropped before start ({w})" for n, w in sorted(dropped.items()))
    if picked is not None and not picked: return step or "pass_now picked nothing"      # #4098: step = the stage of pass_choice that emptied the picks
    return ""

def step(dropped, first, before, after, name, why):
    """#5293: one filter step of pass_choice: each pick in `before` that is not in `after` gets 'name: why' in `dropped` {issue: why} (the first reason stays).
    #4098: a step that leaves none is named in `first` (runner.PICK_WHY) when no earlier one was."""
    kept = {c["number"] for c in after}
    for c in before:
        if c["number"] not in kept: dropped.setdefault(c["number"], f"{name}: {why}")
    if before and not after and not first: first.append(f"{name}: {why}")

def log_drops(dropped, log):
    """#5293: a pass that starts nothing: one log line naming every dropped pick and why. -> dropped (saved in pass.json)."""
    if dropped: log("pass dropped picks: " + "; ".join(f"#{n} {w}" for n, w in sorted(dropped.items())))
    return dropped

def classify(gv, ready, refused, skipped, disk, dead, pause, pc_busy, core_full, busy=None, picked=None, dropped=None, results=None, busy_list=None, step="", startable=None, timed=(), started=0):
    """-> {code, text, issues}. refused = {issue: 'pr-wait'|'stale-session'|'same-file'|...} (issues dropped by the start checks).
    #5417: timed = the skipped steps that hit their time limit (only those: code TIME-LIMIT, never 'read refused').
    #3206: busy = working lanes; picked/dropped/results = what emptied the picks (start_path).
    #5486: started = runs this pass started; above 0 the code says why a lane is STILL free (busy counts the started ones)."""
    gv = gv or {}
    iss = sorted(refused)
    def out(code, text): return {"code": code, "text": text, "issues": iss}
    sp = start_path(picked, dropped, results, step)
    if disk: return out("DISK", disk)
    if skipped: return out("TIME-LIMIT" if set(skipped) <= set(timed) else "GH-REFUSED",
                           "; ".join(f"step {s} skipped ({'time limit' if s in timed else 'GitHub read refused'})" for s in skipped) + (f": {sp}" if dropped else ""))
    if pause: return out("CLOUD-PAUSE", pause)
    if dead: return out("DEAD-SESSIONS", dead)
    if gv.get("stop"): return out("GOV-STOP", gv.get("why") or "governor stop")
    if pc_busy and not refused: return out("PC-LOAD", "PC load: no local start")
    unread = sorted(n for n, w in refused.items() if w == "time-limit")
    if unread and not (busy is not None and isinstance(gv.get("lanes"), int) and busy >= gv["lanes"]): return {"code": "TIME-LIMIT", "text": "not read, time limit of the start checks: " + " ".join(f"#{n}" for n in unread), "issues": unread}
    kinds = set(refused.values())
    lanes = gv.get("lanes")
    if "ci-queue" in kinds and not (busy is not None and isinstance(lanes, int) and busy >= lanes):      # #5915: it holds every new start, other ready issues or not
        return out("CI-QUEUE", "the CI queue is long, no new start: " + " ".join(f"#{n}" for n in iss))
    if refused and busy is not None and isinstance(lanes, int):      # #3643: refusal codes only when no other startable issue is hidden behind them
        if busy >= lanes: return out("GOV-LANES", (gv.get("why") or "no free lane") + f": {busy} of {lanes} lane(s) busy" + (" (" + ", ".join(f"#{n} ({k})" for n, k in busy_list) + ")" if busy_list else ""))
        if ready > len(refused): kinds = set()               # free lane + other ready issues: the refused ones are not the reason
    if kinds == {"pr-wait"}: return out("PR-WAIT", "ready issues wait on their PR: " + " ".join(f"#{n}" for n in iss))
    if kinds == {"start-gate"}: return out("START-GATE", "the start gate holds ready issues (clock hold or script close, #4344): " + " ".join(f"#{n}" for n in iss))
    if "start-guard" in kinds: return out("START-GUARD", "the start guard refused: " + " ".join(f"#{n}" for n in iss))
    if "stale-session" in kinds: return out("STALE-SESSION", "ready issues have a fresh branch or live session: " + " ".join(f"#{n}" for n in iss))
    if "same-file" in kinds: return out("SAME-FILE", "ready issues name the same file as an issue in progress: " + " ".join(f"#{n}" for n in iss))
    if core_full: return out("CORE-FULL", "core limit full: only core issues are ready")
    if not ready: return out("NO-READY", "no ready issue")
    free = busy is not None and isinstance(lanes, int) and lanes > busy
    if free or (sp and sp != "pass_now picked nothing"):      # #3206: a free lane (or picks that were emptied) and no refusal recorded: the exact step, never the generic "no free lane"
        if started: return out("NO-START", f"{lanes} lane(s) allowed, {busy} working ({started} started this pass), {ready} ready issue(s): " + (sp or "no refusal recorded for the free lane"))
        return out("NO-START", f"{lanes} lane(s) allowed, {busy} working, " + (f"{ready} labelled ready, {startable} startable" if startable is not None else f"{ready} ready issue(s)") + ": " + (sp or "no refusal recorded, yet nothing started (unexplained: check the start path)"))
    full = busy is not None and isinstance(lanes, int) and busy >= lanes      # #4098: no refusal and the lanes are full: name who holds them
    return out("GOV-LANES", (gv.get("why") or "no free lane") + (f": {busy} of {lanes} lane(s) busy" + (" (" + ", ".join(f"#{n} ({k})" for n, k in busy_list) + ")" if busy_list else "") if full else ""))

def pc_blocks(pc_busy, local_lanes, cloud_lanes, allowed=None):
    """#3136: PC load is the reason only when it stopped a LOCAL start that was wanted: local lanes exist and no cloud lane could have taken the work.
    #4031: `allowed` = the governor's lanes; 0 (day limit, budget 0, stop) = no start is wanted at all, so PC load holds nothing (None = not known, as before)."""
    return bool(pc_busy) and local_lanes > 0 and cloud_lanes <= 0 and (allowed is None or allowed > 0)

def age_s(runs, now=None):
    """#3136: seconds since the last runner pass wrote pass.json; None when there is no file."""
    try: return max(0, (time.time() if now is None else now) - json.loads((Path(runs) / "pass.json").read_text(encoding="utf-8")).get("at", 0))
    except (OSError, ValueError, TypeError, AttributeError): return None

def saved(runs, now=None):
    """-> (code, [issues]) of the last pass that started nothing or left a lane free (#5486); ('', []) when none, or older than MAX_AGE_S."""
    try:
        d = json.loads((Path(runs) / "pass.json").read_text(encoding="utf-8"))
        if (time.time() if now is None else now) - d.get("at", 0) > MAX_AGE_S: return "", []
        return str(d.get("code") or ""), [int(n) for n in d.get("issues") or []]
    except (OSError, ValueError, TypeError): return "", []

def saved_step(runs, now=None):
    """#4098: the named step (pass_choice) the last pass that started nothing saved; '' when none or older than MAX_AGE_S."""
    try:
        d = json.loads((Path(runs) / "pass.json").read_text(encoding="utf-8"))
        return "" if (time.time() if now is None else now) - d.get("at", 0) > MAX_AGE_S else str(d.get("step") or "")
    except (OSError, ValueError, TypeError): return ""

LOG_MARKS = ("GitHub read refused", "budget guard", "refused:", " refused", "not started", "model starts (cap", "parked", "rate limit")      # #3626: runner.log words of a refused / held start

def log_blocker(runs, now=None, max_age=MAX_AGE_S, tail_bytes=65536):
    """#3626: the FIRST blocker of the last `max_age` seconds in .runs/runner.log (a line `YYYY-MM-DD HH:MM:SS <text>` holding one of LOG_MARKS), as `<text> (log HH:MM)`;
    '' when there is none or the log is unreadable. Lets an idle alarm say why (budget guard, refused pick, start cap) when the saved pass code is missing. Never raises."""
    try:
        now = time.time() if now is None else now
        with open(Path(runs) / "runner.log", "rb") as f:
            f.seek(0, 2); f.seek(max(0, f.tell() - tail_bytes)); lines = f.read().decode("utf-8", "replace").splitlines()
        for line in lines:
            try: at = time.mktime(time.strptime(line[:19], "%Y-%m-%d %H:%M:%S"))
            except ValueError: continue
            if 0 <= now - at <= max_age and any(m in line[19:] for m in LOG_MARKS): return f"{line[19:].strip()[:200]} (log {line[11:16]})"
    except OSError: pass
    return ""

def alarm_why(runs, fallback="", now=None, pass_expected=True, startable=None):
    """The reason text of a stall alarm. #3136: no pass for 15+ min -> 'no runner pass for N min' (never an old reason); else the saved code (+ issues) with its age."""
    age = age_s(runs, now)
    if age is not None and age >= MAX_AGE_S:
        if not pass_expected: return f"nothing startable, so no pass is expected (last pass {int(age // 60)} min ago; work waits on written rules)"      # #4384: a pass starts only when something is startable
        return f"no runner pass for {int(age // 60)} min"
    code, iss = saved(runs, now)
    if startable is not None and iss and not set(iss) & set(startable): code = ""      # #5263: the saved reason is about other tasks only
    if not code: return fallback or log_blocker(runs, now)      # #3626: no saved code, no given reason: the first blocker runner.log names
    st = saved_step(runs, now)
    return code + (": " + " ".join(f"#{n}" for n in iss[:5]) if iss else "") + (f" [{st}]" if st else "") + f" (saved {int((age or 0) // 60)} min ago)"

REFUSED_ALARM_S = 30 * 60      # #5056: every pick refused this long -> ALL-PICKS-REFUSED

def refused_all(why, refused):
    """#5056: {issue: rule} when the last pass_choice refused every pick (start checks or run cap; runner.PICK_WHY / PICK_REFUSED), else {}. A copy: the next pass_choice clears the original."""
    return dict(refused) if why and why[0].startswith(("start checks: all", "run cap:")) else {}

def cap_refused(issues, capped, free):
    """#5056: {issue: rule} of the tasks the run cap left out before the picks; {} with no free lane (then the lanes, not the cap, hold them)."""
    return {i["number"]: f"run cap ({capped[i['number']]})" for i in issues if free and i["number"] in capped and not ({"in-progress"} | NL.HELD) & set(i["labels"])}

def refused_alarm(runs, now=None):
    """#5056: the alarm text when every pick of the runner passes has been refused for over 30 min (pass.json refused_since), naming the rule per pick; else ''."""
    try:
        d = json.loads((Path(runs) / "pass.json").read_text(encoding="utf-8"))
        now = time.time() if now is None else now
        since, ref = d.get("refused_since"), d.get("refused") or {}
        if not isinstance(since, (int, float)) or not ref or now - since < REFUSED_ALARM_S or now - (d.get("refused_at") or d.get("at", 0)) > MAX_AGE_S: return ""
        return (f"ALL-PICKS-REFUSED (runner): every pick refused for {int((now - since) // 60)} min: " + "; ".join(f"#{n}: {w}" for n, w in sorted(ref.items(), key=lambda x: int(x[0])))
                + ". Action: clear the rule that holds each pick (lock, PR wait, run cap, follow-up rule).")
    except (OSError, ValueError, TypeError, AttributeError): return ""

def refine(runs, refusal, now=None):
    """#2747: the SOS stall alarm's refusal: the runner's live code, or, when it only knows 'other', the saved pass reason (PR-WAIT, STALE-SESSION, ...)."""
    return alarm_why(runs, refusal, now, pass_expected=False) if refusal == "other" else refusal
