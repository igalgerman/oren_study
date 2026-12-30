"""#6596: the ONE state of an open task, by the names of GLOSSARY.md "Names the owner sees": nine states, the first line that fits, from the top.
The board (board.py `_work`), the console status card (console_state.py) and the topics table (topics.py) all read it. Pure: no file, no gh, no clock of its own.
The label `blocked` is never a state: only an OPEN blocker is. A task that fits no line is "unsorted" (לא מוינה), so the states add up to the open count.
The keys keep the code names of the board's parts (`can_start` = ready, `parked` = set aside)."""
import re
import time

import auto_wait as AW
import blocker_hygiene as BH
import due as DUE
import no_lane as NL
import prio_ladder as PL
import ready_hold

STATES = ("working", "waits_for_you", "stuck", "verifying", "merging", "blocked", "can_start", "unsorted", "parked")
NAMES = dict(zip(STATES, ("רצה", "מחכה לך", "תקועה", "באימות", "במיזוג", "חסומה", "מוכנה", "לא מוינה", "בצד")))
# a full limit leaves a task ready, with the limit as the reason
LIMIT_HE = {"factory": "תקרת עבודת התשתית", "run_cap": "תקרת הריצות או הטוקנים", "core": "מגבלת העבודה על הליבה", "day": "מגבלת היום",
            "same_file": "משימה רצה נוגעת באותו קובץ", "locked": "ניסיון ההפעלה הקודם סירב, ינוסה שוב בעוד שעה"}
REFUSED_HE = {"guard": "שומר ההתחלה סירב לה", "stopped": "נעצרה אחרי 3 ניסיונות שנכשלו, מחכה להחלטה", "parked": "הגיעה לתקרת ההתחלות"}
PR_HELD_HE = {"approver": "הבודק (Opus) בודק את ה-PR, אין כרטיס עד שיחליט", "refused": "ענית ״לא עכשיו״ על המיזוג",
              "stacked": "ה-PR שלה נשען על PR שלא מוזג", "pr_wait": "ה-PR הפתוח שלה מחכה", "owner": "ה-PR שלה מחכה לאישור מיזוג"}
_WAIT_LINE = re.compile(r"(?m)^Waits for (#\d+(?:, #\d+)*)(?:: same file (\S+))? \(auto\)")

def names(i): return {l.get("name") if isinstance(l, dict) else l for l in i.get("labels") or []}

OWN_REOPEN_S = 3600      # the runner's own reopen minutes after a merge (no `LIVE:` line yet) is not a reopen (runner.reopened_at's rule)

def merged_record(events):
    """-> {n} merged by the lasting record (stats.jsonl events): the PR cache keeps only 100 PRs (about a day). A later run (`start`, `resolve`,
    `retry`) or a `reopen` an hour or more after the merge takes the task out again. None / no events = nothing."""
    at = {}
    for e in sorted((e for e in events or [] if isinstance(e.get("issue"), int) and isinstance(e.get("ts"), (int, float))), key=lambda e: e["ts"]):
        n, kind = e["issue"], e.get("event")
        if kind == "merged": at[n] = e["ts"]
        elif kind in ("start", "resolve", "retry") or (kind == "reopen" and e["ts"] - at.get(n, e["ts"]) >= OWN_REOPEN_S): at.pop(n, None)
    return set(at)

RUN_OVER = "הריצה שלה נגמרה, מחכה למיזוג"      # the label is still on, no PR was seen

def facts(issues, prs=(), now=None, working=None, cards=None, held=None, ready=None, batch=None, record=()):
    """What `of` reads besides the task itself. issues = every open issue of the repo (blockers are looked up here); prs = its PRs, open and merged.
    working / ready = the lane line's sets (None = unknown: the labels say); cards = the issues with an open card to the owner (None = unknown);
    held = the lane line's hold record (its `due` = merged, waits for its Due time); batch = {member: batch number}; record = merged_record()."""
    opened, merged = set(), set()
    for p in prs or []:
        nums = {r.get("number") for r in p.get("closingIssuesReferences") or []}
        m = re.fullmatch(r"lane/(\d+)", p.get("headRefName") or "")
        nums |= {int(m[1])} if m else set()
        nums |= {int(n) for n in ready_hold.FIXES.findall(p.get("body") or "")}
        state = str(p.get("state", "OPEN")).upper()
        if state == "OPEN": opened |= nums
        elif state == "MERGED" or p.get("mergedAt"): merged |= nums
    if held is None: held = {"owner": sorted(ready_hold.owner_held(prs))}
    merged |= set(record or ()) | set(held.get("due") or ())
    return {"open": {i["number"]: i for i in issues if str(i.get("state", "OPEN")).upper() == "OPEN"}, "open_pr": opened, "merged": merged,
            "working": working, "cards": cards, "held": held, "ready": ready, "batch": batch or {}, "now": time.time() if now is None else now}

def blockers(i, f):
    """The OPEN tasks i waits for: its 'Blocked by' lines, the runner's 'Waits for #n (auto)' line and the batch it is part of."""
    n, body = i["number"], i.get("body") or ""
    nums = BH.in_line(body) + [int(x) for m in _WAIT_LINE.finditer(body) for x in re.findall(r"\d+", m[1])]
    if n in f["batch"] and "in-progress" not in names(i): nums.append(f["batch"][n])
    return [b for b in dict.fromkeys(nums) if b != n and b in f["open"] and not BH.never_blocks(f["open"][b])]

def of(i, f):
    """-> (state key, the reason in words)."""
    n, L, body = i["number"], names(i), i.get("body") or ""
    held = lambda kind: n in set(f["held"].get(kind) or [])
    carded = f["cards"] is None or n in f["cards"]
    has_pr, merged = n in f["open_pr"], n in f["merged"]
    due = DUE.due_of(body)
    working = f["working"]
    # 1. running
    if (working is not None and n in working) or (working is None and "in-progress" in L): return "working", "סוכן עובד עליה"
    # 2. waiting for the owner: only with an open card or a set day
    if "waiting-owner" in L: return "waits_for_you", "מחכה לתשובה או לצעד שלך"
    if L & {"ready-for-human", NL.OWNER_STEP} and (carded or due):
        return "waits_for_you", "מחכה להחלטה שלך" if carded else f"צעד שלך ביום {due[0]}"
    if (held("owner") or "Waits for: the merge OK of its open PR (auto)" in body) and f["cards"] is not None and n in f["cards"]:
        return "waits_for_you", "ה-PR שלה מחכה לאישור מיזוג שלך"
    # 3. stuck
    wait = "verifying" in L and due and due[1] > f["now"]      # merged code whose reading day is not here yet: nothing to decide, whoever takes the reading
    # #6722: nothing to decide either while it waits for its day, or when it is a rolling list (a named open task: wait_labels and the stuck pass end its label)
    day_wait = AW.waits_for_day(i, f["now"]) and not blockers(i, f)
    rolling = BH.rolling(i) and not AW.refusal(i)
    calm = day_wait or rolling
    if not calm and ("stuck" in L or ("needs-orchestrator" in L and not wait)): return "stuck", "מחכה להחלטה של מנהל המשמרת"
    for kind, why in REFUSED_HE.items():
        if held(kind): return "stuck", why
    if not calm and BH.BODY_HOLD.search(body): return "stuck", "מוחזקת, מחכה להחלטה"
    if due and due[1] <= f["now"] and not merged and L & {"later", "blocked", "needs-info"}: return "stuck", f"הגיע מועד ההחלטה ({due[0]})"
    # 4. verifying: merged code, only the check that it works is left
    reading = bool(due) or "later" in L or bool(BH.READING.search(body))
    if "verifying" in L or (not has_pr and merged and reading) or (not has_pr and "later" in L and BH.dated_live_point(body)):
        return "verifying", f"הקוד מוזג, בדיקה ב-{due[0]}" if due else "הקוד מוזג, נשארה בדיקה שזה עובד"
    # 5. merging: built, not in main yet
    for kind, why in PR_HELD_HE.items():
        if held(kind): return "merging", why
    if has_pr: return "merging", "ה-PR שלה בבדיקה או במיזוג"
    if "Waits for: the merge OK of its open PR (auto)" in body: return "merging", PR_HELD_HE["owner"]
    if "Waits for: its open PR (auto)" in body: return "merging", PR_HELD_HE["pr_wait"]
    if "in-progress" in L: return "merging", RUN_OVER
    # 6. blocked: an open task, by its number
    if open_blk := blockers(i, f):
        if n in f["batch"] and f["batch"][n] == open_blk[-1] and len(open_blk) == 1: return "blocked", f"מחכה לאצווה #{open_blk[0]}, שהיא חלק ממנה"
        why = "מחכה ל-" + " ול-".join(f"#{b} {str(f['open'][b].get('title') or '')[:70]}" for b in open_blk[:2])
        m = _WAIT_LINE.search(body)
        return "blocked", why + (f" (אותו קובץ: {m[2]})" if m and m[2] else "")
    if day_wait: return "parked", f"מחכה ליום שלה ({due[0]})"
    if rolling: return "parked", "רשימה מתגלגלת"
    # 7. ready: only a free worker is missing
    startable = not L & ({"later"} | NL.NO_LANE) and PL.rung_of(L, raised=1 if f["ready"] is not None and n in f["ready"] else None) != 5
    if startable:
        if "Waits for a core slot (auto)" in body: return "can_start", LIMIT_HE["core"]
        if "Waits for room under a run cap (auto)" in body: return "can_start", LIMIT_HE["run_cap"]
        limit = next((why for kind, why in LIMIT_HE.items() if held(kind)), None)
        if limit: return "can_start", limit
        if (f["ready"] is not None and n in f["ready"]) or ("ready-for-agent" in L and "blocked" not in L): return "can_start", "מוכנה, מחכה לעובד פנוי"
    # 8. unsorted, 9. set aside
    if L & {"needs-triage", "needs-info"}: return "unsorted", "עוד לא מוינה (צריכה מיון או מידע)"
    if "later" in L: return "parked", "נדחתה בכוונה (later)"
    if PL.rung_of(L) == 5: return "parked", "נחמד שיהיה: אף עובד לא מתחיל אותה"
    return "unsorted", "לא ברור מה לעשות איתה"

def count(issues, f, known=None):
    """-> {state: number} over `issues`, all nine keys. known = {number: state} the board already decided (it sees more: cards, holds)."""
    out = dict.fromkeys(STATES, 0)
    for i in issues:
        k = (known or {}).get(i["number"])
        out[k if k in out else of(i, f)[0]] += 1
    return out

def board_states(runs, now, max_age=900):
    """{number: state} of the board's last snapshot (board.json `state_of`), {} when there is none or it is old: the console and the topics table show the board's own answer."""
    import json
    from pathlib import Path
    try:
        b = json.loads((Path(runs) / "board.json").read_text(encoding="utf-8"))
        if now - b["at"] > max_age: return {}
        return {int(n): k for n, k in b["state_of"].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError): return {}
