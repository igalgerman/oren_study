"""#815: deploy failures reach the one backlog. The deploy workflow (INFRA or GAME) writes no issue and needs no `issues: write`: it posts
the commit statuses `deploy` and `deploy-tour` on the deployed sha (the game CI's deploy_ci.py status). The watchdog's one batched read
(ghcache, #329) brings the last main commits of both repos with their statuses (cache['deploys'], no extra call); this tick opens in
INFRA, through R.gh (App token, the #783 scrub):
 - `Deploy failed` (P0): ONE open issue, opened on the first failure, a comment on each new failed deploy; the next green deploy gets
   the 'fixed' comment (and closes it).
 - the tour bug `Live tour failed after deploy <sha7>` (tester.tour_fail_actions: P0 bug; + express undo when the tour passed on the deploy
   before): one per deploy sha (an open one with that title gets a comment instead).
Each (repo, sha, context, state) is handled once (.runs/deploy_watch.json); the very first run only records what is there (no old issues)."""
import json, os
from pathlib import Path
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

def fail_body(sha, url): return f"Deploy of {sha} failed (deploy or live smoke check; the job already tried one recovery redeploy, see the log for whether production answers now). Log: {url}"

def decide(deploys, seen, open_issues):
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

def apply(acts, open_issues, gh, files_of=None):
    """Writes the actions in INFRA with gh(*args) -> (rc, out) (R.gh: --repo INFRA, App token, scrubbed). -> lines done."""
    import tester
    done = []
    df = next((str(i["number"]) for i in open_issues or [] if i.get("title") == TITLE), "")
    titles = {i.get("title"): str(i["number"]) for i in open_issues or []}
    for a in acts:
        if a[0] == "fail":
            if df: gh("issue", "comment", df, "--body", a[1]); done.append(f"commented on #{df}")
            else:
                rc, out = gh("issue", "create", "--title", TITLE, "--label", "P0", "--body", a[1])
                df = (out or "").strip().rstrip("/").rsplit("/", 1)[-1] if rc == 0 else ""; done.append(f"opened {TITLE}")
        elif a[0] == "fixed" and df:
            gh("issue", "close", df, "--comment", a[1]); done.append(f"fixed #{df}"); df = ""
        elif a[0] == "tour":
            fl = (files_of or files_changed)(a[5], a[1]) if a[4] == "pass" else None
            t = tester.tour_fail_actions(a[3], a[1], a[2], a[4], game=bool(fl) and any(is_game_file(f) for f in fl))
            n = titles.get(t["title"])
            if n: gh("issue", "comment", n, "--body", "The tour failed again on a rerun: " + a[3]); done.append(f"commented on #{n}"); continue
            cmd = ["issue", "create", "--title", t["title"], "--body", t["body"]]
            for l in t["labels"]: cmd += ["--label", l]
            gh(*cmd); done.append("opened " + t["title"] + (" (+ undo)" if t["undo"] else ""))
    return done

def _load(path):
    try: return set(json.loads(path.read_text(encoding="utf-8")).get("seen") or [])
    except FileNotFoundError: return None
    except (OSError, ValueError): return set()

def tick(cache=None, gh=None, log=print, path=None, files_of=None):
    """One pass over the cached deploy results. -> lines done ([] on the first run: it only records)."""
    path = Path(path or RUNS / STATE)
    if cache is None:
        import ghcache; cache = ghcache.load()
    if not cache or not isinstance(cache.get("deploys"), dict): return []
    seen = _load(path)
    acts, keep = decide(cache["deploys"], seen or set(), cache.get("open") or [])
    done = []
    if seen is not None and acts:
        if gh is None:
            import runner as R; gh = R.gh
        done = apply(acts, cache.get("open") or [], gh, files_of)
        for d in done: log("deploy watch: " + d)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"seen": sorted(keep)}), encoding="utf-8")
    except OSError as e: log(f"deploy watch state not saved: {e!r}")
    return done
