#!/usr/bin/env python3
"""#3954 the console of THIS checkout on this computer, with real data, read only. Nothing is deployed and nothing is written to the live console.

  Start:  python3 tools/console/preview.py            then open http://127.0.0.1:8954/console
  Stop:   Ctrl+C in the same window

What it does: builds the console worker from this checkout and serves it on 127.0.0.1 only (preview_server.mjs, needs Node 22).
The data is read from the live console with the READ key of the local console.json (console_mirror.CONF; GET only, the push key is never used).
The hour-by-hour day (project `day`, not pushed by the live computer yet) is built here from the local runner files, the same way the watchdog will push it.
The live console has no wait rows until the new worker is deployed, so what waits (and for what, until when) is computed here too, by the runner's own rule (owner_wait.compute).
Every button that writes is refused ("not saved"). Options: --port N, --runs DIR (the runner state folder)."""
import argparse, json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

CON = Path(__file__).resolve().parent
NOWIN = 0x08000000 if os.name == "nt" else 0      # CREATE_NO_WINDOW: no console window flashes (#284, #2007)
RUNNER = CON.parent / "runner"

def main_checkout():
    """the folder of the main checkout: the runner state and the local config live there, also when this is a git worktree."""
    try:
        d = subprocess.run(["git", "-C", str(CON), "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20, creationflags=NOWIN).stdout.strip()
        if d: return Path(d).parent
    except (OSError, subprocess.SubprocessError): pass
    return CON.parents[1]

def data():
    """stdin = {"todos": the open to-do rows of the live console or null, "cards": the keys of its open cards} -> stdout = {"day": the `day` push body, "waits": {repo|key: {on, when}}}. Reads local files only."""
    sys.path.insert(0, str(RUNNER))
    import localcfg
    local = main_checkout() / "tools" / "runner" / localcfg.LOCAL      # the owner's untracked overrides: in the main checkout, not in a worktree
    if local.exists():
        read = localcfg.load_file
        localcfg.load_file = lambda path: localcfg.merge(read(path), localcfg._read(local))
    import console_day as D, ghcache, owner_todo, owner_wait, runner as R, stats
    now = time.time()
    req = json.load(sys.stdin)
    rows = req.get("todos")
    todos = None if rows is None else owner_todo._open_of(rows, now)
    # the watchdog builds right after it wrote the lane line; here, built at any moment, the board is read as of that lane line (else it counts "can start" by a looser rule)
    at = D.BD._raw(R.RUNS, "working.json").get("at")
    b, ledger = D.snapshot(R.RUNS, at + 1 if isinstance(at, (int, float)) and 0 < now - at < D.B.LOOP_STALE_S else now, R.pid_alive)
    gh = D.B._src(R.RUNS, "gh_cache.json", now, max_age=D.B.LOOP_STALE_S)
    body = D.payload(ghcache.REPO, D.build(R.RUNS, now, b, gh, todos, ledger))
    waits = owner_wait.compute(rows or [], req.get("cards") or [], owner_wait._read(R.RUNS / "gh_cache.json"), stats.read_events(R.RUNS / stats.LOG.name),
                               owner_wait._read(R.RUNS / owner_wait.FILE), now, ghcache.REPO, prev=owner_wait.saved(R.RUNS))      # compute only: nothing is saved; another repo's issue keeps the last list's line
    sys.stdout.write(json.dumps({"day": body, "waits": {v["repo"] + "|" + k: {"on": v["on"], "when": v["when"]} for k, v in waits.items()}}, ensure_ascii=False))

def serve(port, runs):
    node = shutil.which("node")
    if not node: sys.exit("preview: Node is not installed")
    with tempfile.TemporaryDirectory(prefix="console-preview-") as tmp:
        worker = Path(tmp) / "_worker.mjs"
        subprocess.run([sys.executable, str(CON / "make_console_worker.py")], env={**os.environ, "CONSOLE_WORKER_OUT": str(worker)}, check=True, stdout=subprocess.DEVNULL, creationflags=NOWIN)
        sys.path.insert(0, str(RUNNER))
        import console_mirror as M                                   # where the local config is and which user agent the live console accepts
        env = {**os.environ, "PREVIEW_CONF": str(M.CONF), "PREVIEW_UA": M.UA, "PYTHONUTF8": "1", "RUNNER_RUNS": str(runs), "PREVIEW_WORKER": str(worker), "PREVIEW_PYTHON": sys.executable,
               "PREVIEW_DATA": str(Path(__file__).resolve()), "PREVIEW_PORT": str(port)}
        try: return subprocess.call([node, "--no-warnings", str(CON / "preview_server.mjs")], env=env, stdout=sys.stdout, stderr=sys.stderr, creationflags=NOWIN)      # no console window; its lines still come here
        except KeyboardInterrupt: return 0

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8954)
    ap.add_argument("--runs", help="the runner state folder (default: tools/runner/.runs of the main checkout)")
    ap.add_argument("--data", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.data: data()
    else:
        runs = Path(a.runs or os.environ.get("RUNNER_RUNS") or main_checkout() / "tools" / "runner" / ".runs")
        sys.exit(serve(a.port, runs))
