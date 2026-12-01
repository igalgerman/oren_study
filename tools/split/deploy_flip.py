#!/usr/bin/env python3
"""#815: the deploy flip is ONE variable change with a guard. DEPLOY_ENABLED=1 may be set in GAME only when the mirror is at lag 0 (#854)
and INFRA's switch is already off. In order: hold game-tree merges (guards.py; released at the end on success AND failure, and it expires
by itself after 15 min) -> INFRA off -> read back -> GAME on -> read back -> release. `--back` is the reverse (GAME off, then INFRA on).
Never both on: on both on it refuses and changes nothing; a failed second step turns the first repo back on (deploy keeps running there).
  python3 tools/split/deploy_flip.py --game DIR [--src DIR] [--back]
  python3 tools/split/deploy_flip.py --init     the starting state, once, BEFORE the switch (#815) is merged: DEPLOY_ENABLED=1 in INFRA,
                                                read back; the App cannot write it -> ONE owner to-do item (#895) with its done check
Repo names come from config.toml (tools/runner/repos.py); gh runs through runner.run (App token, the #783 scrub)."""
import argparse, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C
import guards as G

VAR = "DEPLOY_ENABLED"

def default_run(cmd):
    import runner as R
    return R.run(cmd)

def read_switch(repo, run):
    """-> True (on) | False (off or not set) | None (unreadable)."""
    rc, out = run(["gh", "api", f"repos/{repo}/actions/variables/{VAR}"])
    if rc: return False if "HTTP 404" in (out or "") else None
    try: return str(json.loads(out).get("value", "")).strip() == "1"
    except (ValueError, AttributeError): return None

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
                 f"variable:{VAR}=1", slug="deploy-enabled-infra")
    return T.add(c, it, T.Ctx())

def init(infra, game, run=None, todo=None):
    """#815: the starting state: DEPLOY_ENABLED=1 in INFRA (read back), so merging the switch keeps production deploys and PR previews on.
    Refuses when GAME's switch is on or a switch is unreadable (never both on; nothing changed). The App cannot write it -> todo(infra)
    files ONE owner to-do item. -> (exit code, one line)."""
    run = run or default_run
    a = read_switch(infra, run)
    b = read_switch(game, run) if game and game != infra else False
    if a is None or b is None: return 1, "refused: cannot read the deploy switch of both repos; nothing changed"
    if b: return 1, f"refused: {VAR} is on in {game}; {infra} left as it is (move it with --back); nothing changed"
    if a: return 0, f"nothing to do: {VAR}=1 in {infra} (read back)"
    if set_switch(infra, "1", run) and read_switch(infra, run) is True: return 0, f"ok: {VAR}=1 in {infra} (read back)"
    return 1, f"stopped: the App could not write {VAR} in {infra}; owner to-do item: {(todo or default_todo)(infra)}"

def mirror_lag0(src, game):
    """The mirror is at lag 0: GAME main's tree equals INFRA main's game tree, no mirror PR open, not paused."""
    import mirror
    C.git(game, "fetch", "-q", "origin", check=False)
    st = mirror.load()
    return not st["pr"] and not st["paused"] and mirror.tree_of(src, mirror.infra_head(src), True) == mirror.tree_of(game, "origin/main")

def flip(infra, game, back=False, lag0=lambda: True, run=None, runs=None, now=None):
    """-> (exit code, one line). frm is switched off first, then to is switched on."""
    run = run or default_run
    frm, to = (game, infra) if back else (infra, game)
    if not back and not lag0(): return 1, "refused: the mirror is not at lag 0 (#854); nothing changed"
    a, b = read_switch(frm, run), read_switch(to, run)
    if a is None or b is None: return 1, "refused: cannot read the deploy switch of both repos; nothing changed"
    if a and b: return 1, f"refused: {VAR} is on in both repos; turn one off by hand first; nothing changed"
    if b and not a: return 0, f"nothing to do: deploy is already on in {to} only"
    G.set_hold(True, runs, now)
    try:
        if not set_switch(frm, "0", run) or read_switch(frm, run) is not False:
            if a: set_switch(frm, "1", run)
            return 1, f"stopped: could not turn the switch off in {frm}; {to} left off"
        if not set_switch(to, "1", run) or read_switch(to, run) is not True:
            set_switch(to, "0", run)
            if a: set_switch(frm, "1", run)
            return 1, f"stopped: could not turn the switch on in {to}; {frm} is back as it was"
        return 0, f"flipped: deploy on in {to}, off in {frm}"
    finally:
        G.set_hold(False, runs)

def note_watch(back, rc, line):
    """#1380: a real flip starts the 24 hour watch (cutover_watch.py); the way back stops it. Never fails the flip."""
    if rc != 0 or not line.startswith("flipped"): return
    try:
        import cutover_watch as W
        W.stop() if back else W.start()
    except Exception as e: print(f"24h watch not updated: {e!r}")

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--src", default=str(C.ROOT)); ap.add_argument("--game"); ap.add_argument("--back", action="store_true")
    ap.add_argument("--init", action="store_true", help="DEPLOY_ENABLED=1 in INFRA (the state before the flip), read back")
    a = ap.parse_args(argv)
    import repos
    if a.init:
        rc, line = init(repos.INFRA, repos.GAME); print(line); return rc
    if not a.game: ap.error("--game DIR is needed for the flip")
    if not repos.GAME or repos.GAME == repos.INFRA: print("refused: no GAME repo in config.toml"); return 1
    t0 = time.time()
    rc, line = flip(repos.INFRA, repos.GAME, a.back, lambda: mirror_lag0(Path(a.src), Path(a.game)))
    print(f"{line} ({int(time.time() - t0)} s)"); note_watch(a.back, rc, line); return rc

if __name__ == "__main__":
    sys.exit(main())
