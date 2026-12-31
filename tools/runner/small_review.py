"""#6793: carry or narrow reviews for ordinary PRs, independently of loop_gate."""
import argparse
import json
import re
from collections import Counter

import approver
import merge_ok
import rereview
import review_log

EXCLUDED = {
    "core", "money", "security", "privacy", "backup", "guard", "effort:high",
    "effort:xhigh", "effort:max", "model:opus", "keep-owner", "owner-merge",
    "no-automerge", merge_ok.TASK_GATE,
}
SENSITIVE = re.compile(
    r"(?<![a-z])(?:secrets?|credentials?|passwords?|api[_ -]?keys?|private[_ -]?keys?|"
    r"gh[_ -]?token|money|billing|paid[_ -]?limit|privacy|play[_ -]?data|"
    r"backups?|guards?|force[_ -]?push)(?![a-z])",
    re.I,
)
BUILT_PATHS = [":(exclude,literal)" + path for path in rereview.BUILT]
CAP = 60000
CORE_PATHS = {
    "oren2/core.html", "oren2/talents.js", "oren2/reading.js",  # game-tree-ok: names matched against a PR's file list, never read
    "oren2/wire.js", "oren2/build_talents.py",  # game-tree-ok: names matched against a PR's file list, never read
}
REVIEW_PATHS = {
    "tools/runner/small_review.py", "tools/runner/review_claim.py", "tools/runner/review_cut.py",
    "tools/runner/review_log.py", "tools/runner/runner_resume.py", "tools/runner/rereview.py",
}


def eligible(labels, files, patches):
    if labels is None or not files:
        return False
    names = [item.get("name") if isinstance(item, dict) else item for item in labels]
    if any(not isinstance(name, str) or not name for name in names) or EXCLUDED.intersection(name.casefold() for name in names):
        return False
    if approver.needs_owner(files, names, patches) or approver.moved_kinds(files):
        return False
    source_files = 0
    for file in files:
        path = file.get("path")
        if not path or file.get("status") not in {"added", "modified", "changed"} or file.get("previous"):
            return False
        if (approver.moved_path(path) or approver.keep_word_path(path) or SENSITIVE.search(path)
                or path.startswith((".github/", ".claude/", ".githooks/"))
                or re.search(r"(?<![a-z])keys?(?![a-z])", path, re.I)
                or path in approver.REVIEW_HIGH or path in CORE_PATHS or path in REVIEW_PATHS):
            return False
        if path in rereview.BUILT:
            continue
        patch = patches.get(path)
        if not patch or not patch.startswith("@@") or len(patch) > CAP:
            return False
        if any(SENSITIVE.search(line[1:]) for line in patch.splitlines() if line.startswith(("+", "-"))):
            return False
        source_files += 1
    return source_files > 0


def latest(pr, repo, task, runs):
    """The latest review evidence, including a carry but excluding failed starts."""
    return next((row for row in reversed(review_log.rows(runs))
                 if row.get("pr") == int(pr) and row.get("kind") in ("review", "rereview")
                 and row.get("verdict") in review_log.COVERED + ("fix",)
                 and (not row.get("repo") or (row["repo"], row.get("task")) == (repo, task))), None)


def difference(git, old, head, main, cap=CAP):
    """Compare the reviewed tree with the new tree after applying main mechanically.

    A conflicting or unreadable merge, a rewritten branch or an unreviewable
    patch requires a full review. The patch uses the new head's line numbers.
    """
    if old == head or not all(re.fullmatch(r"[0-9a-f]{40,64}", ref or "") for ref in (old, head)):
        return "full", "no-different-reviewed-head", None
    if git(["merge-base", "--is-ancestor", old, head])[0]:
        return "full", "reviewed-head-not-ancestor", None
    old_rc, old_base = git(["merge-base", old, main])
    new_rc, new_base = git(["merge-base", head, main])
    if old_rc or new_rc or not old_base.strip() or not new_base.strip():
        return "full", "merge-base-unreadable", None
    base = old
    if old_base.strip() != new_base.strip():
        rc, out = git(["merge-tree", "--write-tree", "--name-only", "--no-messages", old, new_base.strip()])
        tree, *conflicts = out.strip().splitlines() or [""]
        if (rc not in (0, 1) or not re.fullmatch(r"[0-9a-f]{40,64}", tree)
                or rc == 1 and (not conflicts or set(conflicts) - set(rereview.BUILT))):
            return "full", "main-merge-unreadable", None
        base = tree
    rc, patch = git(["diff", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames",
                     "--binary", base, head, "--", ".", *BUILT_PATHS])
    if rc or len(patch) > cap or "GIT binary patch" in patch:
        return "full", "delta-unreadable-or-too-large", None
    if not patch.strip():
        if base == old or rereview.own_lines_same(git, old, head, main):
            return "unchanged", "same-own-lines", None
        return "full", "own-diff-changed-with-main", None
    if not patch.startswith("diff --git "):
        return "full", "delta-unreadable-or-too-large", None
    return "delta", "changed-own-lines", patch


def _patch_reader(runner, repo, pr, log):
    cwd, error = runner.resolve_cwd(repo)
    if error:
        raise OSError(error)
    if runner.run(["git", "fetch", "-q", runner.REMOTE, runner.BRANCH, f"pull/{int(pr)}/head"], cwd=cwd, log=log)[0]:
        raise OSError("review refs could not be fetched")
    return lambda args: runner.run(["git", *args], cwd=cwd)[:2]


def prepare(runner, n, pr, head, log=None, points="", points_head=""):
    """Return review plan additions and an optional PASS source. Uncertain classification uses the existing policy."""
    if runner.CFG.get("small_review", True) is not True or not n or not head:
        return {}, None
    try:
        labels = runner.ISSUE_LABELS(n)
        if labels is None or EXCLUDED.intersection(labels):
            return {}, None
        repo = runner.cur_repo()
        rc, out = runner.gh("api", f"repos/{repo}/pulls/{pr}", log=log)
        data = json.loads(out) if not rc else {}
        if ((data.get("head") or {}).get("sha") != head
                or (data.get("base") or {}).get("ref") != runner.BRANCH
                or not isinstance(data.get("labels"), list)):
            return {}, None
        files, patches = runner._approver_files(pr, log)
        if not eligible([*labels, *data["labels"]], files, patches) or runner.head_oid_live(pr) != head:
            return {}, None
    except Exception:
        return {}, None

    plan = {"scope": "full", "scope_reason": "no-recorded-review", "repo": repo,
            "scope_head": head}
    try:
        row = latest(pr, repo, n, runner.RUNS)
        if not row:
            return plan, None
        if not row.get("repo"):
            plan["scope_reason"] = "previous-review-repo-unrecorded"
            return plan, None
        old = row.get("head")
        plan["scope_base"] = old or ""
        if old == head and row["verdict"] in review_log.PASSES:
            return plan, row
        if row["verdict"] == "purple":
            plan["scope_reason"] = "previous-owner-question"
        elif not old:
            plan["scope_reason"] = "no-different-reviewed-head"
        else:
            if old == head:
                scope, reason, patch = "unchanged", "same-head", None
            else:
                git = _patch_reader(runner, repo, pr, log)
                # Leave room for the rest of the review instructions and the launch arguments.
                cap = min(CAP, max(0, runner.remote.MAX_CMD_CHARS // 2 - 2000))
                scope, reason, patch = difference(git, old, head, f"{runner.REMOTE}/{runner.BRANCH}", cap)
            plan["scope_reason"] = reason
            if scope == "unchanged" and row["verdict"] in review_log.PASSES:
                return plan, row
            if scope == "delta" or scope == "unchanged" and row["verdict"] == "fix":
                prior = ""
                if row["verdict"] == "fix":
                    prior = points if old == points_head and 0 < len(points) <= 3000 else (
                        f"Read the trusted FIX review of PR #{pr} at {old} and check its points. "
                        "If you cannot identify that review, do a full review and report REVIEW-SCOPE: full."
                    )
                delta = (rereview.delta_text(old, head, patch, prior) if patch else
                         "\nThis is a DELTA re-review. The reviewed source lines are unchanged. "
                         f"Check only whether these earlier findings are fixed:\n{prior}")
                _acted(pr, head, runner.RUNS)
                plan.update(scope="delta", delta_patch=patch or "", delta=delta,
                            review_context="the supplied delta and the earlier review findings")
                return plan, None
    except Exception:
        plan["scope_reason"] = "review-history-unreadable"
    plan["delta"] = ("\nFULL REVIEW: the runner could not safely narrow this review "
                     f"({plan['scope_reason']}). Read the full PR and report the scope.")
    return plan, None


def scope_note(plan):
    if not (plan or {}).get("scope"):
        return ""
    note = (f"\nStart the report with 'Review at {plan['scope_head']}'. Report the scope you actually read "
            "on a line REVIEW-SCOPE: full or REVIEW-SCOPE: delta. For a full review, "
            "verify you are reading that head. If it moved and you cannot read it, stop without a verdict.")
    if plan["scope"] == "delta":
        note += (" Apply the review skill's Standards and Spec checks to the supplied delta. "
                 "Use the supplied patch for the skill's diff step. If it is incomplete or truncated, "
                 "read the full PR diff and report REVIEW-SCOPE: full.")
    return note


def cloud_delta(plan):
    """Preserve patch line boundaries and double quotes through remote.launch's single-line argument."""
    delta = plan.get("delta", "")
    if plan.get("scope") != "delta":
        return delta
    # Escape the marker characters when they are literal source text.
    encoded = delta.replace("␛", "␛e").replace("␤", "␛n").replace("␢", "␛q")
    encoded = encoded.replace("\n", "␤").replace('"', "␢")
    return ("\nIn the review scope below, ␤ means newline and ␢ means double quote. "
            "Escaped forms ␛e, ␛n and ␛q mean literal ␛, ␤ and ␢ respectively. " + encoded)


def reported(plan, report):
    """Account for a reviewer that needed to fall back to the full PR."""
    if plan.get("scope") == "delta" and re.search(r"(?im)^[*> _`]*REVIEW-SCOPE:\s*full\b", report or ""):
        return {**plan, "scope": "full", "scope_reason": "reviewer-could-not-use-delta", "delta_patch": None}
    return plan


def carry_policy(pr, old, new, runs, cfg, git, main):
    """None leaves legacy carries alone. A scoped review needs the tree proof even on a script path."""
    if (cfg or {}).get("small_review", True) is not True:
        return None
    try:
        row = review_log.last_on_head(pr, old, runs) or {}
        if not row.get("repo"):
            return None
        recent = latest(pr, row["repo"], row.get("task"), runs)
        return bool(recent and recent["head"] == old and recent["verdict"] in review_log.PASSES
                    and difference(git, old, new, main)[0] == "unchanged")
    except Exception:
        return False


def record_sync_carry(runner, pr, old, new, git, proof=None):
    """Keep the existing merge proof for legacy reviews and log verified small-review carries."""
    main = f"{runner.REMOTE}/{runner.BRANCH}"
    move = carry_policy(pr, old, new, runner.RUNS, runner.CFG, git, main) if proof is None else proof
    if move is None:
        return review_log.carry(pr, old, new, runner.RUNS)
    if move:
        source = review_log.last_on_head(pr, old, runner.RUNS) or {}
        if source.get("repo") and source.get("verdict") in review_log.PASSES:
            if why := carry(runner, pr, new, source):
                log_skip(pr, new, source.get("task"), {"repo": source["repo"], "scope": "skipped"}, why, runner.RUNS)
                return True
    return False


def claim_options(plan):
    return {"by_head": True} if plan.get("scope") else {}


def carry(runner, pr, head, source):
    if not source or not head:
        return ""
    old = source["head"]
    if review_log.pass_on_head(pr, head, runner.RUNS):
        return "same-head"
    if old != head and review_log.carry_same_diff(pr, head, source, runner.RUNS):
        return "same-own-lines"
    return ""


def _acted(pr, head, runs):
    """#5907: the rule changed a review (skipped or narrowed it): one trace per PR head for rule_trial.py."""
    __import__("hygiene_flags").acted("small_review", runs=runs, key=f"{pr}:{head}")


def log_skip(pr, head, n, plan, reason, runs):
    if plan.get("scope"):
        _acted(pr, head, runs)
        review_log.record(pr, head, "", "", "review_skip", runs=runs, task=n,
                          scope="skipped", scope_reason=reason, repo=plan["repo"])


def counts(rows, since, until):
    """Count new scope rows by repo and PR, excluding joined and carried copies."""
    result = {}
    skipped = set()
    for row in rows:
        scope = row.get("scope")
        if scope not in {"full", "delta", "skipped"} or row.get("joined") or not since <= row["ts"] < until:
            continue
        key = (row["repo"], row["pr"])
        if scope == "skipped":
            skip = (*key, row["head"])
            if skip in skipped:
                continue
            skipped.add(skip)
        elif row.get("verdict") == "none":
            continue  # a late verdict, if it arrives, will have its own row
        result.setdefault(key, Counter())[scope] += 1
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Count small PR review scopes from the review log.")
    parser.add_argument("since", type=int, help="start of window, Unix seconds inclusive")
    parser.add_argument("until", type=int, help="end of window, Unix seconds exclusive")
    args = parser.parse_args()
    rows = review_log.rows()
    per_pr = counts(rows, args.since, args.until)
    total = sum(per_pr.values(), Counter())
    for (repo, pr), tally in sorted(per_pr.items()):
        print(f"{repo}#{pr} full={tally['full']} delta={tally['delta']} skipped={tally['skipped']}")
    average = (total["full"] + total["delta"]) / len(per_pr) if per_pr else 0
    print(f"PRs={len(per_pr)} full={total['full']} delta={total['delta']} skipped={total['skipped']} reviews_per_pr={average:.2f}")
    reasons = Counter(row["scope_reason"] for row in rows
                      if row.get("scope") == "full" and row.get("scope_reason")
                      and not row.get("joined") and row.get("verdict") != "none"
                      and args.since <= row["ts"] < args.until)
    for reason, count in sorted(reasons.items()):
        print(f"{reason}={count}")
