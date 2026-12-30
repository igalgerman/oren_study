"""#241 durable reminders: a line 'Due: YYYY-MM-DD HH:MM' (the owner's local time) in an open issue body is a reminder.
The watchdog checks every EVERY_S (one gh issue list). Due time passed and no 'Due reached' comment for that time yet ->
post that comment (so it fires once; the state is on GitHub and survives restarts). Dispatch owner reminders through
the question channel and executor work through task_trigger. Send remaining due work to the orchestrator.
A bad date is ignored. Pure functions take gh JSON with labels as names; tick() does the side effects through an injected gh."""
import json, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runner as R
import pc_down as PD
import trust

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

SET_BY = "set by script #6722"      # the mark of a day the stuck pass wrote (wait_labels.stuck_pass): a deadline, not a wait

def due_line(body):
    """The whole line due_of reads, or ''."""
    body = body or ""
    m = DUE_RE.search(body)
    if not m: return ""
    end = body.find("\n", m.end())
    return body[body.rfind("\n", 0, m.start(1)) + 1:len(body) if end < 0 else end]

def candidates(issues, now):
    """Open issues whose Due time has passed (whether already reminded is checked on their comments). A day the stuck pass set
    is not here: the orchestrator gets those as one list (#6722)."""
    return [i for i in issues if i.get("state", "OPEN") == "OPEN" and (d := due_of(i.get("body"))) and d[1] <= now
            and SET_BY not in due_line(i.get("body"))]

def comment_text(due, missed=False):
    return f"Due reached ({due}). Reminder from the watchdog (#241)." + (" Fired at start: missed during PC off (#3564)." if missed else "")

def reminded(due, comments):
    return any((c.get("body") or "").startswith(f"Due reached ({due})") for c in comments)

def _ask(window, question):
    import owner_q
    return owner_q.post(window, question, why="הגיע מועד שנקבע למשימה והיא מחכה להחלטה שלך", keep="judgment", card=owner_q.worker_card(window))   # #3399, #3737

def _read_json(gh, empty, *args):
    """-> the parsed answer of one gh read, or None: gh failed or handed back a cut answer."""
    rc, out = gh(*args)
    if rc: return None
    try: return json.loads(out or empty)
    except ValueError: return None

def read_open(gh=None):
    """#4971: the ONE read of a pass: open issues with body and comments (labels as names); None when GitHub is unreadable.
    #6537: when the read with comments fails (GitHub cuts the big answer), the same list without them: those issues have no "comments" key.
    The watchdog shares it between this tick and task_trigger.tick."""
    for fields in ("number,title,state,labels,body,comments,author", "number,title,state,labels,body,author"):
        issues = _read_json(gh or R.gh, "[]", "issue", "list", "--state", "open", "--limit", "5000", "--json", fields)
        if issues is not None:
            return [{**i, "labels": [l["name"] if isinstance(l, dict) else l for l in i.get("labels") or []]} for i in issues]
    return None

def due_now(now=None, st=None):
    """True when the next tick() would run (EVERY_S passed)."""
    return (now or time.time()) - (_st if st is None else st).get("at", 0) >= EVERY_S

def tick(gh=None, tell=print, log=print, now=None, ask=_ask, st=None, issues=False, remind=None):
    """-> [issue numbers reminded now], or None when not run (too soon / gh error).
    issues: the open issues already read this pass (read_open; None = unreadable); left out -> tick reads them itself."""
    gh, now, st = gh or R.gh, now or time.time(), _st if st is None else st
    if now - st.get("at", 0) < EVERY_S: return None
    st["at"] = now
    if issues is False: issues = read_open(gh)
    if issues is None: log("due: GitHub unreadable"); return None
    from task_trigger import handles_due

    if remind is None:
        def remind(rule, subject, text):
            tell(text)

    done = []
    if any("comments" not in i for i in issues):      # #6537: the warning is posted once only by reading the comments
        log("due: list read without comments; ignored-Due warning (#2894) skipped this pass")
    for i in issues:
        if i.get("state", "OPEN") != "OPEN" or not trust.ok(i) or "comments" not in i: continue
        lost = ignored_due(i.get("body"), trust.only(i.get("comments")), now)
        if lost and not gh("issue", "comment", str(i["number"]), "--body", warn_text(lost))[0]:
            remind("DUE-IGNORED", f"#{i['number']}:{','.join(lost)}",
                   f"DUE IGNORED (#2894): #{i['number']} {i.get('title', '')} has a future Due ({', '.join(lost)}) the watchdog does not read. Fix the line.")
    for i in candidates(trust.only(issues), now):
        n, due = i["number"], due_of(i["body"])[0]
        if reminded(due, i.get("comments") or []): continue          # #4971: the listed comments already show it: no read per issue
        seen = _read_json(gh, "{}", "issue", "view", str(n), "--json", "comments")   # the list may hold only the last comments: confirm before posting
        if seen is None: log(f"due: #{n} comments unreadable, its reminder skipped (retried next pass)"); continue
        if reminded(due, seen.get("comments", [])): continue
        missed = PD.missed_due(due_of(i["body"])[1], PD.load())
        if gh("issue", "comment", str(n), "--body", comment_text(due, missed))[0]: continue   # not posted: retried next pass, nobody told yet
        log(f"due: #{n} reminded ({due})")
        if "owner" in i["labels"]: ask(f"#{n}", f"QUESTION: תזכורת: הגיע הזמן ({due}) - {i.get('title', '')}")
        elif not handles_due(i):
            remind("DUE-REACHED", f"#{n}:{due}",
                   f"DUE REACHED (#241): #{n} {i.get('title', '')} (Due: {due}){' - missed during PC off' if missed else ''}. Do what it says now.")
        done.append(n)
    return done

_st = {}
