"""#4476: a diagnosis issue ("Diagnosis: #n hit the agent-run cap", filed by run_cap.py) is answered when its planner run posted `RESULT: DONE <answer>`.
No worker owns it (label manual), so nothing closed it: the watchdog now does, with ONE comment. The owner may reopen it: our note stays as a comment, so it is not closed twice."""
import re

PREFIX = "Diagnosis:"
CLOSE_NOTE = "Closed: answered (RESULT: DONE above). Reopen if needed."

def answered(title, comments):
    """pure: True when the title is a diagnosis, the LAST RESULT:/QUESTION: line in the comments is `RESULT: DONE <text>` (a bare DONE has no answer),
    and our close note is not there yet (a reopened issue stays open)."""
    if not str(title or "").startswith(PREFIX): return False
    last = ""
    for c in comments or []:
        c = str(c or "")
        if c.strip().startswith(CLOSE_NOTE[:16]): return False
        for ln in c.splitlines():
            ln = ln.strip()
            if ln.startswith(("RESULT:", "QUESTION:")): last = ln
    return last.startswith("RESULT: DONE") and bool(last[len("RESULT: DONE"):].strip(" :-\t"))

def sweep(issues, close):
    """issues = [{number, title, comments: [text]}]; close(n, note) comments and closes. -> the numbers closed."""
    done = []
    for i in issues or []:
        if answered(i.get("title"), i.get("comments")):
            close(i["number"], CLOSE_NOTE); done.append(i["number"])
    return done
