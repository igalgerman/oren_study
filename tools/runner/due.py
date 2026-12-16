"""#241 durable reminders: a line 'Due: YYYY-MM-DD HH:MM' (the owner's local time) in an open issue body is a reminder.
The watchdog checks every EVERY_S (one gh issue list). Due time passed and no 'Due reached' comment for that time yet ->
post that comment (so it fires once; the state is on GitHub and survives restarts), tell the orchestrator, and for an
issue labelled `owner` post an owner question (#193), which opens the question popup (#220).
A bad date is ignored. Pure functions take gh JSON with labels as names; tick() does the side effects through an injected gh."""
import json, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runner as R
import pc_down as PD

EVERY_S = 600
DUE_RE = re.compile(r"(?im)^[\s*_>-]*Due:?[*_]*:?\s+(\d{4}-\d{2}-\d{2}\s+\d{1,2}:\d{2})\b")

def due_of(body):
    """-> (text, epoch) of the issue's 'Due:' line, or None (no line / bad date)."""
    m = DUE_RE.search(body or "")
    if not m: return None
    text = " ".join(m[1].split())
    try: return text, time.mktime(time.strptime(text, "%Y-%m-%d %H:%M"))
    except (ValueError, OverflowError): return None

ANY_RE = re.compile(r"(?i)\bDue:?[*_]*:?\s+(\d{4}-\d{2}-\d{2}\s+\d{1,2}:\d{2})\b")
TIME_RE = re.compile(r"\d{4}-\d{2}-\d{2}\s+\d{1,2}:\d{2}")
WARN_MARK = "Due ignored warning (#2894)"

def warn_text(dates):
    return f"{WARN_MARK}: reminder time {', '.join(dates)} is not on its own first line of the body, so the watchdog does not read it. Put 'Due: YYYY-MM-DD HH:MM' alone at the start of a body line."

def _epoch(text):
    try: return time.mktime(time.strptime(" ".join(text.split()), "%Y-%m-%d %H:%M"))
    except (ValueError, OverflowError): return None

def ignored_due(body, comments, now):
    """#2894: future Due times written where due_of does not look (comment, mid-line, a second body line)."""
    used = due_of(body)
    out = []
    warned = {" ".join(t.split()) for c in comments or [] if (c.get("body") or "").startswith(WARN_MARK)
              for t in TIME_RE.findall(c.get("body") or "")}      # #2930: a time already warned about is not warned again
    for text in [body or ""] + [c.get("body") or "" for c in comments or [] if not (c.get("body") or "").startswith(WARN_MARK)]:
        for m in ANY_RE.finditer(text):
            t = " ".join(m[1].split())
            e = _epoch(t)
            # #2930: the time due_of(body) reads is fine wherever it is repeated (body or comment)
            if e and e > now and not (used and t == used[0]) and t not in warned and t not in out: out.append(t)
    return out

def candidates(issues, now):
    """Open issues whose Due time has passed (whether already reminded is checked on their comments)."""
    return [i for i in issues if i.get("state", "OPEN") == "OPEN" and (d := due_of(i.get("body"))) and d[1] <= now]

def comment_text(due, missed=False):
    return f"Due reached ({due}). Reminder from the watchdog (#241)." + (" Fired at start: missed during PC off (#3564)." if missed else "")

def reminded(due, comments):
    return any((c.get("body") or "").startswith(f"Due reached ({due})") for c in comments)

def _ask(window, question):
    import owner_q
    return owner_q.post(window, question, why="הגיע מועד שנקבע למשימה והיא מחכה להחלטה שלך", keep="judgment", card=owner_q.worker_card(window))   # #3399, #3737

def tick(gh=None, tell=print, log=print, now=None, ask=_ask, st=None, scope=None):
    """-> [issue numbers reminded now], or None when not run (too soon / gh error).
    scope (#860): None = every issue; 'plain' = not the `owner` ones (cloud-watch); 'owner' = only the `owner` ones (the PC while cloud-watch is fresh)."""
    gh, now, st = gh or R.gh, now or time.time(), _st if st is None else st
    if now - st.get("at", 0) < EVERY_S: return None
    st["at"] = now
    rc, out = gh("issue", "list", "--state", "open", "--limit", "5000", "--json", "number,title,state,labels,body,comments")
    if rc: log("due: GitHub unreadable"); return None
    issues = [{**i, "labels": [l["name"] if isinstance(l, dict) else l for l in i["labels"]]} for i in json.loads(out or "[]")]
    if scope: issues = [i for i in issues if ("owner" in i["labels"]) == (scope == "owner")]
    done = []
    for i in issues:
        if i.get("state", "OPEN") != "OPEN" : continue
        lost = ignored_due(i.get("body"), i.get("comments"), now)
        if lost and not gh("issue", "comment", str(i["number"]), "--body", warn_text(lost))[0]:
            tell(f"DUE IGNORED (#2894): #{i['number']} {i.get('title', '')} has a future Due ({', '.join(lost)}) the watchdog does not read. Fix the line.")
    for i in candidates(issues, now):
        n, due = i["number"], due_of(i["body"])[0]
        rc, out = gh("issue", "view", str(n), "--json", "comments")
        if rc: continue
        if reminded(due, json.loads(out or "{}").get("comments", [])): continue
        missed = PD.missed_due(due_of(i["body"])[1], PD.load())
        if gh("issue", "comment", str(n), "--body", comment_text(due, missed))[0]: continue   # not posted: retried next pass, nobody told yet
        tell(f"DUE REACHED (#241): #{n} {i.get('title', '')} (Due: {due}){' - missed during PC off' if missed else ''}. Do what it says now.")
        log(f"due: #{n} reminded ({due})")
        if "owner" in i["labels"]: ask(f"#{n}", f"QUESTION: תזכורת: הגיע הזמן ({due}) - {i.get('title', '')}")
        done.append(n)
    return done

_st = {}
