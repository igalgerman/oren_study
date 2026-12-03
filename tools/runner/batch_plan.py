"""#1757 make batches the default for small P2/P3 pack issues. `python3 tools/runner/batch_plan.py` prints the batches the
inbox `batch` skill should create (nothing is changed). Rules = .claude/skills/batch/SKILL.md: ready-for-agent, P2/P3,
no cloud/in-progress/blocked/manual/spec label, has an Acceptance list, no 'Blocked by', never a Batch issue itself; area =
the title prefix before ':'; 3-8 members per batch (more -> several batches). Review of the batch PR is unchanged
(the normal review: Opus medium or higher). Pure function plan(); main() only reads gh."""
import json, re, subprocess, sys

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

def plan(issues):
    groups = {}
    for i in sorted((x for x in issues if small(x) and area(x)), key=lambda x: x["number"]):
        groups.setdefault(area(i), []).append(i)
    out = []
    for a, items in groups.items():
        chunks = [items[k:k + MAX_M] for k in range(0, len(items), MAX_M)]
        if len(chunks) > 1 and len(chunks[-1]) < MIN_M: chunks[-2] += chunks.pop()   # a short tail joins the one before
        for c in chunks:
            if len(c) < MIN_M: continue
            nums = [x["number"] for x in c]
            ls = [set(x["labels"]) for x in c]
            out.append({"area": a, "members": nums, "lane": "core" if any("core" in l for l in ls) else "pack",
                        "title": "Batch: %s (%s)" % (a, ", ".join("#%d" % n for n in nums)),
                        "labels": ["P3" if all("P3" in l and "P2" not in l for l in ls) else "P2", "ready-for-agent",
                                   "core" if any("core" in l for l in ls) else "pack", "model:sonnet"],
                        "body": "Members:\n" + "\n".join("- [ ] #%d  %s" % (x["number"], x["title"]) for x in c) +
                                "\n## Acceptance\nEvery member's acceptance is met; all suites green; ONE PR with one 'Fixes' line per member. "
                                "Review stays the normal one (Opus medium or higher)."})
    return out

def main():
    r = subprocess.run(["gh", "api", "-X", "GET", "repos/igalgerman/oren_study/issues", "-f", "state=open", "-f", "per_page=100",
                        "--paginate", "--jq", ".[] | select(.pull_request|not) | {number,title,labels,body}"], capture_output=True, text=True)
    if r.returncode: print(r.stderr.strip()); return 1
    issues = [dict(i, labels=[l["name"] for l in i["labels"]]) for i in [json.loads(x) for x in r.stdout.splitlines() if x.strip()]]
    for p in plan(issues): print(p["title"], "| lane", p["lane"], "|", " ".join(p["labels"]))
    return 0

if __name__ == "__main__": sys.exit(main())
