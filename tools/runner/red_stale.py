"""#1827 (a), orchestrator 3 Dec: a PR whose head has a RED review (VERDICT: FIX, or a tester TEST: FAIL: runner.resume_of) and no new commit for 6 h
is handed to a worker by itself: a `fix` resume with the RED points (store the step, label the issue ready-for-agent again, queue it for the cloud lanes
poller) - once per head. If the SAME head is still red and untouched 6 h after that pickup, the PR is closed with a comment and the issue goes to the
orchestrator to be re-split (`blocked` + `needs-orchestrator`), once. Reasons it waits for nothing else: auto-resume (#264) stops after 2 tries and the
reviewer's second round ends in `blocked`, so a RED PR could sit for days with nobody looking.
Skipped: drafts, a PR with no lane issue (a claude/* branch), a lane whose issue lock is held (a run is working on it), a head with no RED review.
State .runs/red_stale.json {prs: {pr: {head, at, picked}}}. tick() takes the PR rows (`gh pr list --json` with comments, commits) and an IO of
resume / close / busy / tell (the watchdog wires the real ones; tests use fakes). A failed action is retried on the next tick (no mark)."""
import no_lane as NL
import json, time
from pathlib import Path

import conflicts
import runner as R

STALE_H = 6

def _ts(iso):
    from datetime import datetime
    try: return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError): return 0.0

def _load(path):
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def red_of(p):
    """Pure: (issue n, red text, head sha, last commit time) when the PR's head is RED and not a draft / unowned; else None."""
    if p.get("isDraft") or (p.get("state") or "OPEN") != "OPEN": return None
    n = conflicts.issue_of(p)
    if not n: return None
    info = R.pr_resume_info(p)
    step, red = R.resume_of({**info, "mergeable": ""})        # a conflict is the resolve step's business (conflicts.py), not ours
    if step != "fix": return None
    last = max([_ts(c.get("committedDate")) for c in p.get("commits") or []] or [0.0])
    return n, red, info["sha"], last

def tick(prs, now, io, path):
    """One pass. -> [(pr, 'picked'|'closed')]."""
    st = _load(path); mem = st.setdefault("prs", {}); out = []
    open_ = {str(p.get("number")) for p in prs}
    for k in [k for k in mem if k not in open_]: mem.pop(k)           # merged / closed PRs drop out
    for p in prs:
        r = red_of(p)
        if not r: continue
        n, red, sha, last = r; k = str(p["number"])
        if not last or now - last < STALE_H * 3600 or io.busy(n): continue
        m = mem.get(k) or {}
        if m.get("head") != sha:                                      # first time we see this head stale: back to a worker
            if io.resume(n, "fix", red, sha): mem[k] = {"head": sha, "at": now}; out.append((p["number"], "picked"))
        elif not m.get("closed") and now - float(m.get("at") or now) >= STALE_H * 3600:
            text = (f"Closed by the watchdog (#1827): this head has been RED with no new commit for {2 * STALE_H}+ h, also after a fix resume. "
                    f"Issue #{n} goes back to the orchestrator to be re-split. Last review: {red[:300]}")
            if io.close(p["number"], n, text):
                m["closed"] = True; mem[k] = m; out.append((p["number"], "closed"))
                io.tell(f"NEEDS YOU: #{n}: PR #{p['number']} stayed RED {2 * STALE_H}+ h with no new commit after a fix pickup; the PR is closed, please re-split the issue (blocked + needs-orchestrator)")
    try: Path(path).parent.mkdir(parents=True, exist_ok=True); Path(path).write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass
    return out

FIELDS = "number,isDraft,state,headRefName,headRefOid,mergeable,body,commits,comments,labels"

def real_io(gh, log, tell):
    """The real actions through gh (R.gh: App token, scrubbed)."""
    import lanes
    def resume(n, step, red, sha):
        import wait_labels as WL
        if WL.stops_on(R.CFG) and WL.guard_stop(n, R.RUNS): return False     # #6812: a guard or permission refusal is never retried
        rc, out = gh("issue", "view", str(n), "--json", "number,title,labels,createdAt")
        try: i = json.loads(out) if rc == 0 else None
        except ValueError: i = None
        if not i or any(l["name"] == "ready-for-human" or NL.no_lane([l["name"]]) for l in i.get("labels", [])): return False
        R.set_resume(n, step, red, sha)
        gh("issue", "edit", str(n), "--add-label", "ready-for-agent", "--remove-label", "blocked", "--remove-label", "needs-orchestrator")
        lanes.queue(R.RUNS, {**i, "labels": [l["name"] for l in i.get("labels", [])]})
        gh("issue", "comment", str(n), "--body", f"Runner (#1827): the PR has a RED review and no fix run or new commit since: handed to a worker again at `fix`.")
        log(f"red_stale: #{n} RED + stale -> fix resume queued"); return True
    def close(pr, n, text):
        gh("pr", "comment", str(pr), "--body", text)
        rc, _ = gh("pr", "close", str(pr))
        gh("issue", "edit", str(n), "--add-label", "blocked", "--add-label", "needs-orchestrator", "--remove-label", "in-progress")
        log(f"red_stale: PR #{pr} closed, #{n} to the orchestrator"); return rc == 0
    return type("IO", (), dict(resume=staticmethod(resume), close=staticmethod(close), tell=staticmethod(tell),
                               busy=staticmethod(lambda n: R.FileLock(f"issue-{n}").held_by_other())))
