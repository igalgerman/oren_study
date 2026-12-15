"""#1380 (part of #797): the 24 hour watch check after the cutover. Deterministic (no AI), read-only towards GitHub.
It answers one question: has the new setup (GAME deploys, INFRA tooling) run for 24 hours with nothing broken?
Nine items, each a pure function over what it reads (status ok / pending / FAIL / unknown):
  game-deploys   deploys from GAME are green (no failed `deploy.yml` run since the start, at least one success)
  game-canary    the game's daily canary (`canary-daily.yml` in GAME) is green
  infra-canary   the infra canary is green (.runs/canary.json: a green run since the start, no alarm, no stuck run)
  merges         PRs were merged in both INFRA and GAME since the start
  access         the access check (#795, repo_access.py) finds nothing missing in any repo
  deploy-switch  exactly one of INFRA and GAME has DEPLOY_ENABLED on (#815)
  deploy-failed  no open `Deploy failed` issue (deploy_watch.py)
  budget         the GitHub budget alarm is quiet (budget_watch.py: not critical, no stall since the start)
  ci-minutes     CI minutes per repo (wall minutes of the workflow runs since the start); a PRIVATE repo over its share of the free
                 quota (PRIVATE_DAY_MIN, 2000 min a month / 30) fails; public repos are free and only reported
`pending` = nothing wrong but the thing has not happened yet (no deploy / merge / canary run since the start); at 24 hours it is a FAIL.
`unknown` = a reader failed (rate limit): never a failure and never a pass, the day cannot finish while an item is unknown.
Clock: .runs/cutover_watch.json {start, restarts, failing, done}. It starts at the flip (deploy_flip.py calls start; `start` by hand too)
and stops at the way back (`--back`). Any FAIL restarts the 24 hours (start = now, held while it still fails) and sends ONE alarm
for each newly failing item (tell + owner push, one Hebrew line); recovery is quiet; 24 hours green = ONE message and the clock stops.
  python3 tools/runner/cutover_watch.py            the check by hand: prints every item, changes nothing (exit 1 if an item fails)
  python3 tools/runner/cutover_watch.py tick       one watchdog step (hourly): checks, restarts, alarms
  python3 tools/runner/cutover_watch.py start|stop [epoch|YYYY-MM-DDTHH:MM:SSZ]
The nightly report (nightly.py) prints night_line(). Names of repos come only from config.toml (repos.py). Never writes to GitHub."""
import calendar, json, os, sys, time, urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import repos

RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
STATE = "cutover_watch.json"
DAY = 24 * 3600
PRIVATE_DAY_MIN = 66          # free quota of a private repo: 2000 minutes a month / 30 days
OK, PENDING, FAIL, UNKNOWN = "ok", "pending", "FAIL", "unknown"
ITEMS = ("game-deploys", "game-canary", "infra-canary", "merges", "access", "deploy-switch", "deploy-failed", "budget", "ci-minutes")

# ---------- pure items ----------
def _t(s):
    """ISO time of GitHub -> epoch, or None."""
    try: return calendar.timegm(time.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError): return None

def _runs_item(label, runs, start, final):
    """Workflow runs of one workflow since `start`: a failed run fails; no success yet is pending (a FAIL at 24 h)."""
    if runs is None: return UNKNOWN, f"{label}: cannot read the runs"
    win = [r for r in runs if (_t(r.get("created_at")) or 0) >= start]
    bad = [r for r in win if r.get("conclusion") in ("failure", "timed_out")]
    good = [r for r in win if r.get("conclusion") == "success"]
    if bad: return FAIL, f"{len(bad)} failed run(s) of {len(win)} since the start"
    if good: return OK, f"{len(good)} green run(s)"
    return (FAIL if final else PENDING), f"no green {label} run since the start"

def game_deploys(runs, start, final): return _runs_item("deploy", runs, start, final)
def game_canary(runs, start, final): return _runs_item("game canary", runs, start, final)

def infra_canary(st, start, final):
    """st: .runs/canary.json (canary.py), None when unreadable."""
    if not isinstance(st, dict): return UNKNOWN, "no .runs/canary.json"
    run = st.get("run") or {}
    if st.get("fail"): return FAIL, f"canary #{st['fail'].get('n')} got stuck at {st['fail'].get('step')}"
    if run.get("alarmed"): return FAIL, f"canary #{run.get('n')} step {run['alarmed'][-1]} is late"
    if (st.get("last_ok") or 0) >= start: return OK, "flow ok since the start"
    why = (st.get("blocked") or {}).get("why")               # #3363: canary.py keeps why a due canary did not start
    return (FAIL if final else PENDING), "no green canary run since the start" + (f"; not starting: {why}" if why else "")

def merges(counts, final):
    """counts: {repo: merged PRs since the start | None}."""
    if None in counts.values(): return UNKNOWN, "cannot read the merged PRs"
    d = ", ".join(f"{r}: {n}" for r, n in counts.items())
    if all(counts.values()): return OK, d
    return (FAIL if final else PENDING), d + " (a repo has no merge yet)"

def access(missing):
    """missing: {repo: [items]} of repo_access.run_check, None when unreadable. The deploy-switch item is checked on its own."""
    if missing is None: return UNKNOWN, "access check unreadable"
    bad = {r: [m for m in ms if not m.startswith("deploy-switch")] for r, ms in missing.items()}
    bad = {r: ms for r, ms in bad.items() if ms}
    return (FAIL, "; ".join(f"{r}: " + ", ".join(ms) for r, ms in bad.items())) if bad else (OK, "all repos reachable")

def deploy_switch(state, read=None):
    """state: {repo: DEPLOY_ENABLED on True | off False | unknown None} of INFRA and GAME. read: {repo: "cannot read"} from repo_access (#3363)."""
    if None in state.values() or len(state) != 2:
        no = sorted(r for r, v in state.items() if v is None and (read or {}).get(r) == "cannot read")
        if no: return UNKNOWN, "cannot read DEPLOY_ENABLED of " + ", ".join(no) + ": no available token can read Actions variables (an owner item: a token with that right)"
        return UNKNOWN, "cannot read a deploy switch"
    n = sum(1 for v in state.values() if v)
    return (OK, "one switch on") if n == 1 else (FAIL, "the switch is on in both repos" if n else "the switch is on in neither repo")

def deploy_failed(titles):
    """titles: titles of the open INFRA issues, None when unreadable."""
    import deploy_watch
    if titles is None: return UNKNOWN, "cannot read the open issues"
    return (FAIL, "an open `Deploy failed` issue") if deploy_watch.TITLE in titles else (OK, "no open Deploy failed issue")

def budget(st, start):
    """st: .runs/gh_budget_watch.json (budget_watch.py); none = the alarm never ran = quiet."""
    st = st or {}
    if st.get("level") == "critical": return FAIL, "GitHub budget is critical"
    stalls = [s for s in st.get("stalls", []) if s and s[-1] >= start]
    open_stall = bool(st.get("stall_at")) and bool(st.get("stall_sent"))      # #4263: an alerted stall still open ends now, so it always counts
    if stalls or open_stall or (st.get("stall_at") or 0) >= start: return FAIL, "a GitHub budget stall since the start"
    return OK, "GitHub budget quiet"

def ci_minutes_of(runs):
    """Wall minutes of the finished workflow runs (the start-to-end of each run; billed minutes are the sum of its jobs, so this is a floor)."""
    tot = 0.0
    for r in runs or []:
        a, b = _t(r.get("run_started_at")), _t(r.get("updated_at"))
        if a is not None and b is not None and r.get("status") == "completed" and b >= a: tot += (b - a) / 60
    return round(tot, 1)

def ci_minutes(minutes, private):
    """minutes: {repo: wall minutes since the start | None}; private: {repo: bool}."""
    if None in minutes.values(): return UNKNOWN, "cannot read the workflow runs"
    d = ", ".join(f"{r}: {m:.0f} min" + (" (private)" if private.get(r) else "") for r, m in minutes.items())
    over = [r for r, m in minutes.items() if private.get(r) and m > PRIVATE_DAY_MIN]
    return (FAIL, d + f"; over {PRIVATE_DAY_MIN} min: " + ", ".join(over)) if over else (OK, d)

# ---------- readers ----------
def _gh(path):
    import repo_access
    return repo_access._gh(path)

def _json_file(name):
    try: return json.loads((RUNS / name).read_text(encoding="utf-8"))
    except (OSError, ValueError): return None

def _since(start): return urllib.parse.quote(">=" + time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(start)), safe="")

def _runs(gh, path, start):
    v = gh(f"{path}?per_page=100&created={_since(start)}")
    return v.get("workflow_runs", []) if isinstance(v, dict) else None

def _access():
    """-> ({repo: missing items}, {repo: report}) of the access check (#795), or (None, {})."""
    try:
        import repo_access
        res = repo_access.run_check()
        return {r: v["missing"] for r, v in res.items()}, {r: v["report"] for r, v in res.items()}
    except Exception: return None, {}

def run_check(start, now, final, gh=None, read_access=None):
    """-> {item: (status, detail)} for the window start..now. Read-only."""
    gh, read_access = gh or _gh, read_access or _access
    I, G = repos.INFRA, repos.GAME
    miss, rep = read_access()
    counts = {}
    for r in repos.both():
        v = gh(f"repos/{r}/pulls?state=closed&sort=updated&direction=desc&per_page=100")
        counts[r] = sum(1 for p in v if (_t(p.get("merged_at")) or 0) >= start) if isinstance(v, list) else None
    issues = gh(f"repos/{I}/issues?state=open&per_page=100")
    titles = [i.get("title") for i in issues if "pull_request" not in i] if isinstance(issues, list) else None
    mins = {}
    for r in rep:
        rs = _runs(gh, f"repos/{r}/actions/runs", start)
        mins[r] = ci_minutes_of(rs) if rs is not None else (0.0 if (rep[r] or {}).get("visibility") == "private" else None)   # DATA has Actions off: no runs = 0
    return {
        "game-deploys": game_deploys(_runs(gh, f"repos/{G}/actions/workflows/deploy.yml/runs", start) if G else None, start, final),
        "game-canary": game_canary(_runs(gh, f"repos/{G}/actions/workflows/canary-daily.yml/runs", start) if G else None, start, final),
        "infra-canary": infra_canary(_json_file("canary.json"), start, final),
        "merges": merges(counts, final),
        "access": access(miss),
        "deploy-switch": deploy_switch({r: (rep.get(r) or {}).get("deploy") for r in (I, G)}, {r: (rep.get(r) or {}).get("deploy_read") for r in (I, G)}),
        "deploy-failed": deploy_failed(titles),
        "budget": budget(_json_file("gh_budget_watch.json"), start),
        "ci-minutes": ci_minutes(mins, {r: (rep.get(r) or {}).get("visibility") == "private" for r in mins}) if mins else (UNKNOWN, "no repos read"),
    }

# ---------- state, line, report ----------
def load():
    try: return json.loads((RUNS / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def _save(st):
    RUNS.mkdir(parents=True, exist_ok=True)
    (RUNS / STATE).write_text(json.dumps(st), encoding="utf-8")

def start(at=None):
    """Start (or restart) the 24 hours at `at` (default now)."""
    _save({"start": at or time.time(), "restarts": 0, "failing": []})

def stop():
    try: (RUNS / STATE).unlink()
    except OSError: pass

def hours(st, now): return max(0, int((now - st["start"]) // 3600))

def line(st, now):
    if not st.get("start"): return "24h watch: not started (starts at the flip, or `cutover_watch.py start`)"
    if st.get("done"): return f"24h watch: green, 24 hours done {time.strftime('%Y-%m-%d %H:%M', time.localtime(st['done']))}"
    r = f" · restarted {st['restarts']}x" if st.get("restarts") else ""
    if st.get("failing"): return f"24h watch: {hours(st, now)} h of 24{r} · failing: " + ", ".join(st["failing"])
    return f"24h watch: {hours(st, now)} h of 24 green{r}"

def report(res, start_, now):
    lines = [f"{i:14} {res[i][0]:8} {res[i][1]}" for i in ITEMS if i in res]
    return "\n".join(lines + [f"24h watch: {max(0, int((now - start_) // 3600))} h of 24 since {time.strftime('%Y-%m-%d %H:%M', time.localtime(start_))}"])

def exit_code(res): return 1 if any(s == FAIL for s, _ in res.values()) else 0

def night_line(check=None, now=None):
    """The line of the nightly report (nightly.py): the clock and, while running, the items that fail now. Never raises."""
    now = now or time.time()
    st = load()
    out = line(st, now)
    if not st.get("start") or st.get("done"): return out
    try:
        res = (check or run_check)(st["start"], now, now - st["start"] >= DAY)
        bad = [f"{i} ({d})" for i, (s, d) in res.items() if s == FAIL]
        unk = [i for i, (s, _) in res.items() if s == UNKNOWN]
        return out + (" · failing now: " + "; ".join(bad) if bad else "") + (" · unreadable: " + ", ".join(unk) if unk else "")
    except Exception as e: return out + f" · check unavailable ({e!r})"

# ---------- the watchdog step ----------
def tick(tell=print, log=print, now=None, send=None, check=None):
    """One check: a FAIL restarts the 24 hours and alarms ONCE per newly failing item; 24 hours green ends it. -> the new alarm texts, or None when not running."""
    st = load()
    if not st.get("start") or st.get("done"): return None
    now = now or time.time()
    res = (check or run_check)(st["start"], now, now - st["start"] >= DAY)
    failing = sorted(i for i, (s, _) in res.items() if s == FAIL)
    texts = []
    if failing:
        new = [i for i in failing if i not in st.get("failing", [])]
        st["start"] = now                                        # the 24 hours begin again, and stay held while an item still fails
        if new:
            st["restarts"] = st.get("restarts", 0) + 1
            texts.append("⚠️ בדיקת 24 השעות אחרי המעבר נכשלה: " + "; ".join(f"{i} ({res[i][1]})" for i in new) + ". הספירה התחילה מחדש.")
    elif st.get("failing"): log("24h watch: recovered, the clock runs from the last failure")
    st["failing"] = failing
    if not failing and now - st["start"] >= DAY and all(s == OK for s, _ in res.values()):
        st["done"] = now
        tell("24h watch (#1380): 24 hours green after the cutover, all nine items ok. The report of #797 can be written.")
        log("24h watch: done")
    _save(st)
    for x in texts:
        tell("ALARM (24h watch): " + x)
        try: (send or __import__("owner_push").send)(x)
        except Exception: pass
    return texts

def main(argv):
    cmd = argv[0] if argv else "check"
    if cmd == "tick": tick(); print(line(load(), time.time())); return 0
    if cmd == "start":
        a = argv[1] if len(argv) > 1 else None
        start(float(a) if a and a.replace(".", "", 1).isdigit() else _t(a) if a else None); print(line(load(), time.time())); return 0
    if cmd == "stop": stop(); print(line(load(), time.time())); return 0
    now, st = time.time(), load()
    s0 = st.get("start") or now - DAY                            # not started: show the last 24 hours
    res = run_check(s0, now, now - s0 >= DAY)
    print(report(res, s0, now) + ("" if st.get("start") else "\n(the watch is not started: the window is the last 24 hours)"))
    return exit_code(res)

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
