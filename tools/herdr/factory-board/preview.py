"""#3954: the owner reviews the redesigned panel live BEFORE the merge, and can go back with one command.
  python preview.py on  [--runs DIR]   back up the installed panel, install this folder's view, start the writer (every minute)
  python preview.py off                stop the writer and put the old panel back
  python preview.py status             what is installed and how old the preview data is
The preview reads its OWN data file (<runs>/panel-preview/), written by THIS folder's board.py from the live runner files, so the watchdog (which keeps
the installed panel equal to the main branch only while it reads the runner's board.json) leaves it alone. A stopped writer shows on the panel itself as old data (with the command to start it again). The writer is a plain process: a PC restart ends it, so run `on` again after one (#4055)."""
import json, os, re, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILES = ("main.js", "board.js", "mod.json", "icon-cloud.svg", "icon-local.svg")   # + the place icons (owner 21 Dec)
EVERY_S, TODO_EVERY_S = 60, 120
LOCK_S, OFF_WAIT_S = 120, 30      # a data round holds once.lock; `off` waits for it (at most OFF_WAIT_S) before it puts the old panel back; a lock older than LOCK_S is a dead round's

def app_mod(): return Path(os.environ.get("HERDR_APP_HOME") or Path(os.environ.get("USERPROFILE") or Path.home()) / ".config" / "herdr-app") / "mods" / "factory-board"

def no_window(): return 0x08000000 if os.name == "nt" else 0   # no console window (#2007)

def main_runs():
    """The live runner's folder: the main checkout of this repo (a worktree has none of its own)."""
    out = subprocess.run(["git", "-C", str(HERE), "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True, encoding="utf-8", creationflags=no_window()).stdout.strip()
    return Path(out).parent / "tools" / "runner" / ".runs"

def installed_board(mod):
    m = re.search(r'^const BOARD = "(.*)";$', (mod / "main.js").read_text(encoding="utf-8").replace("\r\n", "\n"), re.M)
    return m[1] if m else ""

def is_preview(path): return "/panel-preview/" in str(path).replace("\\", "/")

def view_files(board_path):
    main = (HERE / "main.js").read_text(encoding="utf-8").replace("\r\n", "\n").replace('const BOARD = "__BOARD_JSON__";', f'const BOARD = "{board_path}";', 1)
    return {"main.js": main, **{n: (HERE / n).read_text(encoding="utf-8").replace("\r\n", "\n") for n in FILES[1:]}}

def todos(out):
    """The open to-do rows with their issue and steps (read only, at most every 2 min). After the merge the watchdog keeps these itself. None = not read."""
    f = out / "todos.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        if time.time() - d["at"] < TODO_EVERY_S: return d["todos"]
    except (OSError, ValueError, KeyError): pass
    try:
        import console_mirror as CM, modcache, owner_todo as T
        c = CM.conf()
        items = T.fetch(c) if c else None
        if items is None: return None
        rows = modcache.todos_of(T._open_of(items, time.time()))
        f.write_text(json.dumps({"at": time.time(), "todos": rows}), encoding="utf-8")
        return rows
    except Exception as e: print(f"preview: to-do list not read ({e!r})"); return None

def waits(runs, rows, B):
    """What waits (the watchdog keeps this file itself after the merge)."""
    if rows is None: return
    try:
        import console_mirror as CM, owner_wait as W
        m = B._raw(runs, "inspector_mod.json") or {}
        cards = [q["key"] for q in (m.get("data") or m).get("console_qs") or [] if isinstance(q, dict) and q.get("key")]
        W.update(rows, cards, CM.R.REPO, runs, time.time())
    except Exception as e: print(f"preview: waits not computed ({e!r})")

def locked(out):
    """True while a data round runs (once.lock younger than LOCK_S)."""
    try: return time.time() - (out / "once.lock").stat().st_mtime < LOCK_S
    except OSError: return False

def once(runs):
    """One data write (a new process each minute, so a code change applies by itself). It holds once.lock, so `off` never puts the old panel back while a round still writes the preview view files (review note of PR 3984)."""
    out = runs / "panel-preview"; (out / "panel").mkdir(parents=True, exist_ok=True)
    if locked(out): return      # another round is writing: this one is not needed
    (out / "once.lock").write_text(str(os.getpid()), encoding="utf-8")
    try: _once(runs, out)
    finally: (out / "once.lock").unlink(missing_ok=True)

def _once(runs, out):
    os.environ["RUNNER_RUNS"] = str(runs)
    sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1] / "runner"))
    import localcfg
    os.environ.setdefault("OREN_CREDIT_CONFIG", str(runs.parent / localcfg.CONFIG.name))   # the live config and its local file
    import board as B, runner
    read = lambda n: json.loads((out / n).read_text(encoding="utf-8"))
    try: old = read("board.json")
    except (OSError, ValueError): old = {}
    try: done = read("area_done.json")
    except (OSError, ValueError): done = None
    rows = todos(out)
    waits(runs, rows, B)
    b = B.build(runs, None, runner.pid_alive, None, old.get("health"), old.get("tiles"), done, rows)
    done = b.pop("area_done", None)
    if done is not None: (out / "area_done.json").write_text(json.dumps(done), encoding="utf-8")
    body = json.dumps(B._strip(runs, B._name_gap(out / "board.json", b)), ensure_ascii=False)
    for p in (out / "board.json", out / "panel" / "board.json"):
        tmp = p.with_suffix(".tmp"); tmp.write_text(body, encoding="utf-8"); os.replace(tmp, p)
    mod = app_mod()   # a later change of this folder's view reaches the installed preview (only while the preview is installed)
    if not (out / "stop").exists() and (mod / "main.js").is_file() and is_preview(installed_board(mod)):      # `off` wrote stop: the view files are never written again
        for n, text in view_files((out / "panel" / "board.json").as_posix()).items():
            if not (mod / n).is_file() or (mod / n).read_text(encoding="utf-8").replace("\r\n", "\n") != text: (mod / n).write_text(text, encoding="utf-8")

def superseded(out):
    """One writer only: the newest loop owns writer.pid, an older one sees another number there and ends by itself (25 of them once ran side by side)."""
    try: pid = (out / "writer.pid").read_text(encoding="utf-8").strip()
    except OSError: return False
    return bool(pid) and pid != str(os.getpid())

def still_preview(mod):
    """The preview stays installed unless the panel file can be READ and reads another folder. An unreadable file (herdr rewrites its mod folder at a restart) is not 'gone' (#4055)."""
    try: return is_preview(installed_board(mod))
    except OSError: return True

def loop(runs):
    """One round per minute. Nothing but stop / a newer loop / the old panel put back ends it: a failed round is written to loop.log and the next one runs (#4055: one error used to end
    the loop silently after the PC restart, and the preview data froze with an empty writer.log)."""
    out = runs / "panel-preview"; stop = out / "stop"
    (out / "writer.pid").write_text(str(os.getpid()), encoding="utf-8")
    flags = 0x08000000 if os.name == "nt" else 0   # no console window
    over = lambda: stop.exists() or superseded(out)
    while not over() and still_preview(app_mod()):
        try:
            with open(out / "writer.log", "w", encoding="utf-8") as log:
                subprocess.run([sys.executable, str(Path(__file__).resolve()), "once", "--runs", str(runs)], stdout=log, stderr=log, creationflags=flags, env={**os.environ, "PYTHONUTF8": "1"})
        except Exception as e:
            try: (out / "loop.log").write_text(f"{time.strftime('%Y-%m-%d %H:%M:%S')} round failed: {e!r}\n", encoding="utf-8")
            except OSError: pass
        for _ in range(EVERY_S):
            if over(): break
            time.sleep(1)

def on(runs):
    mod, out = app_mod(), runs / "panel-preview"
    if not (mod / "main.js").is_file() or not installed_board(mod): print(f"the panel is not installed in {mod} (install.sh first); nothing changed"); return 1
    if not (runs / "gh_cache.json").is_file(): print(f"{runs} has no runner data; nothing changed"); return 1
    out.mkdir(parents=True, exist_ok=True); (out / "stop").unlink(missing_ok=True)
    backup = out / "backup"
    if not is_preview(installed_board(mod)):   # never overwrite the backup of the old panel with preview files
        backup.mkdir(exist_ok=True)
        for n in FILES:
            if (mod / n).is_file(): (backup / n).write_bytes((mod / n).read_bytes())
    once(runs)
    for n, text in view_files((out / "panel" / "board.json").as_posix()).items(): (mod / n).write_text(text, encoding="utf-8")
    flags = (0x00000008 | 0x00000200 | 0x08000000) if os.name == "nt" else 0   # detached, its own group: it outlives this shell
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "loop", "--runs", str(runs)], creationflags=flags, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, close_fds=True, env={**os.environ, "PYTHONUTF8": "1"}, start_new_session=os.name != "nt")
    print(f"preview panel installed in {mod}\nold panel saved in {backup}\nback to the old panel: \"{sys.executable}\" \"{Path(__file__).resolve()}\" off")
    return 0

def off(runs):
    mod, out = app_mod(), runs / "panel-preview"
    backup = out / "backup"
    if not (backup / "main.js").is_file(): print(f"no backup in {backup}; nothing changed (the old panel: sh tools/herdr/factory-board/install.sh from the main checkout)"); return 1
    (out / "stop").write_text("stop", encoding="utf-8")
    for _ in range(OFF_WAIT_S * 10):      # a round that already started finishes first, so it cannot write the preview files over the old ones
        if not locked(out): break
        time.sleep(0.1)
    for n in FILES:
        if (backup / n).is_file(): (mod / n).write_bytes((backup / n).read_bytes())
    print(f"old panel restored in {mod}; the preview writer stops within a few seconds. The watchdog keeps the panel equal to the main branch again.")
    return 0

def status(runs):
    mod, out = app_mod(), runs / "panel-preview"
    board = installed_board(mod) if (mod / "main.js").is_file() else ""
    age = int(time.time() - (out / "panel" / "board.json").stat().st_mtime) if (out / "panel" / "board.json").is_file() else None
    print(f"installed panel: {'PREVIEW' if is_preview(board) else 'normal' if board else 'not installed'}; reads {board or '-'}; preview data age: {'none' if age is None else str(age) + ' s'}")
    return 0

def main(argv):
    cmd = argv[0] if argv else ""
    if cmd not in ("on", "off", "status", "once", "loop") or (len(argv) > 1 and (argv[1] != "--runs" or len(argv) != 3)): print(__doc__); return 2
    runs = Path(argv[2]).resolve() if len(argv) == 3 else main_runs()
    if cmd == "once": once(runs); return 0
    if cmd == "loop": loop(runs); return 0
    return {"on": on, "off": off, "status": status}[cmd](runs)

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
