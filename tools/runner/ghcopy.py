"""One public copy of the GitHub data, so cloud sessions stop reading GitHub with the owner login (one shared limit of 5,000 calls an hour).
The watchdog calls tick() every EVERY_S. It reads the tasks, PRs and their comments of INFRA and GAME with the App identity ONLY (never the owner login), by repo-wide
`since=` lists of 100, writes one small JSON file per task or PR, and pushes them to the branch `gh-copy/<UTC day>` of INFRA. Readers: `tools/gh_copy.py` (git fetch, no API call).
- Window: everything open, and what changed in the last WINDOW_DAYS. `meta.json` says when it was read and since when changes are complete.
- Label and close events come last and never hold up the rest: `events_since` in `meta.json` says from when they are complete (null = still filling).
- A new day = a new branch, read from scratch: a text or comment removed on GitHub is gone from the copy within about a day. The day before stays up until the new one is complete
  and one day more; older branches are deleted. Plain pushes only, never forced.
- At most MAX_CALLS reads a tick; the next tick goes on where it stopped. While the App's budget is not 'normal' it reads nothing.
- Only what is already public on GitHub, and every title, body and comment goes through scrub.py again. A new push only when something changed, or after BEAT_S.
- Off switch: `gh_copy = false` in config.toml. A failure is one log line; the watchdog's round goes on.
- NOT for merge gates, approvals or who wrote something: those read GitHub live.
Test: test_ghcopy.py (no network)."""
import json, os, re, shutil, subprocess, time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import atomic_io as AW

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
PREFIX = "gh-copy/"
EVENTS = ("labeled", "unlabeled", "closed", "reopened")
DEEP = 10                    # an events read refused after this many pages = GitHub gives no more: what was read is kept, with its own start time
BEAT_S = 600                 # nothing changed: still a new read time this often, so a reader can tell quiet from broken
EVERY_S, WINDOW_DAYS, MAX_CALLS, MAX_S = 300, 8, 60, 60
GIT_CMDS = ("init", "remote", "config", "rev-parse", "ls-remote", "fetch", "reset", "add", "status", "commit", "push")
_last = {"at": 0.0}

class Stop(Exception):
    """This tick ends here (calls used up, or a read failed); the next one goes on."""

def _iso(t): return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def _clean(t):
    import scrub
    return scrub.scrub_all(t or "")
def _who(x): return (x.get("user") or {}).get("login")

def issue_of(i):
    """Title and body only of trusted authors (trust.py, as view.py #800); an untrusted author's text never enters the copy."""
    import trust
    ok = trust.ok(i)
    return {"title": _clean(i["title"]) if ok else "[title hidden]", "body": _clean(i.get("body")) if ok else "[body hidden: written by an untrusted author]", "state": i["state"], "state_reason": i.get("state_reason"), "labels": sorted(l["name"] for l in i["labels"]),
            "author": _who(i), "created_at": i["created_at"], "updated_at": i["updated_at"], "closed_at": i.get("closed_at"), "comments_total": i.get("comments", 0), "is_pr": "pull_request" in i}

def comment_of(c):
    """An untrusted author's comment keeps its author and times, never its text."""
    import trust
    return {"id": c["id"], "author": _who(c), "created_at": c["created_at"], "updated_at": c["updated_at"],
            "body": _clean(c.get("body")) if trust.ok(c) else "[comment hidden: written by an untrusted author]"}

def event_of(e): return {"id": e["id"], "event": e["event"], "label": (e.get("label") or {}).get("name"), "actor": (e.get("actor") or {}).get("login"), "created_at": e["created_at"]}

def pr_of(p):
    return {"head_ref": p["head"]["ref"], "head_sha": p["head"]["sha"], "base": p["base"]["ref"], "draft": bool(p.get("draft")),
            "merged_at": p.get("merged_at"), "merge_sha": p.get("merge_commit_sha") if p.get("merged_at") else None}

def app_read(path):
    """One GET as the App bot -> list. No App token = a refusal, never the owner login (remote.APP_ONLY)."""
    import remote
    rc, out = remote.sh(["gh", "api", path], env={**os.environ, remote.APP_ONLY: "1"})
    if rc: raise Stop(f"read failed: {out[-160:]}")
    try: rows = json.loads(out)
    except ValueError: raise Stop("read failed: not JSON")
    if not isinstance(rows, list): raise Stop("read failed: not a list")
    return rows

def _rm(d):
    """Remove a day folder; git's object files are read-only on Windows."""
    def again(fn, p, _):
        try: os.chmod(p, 0o700); fn(p)
        except OSError: pass
    shutil.rmtree(d, onerror=again)

class Copy:
    """One day's copy: files in root/<day>/, reading position in root/<day>.json."""
    def __init__(s, root, day, now):
        s.day, s.dir, s.pos = day, Path(root) / day, Path(root) / f"{day}.json"
        try: s.st = json.loads(s.pos.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _rm(s.dir)      # no position = unknown content: start over
            s.st = {"since": _iso(now - WINDOW_DAYS * 86400), "cur": {}}
        s.end = ""                 # said once in the log: GitHub gave no older events
        s.dir.mkdir(parents=True, exist_ok=True)

    def save(s): AW.write_text(s.pos, json.dumps(s.st))

    def put(s, repo, n, key, val):
        f = s.dir / repo.split("/")[-1] / f"{n}.json"
        try: d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError): d = {"number": n}
        if isinstance(val, list): d[key] = sorted({x["id"]: x for x in d.get(key, []) + val}.values(), key=lambda x: x["id"])      # comments, events: the newer one of an id wins
        else: d[key] = val
        f.parent.mkdir(parents=True, exist_ok=True)
        AW.write_text(f, json.dumps(d, ensure_ascii=False, indent=0, sort_keys=True) + "\n")

    def walk(s, get, key, path, each, start=None):
        """Oldest change first from the kept position; the position moves with every page, so a stopped walk loses nothing."""
        cur, page = s.st["cur"].get(key, start or s.st["since"]), 1
        while True:
            rows = get(f"{path}&sort=updated&direction=asc&since={cur}&per_page=100&page={page}")
            for r in rows: each(r)
            last = rows[-1]["updated_at"] if rows else cur
            s.st["cur"][key] = last
            if len(rows) < 100: return
            cur, page = (last, 1) if last > cur else (cur, page + 1)

    def pages(s, get, path, each, until=None):
        page = 1
        while True:
            rows = get(f"{path}&per_page=100&page={page}")
            for r in rows: each(r)
            if len(rows) < 100 or (until and rows[-1]["updated_at"] < until): return rows
            page += 1

    def sync(s, repo, get):
        p, cur = f"repos/{repo}", s.st["cur"]
        issue = lambda i: s.put(repo, i["number"], "issue", issue_of(i))
        pr = lambda x: s.put(repo, x["number"], "pr", pr_of(x))
        if not cur.get(f"{repo} open"):                    # once a day: open ones older than the window
            # by time, not by page number: a task closing between two pages would push an older one past the reader
            s.walk(get, f"{repo} open issues", f"{p}/issues?state=open", issue, start="2000-01-01T00:00:00Z"); s.pages(get, f"{p}/pulls?state=open&sort=created&direction=asc", pr)
            cur[f"{repo} open"] = "done"
        top = []                                           # newest first: this list has no `since`
        s.pages(get, f"{p}/pulls?state=all&sort=updated&direction=desc", lambda x: (pr(x), top.append(x["updated_at"])), until=cur.get(f"{repo} pulls", s.st["since"]))
        if top: cur[f"{repo} pulls"] = max(top)
        s.walk(get, f"{repo} issues", f"{p}/issues?state=all", issue)
        s.walk(get, f"{repo} comments", f"{p}/issues/comments?", lambda c: s.put(repo, int(c["issue_url"].rsplit("/", 1)[1]), "comments", [comment_of(c)]))

    def events(s, repo, get):
        """Repo-wide label / close events, newest first (this list has no `since`): page by page back to where the last full walk began. The page is kept, so a stopped
        walk goes on: events that came meanwhile only push older ones to later pages, nothing is skipped, and the next walk brings them."""
        e = s.st.setdefault("events", {}).setdefault(repo, {"page": 1, "top": "", "floor": s.st["since"], "since": None})
        while True:
            try: rows = get(f"repos/{repo}/issues/events?per_page=100&page={e['page']}")
            except Stop as x:
                if not str(x) or e["since"] or e["page"] <= DEEP or re.search(r"rate limit|budget guard|App token|timed out|no time left", str(x), re.I): raise      # ours, not the end of the list
                again = e.get("bad") == e["page"]; e["bad"] = e["page"]      # one failed answer (a 502) is tried again in the next tick
                if not again and "pagination" not in str(x).lower(): raise
                e.update(since=e["oldest"], floor=e["top"], page=1, top=""); s.end = f"{repo}: no events before {e['since']}: {x}"; return
            by = {}
            for r in rows:
                e["top"] = max(e["top"], r["created_at"])
                if r["created_at"] >= e["floor"] and r["event"] in EVENTS and r.get("issue"): by.setdefault(r["issue"]["number"], []).append(event_of(r))
            for n, evs in by.items(): s.put(repo, n, "events", evs)
            if rows: e["oldest"] = rows[-1]["created_at"]
            if len(rows) < 100 or e["oldest"] < e["floor"]:
                e.update(since=e["since"] or s.st["since"], floor=e["top"] or e["floor"], page=1, top=""); return
            e["page"] += 1

def _git(*a, cwd):
    p = subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=90,
                       creationflags=0x08000000 if os.name == "nt" else 0)
    if p.returncode: raise Stop(f"git {next((x for x in a if x in GIT_CMDS), a[0])} failed: {' '.join((p.stderr or p.stdout).split())[:160]}")
    return p.stdout.strip()

def publish(c, url, email, repos_, now):
    own = ("--git-dir", str(c.dir / ".git"), "--work-tree", str(c.dir))      # named outright: git never looks for a repo above, so a damaged .git can not put the checkout's own files here
    def git(*a, cwd): return _git(*own, *a, cwd=cwd)
    try: git("rev-parse", "--git-dir", cwd=c.dir); fresh = False
    except Stop: fresh = True
    if fresh:
        _rm(c.dir / ".git")
        git("init", "-q", cwd=c.dir); git("remote", "add", "origin", url, cwd=c.dir)
        git("config", "user.name", "gh-copy", cwd=c.dir); git("config", "user.email", email, cwd=c.dir)
        ref = f"refs/heads/{PREFIX}{c.day}"
        if git("ls-remote", "origin", ref, cwd=c.dir):      # today's branch is up already (position file or .git lost): build on it, so the plain push fits
            git("fetch", "-q", "--depth", "1", "origin", ref, cwd=c.dir); git("reset", "-q", "--soft", "FETCH_HEAD", cwd=c.dir)
    try:
        git("add", "-A", cwd=c.dir)
        if not git("status", "--porcelain", cwd=c.dir) and now - c.st.get("pushed", 0) < BEAT_S: return
        AW.write_text(c.dir / "meta.json", json.dumps({"read_at": _iso(now), "since": c.st["since"], "events_since": {r: (c.st.get("events", {}).get(r) or {}).get("since") for r in repos_}, "repos": repos_}) + "\n")
        git("add", "-A", cwd=c.dir); git("commit", "-q", "-m", f"GitHub copy {_iso(now)}", cwd=c.dir)
    except (Stop, subprocess.TimeoutExpired):      # a left-over lock or a corrupt index would fail every tick: the next one makes a new .git on today's branch
        _rm(c.dir / ".git"); raise
    git("push", "-q", "origin", f"HEAD:refs/heads/{PREFIX}{c.day}", cwd=c.dir)
    c.st["pushed"] = now; c.save()

git = _git

def drop_old(root, keep, url, cwd):
    """Delete our own day branches and folders older than `keep`: only names of the form gh-copy/YYYY-MM-DD."""
    for line in git("ls-remote", "--heads", url, f"refs/heads/{PREFIX}*", cwd=cwd).splitlines():
        m = re.fullmatch(r"\S+\s+refs/heads/(" + re.escape(PREFIX) + r"(\d{4}-\d\d-\d\d))", line)
        if m and m[2] < keep: git("push", "-q", url, "--delete", m[1], cwd=cwd)
    for f in Path(root).iterdir():
        if re.fullmatch(r"\d{4}-\d\d-\d\d(\.json)?", f.name) and f.name[:10] < keep:
            _rm(f) if f.is_dir() else f.unlink()

def run(now, repos_, url, email, read=app_read, root=None, log=print, clock=time.time, max_calls=MAX_CALLS):
    """One pass: today; while today is not up yet, first the last day that is (a few calls), so readers never get an old copy. -> calls made."""
    root = Path(root or RUNS / "ghcopy"); root.mkdir(parents=True, exist_ok=True)
    today, t0, n = _iso(now)[:10], clock(), [0]
    def get(path):
        if n[0] >= max_calls or clock() - t0 > MAX_S: raise Stop("")
        n[0] += 1; return read(path)
    up = lambda c: "pushed" in c.st
    c = Copy(root, today, now)
    older = [] if up(c) else [d for d in (Copy(root, f.stem, now) for f in sorted(root.glob("????-??-??.json"), reverse=True) if f.stem < today) if up(d)][:1]
    for c in [*older, c]:
        try:
            for r in repos_: c.sync(r, get)
            c.save()
            try:
                for r in repos_: c.events(r, get)
            except Stop as e:
                if str(e): log(f"ghcopy: events: {e}")
            if c.end: log(f"ghcopy: events: {c.end}")
        except Stop as e:
            if str(e): log(f"ghcopy: {e}")
            c.save()
            break                                  # out of calls or refused: this day goes on in the next tick
        c.save()
        try:
            publish(c, url, email, repos_, now)
            drop_old(root, (datetime.fromisoformat(c.day) - timedelta(days=1)).strftime("%Y-%m-%d"), url, c.dir)
        except (Stop, subprocess.TimeoutExpired) as e: log(f"ghcopy: not published: {e}")
    return n[0]

def tick(log=print, now=None):
    now = time.time() if now is None else now
    if now - _last["at"] < EVERY_S: return
    _last["at"] = now
    import budget, gitid, localcfg, repos
    if not localcfg.load(HERE).get("gh_copy") or budget.level("app", now) != "normal": return
    url = git("remote", "get-url", "origin", cwd=HERE)
    run(now, [repos.INFRA] + ([repos.GAME] if repos.GAME else []), url, gitid.email(), log=log)
