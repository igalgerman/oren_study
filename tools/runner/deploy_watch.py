"""#815: deploy failures reach the one backlog. The deploy workflow (INFRA or GAME) writes no issue and needs no `issues: write`: it posts
the commit statuses `deploy` and `deploy-tour` on the deployed sha (the game CI's deploy_ci.py status). The watchdog's one batched read
(ghcache, #329) brings the last main commits of both repos with their statuses (cache['deploys'], no extra call); this tick opens in
INFRA, through R.gh (App token, the #783 scrub):
 - `Deploy failed` (P0): ONE open issue, opened on the first failure, a comment on each new failed deploy; the next green deploy gets
   the 'fixed' comment (and closes it).
 - the tour bug `Live tour failed after deploy <sha7>` (tester.tour_fail_actions: P0 bug; + express undo when the tour passed on the deploy
   before): one per deploy sha (an open one with that title gets a comment instead).
Each (repo, sha, context, state) is handled once (.runs/deploy_watch.json); the very first run only records what is there (no old issues)."""
import json, os, re, time
from pathlib import Path
import alarm_issue as AI   # #3335: one open issue per cause, one comment per hour per issue, a new streak names the old issue
import creator   # #4315: creator:<name> tag on every issue
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); import utf8run   # #1111: one UTF-8 helper

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
STATE = "deploy_watch.json"
TITLE = "Deploy failed"
BAD = ("FAILURE", "ERROR")

def _game_prefixes():
    """The game's path prefixes from projects.toml (#926 survives); the old default when it cannot be read."""
    try:
        import sys; sys.path.insert(0, str(HERE.parent))
        import projects as P
        return tuple(x for pr in P.projects().values() if pr.get("kind") == "game" for x in pr.get("paths", [])) or ("oren2/", "oren/")  # game-tree-ok: path prefixes only, no read
    except Exception: return ("oren2/", "oren/")  # game-tree-ok: path prefixes only, no read

def is_game_file(path):
    return any(path.startswith(x) for x in _game_prefixes()) and "/tests/" not in path

def live_commit(commits):
    """#1541: the merge of the build that is really live = the first commit in `commits` whose `deploy` job SUCCEEDED
    (a skipped or failed deploy never went live). None when there is none. commits: newest first, starting AT the failing commit."""
    return next((c for c in commits or [] if str(((c.get("ctx") or {}).get("deploy") or {}).get("state", "")).upper() == "SUCCESS"), None)

def files_changed(repo, sha):
    """The file names a commit changed (REST), or None when unreadable (then no undo)."""
    import subprocess
    p = utf8run.run(["gh", "api", f"repos/{repo}/commits/{sha}", "--jq", "[.files[].filename]"], capture_output=True)
    try: return json.loads(p.stdout) if p.returncode == 0 else None
    except ValueError: return None

def fail_body(sha, url): return f"Deploy of {sha} failed (deploy or live smoke check). Log: {url} (the log says whether a recovery redeploy ran and whether production answers now)"

FLAKE_STEP = re.compile(r"(?i)npm (ci|install)|pip install|apt-get|setup-(node|python)|checkout|download|upload-artifact|wrangler.*install")   # #4314: steps that fail from the network, not from the code
RERUN_WAIT_S = 40 * 60   # #4314: a re-run (or run) still going after this long is filed anyway
OK_JOB = ("success", "skipped", "neutral")

def classify_run(jobs, run_conclusion=""):
    """#4314 pure. jobs = [{name, conclusion, steps: [{name, conclusion}]}] of the failing run (None = unreadable). -> ('ignore'|'flake'|'real', why).
    ignore = the deploy itself is green (or the whole run was cancelled/superseded) and only a pregen run or a cancelled job failed; flake = the failing step is a known flake (one re-run first)."""
    if jobs and str(run_conclusion).lower() == "running": return "running", "run not finished"
    if not jobs: return ("ignore", "run cancelled") if str(run_conclusion).lower() == "cancelled" else ("real", "run unreadable")
    dep = [j for j in jobs if str(j.get("name", "")).lower().startswith("deploy")]
    bad = [j for j in jobs if str(j.get("conclusion", "")).lower() not in OK_JOB]
    if dep and all(str(j.get("conclusion", "")).lower() == "success" for j in dep) and all(str(j.get("conclusion", "")).lower() == "cancelled" or "pregen" in str(j.get("name", "")).lower() for j in bad):
        return "ignore", "deploy green, only a pregen or cancelled job"
    if bad and all(str(j.get("conclusion", "")).lower() == "cancelled" for j in bad) and not any(str(j.get("conclusion", "")).lower() == "failure" for j in jobs): return "ignore", "superseded (cancelled)"
    steps = [st for j in bad for st in j.get("steps") or [] if str(st.get("conclusion", "")).lower() == "failure"]
    if steps and all(FLAKE_STEP.search(str(st.get("name", ""))) for st in steps): return "flake", steps[0].get("name", "")
    return "real", ""

def decide(deploys, seen, open_issues, judge=None, now=0):
    """Pure. deploys = {repo: [{oid, title, ctx}] newest first}; seen = set of handled keys. -> (actions, keys to keep).
    actions: ('fail', body) | ('fixed', body) | ('tour', sha, merge title, repro, prev, repo) (#1541: sha/title = the live build's merge). 'fail'/'fixed' act on the one open `Deploy failed`."""
    acts, keep = [], set()
    failing = any(i.get("title") == TITLE for i in open_issues or [])
    for repo in sorted(deploys or {}):
        for c in reversed(deploys[repo] or []):                       # oldest first: a failure, then the green that fixed it
            for ctx in ("deploy", "deploy-tour"):
                x = (c.get("ctx") or {}).get(ctx)
                if not x: continue
                key = f"{repo}@{c['oid']}:{ctx}:{x.get('state', '')}"
                keep.add(key)
                if key in seen: continue
                st = str(x.get("state", "")).upper()
                if ctx == "deploy" and st in BAD and judge:                      # #4314: read the failing run first
                    v = judge(repo, c, x)[0]
                    marker = next((m for m in seen if m.startswith(f"rerun:{key}@")), None)
                    waited = now - float(marker.rsplit("@", 1)[1]) if marker else 0
                    if v == "ignore": continue                                   # nothing to file
                    if v == "running" and waited < RERUN_WAIT_S:                 # the run (or its re-run) is still going: look again next pass
                        keep.discard(key)
                        if marker: keep.add(marker)
                        continue
                    if v == "flake" and not marker:                              # one re-run first, then wait for it
                        keep.discard(key); keep.add(f"rerun:{key}@{int(now)}"); acts.append(("rerun", repo, x.get("url", ""))); continue
                if ctx == "deploy" and st in BAD:
                    acts.append(("fail", fail_body(c["oid"], x.get("url", "")))); failing = True
                elif ctx == "deploy" and st == "SUCCESS" and failing:
                    acts.append(("fixed", f"fixed: the deploy of {c['oid'][:7]} is green again (deploy + live smoke check). Log: {x.get('url', '')}")); failing = False
                elif ctx == "deploy-tour" and st in BAD:
                    d = x.get("description", "")
                    prev, sep, repro = d.partition("; ")
                    prev = prev[len("prev="):] if sep and prev.startswith("prev=") else ""
                    cs = deploys[repo]; lv = live_commit(cs[cs.index(c):]) or c
                    acts.append(("tour", lv["oid"], lv.get("title", ""), repro if sep else d, prev if prev in ("pass", "fail") else "", repo))
    return acts, keep

def jobs_for(repo, url):
    """#4314: the jobs (with steps) and the conclusion of the run a status url points to; (None, '') when unreadable."""
    import subprocess
    m = re.search(r"/actions/runs/(\d+)", url or "")
    if not m: return None, ""
    p = utf8run.run(["gh", "api", f"repos/{repo}/actions/runs/{m.group(1)}/jobs", "--jq", "[.jobs[]|{name,conclusion,steps:[.steps[]|{name,conclusion}]}]"], capture_output=True)
    q = utf8run.run(["gh", "api", f"repos/{repo}/actions/runs/{m.group(1)}", "--jq", ".conclusion // \"running\""], capture_output=True)
    try: return (json.loads(p.stdout) if p.returncode == 0 else None), (q.stdout or "").strip()
    except ValueError: return None, ""

def rerun_failed(repo, url):
    m = re.search(r"/actions/runs/(\d+)", url or "")
    if m:
        cmd = ["gh", "api", "-X", "POST", f"repos/{repo}/actions/runs/{m.group(1)}/rerun-failed-jobs"]
        __import__("testguard").gh_write(cmd)   # #4308: a test never re-runs a real workflow (same guard as runner.run, #3678)
        utf8run.run(cmd, capture_output=True)

def apply(acts, open_issues, gh, files_of=None, rerun=None, st=None, now=None):
    """Writes the actions in INFRA with gh(*args) -> (rc, out) (R.gh: --repo INFRA, App token, scrubbed). -> lines done.
    #3335: st = the alarm state (comment times, last issue per cause; the caller saves it)."""
    import tester
    st = {} if st is None else st; now = time.time() if now is None else now
    done = []
    df = next((str(i["number"]) for i in open_issues or [] if i.get("title") == TITLE), "")
    titles = {i.get("title"): str(i["number"]) for i in open_issues or []}
    for ai, a in enumerate(acts):
        if a[0] == "rerun": (rerun or rerun_failed)(a[1], a[2]); done.append("re-ran a flaky deploy once")
        elif a[0] == "fail":
            if df:      # #3335: the open issue is reused; at most one comment per hour
                if AI.may_comment(st, df, now): gh("issue", "comment", df, "--body", a[1]); done.append(f"commented on #{df}")
                else: done.append(f"comment on #{df} held (one per hour)")
            else:
                import still_true   # #4343: the shared still-true check; a False verdict (deploy no longer failing) files nothing; no verdict = file as today
                if still_true.check("deploy", {"status": "success" if any(b[0] == "fixed" for b in acts[ai + 1:]) else "failure"}) is False: done.append("deploy no longer failing: nothing filed"); continue   # live fact: a green deploy later in the same pass means it is not failing now
                gh("label", "create", creator.label("deploy"), "--color", "ededed", "--force")
                if gh("label", "create", "alarm", "--color", "B60205", "--description", "alarm creator kind (#4314)", "--force")[0]: done.append("label alarm not created")   # a missing label fails the create
                rc, out = gh("issue", "create", "--title", TITLE, "--label", "P0", "--label", "alarm", "--label", creator.label("deploy"), "--body", AI.follow_line(AI.last_issue(st, "deploy")) + a[1])
                df = (out or "").strip().rstrip("/").rsplit("/", 1)[-1] if rc == 0 else ""
                if df.isdigit(): AI.remember(st, "deploy", df)
                done.append(f"opened {TITLE}" if rc == 0 else f"FAILED to open {TITLE} (rc {rc})")
        elif a[0] == "fixed" and df:
            gh("issue", "close", df, "--comment", a[1]); done.append(f"fixed #{df}"); df = ""
        elif a[0] == "tour":
            fl = (files_of or files_changed)(a[5], a[1]) if a[4] == "pass" else None
            t = tester.tour_fail_actions(a[3], a[1], a[2], a[4], game=bool(fl) and any(is_game_file(f) for f in fl))
            n = titles.get(t["title"]) or ("" if t["undo"] else AI.open_number(open_issues, prefix=tester.UNDO_TITLE))      # #3335: ONE open tour issue per cause, whatever the sha (an undo of a fresh regression is its own)
            if n:
                if AI.may_comment(st, n, now): gh("issue", "comment", n, "--body", f"The tour failed again after deploy {a[1][:7]}: " + a[3]); done.append(f"commented on #{n}")
                else: done.append(f"comment on #{n} held (one per hour)")
                continue
            cmd = ["issue", "create", "--title", t["title"], "--body", AI.follow_line(AI.last_issue(st, "tour")) + t["body"], "--label", creator.label("deploy")]
            for l in t["labels"]: cmd += ["--label", l]
            gh("label", "create", creator.label("deploy"), "--color", "ededed", "--force"); rc, out = gh(*cmd)
            num = re.search(r"/issues/(\d+)", out or "")
            if rc == 0 and num: AI.remember(st, "tour", num[1]); titles[t["title"]] = num[1]
            done.append("opened " + t["title"] + (" (+ undo)" if t["undo"] else ""))
    return done

def _alarm(path):
    """#3335: the alarm state (comment times, last issue per cause) kept next to the seen keys."""
    try: a = json.loads(path.read_text(encoding="utf-8")).get("alarm")
    except (OSError, ValueError): return {}
    return a if isinstance(a, dict) else {}

def _load(path):
    try: return set(json.loads(path.read_text(encoding="utf-8")).get("seen") or [])
    except FileNotFoundError: return None
    except (OSError, ValueError): return set()

def tick(cache=None, gh=None, log=print, path=None, files_of=None, jobs_of=None, rerun=None):
    """One pass over the cached deploy results. -> lines done ([] on the first run: it only records)."""
    path = Path(path or RUNS / STATE)
    if cache is None:
        import ghcache; cache = ghcache.load()
    if not cache or not isinstance(cache.get("deploys"), dict): return []
    seen = _load(path)
    jf = jobs_of or jobs_for
    def judge(repo, c, x):
        try:
            jobs, concl = jf(repo, x.get("url", "")); return classify_run(jobs, concl)
        except Exception: return ("real", "")
    acts, keep = decide(cache["deploys"], seen or set(), cache.get("open") or [], judge if seen is not None else None, time.time())
    done = []; alarm = _alarm(path)
    if seen is not None and acts:
        if gh is None:
            import runner as R; gh = R.gh
        done = apply(acts, cache.get("open") or [], gh, files_of, rerun, st=alarm)
        for d in done: log("deploy watch: " + d)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"seen": sorted(keep), "alarm": alarm}), encoding="utf-8")
    except OSError as e: log(f"deploy watch state not saved: {e!r}")
    return done
