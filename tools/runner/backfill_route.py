"""#793: one-time backfill: every open issue gets its route label (`game` or `infra`). Dry run by default (prints the list); --apply labels.
  python tools/runner/backfill_route.py [--apply]"""
import json, sys
import remote as r, repos

def plan(issues):
    """Pure: [(n, label)] for open issues with neither `game` nor `infra`; the label follows repos.route (core -> game, else infra)."""
    return [(i["number"], "game" if repos.route(i["labels"]) == repos.GAME and repos.GAME else "infra")
            for i in issues if not {"game", "infra"} & set(i["labels"])]

def main(argv):
    rc, out = r.sh(["gh", "issue", "list", "--repo", repos.INFRA, "--state", "open", "--limit", "500", "--json", "number,labels"])
    issues = [{"number": i["number"], "labels": [l["name"] for l in i["labels"]]} for i in json.loads(out)] if rc == 0 else []
    todo = plan(issues)
    for n, lab in todo: print(f"#{n} -> {lab}")
    if "--apply" in argv:
        for n, lab in todo: r.sh(["gh", "issue", "edit", str(n), "--repo", repos.INFRA, "--add-label", lab])
    else: print(f"dry run: {len(todo)} issues; --apply to label them")
    return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
