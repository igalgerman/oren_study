"""#6493 the daily check behind the merge gate: every PR merged since the last check is judged again by the approval rule (approver.needs_owner). One that is the owner's and has no recorded answer
of his (merge_ok.gate_record) raises ONE alarm to the orchestrator. It reads the answer record itself, never the OWNER-GATE line on the PR (anyone can write a comment); a missing line is written now.
Called by watchdog.nightly_tick on every pass: the list is read once a day, then PER_TICK PRs per pass. State: .runs/owner_merge_audit.json. Test: test_6493_owner_gate.py"""
import json
from datetime import datetime
import atomic_io as AW, israel_time

PER_TICK = 5          # ~3 gh calls per PR
DAY, OVERLAP_S = 86400, 3600
GIVE_UP = 100         # failed reads of one PR (several hours of passes): said to the orchestrator, never dropped silently
STATE = "owner_merge_audit.json"

def _ts(iso):
    try: return datetime.fromisoformat((iso or "").replace("Z", "+00:00")).timestamp()
    except ValueError: return 0.0

def merged_since(gh, repo, since):
    """The PRs merged into main at or after `since` -> [{pr, sha, body}]; None = not readable."""
    out = []
    for page in range(1, 31):
        rc, js = gh("api", f"repos/{repo}/pulls?state=closed&base=main&sort=updated&direction=desc&per_page=100&page={page}")
        try: rows = json.loads(js) if rc == 0 else None
        except ValueError: rows = None
        if not isinstance(rows, list): return None
        out += [{"pr": r["number"], "sha": r["head"]["sha"], "body": r.get("body") or "", "at": _ts(r.get("merged_at"))} for r in rows if _ts(r.get("merged_at")) >= since]
        if len(rows) < 100 or _ts(rows[-1].get("updated_at")) < since: return out
    return None

def judge(pr, sha, body, merged_at=0):
    """'' = fine (not his, or his answer is on record), the reason it is the owner's when no answer is on record, None = not readable now."""
    import runner as R, approver, merge_ok
    files, pt, state = R._approver_files_read(pr)
    if state == "failed": return None
    why = approver.needs_owner(files, (), pt)
    if not why: return ""
    issues = R.pr_issues(body)
    rec = merge_ok.gate_record(pr, sha, issues, merged=True)      # the manager's own approval is a record too, with its own line
    if rec == "error": return None
    if rec is None: return "" if __import__("manager_answer").stopped_after(pr, sha, merged_at) else why
    if rec["how"] == "manager" and merged_at and rec["at"] > merged_at: return why + " (the manager approved it only after the merge)"
    R.OWNER_GATE_NOTE(pr, sha, issues)
    return ""

def tick(now, alarm, log=print):
    """One pass. alarm(rule, subject, text). Never raises."""
    try:
        import runner as R
        f = R.RUNS / STATE
        try: st = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError): st = {}
        todo, done, day = list(st.get("todo") or []), list(st.get("done") or []), israel_time.day(now)
        if st.get("day") != day:
            rows = merged_since(R.gh, R.REPO, st.get("since", now - DAY) - OVERLAP_S)
            if rows is None: log("owner_merge_audit: the merged PRs could not be read (tried again next pass)")
            else:
                known = set(done) | {t["pr"] for t in todo}
                todo += [r for r in rows if r["pr"] not in known]
                st.update(day=day, since=now)
        elif not todo: return
        later = []
        for t in todo[:PER_TICK]:
            why = judge(t["pr"], t["sha"], t["body"], t.get("at", 0))
            if why is None:
                t["tries"] = t.get("tries", 0) + 1
                if t["tries"] < GIVE_UP: later.append(t); continue
                alarm("OWNER-MERGE", f"pr-{t['pr']}", f"WATCHDOG (#6493): merged PR #{t['pr']} could not be checked for the owner's answer ({GIVE_UP} failed reads). Who must act: the orchestrator, check it by hand.")
            elif why:
                alarm("OWNER-MERGE", f"pr-{t['pr']}", f"WATCHDOG (#6493): PR #{t['pr']} merged WITHOUT the owner's recorded answer, but the rule gives it to him: {why}. Who must act: the orchestrator: "
                                                      "tell the inspector, and find which way past the merge gate it took.")
            done.append(t["pr"])
        st.update(todo=todo[PER_TICK:] + later, done=done[-1000:])
        AW.write_text(f, json.dumps(st))
    except Exception as e: log(f"owner_merge_audit error: {e!r}")
