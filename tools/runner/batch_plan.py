"""#1757 make batches the default for small P2/P3 pack issues. `python3 tools/runner/batch_plan.py` prints the batches the
inbox `batch` skill should create (nothing is changed). Rules = .claude/skills/batch/SKILL.md: ready-for-agent, P2/P3,
no cloud/in-progress/blocked/manual/spec label, has an Acceptance list, no 'Blocked by', never a Batch issue itself; area =
the title prefix before ':'; no open PR on it and not named in another open issue's 'Blocked by'; 3-8 members per batch
(the skill aims at 5-8 and says fewer than 3 = no batch; this script is the source for the exact bounds 3-8, more -> several
batches). Review of the batch PR is unchanged (the normal review: Opus medium or higher). Pure function plan(); main() only
reads gh. The repo comes from projects.toml (#956)."""
import json, re, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import projects

MIN_M, MAX_M = 3, 8
SKIP = {"cloud", "in-progress", "blocked", "manual", "spec", "later"}

def small(i):
    L = set(i.get("labels") or [])
    if "ready-for-agent" not in L or not L & {"P2", "P3"} or L & SKIP: return False
    t, b = i.get("title") or "", i.get("body") or ""
    return not t.startswith("Batch:") and "## Acceptance" in b and not re.search(r"(?i)blocked by:\s*#\d", b)

def area(i):
    t = i.get("title") or ""
    return t.split(":", 1)[0].strip() if ":" in t else ""

def blocked_targets(issues):
    """numbers named in any open issue's 'Blocked by: #a, #b' line (an issue another one waits for is never batched)"""
    out = set()
    for i in issues:
        for line in re.findall(r"(?i)blocked by:([^\n]*)", i.get("body") or ""): out |= {int(n) for n in re.findall(r"#(\d+)", line)}
    return out

def plan(issues, open_pr=()):
    """open_pr: issue numbers that already have an open PR (skipped)"""
    skip = blocked_targets(issues) | set(open_pr)
    groups = {}
    for i in sorted((x for x in issues if small(x) and area(x) and x["number"] not in skip), key=lambda x: x["number"]):
        groups.setdefault(area(i), []).append(i)
    out = []
    for a, items in groups.items():
        chunks = [items[k:k + MAX_M] for k in range(0, len(items), MAX_M)]
        if len(chunks) > 1 and len(chunks[-1]) < MIN_M: chunks[-2] += chunks.pop()   # a short tail joins the one before
        for c in chunks:
            if len(c) < MIN_M: continue
            nums = [x["number"] for x in c]
            ls = [set(x["labels"]) for x in c]
            lane = "core" if any("core" in l for l in ls) else "pack"
            out.append({"area": a, "members": nums, "lane": lane,
                        "title": "Batch: %s (%s)" % (a, ", ".join("#%d" % n for n in nums)),
                        "labels": ["P3" if all("P3" in l and "P2" not in l for l in ls) else "P2", "ready-for-agent",
                                   lane, "model:sonnet"],
                        "body": "Members:\n" + "\n".join("- [ ] #%d  %s" % (x["number"], x["title"]) for x in c) +
                                "\n## Acceptance\nEvery member's acceptance is met; all suites green; ONE PR with one 'Fixes' line per member. "
                                "Review stays the normal one (Opus medium or higher)."})
    return out

def gh(path, *jq):
    r = subprocess.run(["gh", "api", "-X", "GET", path, "-f", "state=open", "-f", "per_page=100", "--paginate", "--jq", *jq],
                       capture_output=True, text=True, encoding="utf-8", creationflags=__import__("runner").no_window())
    return r.returncode, r.stdout, r.stderr.strip()

def main():
    repo = projects.repo_for("game", projects.load())
    rc, out, err = gh("repos/%s/issues" % repo, ".[] | select(.pull_request|not) | {number,title,labels,body}")
    if rc: print(err); return 1
    issues = [dict(i, labels=[l["name"] for l in i["labels"]]) for i in [json.loads(x) for x in out.splitlines() if x.strip()]]
    rc, out, err = gh("repos/%s/pulls" % repo, r'.[] | "\(.title) \(.body // "") \(.head.ref)"')
    if rc: print(err); return 1
    open_pr = {int(a or b) for a, b in re.findall(r"#(\d+)|lane/(\d+)", out)}
    for p in plan(issues, open_pr): print(p["title"], "| lane", p["lane"], "|", " ".join(p["labels"]))
    return 0

if __name__ == "__main__": sys.exit(main())
