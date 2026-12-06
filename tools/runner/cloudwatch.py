"""#860 cloud-watch: the watchdog checks that only read and write GitHub, were meant to run in GitHub Actions (cloud-watch.yml, every 10 min) so they keep working with the PC off;
RETIRED (#2482): GitHub ran that cron only ~3 times a day, the workflow is gone and `cloud_watch = false`. The code stays dormant. Plain gh only: no herdr, no .runs from the PC. State that must persist lives
on GitHub itself (a marker line in a comment, from a trusted author only, #800), so a fresh runner every time is fine.
Checks (each one is the existing module, run through an injected gh):
  conflicts  an open PR that conflicts with main and has auto-merge or a review PASS is LISTED once per head (one PR comment).
             cloud-watch never starts a session: the PC runner starts the resolve (conflicts.py, #262), or a cloud trigger (#853).
  stuck      an open issue with no live state for STUCK_H+ gets ONE alarm comment + needs-orchestrator per stuck episode (stuck.py,
             #280): an update after the alarm starts a new episode, so a re-stuck issue is alarmed again (claim_stuck()).
  parked     closed batch -> its open members get ready-for-agent back; a due polish list is promoted (parked.py, #282).
  due        a passed 'Due: YYYY-MM-DD HH:MM' line -> ONE 'Due reached' comment (due.py, #241). `owner` issues stay with the PC
             (their reminder is an owner question popup, which needs the PC).
Every note the PC would tell the orchestrator is printed as a TELL line; the PC relays each run's TELL lines once (sync()).
A run that did the checks prints RAN; only such a run counts as fresh. The PC skips what cloud-watch did in the last FRESH_MIN
minutes: due (except `owner` issues), the STUCK alarm and the parked actions (it keeps the parked alarms). Conflict resolves keep
starting on the PC: only the PC can start a session.
Switches (money, owner only): the job runs only when the repo variable CLOUD_WATCH is 'true' (unset = skipped, nothing billed);
config `cloud_watch = true|false` (tools/runner/config.toml): false = cloud-watch does nothing and the PC never skips.
Usage: python3 tools/runner/cloudwatch.py      (needs GH_TOKEN; exit 1 when GitHub is unreadable)"""
import json, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runner as R
import conflicts as CF
import due as DU
import parked as PK
import stuck as ST
import owner_q as OQ
import scrub, trust

FRESH_MIN = 15                      # the PC skips a check cloud-watch ran this recently
RELAY_MIN = 60                      # the PC relays the TELL lines of runs this recent (once per run)
SLACK_S = 300                       # our own alarm comment + label edit move updatedAt by this much at most
WORKFLOW = "cloud-watch.yml"
CONFLICT_MARK = "<!-- cloud-watch:conflict {head} -->"
STUCK_MARK = "<!-- cloud-watch:stuck -->"
TELL, RAN = "CLOUD-WATCH TELL: ", "CLOUD-WATCH RAN"
ACTIONS_BOTS = {"github-actions", "github-actions[bot]", "app/github-actions"}   # the workflow's own GITHUB_TOKEN author
STATE = R.RUNS / "cloudwatch.json"

def enabled(cfg=None):
    """Config `cloud_watch`: true = on; false or missing = off (the PC does everything, as before #860)."""
    return bool((R.CFG if cfg is None else cfg).get("cloud_watch", False))

# ---------- the PC side: fresh + relay ----------
def _load():
    try: return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def sync(gh, tell, now=None, st=None, on=None):
    """PC: read the successful cloud-watch runs of the last RELAY_MIN; relay each new run's TELL lines to the orchestrator ONCE
    (run ids kept in .runs/cloudwatch.json). -> True when a run that really did the checks (its RAN line) finished within FRESH_MIN.
    Off / gh error / no such run -> False (the PC runs the checks itself)."""
    if not (enabled() if on is None else on): return False
    now, disk = now or time.time(), st is None
    st = _load() if disk else st
    rc, out = gh("run", "list", "--workflow", WORKFLOW, "--status", "success", "--limit", "10", "--json", "databaseId,updatedAt")
    try: rows = json.loads(out or "[]") if rc == 0 else None
    except ValueError: rows = None
    if not isinstance(rows, list): return False
    seen, ok = st.setdefault("seen", {}), False
    for r in sorted(rows, key=lambda r: r.get("databaseId") or 0):
        t, rid = PK.epoch(r.get("updatedAt")), str(r.get("databaseId"))
        if t is None or not 0 <= now - t <= RELAY_MIN * 60: continue
        if rid not in seen:
            rc, text = gh("run", "view", rid, "--log")
            if rc: continue                                # not readable yet: tried again next time
            lines = (text or "").splitlines()
            seen[rid] = any(RAN in l for l in lines)       # a run with cloud_watch = false prints no RAN: never fresh
            for l in lines:
                if TELL in l: tell(l.split(TELL, 1)[1].strip() + " (cloud-watch)")
        ok = ok or (seen[rid] and now - t <= FRESH_MIN * 60)
    st["seen"] = dict(sorted(seen.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else 0)[-50:])
    if disk:
        try: R.RUNS.mkdir(parents=True, exist_ok=True); STATE.write_text(json.dumps(st), encoding="utf-8")
        except OSError: pass
    return ok

# ---------- real gh (Actions): the repo from config, no ghcache, no App token; writes go through the privacy scrub (#783) ----------
def _sh(cmd, input=None):
    cmd, input = scrub.scrub_cmd(cmd, input)
    try:
        p = subprocess.run(cmd, input=input, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=40, creationflags=R.no_window())
    except (OSError, subprocess.TimeoutExpired) as e:
        return 124, str(e)
    return p.returncode, (p.stdout or "") + (p.stderr or "")

def real_gh(*a, input=None): return _sh(["gh", *a, "--repo", R.REPO], input)
def real_api(*a): return _sh(["gh", "api", *a])

def _memo(gh):
    """One pass reads the issue and PR lists once (the checks share them)."""
    got = {}
    def g(*a, input=None):
        if a[:2] not in (("issue", "list"), ("pr", "list")): return gh(*a, input=input)
        if a not in got or got[a][0]: got[a] = gh(*a)
        return got[a]
    return g

# ---------- the checks ----------
def _ours(c): return trust.ok(c) or trust.login(c) in ACTIONS_BOTS

def _posted(comments, mark):
    return any(mark in (c.get("body") or "") and _ours(c) for c in comments or [])

def check_conflicts(gh, log):
    """-> PR numbers listed now. One comment per PR head (the marker); nothing is started."""
    prs = CF.list_prs(gh)
    if prs is None: return None
    listed = []
    for a in CF.decide(prs, set(), set(), {}):
        if a["do"] != "start": continue
        p = next(x for x in prs if x["number"] == a["pr"])
        mark = CONFLICT_MARK.format(head=p.get("headRefOid"))
        if _posted(p.get("comments"), mark): continue
        body = (f"Cloud-watch (#860): this PR conflicts with main and has auto-merge or a review PASS (issue #{a['n']}). "
                "It needs a resolve run: the runner starts it (cloud-watch starts no sessions).\n" + mark)
        if gh("pr", "comment", str(a["pr"]), "--body", body)[0] == 0:
            listed.append(a["pr"]); log(f"conflict: PR #{a['pr']} listed")
    return listed

def owner_questions(issues, api):
    """Issue numbers with an open owner question, read from the pinned 'Questions for the owner' issue; None when unreadable."""
    q = next((i["number"] for i in issues if i["state"] == "OPEN" and i.get("title") == OQ.TITLE), None)
    if q is None: return set()
    cs = PK.list_comments(q, api)
    if cs is None: return None
    return {int(r[1:]) for r in (OQ.issue_ref(x.get("window") or x.get("source")) for x in OQ.open_questions(cs)) if r}

def same_episode(comments, updated):
    """True when this stuck episode is already alarmed: a trusted stuck marker and no update of the issue after it (#280:
    alarm again only after the issue was touched in between). Our own comment + label edit fall inside SLACK_S."""
    ts = [PK.epoch(c.get("createdAt") or c.get("created_at")) for c in comments or [] if _posted([c], STUCK_MARK)]
    last = max((t for t in ts if t), default=None)
    u = PK.epoch(updated)
    return last is not None and (u is None or u <= last + SLACK_S)

def claim_stuck(gh, n, h, missing):
    """Before a STUCK alarm (cloud and PC alike): False when this episode was already alarmed; else post the marker comment +
    needs-orchestrator and -> True. A gh read error -> False (tried again next pass)."""
    rc, out = gh("issue", "view", str(n), "--json", "comments,updatedAt")
    if rc: return False
    try: d = json.loads(out or "{}")
    except ValueError: return False
    if same_episode(d.get("comments"), d.get("updatedAt")): return False
    text = f"Cloud-watch (#860, #280): no live state for {h} h, missing: {missing}. Give it a label, an owner question or a batch.\n" + STUCK_MARK
    if gh("issue", "comment", str(n), "--body", text)[0]: return False
    gh("issue", "edit", str(n), "--add-label", "needs-orchestrator")
    return True

def check_stuck(gh, issues, prs, qs, now, say):
    al = [(n, h, m) for n, h, m in ST.stuck(issues, prs, qs, now) if claim_stuck(gh, n, h, m)]
    if al: say(ST.alarm_text(al))
    return [n for n, _, _ in al]

def run(gh=None, api=None, now=None, log=print):
    """One pass of every check -> {conflicts, stuck, parked, due}, or None when GitHub is unreadable.
    Notes for the orchestrator go out as TELL lines (log), the PC relays them (sync())."""
    gh, api, now = _memo(gh or real_gh), api or real_api, now or time.time()
    say = lambda t: log(TELL + R.one_line(t))
    got = PK.fetch(gh)
    if got is None: log("cloud-watch: GitHub unreadable"); return None
    issues, prs = got
    qs = owner_questions(issues, api)
    out = {"conflicts": check_conflicts(gh, log) or []}
    if qs is None: log("stuck/parked: owner questions unreadable, skipped"); out["stuck"] = out["parked"] = []
    else:
        out["stuck"] = check_stuck(gh, issues, prs, qs, now, say)
        out["parked"] = PK.tick(gh=gh, tell=say, log=log, now=now, questions=lambda: qs, st={}, api=api) or []
    out["due"] = DU.tick(gh=gh, tell=say, log=log, now=now, ask=lambda *a: None, st={}, scope="plain") or []
    log(RAN)
    return out

def repo_private(api=None):
    """#1741 guard: True when the repo is private (Actions minutes are billed), False when public, None when unreadable."""
    rc, out = (api or real_api)(f"repos/{R.REPO}")
    try: p = json.loads(out or "{}").get("private") if rc == 0 else None
    except (ValueError, AttributeError): return None
    return p if isinstance(p, bool) else None

def main(api=None, log=print, runner=None):
    if not enabled(): log("cloud_watch = false: nothing to do"); return 0
    if repo_private(api):          # unreadable (None) never blocks the checks; private switches this run off and alarms
        log(TELL + "cloud-watch is ON but the repo is private: it bills Actions minutes, so it did nothing. Set the CLOUD_WATCH variable to false and cloud_watch = false in config.toml (#1741).")
        return 0
    out = (runner or run)()
    log(json.dumps(out, ensure_ascii=False))
    return 0 if out is not None else 1

if __name__ == "__main__":
    sys.exit(main())
