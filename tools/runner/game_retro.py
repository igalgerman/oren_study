#!/usr/bin/env python3
"""#2108: the nightly GAME retro (docs/agents/cloud-tasks.md, section 'Game retro'). The cloud task `Nightly game retro` (daily 23:30 Israel, after the
Factory retro) reads the private play summaries and opens ONE issue `Game retro <date>` with at most 7 lines
  GAME-RETRO: <recommendation, neutral> | EVIDENCE: <#n> [| ANSWER: <#issue | declined: reason>]
This module is the PC side. It touches NO play data and writes NO GitHub (the retro loop of #1826: every recommendation gets an answer line):
  parse_recs / unanswered / over_cap   the recommendation lines and the ones with no answer yet
  neutral_problems(body, forms)        the kid-name guard + no play numbers (percent, minutes, quoted words) in the public text
  slot_ts / idle_due                   the slot 23:30 Israel; no game retro 24 h after the last one = ONE alarm per missed day
  tick(...)                            the watchdog step: idle alarm, neutral-text alarm, unanswered list once the next run is due
"""
import re, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import israel_time as IT

TITLE_PREFIX = "Game retro "
SLOT_HOUR, SLOT_MIN = 23, 30
IDLE_H = 24
MAX_RECS = 7
EVERY_S = 1800
RULE = "GAME-RETRO"
REC = re.compile(r"^GAME-RETRO:\s*(.*?)\s*(?:\|\s*EVIDENCE:\s*(.*?))?\s*(?:\|\s*ANSWER:\s*(.*?))?\s*$", re.M)

def parse_recs(body):
    return [{"n": i, "text": m.group(1), "evidence": m.group(2) or "", "answer": (m.group(3) or "").strip()}
            for i, m in enumerate(REC.finditer(body or ""), 1)]

def unanswered(body):
    return [r for r in parse_recs(body) if not r["answer"]]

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
    return now - (il - slot).total_seconds()

def idle_due(now, last_ts, st):
    """True once per missed day: IDLE_H hours (and each further 24 h) after the last game retro, or no retro ever."""
    base = last_ts if last_ts is not None else 0
    if now - base < IDLE_H * 3600: return False
    k = int((now - base) // (IDLE_H * 3600)) if last_ts is not None else 1
    key = f"{int(base)}:{k}"
    if st.get("idle") == key: return False
    st["idle"] = key
    return True

def _ts(iso):
    return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()

def tick(now, st, gh, repo, alarm, forms=None):
    """Watchdog step, at most every 30 min. `gh(path)` = REST read, `alarm(rule, subject, text)` injected. Never raises. -> 'gate' | 'ok' | 'error'."""
    if now - st.get("last", 0) < EVERY_S: return "gate"
    st["last"] = now
    try:
        import urllib.parse
        q = urllib.parse.quote(f'repo:{repo} is:issue in:title "{TITLE_PREFIX.strip()}"')
        found = [i for i in (gh(f"search/issues?q={q}") or {}).get("items") or [] if str(i.get("title", "")).startswith(TITLE_PREFIX)]
        found.sort(key=lambda i: _ts(i.get("created_at")), reverse=True)
        last = _ts(found[0]["created_at"]) if found else None
        if idle_due(now, last, st):
            alarm(RULE + "-IDLE", "game-retro", "GAME RETRO: no 'Game retro <date>' issue 24 h after the last one. The scheduled task `Nightly game retro` "
                  "did not run or failed; check it (docs/agents/cloud-tasks.md, Game retro). No owner step.")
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
                miss = unanswered(old.get("body") or "")
                key = f"{old.get('number')}:{len(miss)}"
                if miss and key not in st.setdefault("told", []):
                    st["told"].append(key)
                    alarm(RULE + "-ANSWERS", f"#{old.get('number')}", f"GAME RETRO #{old.get('number')}: {len(miss)} recommendation(s) still have no answer line "
                          f"(#{', #'.join(str(r['n']) for r in miss)} in order): file an issue or write 'declined: reason'.")
        return "ok"
    except Exception:
        return "error"
