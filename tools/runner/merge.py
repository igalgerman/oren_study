"""#636 The only way an orchestrator agent merges a PR by hand. It refuses a draft, a PR labelled blocked / no-automerge /
owner-merge, and a PR whose issue is owner-gated with its gate CLOSED (owner_q.py gate #n) - the same guard as the runner.
Otherwise it marks `gh pr merge <pr> --auto --squash` (GitHub merges when the checks are green); a PR that is already clean is squash-merged directly (#1036). Head pinned.
Usage: python tools/runner/merge.py <pr>
"""
import re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import runner as R

def merge_pr(pr, gh=None, block=None):
    """#1036: returns (rc, line). Head pinned (--match-head-commit); GitHub refuses --auto for a PR already clean -> merge directly."""
    gh = gh or R.gh
    if block and (why := block(pr)):          # injected guard: refuse before any gh call
        return 1, f"REFUSED: PR #{pr}: {why}"
    sha = R.pr_field(gh("pr", "view", pr, "--json", "headRefOid")[1], "headRefOid")   # #904: merge exactly the head the gate was checked for
    if not re.fullmatch(r"[0-9a-f]{40}", sha or ""):
        return 1, f"REFUSED: PR #{pr}: cannot read the head commit"
    why = "" if block else R.merge_block(pr, sha=sha)
    if why:
        return 1, f"REFUSED: PR #{pr}: {why}"
    pin = ["--match-head-commit", sha]
    rc, out = gh("pr", "merge", pr, "--auto", "--squash", *pin)
    if rc == 0:
        return 0, f"PR #{pr}: auto-merge armed (not merged yet; GitHub merges when the checks are green)"
    if R.auto_refused_clean(out):
        rc, out = gh("pr", "merge", pr, "--squash", *pin)
        if rc == 0:
            return 0, f"PR #{pr}: merged (squash; it was already clean, auto-merge not needed)"
    return 1, out.strip() or f"gh pr merge failed (exit {rc})"

def main(argv):
    if len(argv) != 1 or not argv[0].lstrip("#").isdigit():
        print(__doc__); return 2
    rc, line = merge_pr(argv[0].lstrip("#"))
    print(line)
    return rc

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
