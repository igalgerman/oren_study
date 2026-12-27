"""#4338 (factory 10x step 3): narrow fix rounds.
  - prompt(): the fix run gets ONLY the review points and the PR diff (no issue body, no Acceptance, no worker sheet, no history). Same model and effort as before:
    this module never picks a model (runner.fix_rung stays the one rule).
  - split() + run_actions(): wording points in the exact shape `WORDING <path>: "old" -> "new"` and CI-rule points a script can fix (the two built copies,
    the missing `Fixes #n` line) are fixed with no model; the rest goes to the model round.
  - measure(): weighted M per fix round, median cycle of tasks with a fix, share of fix rounds followed by a second FIX (from .runs/stats.jsonl).
  - guard(): the quality guard. Over 30 rounds after the switch, the second-FIX share rose by more than 5 points against the 30 rounds before it = revert:
    the guard file switches narrow rounds off (runner falls back to the #3349 brief). Config `fix_narrow = false` is the owner's off switch.
CLI: `python3 tools/runner/narrow_fix.py measure [--days 3] [--runs DIR]` | `guard [--runs DIR]` (unknown flags: exit 2). Test: test_narrow_fix.py."""
import json, os, re, statistics, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
GUARD_FILE = "fix_narrow_guard.json"
DIFF_CAP = 20000            # chars of the PR diff in the prompt; the points are never cut
GUARD_ROUNDS = 30
GUARD_POINTS = 5.0
FIX_RE = re.compile(r"VERDICT:\s*FIX\b")
PRE = re.compile(r"^\s*(?:VERDICT:\s*)?FIX pre-check \(no review was started\):\s*")
WORDING_RE = re.compile(r'^WORDING\s+(\S+?):\s*"([^"\n]+)"\s*->\s*"([^"\n]*)"\s*$')
REBUILD_RE = re.compile(r"only one of oren2/index\.html and oren2/cf/public/index\.html changed")   # game-tree-ok: precheck text matched, nothing is read
FIXES_RE = re.compile(r"^the PR body has no `Fixes #(\d+)` line$")

def _runs(runs=None):
    return Path(runs or os.environ.get("RUNNER_RUNS") or HERE / ".runs")

# ---------- the flag and the guard file
def read_guard(runs=None):
    try: return json.loads((_runs(runs) / GUARD_FILE).read_text(encoding="utf-8")) or {}
    except (OSError, ValueError): return {}

def write_guard(runs=None, off=False, why="", since=None):
    g = read_guard(runs)
    g.update({"off": bool(off), "why": why, "ts": int(time.time())})
    if since is not None: g["since"] = int(since)
    p = _runs(runs) / GUARD_FILE; p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(g), encoding="utf-8")
    return g

def on(cfg=None, runs=None):
    """Narrow rounds are on unless config `fix_narrow = false` (owner) or the quality guard switched them off."""
    return bool((cfg or {}).get("fix_narrow", True)) and not read_guard(runs).get("off")

def mark_since(runs=None, now=None):
    """The switch time (the first narrow round): the line between 'before' and 'after' for measure() and guard(). Written once. Never raises."""
    try:
        if "since" not in read_guard(runs): write_guard(runs, off=False, why="first narrow fix round", since=int(now or time.time()))
    except Exception as e: _alarm("mark_since", e)

def _alarm(where, e):
    """#4870: a failing guard step is never silent: one line on stderr (the runner's log)."""
    print(f"[narrow_fix] #4338 {where} failed: {e!r}", file=sys.stderr)

# ---------- the prompt
def _has_points(text):
    t = PRE.sub("", (text or "").strip())
    t = re.sub(r"^(VERDICT:\s*)?FIX\b[:\s-]*", "", t).strip()
    return bool(t)

def prompt(n, points, diff, br, pr=None, repo="", remote="origin", main="main", push="git push", tail="", project=""):
    """The whole fix-run prompt: the points, then the PR diff (capped), then the few mechanics lines. Nothing else of the task.
    project (#5832) = the PR's repo when it is an added project: named in the prompt, no game rebuild, the report goes to the backlog issue in `repo`."""
    if not _has_points(points): raise ValueError("#1997: a fix round never carries an empty point list")
    where = (f"PR #{pr}, branch {br}" if pr else f"branch {br}") + (f" in repo {project} (you start in its checkout)" if project else "")
    d = diff or ""
    if len(d) > DIFF_CAP: d = d[:DIFF_CAP] + f"\n... (diff cut at {DIFF_CAP} chars: read the rest with `git diff {remote}/{main}...HEAD`)"
    return (f"Fix round for issue #{n}{' in ' + repo if repo else ''}, {where}. THE POINTS TO FIX:\n---\n{points.strip()[-6000:]}\n---\n"
            + (f"THE PR DIFF (against {main}):\n---\n{d}\n---\n" if d else f"Read the PR diff yourself: `git diff {remote}/{main}...HEAD`.\n")
            + f"You get only the points and the diff (#4338): fix exactly these points, nothing else. If you are not on the branch: `git fetch {remote} {br} && git checkout {br}`. "
            + ("" if project else f"After any merge of {main}, run `python3 build_talents.py` in oren2/ and commit both built index.html copies. ") + f"New commit, `{push} {remote} {br}`, "   # game-tree-ok: prompt text only
            f"no new PR, never force-push, never push to {main}; run the tests you touched. The commit must land on {where}; if it did not, post `RESULT: STUCK <why>`. "
            f"Then post an issue comment on #{n}{f' of {repo} (`gh issue comment {n} --repo {repo}`)' if project else ''} with `RESULT: DONE <PR url>` (or `RESULT: STUCK <why>`, or `QUESTION: <question, options>` and stop) on its own line." + tail)

# ---------- script points
def _safe_path(p):
    return bool(p) and not p.startswith(("/", "\\")) and ".." not in Path(p).parts and ":" not in p

def _action(seg, issue):
    s = seg.strip().rstrip(".")
    if REBUILD_RE.search(s): return {"kind": "rebuild"}
    m = FIXES_RE.match(s)
    if m and int(m[1]) == int(issue): return {"kind": "fixes_line", "issue": int(issue)}
    m = WORDING_RE.match(s)
    if m and _safe_path(m[1]): return {"kind": "wording", "path": m[1], "old": m[2], "new": m[3]}
    return None

def split(text, issue):
    """Pure: the points of a FIX -> {actions: [script actions], rest: the FIX text for the model ('' = nothing left)}. No recognised script point = text unchanged."""
    lines = (text or "").splitlines()
    at = next((i for i, l in enumerate(lines) if FIX_RE.search(l) or PRE.match(l)), None)
    if at is None: return {"actions": [], "rest": text or ""}
    line = lines[at]
    pre = PRE.match(line)
    head = line[:pre.end()] if pre else line[:FIX_RE.search(line).end()] + " "
    body = line[len(head):].strip()
    actions, rest = [], []
    for seg in [s for s in body.split("; ") if s.strip()]:
        a = _action(seg, issue)
        if a is None: rest.append(seg.strip())
        elif a not in actions: actions.append(a)
    if not actions: return {"actions": [], "rest": text}
    if not rest: return {"actions": actions, "rest": ""}
    return {"actions": actions, "rest": "\n".join(lines[:at] + [head.rstrip() + " " + "; ".join(rest)] + lines[at + 1:])}

def apply_wording(text, old, new):
    """Pure: -> (new text, replacements)."""
    k = text.count(old)
    return (text.replace(old, new), k) if k else (text, 0)

def body_with_fixes(body, issue, repo="", word="Fixes"):
    """Pure: the PR body with a `Fixes <repo>#n` line (or `Refs`, #4870) at the end."""
    b = (body or "").rstrip("\n")
    return (b + "\n\n" if b else "") + f"{word} {repo}#{issue}\n"

def _link_word(issue, info=None, repo=""):
    """#4870: `Refs` when precheck.needs_refs gives a reason (main-red, a live or owner Acceptance step, #4037), else `Fixes`.
    info(issue) -> {labels, body} or None (default precheck.issue_info); unreadable = `Fixes` (the old rule)."""
    import precheck
    d = info(issue) if info else precheck.issue_info(issue, repo=repo)
    return "Refs" if d and precheck.needs_refs(d.get("labels"), d.get("body")) else "Fixes"

def run_actions(actions, wt, git, br, remote="origin", rebuild=None, get_body=None, set_body=None, repo="", info=None):
    """Run the script actions in worktree `wt` (on the PR branch). git(args) -> (rc, out); rebuild() -> (rc, out); get_body() -> str; set_body(str) -> ok;
    info(issue) -> {labels, body} of the issue (default precheck.issue_info), for the `Fixes` / `Refs` choice.
    -> {done, failed: [why], pushed}. A wording text not found, a failed rebuild or body edit = that action failed (the model round gets it). Never raises."""
    done, failed, changed = 0, [], False
    for a in actions:
        try:
            if a["kind"] == "wording":
                f = Path(wt) / a["path"]
                new, k = apply_wording(f.read_text(encoding="utf-8"), a["old"], a["new"]) if f.is_file() else ("", 0)
                if not k: failed.append(f'WORDING {a["path"]}: "{a["old"]}" -> "{a["new"]}"'); continue
                f.write_text(new, encoding="utf-8"); done += 1; changed = True
            elif a["kind"] == "rebuild":
                if rebuild is None or rebuild()[0]: failed.append("only one of oren2/index.html and oren2/cf/public/index.html changed: run build_talents.py and commit both"); continue   # game-tree-ok: message text only
                done += 1; changed = True
            elif a["kind"] == "fixes_line":
                if not (get_body and set_body and set_body(body_with_fixes(get_body(), a["issue"], repo, _link_word(a["issue"], info, repo)))): failed.append(f"the PR body has no `Fixes #{a['issue']}` line"); continue
                done += 1
        except Exception as e:
            failed.append(f"{a.get('kind')}: {e!r}")
    pushed = False
    if changed:
        git(["add", "-A"])
        ident = [] if git(["config", "user.email"])[1].strip() else ["-c", "user.name=runner", "-c", "user.email=runner@localhost"]   # as mechsync: no identity = no failed commit
        if not git([*ident, "commit", "-q", "-m", "Fix round by script, no model (#4338)"])[0]:
            pushed = not git(["push", remote, f"HEAD:{br}"])[0]
            if not pushed: failed.append("push of the script fix failed")
    return {"done": done, "failed": failed, "pushed": pushed}

# ---------- measure and guard
def _weight(model):
    try:
        import usage_entities as U
        return U.weight(model), U.CACHE_READ_W
    except Exception: return 1.0, 0.1

def _wm(e):
    w, cw = _weight(e.get("model"))
    n = lambda k: e.get(k) if isinstance(e.get(k), (int, float)) else 0
    return (n("input") + n("output") + cw * n("cache_read")) * w / 1e6

def _second(events):
    """{id(review_fix event): True when the same issue had another review_fix later, before its merge}."""
    by = {}
    for e in sorted((e for e in events if isinstance(e, dict)), key=lambda e: e.get("ts", 0)): by.setdefault(e.get("issue"), []).append(e)
    out = {}
    for evs in by.values():
        for i, e in enumerate(evs):
            if e.get("event") != "review_fix": continue
            nxt = next((x for x in evs[i + 1:] if x.get("event") in ("review_fix", "merged")), None)
            out[id(e)] = bool(nxt and nxt.get("event") == "review_fix")
    return out

def measure(events, since, until):
    ev = [e for e in events if isinstance(e, dict)]
    win = lambda e: since <= e.get("ts", 0) < until
    done = [e for e in ev if e.get("event") == "fix_done" and win(e)]
    model = [e for e in done if e.get("fix_session") != "script"]
    sec = _second(ev)
    fixes = [e for e in ev if e.get("event") == "review_fix" and win(e)]
    cycles = []
    for e in ev:
        if e.get("event") != "merged" or not win(e): continue
        iss = [x for x in ev if x.get("issue") == e.get("issue")]
        st = [x.get("ts", 0) for x in iss if x.get("event") == "start"]
        if st and any(x.get("event") == "review_fix" for x in iss): cycles.append((e.get("ts", 0) - min(st)) / 3600)
    return {"rounds": len(done), "model_rounds": len(model), "script_rounds": len(done) - len(model),
            "weighted_m_per_round": (sum(_wm(e) for e in model) / len(model)) if model else 0.0,
            "weighted_m_per_fix_round": (sum(_wm(e) for e in model) / len(done)) if done else 0.0,   # #4870: script rounds count too (the 0.7-0.8 baseline)
            "median_cycle_h_with_fix": round(statistics.median(cycles), 2) if cycles else 0.0,
            "second_fix_share": (100 * sum(sec.get(id(e), False) for e in fixes) / len(fixes)) if fixes else 0.0}

def measure_line(m, label=""):
    return (f"FIX-NARROW{(' ' + label) if label else ''}: {m['rounds']} fix rounds ({m['script_rounds']} by script), "
            f"weighted {m['weighted_m_per_fix_round']:.2f} M per fix round ({m['weighted_m_per_round']:.2f} per model round), median cycle with a fix {m['median_cycle_h_with_fix']} h, "
            f"second FIX after {m['second_fix_share']:.0f} percent of rounds (#4338)")

def guard(events, since, rounds=GUARD_ROUNDS, points=GUARD_POINTS):
    """-> {decision: wait|keep|revert, before, after} (shares in percent): the last `rounds` FIX rounds before `since` against the first `rounds` after it."""
    ev = sorted((e for e in events if isinstance(e, dict)), key=lambda e: e.get("ts", 0))
    sec = _second(ev)
    fx = [e for e in ev if e.get("event") == "review_fix"]
    b, a = [e for e in fx if e.get("ts", 0) < since][-rounds:], [e for e in fx if e.get("ts", 0) >= since][:rounds]
    share = lambda xs: 100 * sum(sec.get(id(e), False) for e in xs) / len(xs) if xs else 0.0
    if len(a) < rounds or len(b) < rounds: return {"decision": "wait", "before": share(b), "after": share(a)}
    sb, sa = share(b), share(a)
    return {"decision": "revert" if sa - sb > points else "keep", "before": sb, "after": sa}

def check_guard(runs=None):
    """Read stats.jsonl, run guard(); a revert writes the guard file (narrow rounds off). -> the guard result or None. Never raises."""
    try:
        g = read_guard(runs)
        if g.get("off") or "since" not in g: return None
        import stats
        res = guard(stats.read_events(_runs(runs) / "stats.jsonl"), g["since"])
        if res["decision"] == "revert":
            write_guard(runs, off=True, why=f"second-FIX share rose from {res['before']:.0f} to {res['after']:.0f} percent over {GUARD_ROUNDS} rounds (#4338)")
        return res
    except Exception as e: _alarm("check_guard", e); return None

def main(argv):
    args = list(argv)
    if not args or args[0] not in ("measure", "guard"): print(__doc__.splitlines()[-1]); return 2
    cmd, rest, opts = args[0], args[1:], {"--days": "3", "--runs": None}
    while rest:
        k = rest.pop(0)
        if k not in opts or not rest: print(f"unknown or incomplete flag: {k}"); return 2
        opts[k] = rest.pop(0)
    runs = opts["--runs"]
    try: float(opts["--days"])
    except ValueError: print(f"--days must be a number: {opts['--days']}"); return 2
    if cmd == "guard":
        res = check_guard(runs); print(f"FIX-NARROW guard: {res['decision'] if res else 'not started or already off'}" + (f" (before {res['before']:.0f}, after {res['after']:.0f} percent)" if res else "")); return 0
    import stats
    ev, days, since = stats.read_events(_runs(runs) / "stats.jsonl"), float(opts["--days"]) * 86400, read_guard(runs).get("since")
    if since: print(measure_line(measure(ev, since - days, since), "before")); print(measure_line(measure(ev, since, since + days), "after"))
    else: now = time.time(); print(measure_line(measure(ev, now - days, now), "last days"))
    return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
