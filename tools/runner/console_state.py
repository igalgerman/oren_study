"""#888 owner console, the card 'מה קורה': per project what is open, what waits, what ran last.
A plain script, NO model: the watchdog tick builds ONE small json per project from the gh cache (ghcache.json, no extra gh call for this repo)
and pushes it to the console API (POST /api/console/state, push key) into D1 `console_state(project, repo, json, at)`:
when something changed, and at least every PUSH_EVERY_S (the card calls its data 'ישן' after 30 min = the PC is off). One push per project,
at most MAX_BYTES each; a failed push (HTTP error) is retried next tick inside the tick bounds (#365, console_mirror.http has a 10 s limit).
THE push, shared with #880 (the Now/Tasks/Control screens read the same table): one table, one push, `tick()` here is the only writer; #880 reuses it.
Repos other than this runner's own (ghcache.REPO / GAME) have no cache: ONE batched GraphQL read per repo per OTHER_EVERY_S, on its own budget
(`ghcache.dashboard_line()` shows `console state reads N/h`, from `ghcache.console_reads`); a failed read keeps the last data and is NOT retried before the 10 min are over (every attempt counts in the dashboard line).
Only counts and issue titles (scrubbed, #783 / #876: no names list, nothing is pushed). Never play data (#786).
The deploy time is the moment this script first saw the result (the cache has the status, not its time)."""
import hashlib, json, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import console_mirror as CM
import eta as ETA
import ghcache
import no_lane as NL
import prio_ladder as PL
import projects as P
import runner as R
import scrub as SC
import stats
import task_state as TS
import topics as T

PUSH_EVERY_S = 600            # a project is pushed when it changed, and at least this often
OTHER_EVERY_S = 600           # one batched read per foreign repo per this
MAX_BYTES = 10240             # one project's json (the API refuses more with 413)
MAX_TITLES = 5
STATE = R.RUNS / "console_state.json"
NEED = "ready-for-human"      # an open issue with this label waits for the owner
LEVELS = ("P0", "P1", "P2", "P3")
DEPLOY_OK, DEPLOY_BAD = ("SUCCESS",), ("FAILURE", "ERROR")

STATE_PATH = "/api/console/state"  # the ONE place that names the push endpoint (#880 reuses it)
def log(m): CM.log("state: " + m)
def cut(text, n):
    """the first n UTF-16 units of text (what the API's `.length <= n` counts); never splits an emoji."""
    return text.encode("utf-16-le")[:2 * n].decode("utf-16-le", "ignore")
def _load():
    try: return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
def _save(st):
    try: STATE.parent.mkdir(parents=True, exist_ok=True); STATE.write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass

# ---------- pure: issues + PRs -> the state of one project ----------
def pr_class(p):
    """green / red / wait for an OPEN PR: the check rollup of its last commit; no checks yet or pending = wait."""
    r = p.get("statusCheckRollup") or []
    st = str((r[0].get("state") or r[0].get("conclusion") or "") if r else "").upper()
    return "green" if st == "SUCCESS" else "red" if st in ("FAILURE", "ERROR") else "wait"

def build(issues, prs, deploy=None, lanes=None, scrub=None, now=None, known=None, repo_issues=None, repo_prs=None, record=()):
    """-> the dict the card reads (see conStateClean in console_part.js). issues/prs: only this project's; titles go through `scrub`.
    #6596: `states` = how many open tasks are in each state of task_state.py (only the states that are not zero); `blocked` = the open-blocker state, never the label.
    repo_issues / repo_prs = the whole repo (a blocker or a PR may belong to another project); known = the board's own states {number: state}."""
    scrub = scrub or SC.scrub
    opn = [i for i in issues if ETA._open(i) and NL.is_task(i)]      # #5344: tasks only
    o = dict.fromkeys(LEVELS + ("none",), 0)
    for i in opn:
        ls = ETA._labels(i)
        o[next((p for p in LEVELS if p in ls), "none")] += 1
    waiting = sorted([i for i in opn if NEED in ETA._labels(i)], key=ETA.queue_rank)
    prc = dict.fromkeys(("green", "red", "wait"), 0)
    for p in prs:
        if str(p.get("state", "OPEN")).upper() == "OPEN": prc[pr_class(p)] += 1
    titles = []
    for i in waiting[:MAX_TITLES]:
        labels = ETA._labels(i)
        name = PL.rung_name(labels, PL.rung_of(labels), hebrew=True)
        titles.append({"n": i["number"], "t": cut(name + " · " + scrub(i.get("title") or ""), 120)})
    st = TS.count(opn, TS.facts(repo_issues or issues, repo_prs or prs, now=now, record=record), known)
    return {"open": o, "states": {k: n for k, n in st.items() if n}, "blocked": st["blocked"], "human": len(waiting), "prs": prc,
            "deploy": deploy, "lanes": cut(scrub(lanes), 300) if lanes else None,
            "titles": titles}


def deploy_of(commits, st, repo, now):
    """-> {at, ok} of the newest main commit with a finished `deploy` status, or None. `at` = when this script first saw that (sha, state)."""
    for c in commits or []:
        s = str(((c.get("ctx") or {}).get("deploy") or {}).get("state", "")).upper()
        if s in DEPLOY_OK + DEPLOY_BAD:
            seen = st.setdefault("deploys", {})
            key = f"{c.get('oid', '')}:{s}"
            if (seen.get(repo) or {}).get("key") != key: seen[repo] = {"key": key, "at": int(now)}
            return {"at": seen[repo]["at"], "ok": s in DEPLOY_OK}
    return None

# ---------- a repo with no cache: ONE batched read ----------
_QUERY = ("query($o:String!,$r:String!){repository(owner:$o,name:$r){"
          "issues(states:OPEN,first:100){totalCount nodes{number title body state labels(first:20){nodes{name}}}}"
          " pullRequests(states:OPEN,first:100){nodes{number state isDraft headRefName commits(last:1){nodes{commit{statusCheckRollup{state}}}}}}"
          " defaultBranchRef{target{... on Commit{oid status{contexts{context state}}}}}}}")

def parse_other(out):
    """gh graphql answer -> {issues, prs, commits} in the shape of the cache; None when it is not an answer."""
    try: r = json.loads(out)["data"]["repository"]
    except (ValueError, KeyError, TypeError): return None
    if not isinstance(r, dict): return None
    issues = [{"number": n["number"], "title": n.get("title", ""), "body": n.get("body") or "", "state": n.get("state", "OPEN"),
               "labels": [{"name": l["name"]} for l in ((n.get("labels") or {}).get("nodes") or [])]} for n in ((r.get("issues") or {}).get("nodes") or [])]
    prs = []
    for n in ((r.get("pullRequests") or {}).get("nodes") or []):
        cm = (n.get("commits") or {}).get("nodes") or []
        s = (((cm[-1].get("commit") or {}).get("statusCheckRollup") or {}).get("state")) if cm else None
        prs.append({"number": n["number"], "state": n.get("state", "OPEN"), "headRefName": n.get("headRefName"), "statusCheckRollup": [{"state": s, "conclusion": s}] if s else []})
    t = ((r.get("defaultBranchRef") or {}).get("target")) or {}
    commits = [{"oid": t["oid"], "ctx": {x.get("context", ""): {"state": x.get("state", "")} for x in ((t.get("status") or {}).get("contexts") or [])}}] if t.get("oid") else []
    return {"issues": issues, "prs": prs, "commits": commits}

def read_other(repo, st, now, run):
    """ONE gh call per repo per OTHER_EVERY_S, whether the last try worked or not (a repo with no access or a wrong name is not read every tick).
    Every attempt is counted in `reads` (the dashboard line). -> the last good read of the repo, or None."""
    slot = st.setdefault("other", {}).setdefault(repo, {})
    if now - slot.get("tried", 0) < OTHER_EVERY_S: return slot.get("data")
    o, r = repo.split("/", 1)
    slot["tried"] = now
    reads = [t for t in st.setdefault("reads", []) if now - t < 3600]; reads.append(now); st["reads"] = reads
    rc, out = run(["gh", "api", "graphql", "-f", f"query={_QUERY}", "-f", f"o={o}", "-f", f"r={r}"])
    got = None if rc else parse_other(out)
    if got is None: log(f"read of {repo} failed (rc {rc}); the last data stays, next try in {OTHER_EVERY_S // 60} min"); return slot.get("data")
    slot["at"], slot["data"] = now, got
    return got

# ---------- per project ----------
def states(c, st, reg, now, run, gov=None, own=None):
    """-> {project: (repo, state dict)} for every project of the registry."""
    own = own if own is not None else {ghcache.REPO, ghcache.GAME} - {""}
    cache_issues = [i for i in (c.get("open") or [])]
    cache_prs = c.get("prs") or []
    game_prs = (c.get("game") or {}).get("prs") or []
    names = reg["project"]
    of_issue = {i["number"]: T.project_of(i, reg) for i in cache_issues}
    out = {}
    for name, pr in names.items():
        repo = pr.get("repo")
        if not repo: continue
        if repo in own:
            issues = [i for i in cache_issues if of_issue[i["number"]] == name]
            if repo == ghcache.GAME and repo != ghcache.REPO: prs = game_prs
            else:
                prs = [p for p in cache_prs if T.project_of({"labels": _closing_labels(p, cache_issues)}, reg) == name]
            commits = (c.get("deploys") or {}).get(repo)
            lanes = gov
        else:
            d = read_other(repo, st, now, run)
            if d is None: continue            # nothing read yet: no card for it (never an empty-looking one)
            issues, prs, commits, lanes = d["issues"], d["prs"], d["commits"], None
        mine = repo == ghcache.REPO and repo in own
        out[name] = (repo, build(issues, prs, deploy_of(commits, st, repo, now), lanes, now=now,
                                 known=TS.board_states(R.RUNS, now) if mine else None,      # #6596: the board's own states (it knows the cards and the holds)
                                 record=TS.merged_record(stats.read_events(R.RUNS / "stats.jsonl")) if mine else (),
                                 repo_issues=cache_issues if repo in own else None, repo_prs=cache_prs if mine else None))
    return out

def _closing_labels(p, issues):
    """labels of the issue a PR closes (its project), else the PR's own labels."""
    nums = [x.get("number") for x in (p.get("closingIssuesReferences") or [])]
    for i in issues:
        if i["number"] in nums: return i.get("labels") or []
    return p.get("labels") or []

def payload(project, repo, state):
    """-> (body, bytes) of the push; the state is cut to fit MAX_BYTES (titles first) so a push never fails on size."""
    s = dict(state)
    while True:
        body = {"project": project, "repo": repo, "state": s}
        n = len(json.dumps(s, ensure_ascii=False).encode("utf-8"))
        if n <= MAX_BYTES or not (s["titles"] or s["lanes"]): return body, n
        if s["titles"]: s = {**s, "titles": s["titles"][:-1]}
        else: s = {**s, "lanes": None}

def post(c, body, http=None):
    """THE one writer of the console state push (#880/#888): POST body with the push key. -> (code, data)."""
    return (http or CM.http)("POST", c["url"].rstrip("/") + STATE_PATH, c["push_key"], body)

def tick(now=None, run=None, c=None, cache=None, reg=None, gov=None, own=None):
    """One watchdog pass (cheap: cache + local math). -> True when something failed. Never raises, never calls a model."""
    now = time.time() if now is None else now
    c = c or CM.conf()
    if not c: return False
    try:
        cc = cache if cache is not None else ghcache.view()
        if not cc or now - cc.get("ts", 0) > 600: return False        # no fresh cache: nothing to rebuild from (the next minute does)
        SC.require()                                                  # #876: no names list, nothing is sent
        reg = reg or P.load()
        st = _load()
        if gov is None:
            try: gov = json.loads((R.RUNS / "governor.json").read_text(encoding="utf-8")).get("text", "")
            except (OSError, ValueError): gov = ""
        failed = False
        pushed = st.setdefault("pushed", {})
        for name, (repo, state) in states(cc, st, reg, now, run or R.run, gov, own).items():
            body, n = payload(name, repo, state)
            digest = hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest()
            last = pushed.get(name) or {}
            if digest == last.get("digest") and now - last.get("at", 0) < PUSH_EVERY_S: continue
            code, _ = post(c, body)
            if code != 200: log(f"state of {name} not pushed (HTTP {code}); retried next tick"); failed = True; continue
            pushed[name] = {"digest": digest, "at": now, "bytes": n}
        _save(st)
        return failed
    except Exception as e:
        log(f"tick failed: {type(e).__name__}: {e}"); return True

if __name__ == "__main__":
    print(ghcache.console_reads() or "no foreign repo is read")
