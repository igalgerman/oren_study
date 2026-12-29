"""#2644 dry run: what the auto-merge rule would do with a PR, changing nothing. `python3 tools/runner/automerge_dry.py <pr> [<pr> ...]`
-> one line per PR: AUTO (Opus medium+ review PASS on the head, nothing for the approver), APPROVER-FIRST (the Opus approver decides: a kind of approver.approver_kinds, an
owner-merge / no-automerge label, or a review that was not an Opus medium+ run on the head), or OWNER (his fixed list, #5299: the plain area). A merged PR's head is its last commit; the review log may not hold old PRs (then APPROVER-FIRST, the safe answer)."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

def decide(files, labels, patches, opus_ok):
    """Pure -> ('owner', area-he) | ('approver-first', '') | ('auto', '')."""
    import merge_rules, owner_areas
    why = merge_rules.owner_reason(files, labels, patches)
    if why: return "owner", owner_areas.plain_he(why, labels) or why
    names = [l.get("name") if isinstance(l, dict) else l for l in labels or []]
    if {"owner-merge", "no-automerge"} & set(names) or merge_rules.approver_first_refusal(files, labels, patches): return "approver-first", ""      # #5299: never on a review alone
    return ("auto", "") if opus_ok else ("approver-first", "")

def main(argv):
    import runner as R, review_log
    if not argv or not all(a.lstrip("#").isdigit() for a in argv): print(__doc__); return 2
    for a in argv:
        pr = a.lstrip("#")
        files, pt = R._approver_files(pr)
        d = json.loads(R.gh("pr", "view", pr, "--json", "labels,headRefOid")[1] or "{}")
        kind, area = decide(files, d.get("labels"), pt, review_log.opus_pass(pr, d.get("headRefOid"), R.RUNS))
        print(f"PR #{pr}: {kind.upper()}" + (f" ({area})" if area else ""))
    return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
