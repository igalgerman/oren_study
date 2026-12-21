"""#4343 part 1B, row 8 of design section 13: the alarm and observer text that becomes an issue ("Seen on day X"). One open issue per alarm CAUSE, repeats are comments,
and the issue is made ready only after the still-true check (still_true.py "alarm-text": is the alarm still raised?) has passed TWICE. Pure and injectable: no gh here.
cause_key(title) -> the cause of a title with dates, day numbers, counts and issue numbers taken out (so "Seen on day 3: X" and "Seen on day 4: X" are one cause).
file_alarm(title, body, active, open_issues, file, comment, state, now) -> ('comment', n) repeat | ('held', None) not yet confirmed (asked again next pass) | ('filed', n).
  open_issues = [{"number", "title"}], file(title, body) -> number|None (the filer adds ready-for-agent only on 'filed'), comment(n, text) -> bool, state = a dict the caller persists.
Flag `alarm-text` = "off": always ('filed', n), no dedupe, no check (today's behaviour). Every comment and every hold is logged with hygiene_log (one undo line)."""
import re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import hygiene_flags as HF
import still_true as ST

def cause_key(title):
    t = (title or "").lower()
    t = re.sub(r"seen on day\s*\S+", " ", t)
    t = re.sub(r"\d{4}-\d{2}-\d{2}|\d{1,2}:\d{2}|#\d+|\b[0-9a-f]{7,}\b|\d+", " ", t)
    return re.sub(r"[^a-z֐-׿]+", " ", t).strip()[:80]

def file_alarm(title, body, active, open_issues, file, comment, state, now=None):
    now = time.time() if now is None else now
    if not HF.on("alarm-text"): return "filed", file(title, body)
    key = cause_of(title)
    same = [i for i in open_issues or [] if cause_of(i.get("title")) == key]
    counts = state.setdefault("counts", {})
    if same:
        n = min(i["number"] for i in same); counts[key] = counts.get(key, 1) + 1
        if comment(n, f"Seen again ({counts[key]} times) on {__import__('israel_time').day(now)}: {title[:140]}"):
            import hygiene_log; hygiene_log.log_action("fold", n, "alarm_text", f"repeat of the same alarm cause: a comment, no second issue (count {counts[key]})", {"comment_on": n})
        return "comment", n
    if not ST.ready_after("alarm-text", {"active": active, "id": key}, passes=state.setdefault("passes", {}), key=key):
        if state["passes"].get(key) == 1: import hygiene_log; hygiene_log.log_action("hold", 0, "alarm_text", f"alarm not filed yet: the still-true check has not passed twice ({key[:60]})", {"key": key})
        return "held", None
    n = file(title, body)
    if n: counts[key] = 1
    return "filed", n

# ---- the real filer path (tools/file.py): an alarm or observer text is an issue that says "Seen on day X" or names a watchdog alarm rule (alarm_names.RULE_HE) as a whole word ----
TITLE_RE = re.compile(r"(?i)^\s*seen on day\b")
ACTIVE_S = 6 * 3600

def rule_in(title):
    """The alarm rule named in the title as a WHOLE word (an upper-case rule such as WAITS-NO-CARD; a short one such as CI never matches inside another word), else ''."""
    try:
        import alarm_names
        t = title or ""
        return next((r for r in sorted(alarm_names.RULE_HE, key=len, reverse=True) if len(r) >= 3 and re.search(r"(?<![A-Za-z0-9-])" + re.escape(r) + r"(?![A-Za-z0-9-])", t)), "")
    except Exception: return ""

def is_alarm_title(title): return HF.on("alarm-text") and bool(TITLE_RE.match(title or "") or rule_in(title))

def cause_of(title):
    """The cause of an alarm text: the alarm rule it names, else the title with dates and numbers taken out."""
    r = rule_in(title)
    return ("rule:" + r.lower()) if r else cause_key(title)

def alarm_active(title, now=None, sent=None):
    """The still-true check's fact: True when the watchdog's alert log (.runs/alerts.json, key "RULE|subject") has an alert of a rule named in the title (as a whole word) raised in the last 6 h; False when none; None when the log cannot be read."""
    now = time.time() if now is None else now
    try:
        if sent is None:
            import alerts; sent = alerts.load().get("sent") or {}
        t = title or ""
        return any(re.search(r"(?<![A-Za-z0-9-])" + re.escape(str(k).split("|")[0]) + r"(?![A-Za-z0-9-])", t, re.I) and now - float((v or {}).get("last", 0)) < ACTIVE_S
                   for k, v in sent.items() if str(k).split("|")[0])
    except Exception: return None

def for_filing(title, open_issues, comment, state, active=None, now=None):
    """The ONE call of tools/file.py for an alarm text. -> ("comment", n, ready_now) a repeat of an open cause: the comment is posted, nothing is filed, and ready_now is True when
    that open issue is not ready yet and the still-true check has now passed twice (the filer then adds `ready-for-agent` to it) | ("file", ready) file a new one, ready only when the check passed twice.
    state = dict the caller persists (counts, passes)."""
    now = time.time() if now is None else now
    if active is None: active = alarm_active(title, now)
    key = cause_of(title)
    open_issues = [i for i in open_issues or [] if "creator:alarm" in [(l.get("name") if isinstance(l, dict) else l) for l in i.get("labels") or []]]      # #4655: only alarm-made issues are matched; another creator's issue is never commented or relabelled
    same = [i for i in open_issues if cause_of(i.get("title")) == key]
    if same:
        n = min(i["number"] for i in same)
        file_alarm(title, "", bool(active), open_issues, lambda *a: None, comment, state, now)
        is_ready = any("ready-for-agent" in [(l.get("name") if isinstance(l, dict) else l) for l in i.get("labels") or []] for i in same)
        ok = ST.ready_after("alarm-text", {"active": active, "id": key}, passes=state.setdefault("passes", {}), key=key)
        return "comment", n, bool(ok and not is_ready and not state.setdefault("readied", {}).get(str(n)))
    return "file", bool(ST.ready_after("alarm-text", {"active": active, "id": key}, passes=state.setdefault("passes", {}), key=key))
