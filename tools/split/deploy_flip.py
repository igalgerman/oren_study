#!/usr/bin/env python3
"""#815: the deploy flip is ONE variable change with a guard. DEPLOY_ENABLED=1 may be set in GAME only when ALL preconditions hold (#796 part C,
#1372; one refusal line names every failed one, nothing changed): the mirror is at lag 0 (#854), the newest `tests` run on main is green for the
current main in BOTH repos, the login of the flip may read and write the switch in both repos (#5128, switch_access), the last preview comparison (commit status `preview-compare`, posted by deploy.yml's preview-main job) is green for
GAME's current main, that main can walk the whole production path of deploy.sh (commit status `deploy-path`, #6803), and no deploy.yml run is queued or running in either repo; INFRA's switch is already off. In order: hold game-tree merges
(guards.py; released at the end on success AND failure, and it expires by itself after 15 min; the wait below renews it) -> INFRA off -> read back
-> GAME on -> read back -> start the GAME deploy (workflow_dispatch of deploy.yml: the newest main) and wait until its `deploy` job (build, deploy,
live smoke check on the deployment URL and production) is green = live -> release. `--back` is the reverse (GAME off, then INFRA on), no checks.
Never both on: on both on it refuses and changes nothing; a failed second step turns the first repo back on (deploy keeps running there).
A failed GAME deploy (could not start, job red or skipped, timed out) returns to the state before the switch: GAME off, INFRA on, and the line says
which one is on; if even that fails, exactly one stays on and the line says so.
  python3 tools/split/deploy_flip.py --game DIR [--src DIR] [--back]
  python3 tools/split/deploy_flip.py --check [--game DIR]   #3364: changes no switch, prints every precondition, ends with GO or NO-GO: <list> (go_line.py);
                                                #6849: then a closed, unanswered owner gate of the switch is asked once (its only write)
  python3 tools/split/deploy_flip.py --init     the starting state, once, BEFORE the switch (#815) is merged: DEPLOY_ENABLED=1 in INFRA,
                                                read back; the login cannot write it, or gets a 403 reading it (#1346) -> ONE owner to-do item (#895) with its done check
Repo names come from config.toml (tools/runner/repos.py); gh runs through runner.run (App token, the #783 scrub);
only the DEPLOY_ENABLED reads and writes, the plain `repos/<owner>/<repo>` read (that login's role), the GAME deploy start and the cancel
of a timed-out run use the owner's gh login (#5128: the App gets a 403 on Actions variables; #6853: it has `actions: read` only);
--check and the flip's preconditions test the switch access."""
import argparse, json, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C
import guards as G

VAR = "DEPLOY_ENABLED"
DEPLOY_WAIT_S, POLL_S = 30 * 60, 20     # a deploy job has its own 20 min limit; plus the queue
BACKGROUND_JOBS = ("pregen",)           # #4984: voice pregen runs up to 120 min after every deploy and never blocks one (deploy.yml); not "a deploy running"
FLIP_WAIT_S = 20 * 60                   # #4984: the flip waits this long for passing states (tests running, a deploy running, a mirror PR in flight)
# #4984: is_wait matches these parts of the reason lines below (tests_green, preview_green, deploy_running, go_line); reword one there = update it here
WAIT_WORDS = ("are not green for the current main yet", "(in_progress/", "(queued/", "(waiting/", "(requested/", "(pending/",
              "is active in", "could not be read", "no preview comparison for the current main", "no production deploy path result for the current main","is not green (pending)", "not at lag 0")

def is_wait(why):
    """#4984: a precondition that clears by itself (a run still going, a new head not tested yet, a mirror PR in flight, one unreadable read)
    vs a real failure (red tests, red preview, a P0, a watch FAIL). -> bool."""
    return any(w in why for w in WAIT_WORDS)

def as_owner(cmd):
    """#5128: True for the calls that run with the owner's login: the reads and writes of DEPLOY_ENABLED (the App gets a 403 on Actions variables),
    the plain read of `repos/<owner>/<repo>` that says whether that same login may write (switch_access), and (#6853, the App has `actions: read`
    only) the deploy.yml start and the cancel of its run."""
    path = next((str(x) for x in cmd if str(x).startswith("repos/")), "")
    if path.endswith("/actions/workflows/deploy.yml/dispatches") or re.search(r"/actions/runs/\d+/cancel$", path): return True
    return path.endswith(f"/actions/variables/{VAR}") or (path.endswith("/actions/variables") and f"name={VAR}" in cmd) or path.count("/") == 2

def default_run(cmd):
    import runner as R, ghauth
    return R.run(cmd, env={ghauth.OWNER: "1"} if as_owner(cmd) else None)

def read_switch_why(repo, run):
    """#1346: -> (True on | False off or not set | None unreadable, why): why is 'forbidden' for a 403 (the login cannot read Actions variables; a rate limit is not that),
    'logged out' for a missing or expired login (#5085: HTTP 401, or gh asking for `gh auth login`), 'unreadable' for any other failed read, '' when read."""
    rc, out = run(["gh", "api", f"repos/{repo}/actions/variables/{VAR}"])
    if rc:
        if "HTTP 404" in (out or ""): return False, ""
        if "HTTP 401" in (out or "") or "gh auth login" in (out or ""): return None, "logged out"
        return None, "forbidden" if "HTTP 403" in (out or "") and "rate limit" not in out.lower() else "unreadable"
    try: return str(json.loads(out).get("value", "")).strip() == "1", ""
    except (ValueError, AttributeError): return None, "unreadable"

def read_switch(repo, run):
    """-> True (on) | False (off or not set) | None (unreadable: a 403 or any other failed read; never 'unset' or 'set')."""
    return read_switch_why(repo, run)[0]

def switch_access(repo, run):
    """#5128: may the login the flip uses read AND write DEPLOY_ENABLED in `repo`? Read-only: the write right is taken from the repo's `permissions`
    (the role, not the token's scopes: a token limited to reading variables is only found by the flip itself, which then puts the switch back). -> '' or why not."""
    v, why = read_switch_why(repo, run)
    if why == "forbidden": return f"{VAR} of {repo} is forbidden for the login of the flip (HTTP 403)"
    if why == "logged out": return f"{VAR} of {repo}: the login of the flip is missing or expired (HTTP 401)"
    if v is None: return f"{VAR} of {repo} could not be read"
    d = _api(run, f"repos/{repo}")
    perm = d.get("permissions") if isinstance(d, dict) else None
    if not isinstance(perm, dict): return f"the write right on {VAR} of {repo} could not be read"
    return "" if perm.get("push") else f"the login of the flip may not write {VAR} in {repo}"

def set_switch(repo, value, run):
    rc, out = run(["gh", "api", "-X", "PATCH", f"repos/{repo}/actions/variables/{VAR}", "-f", f"name={VAR}", "-f", f"value={value}"])
    if rc and "HTTP 404" in (out or ""):            # not created yet in this repo
        rc, out = run(["gh", "api", "-X", "POST", f"repos/{repo}/actions/variables", "-f", f"name={VAR}", "-f", f"value={value}"])
    return rc == 0

def default_todo(repo):
    """#895: ONE owner to-do item (done check variable:DEPLOY_ENABLED=1; already done = not added). -> add()'s result."""
    import owner_todo as T
    c = T.CM.conf()
    if not c: return "not filed (no ~/.oren/console.json)"
    it = T.build("infra", repo, 815, f"להגדיר {VAR}=1 במאגר התשתית (אחרת אין עלייה לאתר)",
                 ["GitHub ← המאגר ← Settings ← Secrets and variables ← Actions", "Variables ← New repository variable", f"Name: {VAR}  Value: 1"],
                 f"variable:{VAR}=1", slug="deploy-enabled-infra", keep="settings", waits_for="העלייה לאתר, שלא תקרה בלי זה")
    return T.add(c, it, T.Ctx())

def init(infra, game, run=None, todo=None):
    """#815: the starting state: DEPLOY_ENABLED=1 in INFRA (read back), so merging the switch keeps production deploys and PR previews on.
    Refuses when GAME's switch is on or a switch is unreadable (never both on; nothing changed). The login cannot write it -> todo(infra)
    files ONE owner to-do item. -> (exit code, one line)."""
    run = run or default_run
    (a, wa), (b, wb) = read_switch_why(infra, run), (read_switch_why(game, run) if game and game != infra else (False, ""))
    if a is None or b is None:
        for why, note in (("forbidden", "HTTP 403: the login cannot read Actions variables"), ("logged out", "HTTP 401: the login is missing or expired")):
            if why in (wa, wb):             # #1346: a 403 / 401 on Actions variables: never treated as unset/set; the owner sets it (ONE item, de-duplicated by the to-do list)
                repo = infra if wa == why else game
                return 1, f"refused: cannot read the deploy switch of {repo} ({note}); nothing changed; owner to-do item: {(todo or default_todo)(infra)}"
        return 1, "refused: cannot read the deploy switch of both repos; nothing changed"
    if b: return 1, f"refused: {VAR} is on in {game}; {infra} left as it is (move it with --back); nothing changed"
    if a: return 0, f"nothing to do: {VAR}=1 in {infra} (read back)"
    if set_switch(infra, "1", run) and read_switch(infra, run) is True: return 0, f"ok: {VAR}=1 in {infra} (read back)"
    return 1, f"stopped: the login could not write {VAR} in {infra}; owner to-do item: {(todo or default_todo)(infra)}"

def mirror_lag0(src, game):
    """The mirror is at lag 0: GAME main's tree equals INFRA main's game tree, no mirror PR open, not paused."""
    import mirror
    C.git(game, "fetch", "-q", "origin", check=False)
    st = mirror.load()
    return not st["pr"] and not st["paused"] and mirror.tree_of(src, mirror.infra_head(src), True) == mirror.tree_of(game, "origin/main")

def _api(run, path):
    """-> parsed JSON or None (unreadable)."""
    rc, out = run(["gh", "api", path])
    if rc: return None
    try: return json.loads(out)
    except ValueError: return None

def main_head(repo, run):
    d = _api(run, f"repos/{repo}/commits/main")
    return (d or {}).get("sha") if isinstance(d, dict) else None

def tests_green(repo, run):
    """#1372: the newest `tests` push run on main finished green AND is for main's current head. -> '' or why not."""
    head = main_head(repo, run)
    d = _api(run, f"repos/{repo}/actions/workflows/tests.yml/runs?branch=main&event=push&per_page=1")
    if not head or d is None: return f"tests of {repo} could not be read"
    runs = d.get("workflow_runs") or []
    if not runs: return f"no tests run on main in {repo}"
    r = runs[0]
    if r.get("head_sha") != head: return f"tests of {repo} are not green for the current main yet"
    if r.get("status") != "completed" or r.get("conclusion") != "success": return f"tests are not green in {repo} ({r.get('status')}/{r.get('conclusion')})"
    return ""

def _status_of(game, context, run):
    """-> (commit status `context` of GAME's current main or None, readable)."""
    head = main_head(game, run)
    d = _api(run, f"repos/{game}/commits/{head}/status") if head else None
    if d is None: return None, False
    return next((x for x in d.get("statuses") or [] if x.get("context") == context), None), True

def preview_green(game, run):
    """#1372: the last preview comparison = commit status `preview-compare` on GAME's current main (deploy.yml, job preview-main). -> '' or why not."""
    st, read = _status_of(game, "preview-compare", run)
    if not read: return "the preview comparison could not be read"
    if not st: return "no preview comparison for the current main of " + game
    if st.get("state") != "success": return f"the preview comparison is not green ({st.get('state')})"
    return ""

def path_green(game, run):
    """#6803: GAME's current main walked the whole production path of deploy.sh (its ci/deploy_path.py, fake network) = commit status
    `deploy-path` (deploy.yml, job preview-main; the preview deploy itself skips the production-only steps). -> '' or why not."""
    st, read = _status_of(game, "deploy-path", run)
    if not read: return "the production deploy path result could not be read"
    if not st: return f"no production deploy path result for the current main of {game}"
    if st.get("state") != "success": return f"the current main of {game} cannot pass the production deploy path (deploy-path: {st.get('state')})"
    return ""

def deploy_running(repo, run):
    """#1372: a deploy.yml run (deploy, preview-main or the scheduled one) is queued, waiting or in progress. -> '' or why."""
    #4984: a run whose only unfinished job is a background job (voice pregen) is not active: it runs for up to 2 h after every deploy.
    for state in ("in_progress", "queued", "waiting"):
        d = _api(run, f"repos/{repo}/actions/workflows/deploy.yml/runs?status={state}&per_page=20")
        if d is None: return f"deploy runs of {repo} could not be read"
        if not d.get("total_count"): continue
        rs = d.get("workflow_runs")
        if not rs: return f"a deploy.yml run is active in {repo} ({state})"          # no list = cannot tell: active
        for r in rs:
            j = _api(run, f"repos/{repo}/actions/runs/{r.get('id')}/jobs?per_page=100")
            jobs = (j or {}).get("jobs") if isinstance(j, dict) else None
            if not jobs or any(x.get("name") not in BACKGROUND_JOBS and x.get("status") != "completed" for x in jobs):
                return f"a deploy.yml run is active in {repo} ({state})"
    return ""

def preconditions(infra, game, lag0, run):
    """#1372 (#796 part C): every failed precondition, named. [] = the switch may start."""
    bad = []
    if not lag0(): bad.append("the mirror is not at lag 0 (#854)")
    bad += [w for w in (tests_green(infra, run), tests_green(game, run), preview_green(game, run), path_green(game, run), deploy_running(infra, run), deploy_running(game, run),
                        switch_access(infra, run), switch_access(game, run)) if w]     # #5085: a missing write right is named before anything is switched
    return bad

def game_deploy(game, run, runs=None, sleep=time.sleep, clock=time.time):
    """#1372: start the GAME deploy (newest main) and wait until its `deploy` job is green = built, deployed and smoke-checked live.
    Renews the merge hold on every poll (it expires by itself after 15 min). -> (ok, one line)."""
    d = _api(run, f"repos/{game}/actions/workflows/deploy.yml/runs?event=workflow_dispatch&per_page=20")
    if d is None: return False, "could not read the deploy runs of " + game
    before = {r["id"] for r in d.get("workflow_runs") or []}
    rc, out = run(["gh", "api", "-X", "POST", f"repos/{game}/actions/workflows/deploy.yml/dispatches", "-f", "ref=main"])
    if rc: return False, f"the GAME deploy could not be started ({(out or '').strip()[:80]})"
    t0, rid = clock(), None
    while clock() - t0 < DEPLOY_WAIT_S:
        G.set_hold(True, runs)
        if rid is None:
            d = _api(run, f"repos/{game}/actions/workflows/deploy.yml/runs?event=workflow_dispatch&per_page=20")
            new = [r["id"] for r in (d or {}).get("workflow_runs") or [] if r["id"] not in before]
            rid = max(new) if new else None
        j = _api(run, f"repos/{game}/actions/runs/{rid}/jobs?per_page=100") if rid else None
        job = next((x for x in (j or {}).get("jobs") or [] if x.get("name") == "deploy"), None)
        if job and job.get("status") == "completed":
            if job.get("conclusion") == "success": return True, f"the GAME deploy is live (run {rid}: build, deploy and live smoke check green)"
            return False, f"the GAME deploy failed (run {rid}: {job.get('conclusion')})"
        sleep(POLL_S)
    # #1576: a timed-out run is cancelled BEFORE the switch is turned back, or it could still deploy later
    msg = "the GAME deploy timed out (no result after %d min)" % (DEPLOY_WAIT_S // 60)
    if rid is None: return False, msg + "; its run was never seen, so none could be cancelled"
    crc, _ = run(["gh", "api", "-X", "POST", f"repos/{game}/actions/runs/{rid}/cancel"])
    return False, msg + (f"; run {rid} cancelled" if crc == 0 else f"; run {rid} could NOT be cancelled, it may still deploy")

def settle(infra, game, why, run):
    """#1372: a failed GAME deploy -> the state before the switch: GAME off, INFRA on. Never leaves both or (when it can help it) none on.
    -> (exit code, one line) that says which switch is on."""
    if not set_switch(game, "0", run) or read_switch(game, run) is not False:
        return 1, f"{why}; could not turn GAME off: the one switch on stays on in {game}"
    if set_switch(infra, "1", run) and read_switch(infra, run) is True:
        return 1, f"{why}; back to before the switch: deploy on in {infra} only"
    if set_switch(game, "1", run) and read_switch(game, run) is True:       # #1576: read back, like every other write
        return 1, f"{why}; could not turn INFRA on: the one switch on stays on in {game}"
    return 1, f"{why}; could not turn INFRA on and GAME could not be turned back on: no switch on (the state from before the switch was INFRA on): turn the switch on in INFRA, set {VAR}=1 in {infra} by hand"

def flip(infra, game, back=False, lag0=lambda: True, run=None, runs=None, now=None, sleep=time.sleep, clock=time.time, wait_s=0):
    """-> (exit code, one line). frm is switched off first, then to is switched on; forward = preconditions first, the GAME deploy last.
    #4984: wait_s > 0 = while every failed precondition is a passing one (is_wait), hold game-tree merges and look again every POLL_S, up to wait_s."""
    run = run or default_run
    frm, to = (game, infra) if back else (infra, game)
    held = [False]
    def hold(): G.set_hold(True, runs, now); held[0] = True
    try:                                                                  # #4984: any hold set here (the wait or the switch) is released on every return
        if not back:
            bad, t0 = preconditions(infra, game, lag0, run), clock()
            while bad and wait_s and all(is_wait(w) for w in bad) and clock() - t0 < wait_s:
                hold(); print("waiting: " + "; ".join(bad), flush=True); sleep(POLL_S)
                bad = preconditions(infra, game, lag0, run)
            if bad: return 1, "refused: " + "; ".join(bad) + "; nothing changed"
        a, b = read_switch(frm, run), read_switch(to, run)
        if a is None or b is None: return 1, "refused: cannot read the deploy switch of both repos; nothing changed"
        if a and b: return 1, f"refused: {VAR} is on in both repos; turn one off by hand first; nothing changed"
        if b and not a: return 0, f"nothing to do: deploy is already on in {to} only"
        hold()
        if not set_switch(frm, "0", run) or read_switch(frm, run) is not False:
            if a: set_switch(frm, "1", run)
            return 1, f"stopped: could not turn the switch off in {frm}; {to} left off"
        if not set_switch(to, "1", run) or read_switch(to, run) is not True:
            set_switch(to, "0", run)
            if a: set_switch(frm, "1", run)
            return 1, f"stopped: could not turn the switch on in {to}; {frm} is back as it was"
        if back: return 0, f"flipped: deploy on in {to}, off in {frm}"
        ok, line = game_deploy(game, run, runs, sleep, clock)
        if not ok: return settle(infra, game, line, run)
        return 0, f"flipped: deploy on in {to}, off in {frm}; {line}"
    finally:
        if held[0]: G.set_hold(False, runs)

def note_watch(back, rc, line):
    """#1380: a real flip starts the 24 hour watch (cutover_watch.py); the way back stops it. Never fails the flip."""
    if rc != 0 or not line.startswith("flipped"): return
    try:
        import cutover_watch as W
        W.stop() if back else W.start()
    except Exception as e: print(f"24h watch not updated: {e!r}")

def game_checkout():
    """#4984: config `game_checkout` (config.toml + config.local.toml) when it is a folder, else None. Without it --check read 'not at lag 0' by hand."""
    try:
        import localcfg
        g = localcfg.load_file(localcfg.CONFIG).get("game_checkout")
    except Exception: return None
    return g if g and Path(g).is_dir() else None

def raise_switch_gate():
    """#6849: the owner gate of the switch task (three_repos.py step `cutover`): closed and not yet answered -> asked once by the owner-question
    route. Never changes the GO / NO-GO result; a failed read is said in one line."""
    try:
        import runner as R, three_repos
        for k in next(s["issues"] for s in three_repos.STEPS if s["key"] == "cutover"):
            if R.raise_closed_gate(k): print(f"owner gate of #{k} is closed: asked the owner")
    except Exception as e: print(f"owner gate of the switch not read: {type(e).__name__}: {e}")

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--src", default=str(C.ROOT)); ap.add_argument("--game", help="the GAME checkout; default: config `game_checkout` (#4984)")
    ap.add_argument("--back", action="store_true")
    ap.add_argument("--check", action="store_true", help="read-only: every precondition, then GO or NO-GO: <list> (#3364)")
    ap.add_argument("--init", action="store_true", help="DEPLOY_ENABLED=1 in INFRA (the state before the flip), read back")
    a = ap.parse_args(argv)
    import repos
    if not a.game: a.game = game_checkout()
    if a.init:
        rc, line = init(repos.INFRA, repos.GAME); print(line); return rc
    if a.check:
        import go_line, cutover_watch
        if not repos.GAME or repos.GAME == repos.INFRA: print("NO-GO: no GAME repo in config.toml"); return 1
        lag0 = (lambda: mirror_lag0(Path(a.src), Path(a.game))) if a.game else (lambda: False)
        rc = go_line.main_check(repos.INFRA, repos.GAME, lag0, default_run, cutover_watch.run_check)
        raise_switch_gate()      # #6849: a closed owner gate of the switch is asked now, not found at the flip
        return rc
    if not a.game: ap.error("--game DIR is needed for the flip")
    if not repos.GAME or repos.GAME == repos.INFRA: print("refused: no GAME repo in config.toml"); return 1
    if not a.back:                        # #6829: never start a flip GitHub cannot carry to its end; the way back is never held
        import go_line
        why = go_line.github_room()
        if why: print(f"refused: {why}; nothing changed"); return 1
    t0 = time.time()
    rc, line = flip(repos.INFRA, repos.GAME, a.back, lambda: mirror_lag0(Path(a.src), Path(a.game)), wait_s=FLIP_WAIT_S)
    print(f"{line} ({int(time.time() - t0)} s)"); note_watch(a.back, rc, line); return rc

if __name__ == "__main__":
    sys.exit(main())
