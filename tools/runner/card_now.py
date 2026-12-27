"""#4865: the merge-OK card, or the Opus approver run, for ONE PR now. An owner-task PR (branch lane/<n>, issue labelled owner-worker) has no runner lane
that asks its card; the watchdog sweep looks at 3 PRs per pass and waits for its gh budget (20 Dec: PR 4812 waited about 1 h).
  python3 tools/runner/card_now.py <pr>
The same rules as the sweep (runner.merge_ok_sweep, no per-pass limit): an owner label or Tier R path, not a draft, not conflicting, base main, CI green,
review PASS on exactly the head, the tester where needed. Then an approver-first kind starts the Opus approver (once per head) and anything else asks the
owner card (once per head, merge_ok.ensure_item, which also checks the PR is final). Safe to run again: nothing is asked twice. Prints one line."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

FIELDS = "headRefName,number,title,labels,isDraft,mergeable,headRefOid,body,statusCheckRollup,commits,comments,files,baseRefName"

def fail_why(rc, out):
    """#5685: the real reason of a failed gh read in one line: the budget guard or rate limit in its own words, else the exit code and the first line gh wrote."""
    import runner as R
    first = (str(out or "").strip().splitlines() or [""])[0][:200]
    if rc == 0: return "GitHub's answer is not JSON"
    why = R.unreadable_cause(out, rc)
    return why + (f": {first}" if first and why.startswith("gh exit") else "")

def _late_why():
    """The reason of a read that failed after the PR itself was read ('' = none known)."""
    import runner as R, owner_q
    f = R.ghcache.last_fail()
    return fail_why(*f) if f else owner_q.LAST_WHY

def outcome(pr, sha, asked, approver, recorded, unread=False, why=""):
    """Pure: the one line of what happened for PR `pr` head `sha`."""
    h = (sha or "")[:7]
    if asked: return f"PR #{pr} head {h}: merge-OK card asked"
    if unread and why: return f"PR #{pr} head {h}: its card state could not be read now ({why}); run it again"      # #5685: before 'the approver has this head': the failed read decides
    if recorded: return f"PR #{pr} head {h}: its merge-OK card was already asked"
    if unread: return f"PR #{pr} head {h}: its card state could not be read now; run it again"      # #5300: never "nothing to ask now"
    if approver: return f"PR #{pr} head {h}: the Opus merge approver has this head (started now or before)"
    return f"PR #{pr} head {h}: nothing to ask now (not final yet, or no owner card needed: review + CI merge it)"

def ask(pr):
    """The card (or approver run) of PR `pr` now -> (rc, the one line). #5056: also the WAITS-NO-CARD fixer's merge-card step (nocard_fix)."""
    import runner as R, merge_ok, owner_q
    rc, out = R.gh("pr", "view", str(pr), "--json", FIELDS)
    try: p = json.loads(out) if rc == 0 else None
    except ValueError: p = None
    if not isinstance(p, dict): return 1, f"PR #{pr}: could not be read now ({fail_why(rc, out)}); run it again"
    if (got := hand_over(p)) is not None: return got
    unread = []; R.ghcache.last_fail(clear=True); owner_q.LAST_WHY = ""
    asked = R.merge_ok_sweep([p], limit=None, unread=unread)
    sha, issues = p.get("headRefOid") or "", R.pr_issues(p.get("body"))
    return 0, outcome(p["number"], sha, bool(asked), bool(R._approver_code(p["number"], sha, issues)), merge_ok.recorded(p["number"], sha) if not asked else False, bool(unread), _late_why() if unread else "")

def hand_over(p):
    """#5325: on a machine that does not hold merging nothing is asked or started here: the orchestrator where merging is gets one line. -> (rc, line), None = this machine asks."""
    import re, msg, placement, runner as R, worker_place as WP
    of = [int(n) for n in re.findall(r"^lane/(\d+)", p.get("headRefName") or "")] + [int(n) for n in R.pr_issues(p.get("body")) or []]
    n = next((n for n in of if WP.home(n, R.RUNS)), None)
    if n is None and not placement.why_not("control", R.RUNS): return None
    r = msg.send(f"owner-task-{n or (of or ['worker'])[0]}", "orchestrator", "RESULT", f"PR #{p['number']} of an owner task is ready. This machine holds merging: run python3 tools/runner/card_now.py {p['number']} here.", runs=R.RUNS)
    where = r.get("waiting") or "that holds merging"
    return (0, f"PR #{p['number']}: handed to the orchestrator on machine {where}") if r["rc"] == 0 else (1, f"PR #{p['number']}: merging is not on this machine and the message was not stored; run it again")

def main(argv):
    if len(argv) != 1 or not argv[0].isdigit(): print("usage: card_now.py <pr>"); return 2
    rc, line = ask(argv[0]); print(line)
    return rc

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
