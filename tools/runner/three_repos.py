"""#2011 the three-repos move (INFRA, GAME, DATA): its steps, each with its issue, the LIVE status read from the issues (no notes),
one startup line, and the alarm for a ready move issue nobody started. Skill: .claude/skills/three-repos/SKILL.md. Plan: docs/plan-three-repos.md.
  python3 tools/runner/three_repos.py          every step with its issue and live status ('unknown' where no tool shows it)
  python3 tools/runner/three_repos.py line     the one startup line (also printed by `startup.py state`), then the deploy-flip line (#3364)
Never writes to GitHub. A read that fails says 'unknown'; it is never a guess."""
import json, os, re, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import no_lane as NL

STALL_MIN = 60          # alarm: a ready move issue that nobody started for this long
# THE one table of the move: key, plain label, issues, steps it waits for (plan sections 2 and 4b). Statuses come from the issues, not from here.
STEPS = [
    {"key": "earlier", "label": "S, 0, 1, A-C, M: hardening, privacy, repos, runner, CI, placeholder, deploy switch, mirror (plan #687)",
     "issues": [687, 789, 790, 791, 792, 793, 794, 795, 814, 815, 854, 1606], "after": []},
    {"key": "cutover", "label": "2: mirror + preview proof, ONE deploy flip to GAME (owner sitting)", "issues": [796], "after": ["earlier"]},
    {"key": "watch", "label": "3: one day watch, then the clean-up PR (game tree leaves INFRA)", "issues": [797], "after": ["cutover"]},
    {"key": "T1", "label": "move end T1: access + settings check for the fresh repo", "issues": [1633], "after": []},
    {"key": "T2", "label": "move end T2: refile.py re-files open issues", "issues": [1634], "after": ["T1"]},
    {"key": "T3", "label": "move end T3: owner scripts (create repo, remote switch)", "issues": [1635], "after": ["T1"]},
    {"key": "T4", "label": "move end T4: the switch to the fresh tools repo", "issues": [1636], "after": ["T2", "T3", "watch"]},
    {"key": "T5", "label": "move end T5: freeze the old repo, then private archive", "issues": [1637], "after": ["T4"]},
]
MOVE_ISSUES = {n for s in STEPS for n in s["issues"]}
OWNER_LABELS = ("no-automerge", "owner-merge", "ready-for-human")   # the owner's merge OK or an answer is needed

def read_issue(n, cache=None, gh=None):
    """-> {number, state, labels} from the shared cache when it knows the issue, else one read through the runner's gh; None = unknown."""
    if cache:
        if any(i.get("number") == n for i in cache.get("closed", [])): return {"number": n, "state": "CLOSED", "labels": []}
        for i in cache.get("open", []):
            if i.get("number") == n: return {"number": n, "state": "OPEN", "labels": [l["name"] for l in i.get("labels") or []]}
        if cache.get("open_complete"): return {"number": n, "state": "CLOSED", "labels": []}      # #5284: not among ALL open issues = closed (the cache keeps only 300 closed; each older one cost a GitHub read)
    if gh is None:
        import startup; gh = startup._gh
    rc, out = gh("issue", "view", str(n), "--json", "number,state,labels")
    try:
        d = json.loads(out) if rc == 0 else None
        if isinstance(d, dict) and d.get("number") == n:
            return {"number": n, "state": str(d.get("state", "")).upper(), "labels": [l["name"] for l in d.get("labels") or []]}
    except (ValueError, TypeError, KeyError): pass
    return None

def _one(issues):
    """-> (status, owner?, open issue numbers) of one step from its issues' readings."""
    if any(i is None for i in issues): return "unknown", False, []
    op = [i for i in issues if i["state"] != "CLOSED"]
    if not op: return "done", False, []
    owner = any(l in OWNER_LABELS for i in op for l in i["labels"])
    lb = set(l for i in op for l in i["labels"])
    st = ("running" if "in-progress" in lb else "waits for the owner" if "ready-for-human" in lb else "blocked" if "blocked" in lb
          else "ready" if "ready-for-agent" in lb else "open, not ready")
    return st, owner, [i["number"] for i in op]

def status(read=None):
    """-> one row per step: key, label, issues, status (done | running | ready | blocked | waits for the owner | waits for <step> | open, not ready | unknown),
    owner (True = needs the owner's merge OK or an answer), open (the still open issues)."""
    read = read or read_issue
    rows = []
    for s in STEPS:
        st, owner, op = _one([read(n) for n in s["issues"]])
        rows.append({"key": s["key"], "label": s["label"], "issues": s["issues"], "status": st, "owner": owner, "open": op, "after": s["after"]})
    by = {r["key"]: r for r in rows}
    for r in rows:      # a ready step behind a step that is not done is waiting, whatever its label says
        if r["status"] in ("ready", "open, not ready"):
            w = [k for k in r["after"] if by[k]["status"] != "done"]
            if w: r["status"] = "waits for " + ", ".join(w)
    return rows

def status_lines(rows):
    out = []
    for r in rows:
        if r["key"] == "earlier":
            out.append(f"{r['key']:8} {r['status']:20} {r['label']}" + (f" (open: {', '.join('#%d' % n for n in r['open'])})" if r["open"] else ""))
            continue
        out.append(f"{r['key']:8} {r['status']:20} {', '.join('#%d' % n for n in r['issues'])} {r['label']}" + ("  [owner: merge OK / answer]" if r["owner"] else ""))
    out.append("proof run, mirror lag, watch clock: not an issue state; read `python3 tools/split/mirror.py --status` and `python3 tools/runner/cutover_watch.py` (unknown until read)")
    return "\n".join(out)

def one_line(rows):
    """The startup line: the first step that is not done, and the counts. Always one line."""
    if any(r["status"] == "unknown" for r in rows) and all(r["status"] == "unknown" for r in rows):
        return "three repos: status unknown (issues not readable); skill three-repos, .claude/skills/three-repos/SKILL.md"
    nd = [r for r in rows if r["status"] != "done"]
    if not nd: return "three repos: all steps done; skill three-repos"
    nxt = nd[0]
    ids = ",".join("#%d" % n for n in (nxt["open"] or nxt["issues"])[:3])
    return (f"three repos: {len(rows) - len(nd)}/{len(rows)} steps done, next {nxt['key']} {ids} = {nxt['status']}"
            + (f", {sum(r['status'] == 'unknown' for r in rows)} unknown" if any(r["status"] == "unknown" for r in rows) else "")
            + "; skill three-repos (.claude/skills/three-repos/SKILL.md)")

def live_rows(cache=None, gh=None):
    return status(lambda n: read_issue(n, cache, gh))

# ---------- the alarm: a ready move issue that nobody started ----------
BLOCKED_BY = re.compile(r"Blocked by:?\s*#(\d+)", re.I)

def stalled(issues, now, seen, open_nums):
    """Pure. issues: open issues {number, labels (names), body}; seen: {str(n): epoch it was first seen ready}; open_nums: numbers of all open issues.
    -> (new seen, [alarm texts]). Ready = ready-for-agent, not in-progress / blocked / manual, no open `Blocked by`. The clock restarts when it stops being ready."""
    new, out = {}, []
    for i in issues:
        n = i["number"]
        if n not in MOVE_ISSUES: continue
        lb = set(i.get("labels") or [])
        chain = [int(x) for x in BLOCKED_BY.findall(i.get("body") or "")]
        if "ready-for-agent" not in lb or lb & ({"in-progress", "blocked"} | NL.NO_LANE) or any(b in open_nums for b in chain): continue
        t = seen.get(str(n), now); new[str(n)] = t
        if now - t >= STALL_MIN * 60:
            key = next((s["key"] for s in STEPS if n in s["issues"]), "?")
            out.append(f"THREE-REPOS: #{n} ({key}) is ready and nobody started it for {int((now - t) / 60)} min (limit {STALL_MIN}); the move has the owner's deadline, start it or say what blocks it (skill three-repos)")
    return new, out

def tick(alarm, now=None, gh=None):
    """Watchdog step (every 10 min): read the open issues, run stalled(), alarm. State in .runs/three_repos.json. Never raises."""
    import time
    now = now or time.time()
    try:
        if gh is None:
            import startup; gh = startup._gh
        rc, out = gh("issue", "list", "--state", "open", "--limit", "5000", "--json", "number,labels,body")
        if rc != 0: return []
        iss = [{**i, "labels": [l["name"] for l in i.get("labels") or []]} for i in json.loads(out)]
        runs = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs"); p = runs / "three_repos.json"
        try: seen = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError): seen = {}
        seen, al = stalled(iss, now, seen, {i["number"] for i in iss})
        try: p.write_text(json.dumps(seen), encoding="utf-8")
        except OSError: pass
        for t in al: alarm("THREE-REPOS-STALLED", t.split(" ")[1], t)
        return al
    except Exception: return []

def deploy_go_line(runs=None):
    """#3364: `deploy flip: GO since <Israel time>` / `NO-GO since ...`, from .runs/deploy_go.json (written by the watchdog step of tools/split/go_line.py). Read-only."""
    import israel_time
    try:
        d = json.loads((Path(runs or os.environ.get("RUNNER_RUNS") or HERE / ".runs") / "deploy_go.json").read_text(encoding="utf-8"))
        w = f" (a passing state since {israel_time.fmt(d['wait_since'])}: {d.get('wait', '')[:120]}; the clock keeps counting, #4984)" if d.get("wait_since") else ""
        return f"deploy flip: {'GO' if d['go'] else 'NO-GO'} since {israel_time.fmt(d['since'])}" + w
    except (OSError, ValueError, KeyError, TypeError): return "deploy flip: unknown (no check recorded yet; `python3 tools/split/deploy_flip.py --check`)"

def main(argv):
    rows = live_rows()
    print(one_line(rows) + "\n" + deploy_go_line() if argv[:1] == ["line"] else status_lines(rows)); return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
