#!/usr/bin/env python3
"""#5327: the PC window after the factory moved away (tools/move/switch.py). Reads the other machine's board and panel data over the same `switch` link
(op `view`, read only) and puts it where this machine's screens read it. It starts no factory work, and it ends by itself after `switch.py back`.
#5510: each round also types here the messages from that machine (tools/move/window.py).
  .runs/board.json, .runs/panel/board.json   the board view (main.js): the other machine's board; `link_down` = its name while it does not answer and its data is old
  .runs/away_view/                           the oren-lanes pane: the other machine's files, and meta.json {to, ok, at = time of that data}
Started by `switch.py to` and, after a restart of this machine, by the heartbeat check (beatcheck.py). By hand: python3 tools/herdr/factory-board/away_view.py --loop"""
import json, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parents[1]
for _d in ("move", "runner"): sys.path.insert(0, str(TOOLS / _d))
import atomic_io, freeze as F, link

VIEW = "away_view"
LOCK = "away_view"       # .runs/away_view.lock: one loop (switch.op_running leaves it out)
EVERY_S = 60             # the other machine writes its board once a minute; the pane there reads at the same rate
PULL_S = 150             # one answer of the other machine: it asks GitHub and its terminal tool (30 + 30 + 60 s at most)
GAP_S = 300              # #5749: a missed fetch marks the link down only when the last data is older than this

def _call(argv, request):
    import switch as S
    return S._call(argv, request, timeout=PULL_S)

def _read(path, default=None):
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError): return default

def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True); atomic_io.write_text(path, text, retries=3)

def _board(runs, b):
    text = json.dumps(b, ensure_ascii=False)
    for p in (runs / "board.json", runs / "panel" / "board.json"): _write(p, text)

def _meta(runs, to, ok, at): _write(runs / VIEW / "meta.json", json.dumps({"to": to, "ok": ok, "at": at}))

def _down(runs, to, now):
    """A short gap (the last data is at most GAP_S old): nothing is written, the screens keep that data and show its age. Older: it stays with its own
    time, marked. Data of this machine from before the move is dropped: it is not the factory's now."""
    old = _read(runs / "board.json")
    if not isinstance(old, dict) or old.get("from_machine") != to: old = {"at": 0, "from_machine": to}
    if old.get("at") and now - old["at"] <= GAP_S: return
    _board(runs, {**old, "link_down": to}); _meta(runs, to, False, old.get("at") or 0)

def _inside(view, name):
    """#5925 a file name from the other machine stays inside the view folder, on Windows too (no backslash, no drive)."""
    if "\\" in name or ":" in name: return False
    return view.resolve() in (view / name).resolve().parents

def pull(runs, cfg, call=_call, clock=time.time):
    """One round -> 'off' (the factory is here: nothing written) | 'ok' | 'down'."""
    runs = Path(runs); to = F.moved(runs)
    if not to: return "off"
    import switch as S      # here: the heartbeat check imports this file and needs none of the move
    me, all_ = link.machines(cfg)
    argv = all_.get(to, {}).get("switch")
    try:
        if not argv: raise S.Unreachable(f"no `switch` command under [machines.{to}]")
        got = S.Remote(to, me, argv, call).do("view")
    except S.Failed as e:
        print(f"away_view: {time.strftime('%H:%M:%S')} {e}", file=sys.stderr, flush=True)
        if not F.moved(runs): return "off"
        _down(runs, to, clock()); return "down"
    if not F.moved(runs): return "off"      # `back` ran while we waited
    files, missing, view = got.get("files") or {}, got.get("missing") or [], runs / VIEW
    if missing: print(f"away_view: {time.strftime('%H:%M:%S')} old copy kept: {', '.join(missing)}", file=sys.stderr, flush=True)      # #5260
    kept = set(files) | set(missing)      # #5749: a file whose command was slow there keeps its last copy here
    for p in [*view.glob("*.json*"), *view.glob("*.toml"), *view.glob("*/where")]:
        if p.name != "meta.json" and p.relative_to(view).as_posix() not in kept: p.unlink(missing_ok=True)
    for name, text in files.items():
        if _inside(view, name): _write(view / name, text)
    try: b = json.loads(got.get("board") or "")
    except ValueError: b = None
    at = b.get("at") if isinstance(b, dict) else None
    if not isinstance(at, (int, float)): _board(runs, {"at": 0, "from_machine": to}); at = 0      # it has no board yet
    else: _board(runs, {**b, "at_local": time.strftime("%H:%M", time.localtime(at)), "from_machine": to})
    _meta(runs, to, True, at)
    return "ok"

def loop(runs, cfg=None, pull_=pull, sleep=time.sleep, after=None):
    import window      # #5510: the server's messages
    while F.moved(runs):
        try:
            now = link.load_cfg() if cfg is None else cfg
            pull_(Path(runs), now); (after or window.while_away)(Path(runs), now)
        except Exception as e: print(f"away_view: {e!r}", file=sys.stderr, flush=True)
        sleep(EVERY_S)

def _spawn(runs):
    import beatcheck, slack_io
    with open(Path(runs) / "away_view.log", "a", encoding="utf-8") as log:
        slack_io.spawn_detached([beatcheck.pythonw(), str(HERE / "away_view.py"), "--loop"], log, cwd=str(TOOLS.parent))

def ensure(runs, cfg=None, spawn=_spawn, alive=None):
    """Start the loop when the factory is away, there is a link to it and no loop runs.
    #5849: the factory's board writer does not run here while it is away, so the installed panel copy is refreshed here (board.view_sync)."""
    to = F.moved(runs)
    if to:
        try:
            import board
            board.view_sync(Path(runs))
        except Exception as e: print(f"away_view: panel view not updated: {e!r}", file=sys.stderr, flush=True)
    if not to or not link.machines(link.load_cfg() if cfg is None else cfg)[1].get(to, {}).get("switch"): return
    try: pid = int((Path(runs) / f"{LOCK}.lock").read_text(encoding="utf-8").split("\n")[0])
    except (OSError, ValueError): pid = 0
    if alive is None:
        import runner; alive = runner.pid_alive
    if not (pid and alive(pid)): spawn(runs)

def main(argv):
    if argv != ["--loop"]: print("usage: python3 tools/herdr/factory-board/away_view.py --loop"); return 2
    import runner as R
    try:
        with R.FileLock(LOCK): loop(R.RUNS)
    except R.Blocked: print("the mirror runs already")
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
