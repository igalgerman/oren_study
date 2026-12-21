#!/usr/bin/env python3
"""#1634 (move end T2, plan docs/plan-three-repos.md section 4b point 2): re-file the OPEN issues of the old repo into the fresh one.
  refile.py --from OLD --to NEW [--dry-run]     (default) writes ONLY the list file: per old number create / skip-scrub / skip-playdata / skip-special
  refile.py --from OLD --to NEW --apply         labels first, issues smallest number first (title + one `Re-filed from old issue n` line), then a second pass
                                                 that writes the bodies with every #n, Blocked by, Fixes and issue URL rewritten through the map
  refile.py --from NEW --to OLD --reverse ...   the way back: the same, new -> old (an issue already mapped is not filed again)
Rules: open issues only (no PRs); a title, body or comment that matches the private names list (tools/runner/scrub.py) or looks like play data
is skipped and listed, never copied; special issues (the exact titles the runner tools use, and the recover issue number) are created fresh
by the executor, not copied; `in-progress` is not copied. A number not in the map is written without `#` ('(done, old issue n)'), never a live
link; in a `Blocked by` line a done blocker is dropped, and the line with it when none is left (runner.blockers and observer.normalize_body
read every number on that line). `#n` inside code is left alone. Lane branches (`--checkout DIR`) are re-pushed as lane/<new>, the issue is re-queued.
The issues are POSTed directly, not through tools/file.py: this is a bulk move of issues that already passed it (duplicate check, labels) once.
The map and the list live OUTSIDE the repo (private data folder); the output holds counts only, never issue text or titles. Idempotent: a second --apply writes nothing.
Need check (#5022, owner rule 29 of epic #4342): an open issue with the cleaner's shelf label (groom.SHELF) is `skip-need`, not copied; nothing else
is judged here (an owner or game task with an open cleaner question moves: no answer = keep). --apply needs a weekly full cleaner pass that really
ran (not skipped, failed, cut or a --check dry run, #5024) in the last 7 days, else it refuses before any write; the dry run only warns; --reverse needs no pass and skips nothing for need.
The list file is what the owner reads before the move: "moves" and "stays, with the reason", each row with the Hebrew title (the body's
'שם בעברית:' line, else the title); a name or play-data skip shows only number and reason; a mover whose open blocker stays says "blocker stays behind"."""
import argparse, json, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C
import export as E
import scrub
sys.path.insert(0, str(C.ROOT / "tools" / "runner"))
import runner, owner_q, desks, canary          # the exact titles of the special issues (no copies of the strings here)
import groom, task_class as TC                  # #5022: the cleaner's shelf label and run log (no copies of the strings here)

RUN = E.gh_run                        # tests swap in a fake gh
DROP_LABELS = {"in-progress"}
READY = "ready-for-agent"
SPECIAL_EXACT = {owner_q.TITLE, desks.TITLE, canary.TITLE}
RENEW_TITLE = "Reminder: renew the repo interaction limit"     # #829: filed by hand once, the owner renews; the executor files it fresh
SPECIAL_PREFIX = (owner_q.ARCH_TITLE, runner.POLISH_TITLE, RENEW_TITLE)
# play data shapes (#786): the private play-log file names and record-like key/value text; a hit is skipped, never copied
PLAYDATA = re.compile(r"(?i)playlog/\S+\.json|\"(?:answers?|kid_?words?|minutes|session_?id|day_?summary)\"\s*:|\b(?:kid|child) (?:answered|typed|said)\s*[:\"“]")
REF = re.compile(r"(?<![\w/&])#(\d+)\b")
SHELF = groom.SHELF
GROOM_LOG = None                      # the cleaner's run log; None = runner.RUNS / groom.RUNLOG (tests point it at a fake)
FRESH_DAYS = 7
NOT_RUN = ("failed:", "cut:", "proposer failed:", "check:")      # #5024: groom.run lines of a weekly run that refreshed no shelf decisions ("cut:" may follow "; ")
HEB_NAME = re.compile(r"^\s*שם בעברית:\s*(.+?)\s*$", re.M)
PRIVATE = ("skip-scrub", "skip-playdata")      # these rows show only number and reason (the text may hold a name or play data)

def pass_problem(now=None):
    """-> '' when the last weekly full cleaner pass really ran in the last 7 days, else why not (missing / skipped / did not really run / too old)."""
    now = time.time() if now is None else now
    f = Path(GROOM_LOG) if GROOM_LOG else runner.RUNS / groom.RUNLOG
    recs = []
    try:
        for l in f.read_text(encoding="utf-8").splitlines():
            try: d = json.loads(l)
            except ValueError: continue
            if isinstance(d, dict) and d.get("stage") == "weekly": recs.append(d)
    except OSError: pass
    if not recs: return "no weekly full cleaner pass found in the cleaner's run log"
    last = max(recs, key=lambda d: d.get("ts") or 0)
    line = str(last.get("line") or "")
    if line.startswith("skipped") or line == "off": return "the last weekly full cleaner pass was skipped"
    if any(line.startswith(p) or "; " + p in line for p in NOT_RUN): return "the last weekly full cleaner pass did not really run (" + line.split(":")[0] + ")"
    age = (now - (last.get("ts") or 0)) / 86400
    if age > FRESH_DAYS: return f"the last weekly full cleaner pass is older than {FRESH_DAYS} days ({age:.0f} days)"
    return ""

def heb_title(issue):
    m = HEB_NAME.search(issue.get("body") or "")
    return " ".join((m[1] if m else issue.get("title") or "").split())

def inside_repo(p):
    try: Path(p).resolve().relative_to(C.ROOT.resolve()); return True
    except ValueError: return False

def api(*a):
    rc, out = RUN(["gh", "api", *a])
    if rc: raise RuntimeError("gh api failed: " + " ".join(a[:3]))      # no output text: it may hold issue content
    return out

def pages(path, **fields):
    n, res = 1, []
    while True:
        args = ["-X", "GET", path, "-f", "per_page=100", "-f", f"page={n}"]
        for k, v in fields.items(): args += ["-f", f"{k}={v}"]
        got = json.loads(api(*args) or "[]")
        res += got
        if len(got) < 100: return res
        n += 1

def open_issues(repo):
    return sorted((i for i in pages(f"repos/{repo}/issues", state="open") if "pull_request" not in i), key=lambda i: i["number"])

def special(issue, numbers=()):
    """the runner's own issues (owner questions + archives, desks, canary, polish lists, renewal reminder, recover issue): filed fresh, never copied."""
    t = (issue.get("title") or "").strip()
    return t in SPECIAL_EXACT or t.startswith(SPECIAL_PREFIX) or issue["number"] in numbers

def decide(repo, issue, ns, numbers=(), need=True):
    """-> 'create' | 'skip-scrub' | 'skip-playdata' | 'skip-special' | 'skip-need' (a pure check, never prints text).
    The privacy checks come first, so a shelved issue with a name still shows only its number in the list."""
    if special(issue, numbers): return "skip-special"
    comments = [c.get("body") or "" for c in pages(f"repos/{repo}/issues/{issue['number']}/comments")]
    texts = [issue["title"], issue.get("body") or "", *comments]
    if any(scrub.scrub(t, ns) != t for t in texts): return "skip-scrub"
    if any(PLAYDATA.search(t) for t in texts): return "skip-playdata"
    if need and SHELF in {(l.get("name") if isinstance(l, dict) else l) for l in issue.get("labels") or []}: return "skip-need"
    return "create"

def rewrite(text, src, mapping, side="old"):
    """every #n, `Fixes` number and full issue URL of the source repo through the map; unknown -> '(done, old issue n)', no `#`, never a link.
    A `Blocked by` line keeps only the mapped blockers ('Blocked by: #a, #b'); none left -> the line is dropped. Code (``` blocks, `x`) is left alone."""
    refs = re.compile(r"https://github\.com/" + re.escape(src) + r"/(?:issues|pull)/(\d+)\b|" + REF.pattern)
    sub = lambda m: f"#{mapping[n]}" if (n := m[1] or m[2]) in mapping else f"(done, {side} issue {n})"
    out, fence = [], False
    for line in (text or "").split("\n"):
        if line.lstrip().startswith("```"): fence = not fence
        if fence or line.lstrip().startswith("```"): out.append(line); continue
        if line.lstrip(" \t-*>").lower().startswith("blocked by") and re.search(r"\d", line):
            keep = dict.fromkeys(f"#{mapping[n]}" for n in (a or b for a, b in refs.findall(line)) if n in mapping)
            if keep: out.append("Blocked by: " + ", ".join(keep))
            continue
        parts = re.split(r"(`[^`\n]*`)", line)
        out.append("".join(p if k % 2 else refs.sub(sub, p) for k, p in enumerate(parts)))
    return "\n".join(out)

def ensure_labels(src, dst, apply):
    have = {l["name"] for l in pages(f"repos/{dst}/labels")}
    todo = [l for l in pages(f"repos/{src}/labels") if l["name"] not in have]
    if apply:
        for l in todo:
            api("-X", "POST", f"repos/{dst}/labels", "-f", f"name={l['name']}", "-f", f"color={l.get('color') or 'ededed'}", "-f", f"description={l.get('description') or ''}")
    return len(todo)

def load(path, default):
    p = Path(path)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default

def save(path, data):
    p = Path(path); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8", newline="\n")

def push_branches(checkout, src_remote, dst_remote, mapping):
    """lane/<old> of the source remote -> lane/<new> of the destination remote (never main, never forced). -> {old: new} of the pushed ones."""
    done = {}
    for old, new in sorted(mapping.items(), key=lambda kv: int(kv[0])):
        br_old, br_new = f"lane/{old}", f"lane/{new}"
        C.guard_branch(br_new)
        if C.git(checkout, "ls-remote", "--exit-code", "--heads", src_remote, br_old, check=False)[0] != 0: continue
        if C.git(checkout, "fetch", "-q", src_remote, f"refs/heads/{br_old}", check=False)[0] != 0: continue
        if C.git(checkout, "push", "-q", dst_remote, f"FETCH_HEAD:refs/heads/{br_new}", check=False)[0] != 0: continue
        done[old] = new
    return done

def owner_list(issues, plan, missing_labels):
    """#5022: the list the owner sees before the move. Moves: created now or before; stays: with the reason; mapped (reverse) are omitted."""
    by = {str(i["number"]): i for i in issues}
    stay = {n for n, d in plan.items() if d.startswith("skip-")}
    moves, stays = [], []
    for n, d in plan.items():
        if d == "mapped": continue
        if n in stay:
            stays.append(f"#{n} {d}" if d in PRIVATE else f"#{n} {d} {heb_title(by[n])}"); continue
        left = [b for b in runner.blockers(by[n].get("body") or "") if str(b) in stay]
        moves.append(f"#{n} {heb_title(by[n])}" + (f" -- blocker stays behind: {', '.join(f'#{b}' for b in left)}" if left else ""))
    return [f"moves ({len(moves)})", *moves, "", f"stays, with the reason ({len(stays)})", *stays, "", f"labels to create {missing_labels}"]

def refile(src, dst, mapfile, listfile, apply, ns, reverse=False, checkout=None, src_remote="origin", dst_remote="newrepo"):
    scrub.require(ns)
    if not reverse and (why := pass_problem()):                  # #5022: the need check must be fresh
        if apply:
            print(f"REFUSED: {why}; run the weekly full cleaner pass first (tools/runner/groom.py run weekly). Nothing was written.")
            return 3
        print(f"WARNING: {why}; --apply will refuse until a weekly full cleaner pass ran in the last {FRESH_DAYS} days.")
    pre = {}
    if reverse:                                                    # the forward map, turned around: new number -> old number
        pre = {str(v): k for k, v in load(mapfile, {}).get("map", {}).items()}
        mapfile = str(mapfile) + ".reverse"
    state = load(mapfile, {"map": {}, "fixed": [], "pushed": []})
    mapping = {**pre, **state["map"]}
    side = "new" if reverse else "old"
    plain = f"Re-filed from {side} issue "
    numbers = set() if reverse else {int(runner.CFG.get("recover_issue", 138))}   # the recover issue number is the old repo's
    issues = open_issues(src)
    plan = {}
    for i in issues:
        n = str(i["number"])
        plan[n] = "mapped" if n in pre else ("done" if n in state["map"] else decide(src, i, ns, numbers, need=not reverse))
    missing_labels = ensure_labels(src, dst, apply)
    lines = owner_list(issues, plan, missing_labels)
    lf = Path(listfile)
    if inside_repo(lf): raise RuntimeError("the list file must be outside the repo")
    lf.parent.mkdir(parents=True, exist_ok=True); lf.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    new_now = 0
    if apply:
        by = {str(i["number"]): i for i in issues}
        for n, d in plan.items():                                  # pass 1: create, smallest number first; the body is only the plain line for now
            if d != "create": continue
            labels = [l["name"] for l in by[n].get("labels", []) if l["name"] not in DROP_LABELS]
            args = ["-X", "POST", f"repos/{dst}/issues", "-f", f"title={by[n]['title']}", "-f", f"body={plain}{n}"]
            for l in [*labels, *([] if any(l.startswith("creator:") for l in labels) else ["creator:agent"])]: args += ["-f", f"labels[]={l}"]   # #4315
            state["map"][n] = json.loads(api(*args))["number"]
            mapping[n] = state["map"][n]; new_now += 1
            save(mapfile, state)
        for n, new in sorted(state["map"].items(), key=lambda kv: int(kv[0])):   # pass 2: the bodies, now that every new number exists
            if n in state["fixed"] or n not in by: continue
            body = rewrite(by[n].get("body") or "", src, mapping, side).rstrip() + f"\n\n{plain}{n}"
            api("-X", "PATCH", f"repos/{dst}/issues/{new}", "-f", f"body={body}")
            state["fixed"].append(n); save(mapfile, state)
        if checkout and not reverse:                               # lane branches re-pushed, the issue re-queued
            todo = {o: nw for o, nw in state["map"].items() if o not in state["pushed"]}
            for o, nw in push_branches(checkout, src_remote, dst_remote, todo).items():
                api("-X", "POST", f"repos/{dst}/issues/{nw}/labels", "-f", f"labels[]={READY}")
                state["pushed"].append(o); save(mapfile, state)
    created = len(state["map"]) + (0 if apply else sum(1 for d in plan.values() if d == "create"))
    mapped = sum(1 for d in plan.values() if d == "mapped")       # reverse: issues that came from the old repo go back to their old number
    skipped = len(issues) - created - mapped
    kinds = {k: sum(1 for d in plan.values() if d == k) for k in ("skip-scrub", "skip-playdata", "skip-special", "skip-need")}
    print(f"counts: {side} open {len(issues)} = created {created} + mapped {mapped} + skipped {skipped}; new this run {new_now}; "
          f"skipped scrub {kinds['skip-scrub']}, playdata {kinds['skip-playdata']}, special {kinds['skip-special']}; skipped need {kinds['skip-need']}; labels to create {missing_labels}; mode {'apply' if apply else 'dry-run'}")
    print(f"list: {lf}")
    return 0

def main(argv=None, ns=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--from", dest="src", required=True); ap.add_argument("--to", dest="dst", required=True)
    g = ap.add_mutually_exclusive_group(); g.add_argument("--dry-run", action="store_true", help="the default, spelled out"); g.add_argument("--apply", action="store_true")
    ap.add_argument("--reverse", action="store_true", help="the way back (new -> old)")
    home = scrub.HOME / "refile"
    ap.add_argument("--map", default=str(home / "map.json")); ap.add_argument("--list", default=str(home / "list.txt"))
    ap.add_argument("--checkout", help="a local checkout holding both remotes: lane branches are re-pushed")
    ap.add_argument("--src-remote", default="origin"); ap.add_argument("--dst-remote", default="newrepo")
    a = ap.parse_args(argv)
    if inside_repo(a.map) or inside_repo(a.list): ap.error("--map and --list must be outside the repo (private data folder)")
    ns = scrub.names() if ns is None else ns
    return refile(a.src, a.dst, a.map, a.list, a.apply, ns, a.reverse, a.checkout, a.src_remote, a.dst_remote)

if __name__ == "__main__":
    sys.exit(main())
