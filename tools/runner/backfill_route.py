"""#793/#1375: one-time backfill: every open issue gets its route label (`game` or `infra`). Dry run by default (prints the list); --apply creates the two labels and labels.
  python tools/runner/backfill_route.py [--apply]
Rule: `core` -> game. Otherwise the files the title/body name decide (path prefixes of the projects in projects.toml: a game project's -> game, an infra project's -> infra).
Only game files -> game, only infra files -> infra; mixed or none = "cannot decide": listed, left unlabelled (they stay in INFRA until a human or the orchestrator labels them)."""
import json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # tools/ (projects.py), like dashboard.py
import remote as r, repos
import projects as P

def _prefixes():
    """-> (game path prefixes, infra path prefixes) from projects.toml."""
    out = {"game": [], "infra": []}
    for pr in P.projects().values():
        out["game" if pr.get("kind") == "game" else "infra"] += pr.get("paths", [])
    return out["game"], out["infra"]

def decide(issue, prefixes=None):
    """Pure: 'game' | 'infra' | None (cannot decide) for one issue; None also for an issue that already has a route label."""
    labels = set(issue.get("labels") or ())
    if {"game", "infra"} & labels: return None
    if "core" in labels: return "game"
    game, infra = prefixes or _prefixes()
    paths = {re.sub(r"^\./", "", t) for t in re.findall(r"[\w./-]+", f"{issue.get('title') or ''}\n{issue.get('body') or ''}")}
    g = any(p.startswith(pre) for p in paths for pre in game)
    i = any(p.startswith(pre) for p in paths for pre in infra)
    return "game" if g and not i else "infra" if i and not g else None

def plan(issues):
    """[(n, label)] for open issues with neither `game` nor `infra` whose route can be decided."""
    pre = _prefixes()
    return [(i["number"], d) for i in issues for d in [decide(i, pre)] if d]

def undecided(issues):
    """[n] of open issues with no route label that `plan` cannot decide."""
    pre = _prefixes()
    return [i["number"] for i in issues if not {"game", "infra"} & set(i.get("labels") or ()) and not decide(i, pre)]

def main(argv):
    rc, out = r.sh(["gh", "issue", "list", "--repo", repos.INFRA, "--state", "open", "--limit", "500", "--json", "number,title,body,labels"])
    issues = [{"number": i["number"], "title": i.get("title", ""), "body": i.get("body", ""), "labels": [l["name"] for l in i["labels"]]} for i in json.loads(out)] if rc == 0 else []
    todo = plan(issues); skip = undecided(issues)
    for n, lab in todo: print(f"#{n} -> {lab}")
    for n in skip: print(f"#{n} cannot decide (mixed or no files named): label it game or infra by hand")
    if "--apply" in argv:
        for lab in ("game", "infra"): r.sh(["gh", "label", "create", lab, "--repo", repos.INFRA, "--force", "--description", f"#1375: route to the {lab} repo"])
        for n, lab in todo: r.sh(["gh", "issue", "edit", str(n), "--repo", repos.INFRA, "--add-label", lab])
        print(f"applied: {len(todo)} labelled, {len(skip)} cannot decide")
    else: print(f"dry run: {len(todo)} issues get a route, {len(skip)} cannot decide; --apply to create the labels and label them")
    return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
