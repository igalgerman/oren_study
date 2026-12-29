#!/usr/bin/env python3
"""#854: the mirror. GAME follows INFRA main as ONE auto-merging PR per tick (no AI, no freeze, no new secret).
  mirror.py --tick  [--src DIR --game DIR]   one pass (the watchdog calls tick(); gh goes through runner.run = App token)
  mirror.py --status                         last mirrored INFRA commit, commits behind, tree hash equal? ("lag 0")
  mirror.py --resume                         clear a pause (after the conflict / verify hit was fixed)
  mirror.py --stop                           end the mirror cleanly (#796 part C)
How: the delta of the allowlisted paths (#814, common.is_game_path) from the last mirrored INFRA commit L to INFRA main H is applied to
GAME main as a PATCH (never an overwrite), so a commit made directly in GAME survives. The PR is made by the neutral author, titled and
described with the INFRA commit range only, labelled `mirror`, and auto-merges when `tests` is green. A catch-up PR (changes older than 24 h) is
opened with auto-merge OFF and waits for a review and a merge by hand (#6495).
The last mirrored INFRA commit lives in GAME itself: the file `.mirror-state` (changed by the mirror PR, so it survives squash and restarts);
before the first mirror PR the `Synced-From:` trailer of the first import (export.py) counts.
State of the mirror process (pause, open PR, lag clock): RUNS/mirror.json. An idle tick makes no GitHub API call (it fetches GAME and compares file modes, #2064)
(INFRA main is the local checkout, fast-forwarded by the main sync); an open mirror PR is checked against GAME main.
A conflict or a verify hit pauses the mirror with ONE action line (commit, reason, path and count only, never text; #3780): it starts with ACTION and the
watchdog raises it as the instant rule MIRROR-PAUSED (rule_of); the lag alarm of a paused mirror is the same kind of line.
While #796 is open and not ended with --stop, a copy that is off (no `game_checkout`, paused) or more than 24 h behind is the alarm MIRROR-OFF (off_alarm, #6495)."""
import argparse, json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C
import export as E
import guards as G
import merge as MG

STATE_FILE = ".mirror-state"          # in GAME: the last mirrored INFRA sha
LABEL = "mirror"
LAG_ALARM_MIN = 30
DAY_S = 86400
ACTION = "MIRROR ACTION:"             # #3780: the first words of a line the orchestrator must act on (a pause, the lag of a paused mirror)
FIX = "Do: fix it in GAME (or in INFRA), then run `python3 tools/split/mirror.py --resume`."
IDLE_FETCH_S = 300                    # #2450: nothing changed in INFRA -> re-check GAME at most this often

def runs_dir(): return G.runs_dir()
def state_path(): return runs_dir() / "mirror.json"

def load():
    try: d = json.loads(state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    return {"seen": d.get("seen", ""), "pr": d.get("pr"), "paused": d.get("paused", ""), "stopped": bool(d.get("stopped")),
            "behind_since": d.get("behind_since"), "lag_alarmed": bool(d.get("lag_alarmed")), "lag_alarm_at": d.get("lag_alarm_at", 0), "rerun": d.get("rerun"), "review_pr": d.get("review_pr"), "red": d.get("red", ""), "fetched": d.get("fetched", 0), "pauses": int(d.get("pauses") or 0)}

def save(st):
    runs_dir().mkdir(parents=True, exist_ok=True)
    state_path().write_text(json.dumps(st), encoding="utf-8")

def default_run(cmd, input=None):
    import runner as R
    return R.run(cmd, input=input)

def default_rerun(run_id, repo):
    """#3456: rerun the failed jobs of one run through runner.rerun_failed (the owner's login; the App token is refused). -> (rc, out)."""
    import runner as R
    return R.rerun_failed(run_id, repo)

# ---------- reading the two trees ----------
def infra_head(src): return C.git(src, "rev-parse", "main")[1].strip()

def last_mirrored(game, ref="origin/main"):
    """INFRA sha GAME has: the `.mirror-state` file, else the first import's Synced-From trailer, else ''."""
    rc, out = C.git(game, "show", f"{ref}:{STATE_FILE}", check=False)
    if rc == 0 and re.fullmatch(r"[0-9a-f]{7,40}", out.strip()): return out.strip()
    return E.last_sync(game, ref)[1] or ""

def delta_paths(src, base, head):
    """INFRA paths of the allowlist that changed between base and head."""
    out = C.git(src, "diff", "--name-only", "--no-renames", base, head)[1].splitlines()
    return sorted(p for p in out if C.to_game(p))

def delta_patch(src, base, head, paths):
    """The delta as a patch with GAME paths (the files of C.RENAMED, e.g. the game CLAUDE.md, come from their INFRA source)."""
    raw = subprocess.run(["git", "-C", str(src), "diff", "--binary", "--no-renames", base, head, "--", *paths], capture_output=True, check=True, creationflags=C.NOWIN).stdout
    if not any(k.encode() in raw for k in C.RENAMED): return raw
    out = []
    for line in raw.split(b"\n"):
        if line.startswith((b"diff --git ", b"--- ", b"+++ ")):
            for k, v in C.RENAMED.items(): line = line.replace(k.encode(), v.encode())
        out.append(line)
    return b"\n".join(out)

def modes_of(repo, ref, to_game=False):
    """{game path: git mode} of the tree at `ref` (INFRA paths mapped to GAME paths, only allow-listed ones)."""
    d = {}
    for l in C.git(repo, "ls-tree", "-r", ref)[1].splitlines():
        meta, _, p = l.partition("\t"); g = C.to_game(p) if to_game else p
        if g: d[g] = meta.split()[0]
    return d

def drift_paths(src, game, head):
    """#2050/#2064: GAME paths whose exec bit differs from INFRA main, both ways (only files both trees have: a file missing in GAME is no mode drift)."""
    i, g = modes_of(src, head, True), modes_of(game, "origin/main")
    return sorted(p for p in i.keys() & g.keys() if (i[p] == "100755") != (g[p] == "100755"))

def empty_tree(src):
    """git's empty tree, written into the repo when it is not there yet (`git diff` cannot name an object that is not stored): a diff from it adds a file whole."""
    return subprocess.run(["git", "-C", str(src), "hash-object", "-w", "-t", "tree", "--stdin"], input=b"", capture_output=True, check=True, creationflags=C.NOWIN).stdout.decode().strip()

def new_paths(src, game, head):
    """#3811: INFRA paths of the allowlist that GAME main has never had: a file newly added to GAME_FILES (or moved into a game folder) has no content change
    since the last mirrored commit, so no delta names it. A file GAME once had and deleted on purpose is not new (its history shows it) and stays deleted."""
    have = set(C.git(game, "ls-tree", "-r", "--name-only", "origin/main")[1].splitlines())
    out = []
    for p in C.git(src, "ls-tree", "-r", "--name-only", head)[1].splitlines():
        g = C.to_game(p)
        if g and g not in have and not C.git(game, "log", "-1", "--format=%H", "origin/main", "--", g, check=False)[1].strip(): out.append(p)
    return sorted(out)

def tree_of(repo, ref, to_game=False):
    """{game path: blob sha} of the exported tree at `ref` (GAME: everything but the state file)."""
    out = C.git(repo, "ls-tree", "-r", ref)[1].splitlines(); d = {}
    for l in out:
        meta, _, p = l.partition("\t"); blob = meta.split()[2]
        if to_game:
            g = C.to_game(p)
            if g: d[g] = blob
        elif p != STATE_FILE: d[p] = blob
    return d

def behind(src, last, head):
    if not last: return -1
    return int(C.git(src, "rev-list", "--count", f"{last}..{head}", check=False)[1].strip() or 0)

def status_lines(src, game):
    last = last_mirrored(game); head = infra_head(src)
    if not last: return ["mirror: GAME has no mirrored INFRA commit yet (first import first: export.py --sync)"]
    n = behind(src, last, head)
    eq = tree_of(src, head, True) == tree_of(game, "origin/main")
    st = load()
    flags = (" PAUSED: " + st["paused"] if st["paused"] else "") + (" STOPPED" if st["stopped"] else "") + (f" PR #{st['pr']} open" if st["pr"] else "")
    return [f"mirror: GAME has INFRA {last[:12]}, {n} INFRA commits behind (INFRA main {head[:12]})",
            "mirror: game tree equals INFRA main: " + ("yes (lag 0)" if eq else "no") + flags]

# ---------- one pass ----------
def rule_of(text):
    """#3780: the alarm rule of a mirror line: an action line (pause, lag of a paused mirror) is the instant MIRROR-PAUSED, anything else stays MIRROR."""
    return "MIRROR-PAUSED" if str(text or "").startswith(ACTION) else "MIRROR"

def first_error(stderr):
    """#3780: the first line of git's stderr, only when it is `error: ...` or `fatal: ...` (path and reason; git prints file text only on later lines), cut short. -> '' when none."""
    line = (stderr or b"").decode("utf-8", "replace").strip().splitlines()[:1]
    line = line[0].strip() if line else ""
    return line[:160] if re.match(r"(error|fatal): ", line) and "while searching" not in line else ""

def pause(st, why, say, key):
    st["pauses"] = st.get("pauses", 0) + 1                        # the number makes a new pause after a resume a new line for the alarm dedupe
    st["paused"] = why; save(st)
    say(f"{ACTION} paused at INFRA {key}: {why}. {FIX} (pause #{st['pauses']})")

def tick(src, game, run=None, say=print, game_repo=E.GAME_REPO, now=None, rerun=None):
    """-> short text of what happened. Never raises for a GitHub or git problem it can name; never pushes main."""
    run = run or default_run; now = now or time.time()
    rerun = rerun or (lambda rid: default_rerun(rid, game_repo))
    src, game = Path(src), Path(game)
    st = load()
    if st["stopped"]: return "stopped"
    head = infra_head(src)
    if st["pr"]:                                                  # one PR in flight
        rc, out = run(["gh", "pr", "view", str(st["pr"]), "--repo", game_repo, "--json", "state,autoMergeRequest,files,statusCheckRollup"])
        if rc: return f"cannot read PR #{st['pr']} ({out[:80]})"
        d = json.loads(out) if out.strip().startswith("{") else {}
        s = d.get("state") or ""
        replaced = False
        if s == "OPEN":
            gh = mirror_gh(run, game_repo)
            if MG.stale_ci_refusal(d, gh, game_repo):
                if d.get("autoMergeRequest") and (err := MG.disarm(st["pr"], gh)):
                    MG.alarm(f"mirror PR #{st['pr']}: {err}", st["pr"], gh)
                    return f"PR #{st['pr']} stale CI: waiting to disarm auto-merge"
                reason = "CI is stale against GAME main"
            else:
                red = red_checks(d.get("statusCheckRollup"))
                st["red"] = ", ".join(n for n, _ in red); save(st)
                if red and st["rerun"] != st["pr"]:                   # #3362: a red check gets ONE rerun
                    bad = [(rid, out) for rid in sorted({r for _, r in red if r}) for rc, out in [rerun(rid)] if rc]
                    if bad:                                           # #3456: a refused rerun is not 'still red'; it is not counted, so the next tick tries again
                        say(f"MIRROR PR #{st['pr']}: rerun failed for run {bad[0][0]} ({(bad[0][1] or '')[:60]}); will retry")
                        return lag_check(st, say, now) or f"PR #{st['pr']} has a red check ({st['red']}): rerun failed"
                    st["rerun"] = st["pr"]; save(st)
                    return lag_check(st, say, now) or f"PR #{st['pr']} has a red check ({st['red']}): rerun once"
                if not red:
                    if st["review_pr"] == st["pr"]: note = " (auto-merge off: waits for a review)"   # #6495
                    else: note = "" if d.get("autoMergeRequest") else arm_auto_merge(st["pr"], run, game_repo)   # #2273: re-armed on every tick until GitHub shows it armed
                    return lag_check(st, say, now) or f"PR #{st['pr']} still open{note}"
                reason = f"{st['red']} still red after one rerun"
            # Rebuild the patch from the updated GAME main so the replacement gets fresh CI.
            rc, out = run(["gh", "pr", "close", str(st["pr"]), "--repo", game_repo, "--delete-branch",
                           "--comment", f"Mirror: {reason}. Replacing with a fresh mirror PR."])
            if rc: return f"cannot replace PR #{st['pr']} ({out[:80]})"
            say(f"MIRROR PR #{st['pr']} closed: {reason}; opening a new one")
            replaced = True
        pr = st["pr"]; st.update(pr=None, seen="", rerun=None, red="")
        if s == "MERGED": st.update(behind_since=None, lag_alarmed=False)   # a merge ends the episode: back-to-back PRs must not add up to a false lag alarm
        if s != "MERGED" and not replaced: save(st); return pause(st, f"PR #{pr} was closed without merging", say, head[:12]) or "paused"
        save(st)
    if st["paused"]: return lag_check(st, say, now) or "paused"
    if st["seen"] == head and not st["behind_since"] and now - st["fetched"] < IDLE_FETCH_S: return "nothing to mirror"   # #2450: idle tick = no fetch; GAME is fetched at most every 5 min
    C.set_identity(game)
    C.git(game, "fetch", "-q", "origin")                          # git only, no GitHub API call
    st["fetched"] = now; save(st)
    if st["seen"] == head and not st["behind_since"] and not drift_paths(src, game, head) and not new_paths(src, game, head): return "nothing to mirror"   # #2064: drift is checked on every tick; #3811: so is a file GAME never had
    last = last_mirrored(game)
    if not last: st["seen"] = ""; save(st); return "GAME has no first import yet"
    paths = delta_paths(src, last, head)
    fresh = new_paths(src, game, head)                            # #3811: files GAME has never had, added whole (not as a delta from `last`)
    paths = sorted(set(paths) | set(fresh))
    drift = drift_paths(src, game, head)
    if not paths and not drift:                                # #2050: an exec-bit-only difference (drift) still opens a PR
        st.pop("drift", None)
        st.update(seen=head, behind_since=None, lag_alarmed=False); save(st)
        return "no allowlisted change"
    if not st["behind_since"]: st["behind_since"] = now
    st["seen"] = head; save(st)
    return open_mirror_pr(st, src, game, last, head, paths, run, say, game_repo, now, fresh)

def open_mirror_pr(st, src, game, last, head, paths, run, say, game_repo, now, fresh=()):
    """#3457: the branch is built in a temporary worktree of the game checkout, so that checkout is never dirty or detached."""
    br = f"mirror/{head[:12]}"
    # a replaced PR for the same head finds its branch already on the remote: new commit, same name = rejected push (flaky in CI)
    def taken(name): return bool(C.git(game, "ls-remote", "--heads", "origin", name, check=False)[1].strip())
    if taken(br):
        base, n = f"{br}-{int(now)}", 1                           # #4568: same head, same second: count up until the name is free
        br = base
        while taken(br): n += 1; br = f"{base}-{n}"
    C.guard_branch(br)
    wt = Path(tempfile.mkdtemp(prefix="mirror-wt-")) / "game"
    C.git(game, "worktree", "prune", check=False)
    C.git(game, "branch", "-qD", br, check=False)
    C.git(game, "worktree", "add", "-q", "-B", br, str(wt), "origin/main")
    try: return _build_pr(st, src, wt, last, head, paths, run, say, game_repo, now, br, fresh)
    finally:
        C.git(game, "worktree", "remove", "--force", str(wt), check=False); shutil.rmtree(wt.parent, ignore_errors=True)
        C.git(game, "worktree", "prune", check=False); C.git(game, "branch", "-qD", br, check=False)

def _build_pr(st, src, game, last, head, paths, run, say, game_repo, now, br, fresh=()):
    old = [p for p in paths if p not in fresh]
    patch = (delta_patch(src, last, head, old) if old else b"") + (delta_patch(src, empty_tree(src), head, list(fresh)) if fresh else b"")   # #3811: a new file is added whole
    def leave(): pass                                             # the caller removes the worktree and the branch
    ap = subprocess.run(["git", "-C", str(game), "apply", "--index", "-"], input=patch, capture_output=True, creationflags=C.NOWIN) if patch else None
    if ap is not None and ap.returncode:
        err = first_error(ap.stderr)                              # #3780: read before the reset; path and reason only
        subprocess.run(["git", "-C", str(game), "reset", "-q", "--hard"], capture_output=True, creationflags=C.NOWIN)
        leave()
        pause(st, f"INFRA {head[:12]} does not apply on GAME main ({len(paths)} files)" + (f"; git: {err}" if err else ""), say, head[:12]); return "paused: conflict"
    C.apply_exec(game, C.exec_paths(src, head))                   # #2050: modes come from the INFRA tree, not from the disk
    ex = C.exec_paths(src, head)
    for p in drift_paths(src, game, head):                        # #2064: a bit GAME has and INFRA lacks is cleared too
        if p not in ex: C.git(game, "update-index", "--chmod=-x", "--", p)
    changed = C.git(game, "diff", "--cached", "--name-only")[1].splitlines()
    tmp = Path(tempfile.mkdtemp(prefix="mirror-verify-"))
    try:
        for p in changed:
            f = game / p
            if f.is_file(): (tmp / p).parent.mkdir(parents=True, exist_ok=True); (tmp / p).write_bytes(f.read_bytes())
        bad = C.verify_tree(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if bad:
        subprocess.run(["git", "-C", str(game), "reset", "-q", "--hard"], capture_output=True, creationflags=C.NOWIN); leave()
        pause(st, f"verify hit in {len(bad)} place(s): " + "; ".join(b.rsplit(" (", 1)[0] for b in bad[:3]) + " (paths only)", say, head[:12]); return "paused: verify"
    (game / STATE_FILE).write_text(head + "\n", encoding="utf-8", newline="\n")
    C.git(game, "add", STATE_FILE)
    rng = f"{last[:12]}..{head[:12]}"
    n = behind(src, last, head)
    title = f"Mirror INFRA {rng}"
    body = f"Mirror of INFRA commits {rng} ({n} commits, {len(changed)} files changed).\n\n{E.TRAILER}{head}"
    C.commit(game, f"{title}\n\n{E.TRAILER}{head}")
    E.RUN = run                                                   # export.open_pr / push use the same gh
    E.push(game, br, force=True)   # same head rebuilt on a retry: the old mirror branch is stale
    url = E.open_pr(game_repo, title, br, "main", body)
    leave()
    m = re.search(r"/pull/(\d+)", url or "") or re.search(r"(\d+)\s*$", url or "")
    if not m: pause(st, "PR opened but its number is unknown: " + (url or "")[:80], say, head[:12]); return "paused: no pr number"
    catch_up = older_than_a_day(src, last, head, paths, now)      # #6495: days of changes into a public repo are read by someone before they merge
    num = int(m[1]); st.update(pr=num, review_pr=num if catch_up else None); save(st)
    run(["gh", "api", f"repos/{game_repo}/issues/{num}/labels", "-f", f"labels[]={LABEL}"])
    if catch_up: say(f"{ACTION} PR #{num} in {game_repo} copies more than 24 h of changes: auto-merge is off. Do: a full review (private-content check included), then merge it by hand.")
    else: arm_auto_merge(num, run, game_repo)                     # a refused call is not lost: the next tick sees no autoMergeRequest and re-arms
    return f"mirror PR #{num} for {rng}"

def mirror_gh(run, repo):
    def gh(*args):
        return run(["gh", *args, *(["--repo", repo] if args[0] == "pr" else [])])
    return gh


def arm_auto_merge(num, run, game_repo):
    """#2273: arm auto-merge and check the result. The next tick retries a refusal."""
    try:
        rc, out = MG.checked_merge(num, mirror_gh(run, game_repo), auto=True, repo=game_repo)
    except MG.StaleCI as e:
        rc, out = 1, str(e)
    return "" if not rc else f" (auto-merge arm refused: {(out or '')[:60]}; retry next tick)"

def red_checks(rollup):
    """#3362: [(check name, run id)] of the finished-red checks of a PR (a pending rerun is not red)."""
    out = []
    for c in rollup or []:
        if (c.get("conclusion") or "").upper() in ("FAILURE", "TIMED_OUT", "STARTUP_FAILURE") or (c.get("state") or "").upper() in ("FAILURE", "ERROR"):
            m = re.search(r"/actions/runs/(\d+)", c.get("detailsUrl") or c.get("targetUrl") or "")
            out.append((c.get("name") or c.get("context") or "check", m[1] if m else ""))
    return out

def lag_check(st, say, now):
    """ONE alarm per episode when the lag is over 30 min, whatever the cause (#2273); behind for over 24 h it repeats once a day and names the red check (#3362). -> '' (keeps the caller's text)."""
    if not st["behind_since"]: return ""
    late = now - st["behind_since"] > LAG_ALARM_MIN * 60
    daily = st["lag_alarmed"] and now - st["behind_since"] > DAY_S and now - (st.get("lag_alarm_at") or 0) >= DAY_S
    if late and (not st["lag_alarmed"] or daily):
        st["lag_alarmed"] = True; st["lag_alarm_at"] = now; save(st)
        why = (f": mirror PR #{st['pr']} " + ("waits for a review (auto-merge off)" if st["review_pr"] == st["pr"] else "is open and stuck") +(f", red check: {st['red']}" if st.get("red") else "")) if st["pr"] and not st["paused"] else " with no mirror PR open or the mirror paused"
        if st["paused"]: say(f"{ACTION} lag over {LAG_ALARM_MIN} min with the mirror paused ({st['paused'][:120]}). {FIX} (pause #{st.get('pauses', 0)})" + (" (daily repeat)" if daily else ""))   # #3780: an action line
        else: say(f"MIRROR lag over {LAG_ALARM_MIN} min" + why + (" (daily repeat)" if daily else ""))
    return ""

def older_than_a_day(src, last, head, paths, now):
    """#6495: is the oldest INFRA commit in last..head that touches `paths` older than 24 h?"""
    times = C.git(src, "log", "--first-parent", "--format=%ct", f"{last}..{head}", "--", *paths)[1].split()
    return bool(times) and now - min(map(int, times)) > DAY_S

def off_reason(src, game, st, now):
    """#6495: why the copy does not work: off (no `game_checkout`, no checkout there, paused) or more than 24 h behind; '' = fine. git only, no fetch."""
    if not game: return "game_checkout is not set. Do: owner to-do item, one command the owner runs: python3 tools/owner_scripts/796_game_checkout.py (--check first; agents' gate refuses it: owner-only)"
    if not (Path(game) / ".git").exists(): return "the game_checkout folder is missing or not a git repo. Do: fix game_checkout in tools/runner/config.local.toml"
    if st["paused"]: return f"paused: {st['paused'][:120]}. {FIX}"
    try:
        last, head = last_mirrored(game), infra_head(src)
        if not last: return "GAME has no first import. Do: python3 tools/split/export.py --sync"
        paths = delta_paths(src, last, head)
        if not paths: return ""
        if older_than_a_day(src, last, head, paths, now): return "more than 24 hours behind INFRA main. Do: python3 tools/split/mirror.py --status --game <game_checkout>"
    except (OSError, subprocess.SubprocessError, RuntimeError, AssertionError) as e:
        return f"its state cannot be read ({type(e).__name__}). Do: python3 tools/split/mirror.py --status --game <game_checkout>"
    return ""

def off_alarm(src, game, issue_open, say, now=None):
    """#6495: one line while the copy is off or far behind, unless it was ended with --stop or #796 is closed (`issue_open()`, asked only when there is something to say)."""
    st = load()
    why = "" if st["stopped"] else off_reason(src, game, st, now or time.time())
    if why and issue_open(): say(f"MIRROR the copy to the game repo does not run (#796): {why}")

def resume():
    st = load(); st.update(paused="", seen="", lag_alarmed=False); save(st)

def stop():
    st = load(); st["stopped"] = True; save(st)
    return f"mirror stopped" + (f"; mirror PR #{st['pr']} is still open (it auto-merges or close it)" if st["pr"] else "")

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    for f in ("tick", "status", "resume", "stop"): g.add_argument("--" + f, action="store_true")
    ap.add_argument("--src", default=str(C.ROOT)); ap.add_argument("--game"); ap.add_argument("--game-repo", default=E.GAME_REPO)
    a = ap.parse_args(argv)
    if a.resume: resume(); print("mirror resumed"); return 0
    if a.stop: print(stop()); return 0
    if not a.game: ap.error("--game DIR is required")
    if a.status:
        C.git(a.game, "fetch", "-q", "origin", check=False)
        print("\n".join(status_lines(a.src, a.game))); return 0
    print(tick(a.src, a.game, game_repo=a.game_repo)); return 0

if __name__ == "__main__":
    sys.exit(main())
