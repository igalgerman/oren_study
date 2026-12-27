"""#862 the ONE rule module for 'is this PR ready to merge' that the runner side (watchdog mergegap, runner wait) and the merge workflow
(.github/workflows/merge.yml -> tools/runner/merge.py --pr n) share, so the rules live once. Pure functions on `gh pr view --json` data.
  review_refusal(pj): why a PR is NOT ready ('' = ready): not draft, no conflict, VERDICT PASS / PASS-NOTES for the head from a trusted author
    (#800), `TEST: PASS` for T2+ (#618), every check green (the merge workflow's own run is ignored).
  where(cfg): `merge_where` of config.toml: "pc" (default) = the runner on the PC merges as before; "actions" = the merge workflow merges.
The label / owner-gate rules stay in runner.merge_block (the one guard, #636); merge.py runs both."""
import json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import tester

OWN_WORKFLOW = "merge"        # the check run of .github/workflows/merge.yml: it is running while it decides, so it never counts

def where(cfg):
    """'pc' | 'actions'; anything else (or unset) = 'pc'."""
    return "actions" if (cfg or {}).get("merge_where") == "actions" else "pc"

def armed_state(pr, gh):
    """#3806: is auto-merge still armed on PR `pr`? -> True | False (also False for a closed or merged PR: nothing is left to disarm) | None (the call failed, unknown)."""
    rc, out = gh("pr", "view", str(pr), "--json", "state,autoMergeRequest")
    if rc: return None
    try: d = json.loads(out)
    except (ValueError, TypeError): return None
    if not isinstance(d, dict): return None
    if (d.get("state") or "OPEN").upper() != "OPEN": return False
    return bool(d.get("autoMergeRequest"))

def disarm_error(pr, gh, err=""):
    """#3806: a `gh pr merge --disable-auto` call failed with `err`. A cancelled or timed-out call says nothing about the PR, and a closed or merged PR has nothing to disarm, so check the PR
    again before an alarm: not armed (or closed / merged) -> ''; still armed or unknown -> disarm once more, then check again. -> '' (no alarm due) | the error text of the last failed try."""
    if armed_state(pr, gh) is False: return ""
    rc, out = gh("pr", "merge", str(pr), "--disable-auto")
    if rc == 0: return ""
    err = (out or "").strip() or err or f"gh pr merge --disable-auto failed (exit {rc})"
    return "" if armed_state(pr, gh) is False else err

OK_STATES = ("SUCCESS", "SKIPPED", "NEUTRAL")

def check_ok(c):
    """#2805: ONE rule for a `statusCheckRollup` entry. A check run has `conclusion` / `status`, a commit status (`tests-tree`) only `state`."""
    return (c.get("conclusion") or c.get("status") or c.get("state") or "").upper() in OK_STATES

def latest_checks(checks):
    """#2893: only the newest run per (workflow, check name) counts: a re-run leaves an older CANCELLED / failed copy on the same head.
    Newest = latest startedAt (completedAt / createdAt if missing); equal or no time = the later entry in the list."""
    best = {}
    for i, c in enumerate(checks or []):
        key = (c.get("workflowName") or "", c.get("name") or c.get("context") or f"#{i}")
        when = (c.get("startedAt") or c.get("completedAt") or c.get("createdAt") or "", i)
        if key not in best or when >= best[key][0]: best[key] = (when, c)
    return [v[1] for v in best.values()]

FAILED_STATES = ("FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "STARTUP_FAILURE", "ACTION_REQUIRED")

def red_checks(checks):
    """#3492: the names of the checks of the head that FAILED (newest run per check, #2893); [] = none failed (pending is not red). A nameless
    STARTUP_FAILURE is skipped: a worker cannot fix it (#3269)."""
    out = set()
    for c in latest_checks([x for x in checks or [] if x.get("workflowName") != OWN_WORKFLOW]):      # the merge workflow's own run never counts (as in green())
        name = c.get("name") or c.get("context") or c.get("workflowName")
        st = (c.get("conclusion") or c.get("state") or "").upper()
        if st in FAILED_STATES and not (not name and st in ("STARTUP_FAILURE", "CANCELLED")): out.add(name or "unnamed check")
    return sorted(out)

def ci_started(checks):
    """#3809: when the CI of a PR head started: the earliest start of its checks (newest run per check, #2893; the merge workflow's own run never counts). '' = unknown."""
    starts = [c.get("startedAt") or c.get("completedAt") or c.get("createdAt") or "" for c in latest_checks([x for x in checks or [] if x.get("workflowName") != OWN_WORKFLOW])]
    return min([t for t in starts if t] or [""])

def rollup_green(checks):
    """#2805: a non-empty rollup whose every entry passed or was skipped (#2893: judged on the newest run per check)."""
    checks = latest_checks(checks)
    return bool(checks) and all(check_ok(c) for c in checks)

def green(p, ignore=OWN_WORKFLOW):
    """Every check of the PR (`statusCheckRollup`) passed or was skipped, and there is at least one besides `ignore`'s own run."""
    c = [x for x in p.get("statusCheckRollup") or [] if x.get("workflowName") != ignore]
    return rollup_green(c)

def level_of(p, review, diff=None):
    """The tester level of the head's review. With the PR diff: the runner's own rule (tester.effective_level, #746 raise to T3 + #1478 lower to T0).
    Without: only the lowering, on the file list (tester.GAME_PATHS, the runner's own list, #5691); nothing is raised. The watchdog merge-gap pass lists PRs this way,
    and it DOES merge (merge_where "pc"), so it reads the diff and asks this rule again right before each merge (mergegap.tester_hold)."""
    if diff: return tester.effective_level(review, diff)
    level = tester.parse_level(review)
    files = [f.get("path", "") for f in p.get("files") or []]
    return "T0" if files and not any(f.startswith(tester.GAME_PATHS) for f in files) else level

def review_refusal(p, diff):
    """Pure: why the PR must not be merged yet ('' = review, tester and tests are fine for its head). Needs the fields
    number,isDraft,mergeable,headRefOid,commits,comments,files,statusCheckRollup and `diff` = `gh pr diff` (the tester level depends on it; unreadable = refused)."""
    import runner as R
    from runner import parse_verdict
    if p.get("isDraft"): return "PR is a draft"
    if (p.get("mergeable") or "").upper() == "CONFLICTING": return "PR conflicts with main"
    info = R.pr_resume_info(p)
    if parse_verdict(info["verdict"])[0] not in ("pass", "notes"): return "no review PASS (VERDICT) for this head from a trusted author"
    if "diff --git" not in (diff or ""): return "cannot read the PR diff (the tester level needs it)"
    level = level_of(p, info["review"], diff)
    kind = tester.parse_result(info["test"])[0]
    if kind == "fail": return f"the tester found a bug: TEST: FAIL stands for this head (level {level}, no TEST: PASS applies)"
    if tester.needs_test(level) and kind != "pass": return f"waiting for the tester: no TEST: PASS for this head (level {level})"
    if not green(p): return "the tests are not green yet (a check is red, pending or missing)"
    return ""

# ---- #1910: the standing owner decision: a PR with review PASS / PASS-NOTES for its head and green CI merges with NO owner merge-OK card ----
RULE_PATHS = (".claude/settings", ".claude/hooks/", ".claude/permissions",
              "tools/runner/merge_rules.py", "tools/runner/tester.py")    # permission / settings files (FLOW.md moved to the approver, #3295) + the no-card merge gate itself (CLAUDE.md is in approver.APPROVAL_PATHS)

# #2018: the owner's ONE standing approval, as a record. The quote is his exact words (4 Dec 2026); only the inspector writes or renews it, only from his exact
# words, by editing these two lines (merge_rules.py is a RULE_PATHS file: such a PR is owner-only). After STANDING_UNTIL the no-card rule closes and every Tier R PR
# gets its merge-OK card again (the safe default) until a renewed quote is recorded. Scope: only PRs with no owner_reason (Tier R paths, rules, secrets, money,
# privacy, deletes, keep-owner, owner scripts stay with the owner) and a review PASS / PASS-NOTES for the head; a conflict-only head change needs nothing new
# (the review/CI gate is per head, and an already-asked card carries forward, merge_ok.carry #1784).
STANDING_QUOTE = "i approve but again and again and again, not need to ask for more approve"
STANDING_UNTIL = "2027-03-04"

def standing_refusal(today):
    """Pure: '' while the owner's standing approval is recorded and not expired (today = 'YYYY-MM-DD'), else why the owner card is needed again."""
    if not STANDING_QUOTE.strip(): return "no standing approval recorded"
    return "" if today <= STANDING_UNTIL else f"the owner's standing approval expired on {STANDING_UNTIL}"

def owner_reason(files, labels=(), patches=None, narrow=True):
    """Pure: '' when no owner reason exists, else why the owner still decides: the approver's hard stops (CLAUDE.md, the merge guard and
    approval code, secrets / money / kid privacy, deletes, sensitive workflows, label keep-owner, unreadable file list) plus FLOW.md, permissions
    and settings files. files = [{path, previous?, status?}] (None = unreadable)."""
    import approver
    why = approver.needs_owner(files, labels, patches, narrow)
    if why: return why
    for f in files or []:
        for q in (f.get("path"), f.get("previous")):
            q = (q or "").replace("\\", "/")
            if q.startswith(RULE_PATHS): return f"changes rules, permissions or settings ({q})"
    return ""

def approver_first_refusal(files, labels=(), patches=None):
    """Pure (#3049): '' or why the no-card rule must NOT merge this PR on a review alone: it is one of the three kinds the owner moved from his card to the
    separate Opus approver (approver.approver_first); the approver's approval of the exact head is what lets it merge (runner._approver_ok)."""
    import approver
    kind = approver.approver_first(files, labels, patches)
    return f"waits for the Opus approver ({kind}, #3049)" if kind else ""

def auto_merge_refusal(p, diff, files, patches=None, today=None):
    """Pure: '' when the PR may merge without the owner's merge-OK: review_refusal is '' (PASS for the head, tests, green CI, not draft) AND
    owner_reason is ''. Else the reason. A failed review or red CI is never '' here."""
    import time
    return review_refusal(p, diff) or owner_reason(files, p.get("labels"), patches) or approver_first_refusal(files, p.get("labels"), patches) or standing_refusal(today or time.strftime("%Y-%m-%d"))

# ---- #3064: the nightly handoff PR has no issue, so no approver can start: this ONE shape needs no Opus approval ----
HANDOFF_FILE, HANDOFF_HEADING = "ORCHESTRATOR.md", "## Handoff (nightly)"

def handoff_only(files, head_ref, patches):
    """Pure: True only for the nightly handoff PR: branch nightly/handoff-YYYY-MM-DD, exactly ONE file (ORCHESTRATOR.md, not renamed) and
    every changed line after the '## Handoff (nightly)' heading (seen as a context line), no changed heading line. Anything else (None, no patch) = False."""
    import re
    if not re.fullmatch(r"nightly/handoff-\d{4}-\d{2}-\d{2}", head_ref or ""): return False
    if not files or len(files) != 1: return False
    f = files[0]
    if f.get("path") != HANDOFF_FILE or (f.get("previous") or HANDOFF_FILE) != HANDOFF_FILE: return False
    patch = (patches or {}).get(HANDOFF_FILE)
    if not patch: return False
    seen = False
    for line in patch.split("\n"):
        if line.startswith("@@"): continue
        if line[:1] in ("+", "-"):
            if not seen or line[1:].startswith("#"): return False
        elif line[1:] == HANDOFF_HEADING: seen = True
    return seen
