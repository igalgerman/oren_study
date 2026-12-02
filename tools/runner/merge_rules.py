"""#862 the ONE rule module for 'is this PR ready to merge' that the runner side (watchdog mergegap, runner wait) and the merge workflow
(.github/workflows/merge.yml -> tools/runner/merge.py --pr n) share, so the rules live once. Pure functions on `gh pr view --json` data.
  review_refusal(pj): why a PR is NOT ready ('' = ready): not draft, no conflict, VERDICT PASS / PASS-NOTES for the head from a trusted author
    (#800), `TEST: PASS` for T1+ (#618), every check green (the merge workflow's own run is ignored).
  where(cfg): `merge_where` of config.toml: "pc" (default) = the runner on the PC merges as before; "actions" = the merge workflow merges.
The label / owner-gate rules stay in runner.merge_block (the one guard, #636); merge.py runs both."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import tester

OWN_WORKFLOW = "merge"        # the check run of .github/workflows/merge.yml: it is running while it decides, so it never counts

def where(cfg):
    """'pc' | 'actions'; anything else (or unset) = 'pc'."""
    return "actions" if (cfg or {}).get("merge_where") == "actions" else "pc"

def green(p, ignore=OWN_WORKFLOW):
    """Every check of the PR (`statusCheckRollup`) passed or was skipped, and there is at least one besides `ignore`'s own run."""
    c = [x for x in p.get("statusCheckRollup") or [] if x.get("workflowName") != ignore]
    return bool(c) and all((x.get("conclusion") or x.get("status")) in ("SUCCESS", "SKIPPED", "NEUTRAL") for x in c)

def level_of(p, review, diff=None):
    """The tester level of the head's review. With the PR diff: the runner's own rule (tester.effective_level, #746 raise to T3 + #1478 lower to T0).
    Without: #1478 on the file list only (the watchdog merge-gap pass, which never merges itself)."""
    if diff: return tester.effective_level(review, diff)
    level = tester.parse_level(review)
    files = [f.get("path", "") for f in p.get("files") or []]
    return "T0" if files and not any(f.startswith("oren2/") for f in files) else level  # game-tree-ok: path prefix only, no read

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
    if tester.needs_test(level) and tester.parse_result(info["test"])[0] != "pass": return f"waiting for the tester: no TEST: PASS for this head (level {level})"
    if not green(p): return "the tests are not green yet (a check is red, pending or missing)"
    return ""
