#!/usr/bin/env python3
"""#815: the deploy flip is ONE variable change with a guard. DEPLOY_ENABLED=1 may be set in GAME only when the mirror is at lag 0 (#854)
and INFRA's switch is already off. In order: hold game-tree merges (guards.py; released at the end on success AND failure, and it expires
by itself after 15 min) -> INFRA off -> read back -> GAME on -> read back -> release. `--back` is the reverse (GAME off, then INFRA on).
Never both on: on both on it refuses and changes nothing; a failed second step turns the first repo back on (deploy keeps running there).
  python3 tools/split/deploy_flip.py --game DIR [--src DIR] [--back]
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

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--src", default=str(C.ROOT)); ap.add_argument("--game", required=True); ap.add_argument("--back", action="store_true")
    a = ap.parse_args(argv)
    import repos
    if not repos.GAME or repos.GAME == repos.INFRA: print("refused: no GAME repo in config.toml"); return 1
    t0 = time.time()
    rc, line = flip(repos.INFRA, repos.GAME, a.back, lambda: mirror_lag0(Path(a.src), Path(a.game)))
    print(f"{line} ({int(time.time() - t0)} s)"); return rc

if __name__ == "__main__":
    sys.exit(main())
