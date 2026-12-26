"""#6209: the lanes poller loads ALL its code when it starts. It may run for hours on code older than the disk (sos.poller_step holds its restart while retired
pollers live and for an hour after the last one), and a module first imported after a pull is the new file under the old runner.py: AttributeError, the task is
blocked. Loaded at the start, that module stays the copy this poller began with. Called by runner.main (`--lanes`) before the first pick.
The status helpers that fresh_remote() reloads on purpose (#364, #2591) still reload. Test: test_5523_scenarios.py poller_old_code."""
import ast, importlib
from pathlib import Path

HERE = Path(__file__).resolve().parent

_KEPT = {}      # file -> (mtime, size, names): runner.reload_closure asks for every file on every status poll

def imports(path):
    """-> (names of the import statements, at the top and inside functions; names of __import__("name") calls) of a file, parsed once per change."""
    path = Path(path); st = path.stat(); kept = _KEPT.get(path)
    if kept and kept[:2] == (st.st_mtime_ns, st.st_size): return kept[2]
    said, called = set(), set()
    for x in ast.walk(ast.parse(path.read_text(encoding="utf-8", errors="replace"))):
        if isinstance(x, ast.Import): said |= {a.name.split(".")[0] for a in x.names}
        elif isinstance(x, ast.ImportFrom) and x.module and not x.level: said.add(x.module.split(".")[0])
        elif isinstance(x, ast.Call) and getattr(x.func, "id", "") == "__import__" and x.args and isinstance(x.args[0], ast.Constant): called.add(str(x.args[0].value).split(".")[0])
    _KEPT[path] = (st.st_mtime_ns, st.st_size, (said, called))
    return said, called

def load_all(root="runner", log=print):
    """Import every tools/runner module that `root` can reach. A module that cannot load is named in one log line and left for its first use. -> the names that failed."""
    todo, seen, bad = [root], set(), []
    while todo:
        name = todo.pop(); f = HERE / f"{name}.py"
        if name in seen or not f.exists(): continue
        seen.add(name)
        try: todo += set().union(*imports(f)); name == root or importlib.import_module(name)
        except Exception as e: bad.append(f"{name} ({type(e).__name__})")
    if bad: log(f"poller: {len(bad)} module(s) not loaded at the start: {', '.join(sorted(bad))[:300]} (#6209)")
    return bad
