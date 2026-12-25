#!/usr/bin/env python3
"""#2108 / #2434: the nightly GAME retro, PC side. No claude.ai scheduled task (it cannot be created from a session, owner decision 5 Dec: A) and no cloud
play-log key: the watchdog starts ONE headless read-only run at 23:30 Israel (`tick` -> `run_once`) that reads the private play summaries (tools/playlog.py,
its HOME), and the FULL report goes ONLY to the private drop `game-retro-<date>` (tools/runner/dot_drop.py) and to HOME/reports (private, outside the repo). No Slack.
#3305: its closed-form `ACTION: <check> | <area id> | <kind>` lines are filed by Python (game_health_file.file_report, duplicate check, 3 a day shared); the report text never reaches GitHub. Alarm `GAME-RETRO-IDLE` when no report
reached the drop 24 h after the last one. Older `Game retro <date>` issues (the first design, #2108) still get the neutral-text and answer-line checks:
  GAME-RETRO: <recommendation, neutral> | EVIDENCE: <#n> [| ANSWER: <#issue | declined: reason>]
Helpers:
  parse_recs / unanswered / over_cap   the recommendation lines and the ones with no answer yet (line tail or ANSWER comment, #3509)
  neutral_problems(body, forms)        the kid-name guard + no play numbers (percent, minutes, quoted words) in the public text
  slot_ts / idle_due                   the slot 23:30 Israel; no game retro 24 h after the last one = ONE alarm per missed day
  due / run_once / tick                the watchdog step: start the run when the slot is due, write the drop, idle alarm; old-issue checks
"""
import re, subprocess, sys
import model_pins, testguard
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import israel_time as IT
import game_health_file as F   # #3305: closed lists + the ACTION-line filer; it never reads play data

TITLE_PREFIX = "Game retro "
SLOT_HOUR, SLOT_MIN = 23, 30
IDLE_H = 26      # hours after the last reported SLOT (23:30), not after the upload: a late tick and the run itself fit in the 2 h of grace
MAX_RECS = 7
EVERY_S = 1800
RULE = "GAME-RETRO"
REC = re.compile(r"^GAME-RETRO:\s*(.*?)\s*(?:\|\s*EVIDENCE:\s*(.*?))?\s*(?:\|\s*ANSWER:\s*(.*?))?\s*$", re.M)

PROMPT = """You are the GAME RETRO of the study game ({date}): how the game plays and where it fails. Read-only: you change nothing.
Use the play-review skill: read the last 24 h of private play summaries with `python3 tools/playlog.py day {date} --by retro` (and the game checks if they exist).
Output the report, in English, then ONE short paragraph in plain Hebrew for the owner (findings, recommendation). The report stays private, so details are allowed
there, but never copy the kid's real name. Say 'the kid'.
End with at most 3 action lines, each on its own line, ids only, exactly this form:
  ACTION: <check id> | <area id> | <kind>
check id from {checks}; area id = an id of the game's universe.json (a screen, world, item or mission); kind from {kinds}.
Never a number, a sentence or a word of the kid in an ACTION line: Python files each valid line as a neutral task (a line that does not fit is dropped). No ACTION line = nothing is filed."""
TOOLS = ["Read", "Grep", "Glob", "Bash(python3 tools/playlog.py:*)", "Bash(git log:*)"]
TIMEOUT_S = 900
RETRY_S = 6 * 3600
RUN = subprocess.run         # tests swap in a fake claude

def drop_name(date):
    return "game-retro-" + date

def build_prompt(date):
    return PROMPT.format(date=date, checks=", ".join(F.CHECKS), kinds=", ".join(F.KINDS))

def command(model="opus", effort="medium"):
    import shutil
    return model_pins.pin([shutil.which("claude") or "claude", "-p", "--model", model, "--effort", effort, "--no-session-persistence",
            "--tools", "Read,Grep,Glob,Bash", "--allowedTools", *TOOLS])

def ask_claude(prompt, cwd=None):
    """-> (ok, text). One headless read-only run on the PC (the subscription, like nightly.py)."""
    if testguard.real_claude(RUN): return False, "BLOCKED (#5974): a test started a real claude"
    import runner as R
    import usage_entities as UE; UE.log_start("game_retro", "opus")   # #1482
    try:
        p = RUN(command(), input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_S, cwd=str(cwd or R.ROOT), creationflags=R.no_window())
    except subprocess.TimeoutExpired: return False, "timeout"
    except OSError: return False, "could not start claude"
    if p.returncode or not (p.stdout or "").strip(): return False, f"claude exit {p.returncode}"
    return True, p.stdout.strip()

def date_of(now):
    return IT.now_il(now).strftime("%Y-%m-%d")

def is_done(st, slot):
    """#3076: the slot has its report. A done_slot one second off the real slot (saved by the old float jitter) still counts."""
    d = st.get("done_slot")
    return isinstance(d, (int, float)) and abs(d - slot) <= 1

def due(now, st):
    """True when the latest 23:30 slot has no report in the drop yet and the last failed try is older than RETRY_S."""
    slot = slot_ts(now)
    if is_done(st, slot): return False
    return now - st.get("tried", 0) >= RETRY_S

def run_once(now, st, ask=None, put=None, log=lambda m: None, fileit=None):
    """The report of the slot's day -> the private drop. Logs ONE neutral line (no content). -> 'dropped' | 'failed'."""
    if put is None:
        import dot_drop; put = lambda n, t: dot_drop.call("PUT", n, t)[0]
    slot = slot_ts(now); date = date_of(slot); st["tried"] = now
    ok, text = (ask or ask_claude)(build_prompt(date))
    if not ok:
        log(f"game retro {date}: the run failed ({text[:60]})"); return "failed"
    status = put(drop_name(date), text)
    if status != 200:
        log(f"game retro {date}: the drop did not take the report (HTTP {status})"); return "failed"
    st["done_slot"] = int(slot); st["last_drop"] = now; st["last_date"] = date
    log(f"game retro {date}: the report is in the private drop {drop_name(date)} ({len(text)} chars)")
    try:       # #3305: save privately + file the closed-form ACTION lines (counts only in the log)
        r = (fileit or F.file_report)(text, drop_name(date), IT.now_il(slot).strftime("%G-W%V"), now)
        log(f"game retro {date}: actions filed {r['filed']}, waiting {r['waiting']}, dropped {r['dropped']}")
    except Exception as e:
        log(f"game retro {date}: action filing failed ({type(e).__name__})")
    return "dropped"

def parse_recs(body):
    return [{"n": i, "text": m.group(1), "evidence": m.group(2) or "", "answer": (m.group(3) or "").strip()}
            for i, m in enumerate(REC.finditer(body or ""), 1)]

ANS = re.compile(r"^\s*ANSWER\s+(\d+)\s*:\s*(#\d+|declined:\s*\S.*)\s*$", re.M | re.I)   # the comment form, as in retro_answers.py

def unanswered(body, comments=()):
    """#3509: an answer is the `| ANSWER:` tail of the line OR an `ANSWER <n>: #issue | declined: reason` comment (issue 2120 was answered by comment)."""
    done = {int(m.group(1)) for c in comments or () for m in ANS.finditer(c or "")}
    return [r for r in parse_recs(body) if not r["answer"] and r["n"] not in done]

def read_comments(gh, repo, number):
    """-> [comment bodies], or None when they cannot be read (an error or not a list): then no 'unanswered' alarm (#3509)."""
    try:
        got = gh(f"repos/{repo}/issues/{number}/comments?per_page=100")
    except Exception:
        return None
    if not isinstance(got, list): return None
    return [str((c or {}).get("body") or "") for c in got]

def over_cap(body):
    return len(parse_recs(body)) > MAX_RECS

NUMBERS = [re.compile(r"\d+\s*%"), re.compile(r"\d+\s*(?:minutes?|mins?|hours?|seconds?|דקות|דקה|שעות)\b", re.I),
           re.compile(r"[֐-׿]+\s*[\"'“”]|[\"'“”][^\"'“”]*[֐-׿]")]

def neutral_problems(body, forms):
    """-> list of problems: the kid's name (forms = name_guard.known_forms() or ([], [])), a percentage, minutes/hours, a quoted Hebrew word."""
    out = []; hes, ens = forms or ([], [])
    low = (body or "")
    for n in list(hes) + list(ens):
        if n and n.lower() in low.lower(): out.append("kid name"); break
    for rx, what in zip(NUMBERS, ("percentage", "minutes or hours", "quoted kid word")):
        if rx.search(low): out.append(what)
    return out

def slot_ts(now):
    """Epoch of the latest 23:30 Israel at or before `now`."""
    il = IT.now_il(now)
    slot = il.replace(hour=SLOT_HOUR, minute=SLOT_MIN, second=0, microsecond=0)
    if slot > il: slot -= timedelta(days=1)
    return float(round(now - (il - slot).total_seconds()))     # #3076: a whole second, the same for every `now` inside the slot

def idle_due(now, last_ts, st):
    """True once per missed day: IDLE_H hours (and each further 24 h) after the last game retro, or no retro ever."""
    base = last_ts if last_ts is not None else 0
    if now - base < IDLE_H * 3600: return False
    k = int((now - base) // 86400) if last_ts is not None else 1
    key = f"{int(base)}:{k}"
    if st.get("idle") == key: return False
    st["idle"] = key
    return True

def _ts(iso):
    return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()

def _save(save):
    try:
        if save: save()
    except Exception: pass

def tick(now, st, gh, repo, alarm, forms=None, launch=None, ask=None, put=None, log=lambda m: None, save=None):
    """Watchdog step, at most every 30 min. `gh(path)` = REST read, `alarm(rule, subject, text)` injected; `launch(fn)` runs the report off the watchdog
    thread (default: inline). Never raises. -> 'gate' | 'ok' | 'error'."""
    if now - st.get("last", 0) < EVERY_S: return "gate"
    st["last"] = now
    try:
        if due(now, st) and now - st.get("running_at", 0) > TIMEOUT_S + 120:     # a stale flag (crash) frees itself
            st["running_at"] = now
            st["tried"] = now; _save(save)                       # #3076: `tried` is on disk before the paid run starts
            def job():
                try:
                    run_once(now, st, ask, put, log)
                finally:
                    st["running_at"] = 0; _save(save)            # #3076: done_slot / last_drop reach disk when the run ends
            (launch or (lambda f: f()))(job)
        base = st.get("done_slot") or slot_ts(st.setdefault("since", now))     # the slot of the last report (stable), else the slot before the first sight
        if now - st.get("running_at", 0) > TIMEOUT_S + 120 and idle_due(now, base, st):   # never while tonight's run is still going
            alarm(RULE + "-IDLE", "game-retro", "GAME RETRO: no report reached the private drop 26 h after the last report slot (the nightly PC run at 23:30 failed or "
                  "did not start; see watchdog.log). The inspector checks it. No owner step.")
        import urllib.parse
        q = urllib.parse.quote(f'repo:{repo} is:issue in:title "{TITLE_PREFIX.strip()}"')
        found = [i for i in (gh(f"search/issues?q={q}") or {}).get("items") or [] if str(i.get("title", "")).startswith(TITLE_PREFIX)]
        found.sort(key=lambda i: _ts(i.get("created_at")), reverse=True)
        if found:
            top = found[0]
            if forms is None:
                try:
                    import name_guard; forms = name_guard.known_forms()
                except Exception: forms = None
            bad = neutral_problems(top.get("body") or "", forms)
            if bad and st.get("bad") != top.get("number"):
                st["bad"] = top.get("number")
                alarm(RULE + "-PRIVACY", f"#{top.get('number')}", f"GAME RETRO #{top.get('number')}: the public text has {', '.join(bad)}; edit the issue now (play data never goes to GitHub, #786).")
            # the answer lines are due by the NEXT run: report the previous retro's unanswered ones, once
            for old in found[:3]:
                if now - _ts(old["created_at"]) < IDLE_H * 3600: continue
                if not unanswered(old.get("body") or ""): continue
                comments = read_comments(gh, repo, old.get("number"))
                if comments is None: continue                      # #3509: unreadable comments never count as 'no answer'
                miss = unanswered(old.get("body") or "", comments)
                key = f"{old.get('number')}:{len(miss)}"
                if miss and key not in st.setdefault("told", []):
                    st["told"].append(key)
                    alarm(RULE + "-ANSWERS", f"#{old.get('number')}", f"GAME RETRO #{old.get('number')}: {len(miss)} recommendation(s) still have no answer line "
                          f"(#{', #'.join(str(r['n']) for r in miss)} in order): file an issue or write 'declined: reason'.")
        return "ok"
    except Exception:
        return "error"
