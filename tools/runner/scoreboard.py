"""#3334 (epic #3309 topic 3): ONE `SCOREBOARD:` line for the nightly report. Counts only: no play data, no kid name, no issue text.
Per day: merged PRs game / factory (by files, nightly.is_game_pr, as the GAME line, #3497), new issues game / factory (label `core` or `game` = game), minutes with ready work and zero workers split by kind,
longest wait of a green reviewed PR, alarms by cause (top 3), open Polish lists. A value the factory cannot read is `unknown`, never 0.
Reuses: the lane-count log line (lane_count.py, watchdog.log), alerts.alarm_report (#2885), mergegap.stalled, parked.is_polish. No state file.
Zero-worker kinds (minutes, one lane-count line = one minute; the kind of a line is idle_kind.classify, #3373):
  A lanes allowed and startable work, nothing running   B governor allowed 0   C nothing startable   D PC silent (no lane line)   E cloud starts paused after a refusal"""
import calendar, re, time
import idle_kind

DAY = 86400
GAME_LABELS = {"core", "game"}
LANE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) lanes: working (\?|\d+)(?: \([^)]*\))?, allowed (\d+)(?: \(\+\d+ express\))?(?: \[[^\]]*\])?, limiting factor (.*?), ready (.*)$")
KINDS = "ABCDE"

def _epoch(s): return time.mktime(time.strptime(s, "%Y-%m-%d %H:%M:%S"))

def zero_worker(lines, now, hours=24):
    """Pure: watchdog log lines -> {A..E: minutes} for the last `hours` h, or None when no lane-count line is in the window (then unknown, not 0)."""
    rows = []
    for l in lines or []:
        m = LANE.match(l)
        if not m: continue
        try: t = _epoch(m[1])
        except ValueError: continue
        if now - hours * 3600 < t <= now: rows.append((t, m))
    if not rows: return None
    out = dict.fromkeys(KINDS, 0)
    rows.sort(key=lambda r: r[0])
    for (t0, _), (t1, _) in zip(rows, rows[1:]):
        gap = int(round((t1 - t0) / 60)) - 1
        if gap >= 2: out["D"] += gap          # more than a missed beat: the watchdog (the PC) was silent
    for _, m in rows:
        if m[2] != "0": continue              # '?' = poller down (unknown) and N>0 = a worker runs: no zero-worker minute
        allowed, factor, ready = int(m[3]), m[4], m[5]
        k = re.match(r"(\d+) startable", ready) or re.match(r"(\d+)$", ready.strip())
        startable = int(k[1]) if k else 0
        out[idle_kind.classify(0, allowed, startable, paused="cloud starts paused" if "cloud starts paused" in factor else "")["kind"]] += 1      # #3373: the ONE function decides the kind
    return out

def split_text(z):
    """-> `45 (A 10, B 20, E 15; no work C 300, PC silent D 5)`; the headline = minutes with ready work (A + B + E)."""
    if z is None: return "unknown"
    return f"{z['A'] + z['B'] + z['E']} (A {z['A']}, B {z['B']}, E {z['E']}; no work C {z['C']}, PC silent D {z['D']})"

def is_game(labels): return bool(GAME_LABELS & {l.get("name") if isinstance(l, dict) else l for l in labels or []})

def count_game(rows, key, now, hours=24):
    """rows: [{labels, <key> epoch}] -> (game, factory) in the window, or None when rows is None."""
    if rows is None: return None
    win = [r for r in rows if now - hours * 3600 < (r.get(key) or 0) <= now]
    g = sum(is_game(r.get("labels")) for r in win)
    return g, len(win) - g

def count_merged(prs, now, hours=24):
    """#3497: merged PRs [{ts, files, game_repo}] -> (game, factory) in the window, or None when prs is None. A game PR is decided by nightly.is_game_pr,
    the same function the GAME line uses (it used to be the label `core`/`game`, so the two numbers of one report disagreed)."""
    if prs is None: return None
    import nightly
    win = [p for p in prs if now - hours * 3600 < (p.get("ts") or 0) <= now]
    g = sum(nightly.is_game_pr(p.get("files"), p.get("game_repo")) for p in win)
    return g, len(win) - g

def pair(p): return "unknown" if p is None else f"game {p[0]} / factory {p[1]}"

def iso(s):
    try: return calendar.timegm(time.strptime(s, "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError): return 0

def longest_wait(prs, now):
    """-> minutes the longest-waiting green reviewed PR has waited (0 = none waits), None = the PR list is unreadable. mergegap.stalled with minutes=0."""
    if prs is None: return None
    import mergegap
    rows = mergegap.stalled(prs, now, minutes=0)
    return max((int((now - r["since"]) // 60) for r in rows), default=0)

def alarm_top(lines, now, n=3):
    """-> `canary 5, deploy 3` (the top n rules by alarms in 24 h), `none`, or None when the log is unreadable."""
    if lines is None: return None
    import alerts
    tot = {r: sum(v.values()) for r, v in alerts.alarm_report(lines, now, 24).items()}
    return ", ".join(f"{r} {tot[r]}" for r in sorted(tot, key=lambda r: (-tot[r], r))[:n]) or "none"

def polish_open(issues):
    if issues is None: return None
    import parked
    return sum(parked.is_polish(i) for i in issues)

def line(merged, new, zero, wait, alarms, polish, reopened=None):
    """Pure: the already-read inputs (None = unreadable) -> the one SCOREBOARD line."""
    return ("SCOREBOARD: merged PRs " + pair(merged) + " · new issues " + pair(new) + " · zero-worker min with ready work " + split_text(zero)
            + " · longest green PR wait " + ("unknown" if wait is None else f"{wait} min") + " · alarms top 3 " + ("unknown" if alarms is None else alarms)
            + " · open Polish lists " + ("unknown" if polish is None else str(polish))
            + " · fixes reopened by symptom " + ("unknown" if reopened is None else str(reopened)))      # #3338

def _gh_rows(repo_state, fields, key_field, R):
    """gh list of the registry's repos -> [{labels, ts}] or None when unreadable."""
    import json, projects
    out = []
    for repo in dict.fromkeys((projects.repo_for("infra"), projects.code_repo("game"))):
        rc, txt = R.run(["gh", repo_state[0], "list", "--repo", repo, "--state", repo_state[1], "--limit", "300", "--json", fields], timeout=120)
        if rc: return None
        try: rows = json.loads(txt or "[]")
        except ValueError: return None
        out += [{"labels": r.get("labels") or [], "ts": iso(r.get(key_field)), "game_repo": repo == projects.code_repo("game") != projects.repo_for("infra")} for r in rows]
    return [{**r, "labels": r["labels"] + (["game"] if r["game_repo"] else [])} for r in out]

def line_now(now=None, R=None, merged=None, issues=None, prs=None, log=None, open_issues=None, reopened=None):
    """The night report's line. Every source is read on its own and a failing one only makes its own value `unknown`; the arguments are test hooks."""
    import runner; R = R or runner; now = now or time.time()
    def safe(f):
        try: return f()
        except Exception: return None
    def read_merged():
        import nightly; return nightly.merged_prs(now)      # #3497: the same rows the GAME line counts
    m = safe(lambda: count_merged((merged or read_merged)(), now))
    n = safe(lambda: count_game((issues or (lambda: _gh_rows(("issue", "all"), "number,labels,createdAt", "createdAt", R)))(), "ts", now))
    def rd_log():
        try: return (R.RUNS / "watchdog.log").read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError: return None
    lg = safe(log or rd_log)
    def cache():
        import ghcache; return ghcache.load()
    c = None if (prs and open_issues) else safe(cache)
    pr_list = safe(lambda: prs() if prs else (c or {}).get("prs") if c and "prs" in c else None)
    op = safe(lambda: open_issues() if open_issues else (c or {}).get("open") if c and "open" in c else None)
    return line(m, n, safe(lambda: zero_worker(lg, now)), safe(lambda: longest_wait(pr_list, now)), safe(lambda: alarm_top(lg, now)), safe(lambda: polish_open(op)), safe(reopened or (lambda: __import__('close_by_symptom').count_now())))
