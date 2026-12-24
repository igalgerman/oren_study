"""#1757 make batches the default for small P2/P3 pack issues. `python3 tools/runner/batch_plan.py` prints the batches the
inbox `batch` skill should create (nothing is changed). Rules = .claude/skills/batch/SKILL.md: ready-for-agent, P2/P3,
no cloud/in-progress/blocked/manual/spec label, has an Acceptance list, no 'Blocked by', never a Batch issue itself; area =
the title prefix before ':'; no open PR on it, not named in another open issue's 'Blocked by' and not listed by an open Batch issue (#5435); 3-8 members per batch
(the skill aims at 5-8 and says fewer than 3 = no batch; this script is the source for the exact bounds 3-8, more -> several
batches). Review of the batch PR is unchanged (the normal review: Opus medium or higher). Pure function plan(); main() only
reads gh. The repo comes from projects.toml (#956).
#4917 (owner, #4788): the area is the `area:` + `sub:` labels (title prefix only when there is no area label); small also means no
effort:high/xhigh, no model:opus/fable, not the owner's task (task_class) and not the review lane. auto() is the automatic form: the
hourly watchdog tick (parked.py) files each planned batch (creator:groom) and marks the members as the skill does (comment
'In batch #N', ready-for-agent removed). Hygiene flag `auto-batch` (on | off; off = manual only, as before)."""
import json, re, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1])); sys.path.insert(0, str(Path(__file__).resolve().parent))
import batch_lists as BL
import no_lane as NL
import projects

MIN_M, MAX_M = 3, 8
SKIP = NL.NO_LANE | {"cloud", "in-progress", "blocked", "spec", "later", "P0", "P1", "effort:high", "effort:xhigh", "model:opus", "model:fable", "review"}   # #4917: big or review-lane = never batched

def small(i, open_nums=None):
    """open_nums (#4917): the open issue numbers; a 'Blocked by' whose blockers are all closed no longer counts. None = any 'Blocked by' line skips (as before)."""
    L = set(i.get("labels") or [])
    if "ready-for-agent" not in L or not L & {"P2", "P3"} or L & SKIP: return False
    t, b = i.get("title") or "", i.get("body") or ""
    try:                                                   # #4917: the owner's task and money/privacy/secret/kid-safety stay alone
        import task_class as TC
        if L & (TC.OWNER_LABELS | TC.OWNER_PATH_LABELS | {"creator:owner"}) or TC.is_hands_off_text(i): return False
    except Exception: return False
    waits = {int(n) for line in re.findall(r"(?i)blocked by:([^\n]*)", b) for n in re.findall(r"#(\d+)", line)}
    return not t.startswith("Batch:") and "## Acceptance" in b and not (waits if open_nums is None else waits & set(open_nums))

def tags(i):
    """#4917: the issue's `area:` and `sub:` labels (each '' when missing)."""
    L = i.get("labels") or []
    return tuple(next((l for l in L if l.startswith(p)), "") for p in ("area:", "sub:"))

def area(i):
    a, s = tags(i)
    if a: return " ".join(x.split(":", 1)[1] for x in (a, s) if x)   # #4917: same area + sub = one group ('factory leftovers')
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
    skip = blocked_targets(issues) | set(open_pr) | BL.open_members(issues)   # #5435: a listed task stays with its open batch
    live = {x["number"] for x in issues if str(x.get("state") or "OPEN").upper() == "OPEN"}
    groups = {}
    for i in sorted((x for x in issues if small(x, live) and area(x) and x["number"] not in skip), key=lambda x: x["number"]):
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
                                   lane, "model:sonnet", *[t for t in tags(c[0]) if t]],
                        "body": "Members (each keeps its own acceptance; read every member issue with --comments):\n" + "\n".join("- [ ] #%d  %s" % (x["number"], x["title"]) for x in c) +
                                "\n## Acceptance\nEvery member's acceptance is met; all suites green; ONE PR with one 'Fixes' line per member. "
                                "Review stays the normal one (Opus medium or higher).\n" + HOW})
    return out

HOW = ("## How to work (worker)\n- Members that touch DIFFERENT files are independent: you may hand each to a sub-agent with the member issue, the files it may touch and 'do not commit'. "
       "Members on the same files: do them yourself, one after the other.\n- You integrate: review every sub-agent diff, run the tests once for all, commit, push, open the ONE PR.\n"
       "- A member that turns out bigger than expected: leave it out, comment on it 'taken out of batch #N: <why>', put ready-for-agent back on it, and say so in the PR.\n")

def open_prs(prs):
    """Issue numbers an open PR names (#n in its title/body, or its lane/<n> branch): never batched."""
    return {int(a or b) for p in prs or [] for a, b in re.findall(r"#(\d+)|lane/(\d+)", "%s %s %s" % (p.get("title") or "", p.get("body") or "", p.get("headRefName") or ""))}

def auto(issues, prs, gh, log=print):
    """#4917 the automatic batch (hourly watchdog tick, parked.py). issues: [{number, title, state, labels: [names], body}]; prs: the open PRs;
    gh(*args, input=None) -> (rc, out). Files each planned batch (creator:groom) and marks its members as the skill does. -> the new batch numbers.
    Flag `auto-batch` off = nothing. A failed create touches no member."""
    import hygiene_flags as HF, creator
    if not HF.on("auto-batch"): return []
    made = []
    for p in plan([i for i in issues if str(i.get("state") or "OPEN").upper() == "OPEN"], open_prs(prs)):
        args = ["issue", "create", "--title", p["title"], "--body-file", "-"]
        for l in [*p["labels"], creator.label("groom")]: args += ["--label", l]
        rc, out = gh(*args, input=p["body"])
        m = re.search(r"/issues/(\d+)", out or "")
        if rc or not m: log(f"auto-batch: could not file {p['title']}"); continue
        n = int(m.group(1)); made.append(n); HF.acted("auto-batch")
        for x in p["members"]:
            gh("issue", "comment", str(x), "--body", f"In batch #{n} (auto-batch, #4917): the batch worker does this one; ready-for-agent is off so it is not started alone.")
            gh("issue", "edit", str(x), "--remove-label", "ready-for-agent")
        log(f"auto-batch: #{n} {p['area']}: {', '.join('#%d' % x for x in p['members'])}")
    return made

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
