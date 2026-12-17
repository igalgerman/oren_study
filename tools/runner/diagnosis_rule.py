"""#4343 part 1B, row 2 of design section 13: the decision of the "diagnosis" filer, as one pure function. The filer lives in runner.py (cap_adapters ->
run_cap.on_cap(file_issue=...)), which part 1B must not change: the wiring is Build 2 (on_cap calls decide() first and, for any action but "file-issue", posts the
comment through apply() and does not file). Flag `diagnosis` = "off" -> decide() always says "file-issue" = today's behaviour.
Rules: count only worker and fix runs (waits, reviews and merge rounds do not trip the cap); a closed task gets nothing; a task whose PR is green and reviewed gets ONE
"ready to merge" comment; otherwise the diagnosis is a COMMENT on the parent task, never a new issue; one per task, ever (`done` = tasks already answered).
decide(task, runs, cap, pr=None, done=()) -> {"action": none|skip-closed|skip-done|comment-ready|comment-diagnosis|file-issue, "text", "counted"}
  task = {"number", "state"}; runs = list of run kinds ("worker", "fix", "review", "approver", "merge", "wait", ...); pr = {"green": bool, "reviewed": bool} or None."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import hygiene_flags as HF

COUNTED = ("worker", "fix")

def counted(runs): return sum(1 for k in runs or [] if k in COUNTED)

def decide(task, runs, cap, pr=None, done=()):
    n, c = task.get("number"), counted(runs)
    if not HF.on("diagnosis"): return {"action": "file-issue", "text": "", "counted": len(runs or [])}
    if str(task.get("state", "open")).lower() == "closed": return {"action": "skip-closed", "text": "", "counted": c}
    if n in set(done): return {"action": "skip-done", "text": "", "counted": c}
    if c < int(cap): return {"action": "none", "text": "", "counted": c}
    if pr and pr.get("green") and pr.get("reviewed"):
        return {"action": "comment-ready", "text": f"Runner (#4343): task #{n} used {c} worker/fix runs and its PR is green and reviewed: ready to merge, no diagnosis needed.", "counted": c}
    return {"action": "comment-diagnosis", "counted": c,
            "text": f"Runner (#4343): task #{n} hit the cap with {c} worker/fix runs (waits, reviews and merge rounds are not counted). Find why the runs did not finish "
                    f"(missing Acceptance, too big, flaky test, conflict loop) and re-spec or split it. This is the only diagnosis this task gets."}

def apply(d, n, comment, mark=None, log=True):
    """Post the decision's comment on the parent task n (comment(n, text) injected), mark the task done, log it. -> True when something was posted."""
    if d["action"] not in ("comment-ready", "comment-diagnosis"): return False
    ok = bool(comment(n, d["text"]))
    if ok and mark: mark(n)
    if ok and log:
        import hygiene_log
        hygiene_log.log_action("fold", n, "diagnosis_rule", f"{d['action']}: diagnosis kept as a comment on the task, no new issue", {"comment": d["text"]})
    return ok
