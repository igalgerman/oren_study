"""#5068: after an update the watchdog reloads its modules one by one while other steps run. A module must be reloaded AFTER every module it imports at its top level: a new runner.py that met the old
ghcache.py failed seven steps for 45 s (21 Dec 2026, "module 'ghcache' has no attribute 'waiting'"). Pure: the two order functions are read out of watchdog.py, the watchdog is not started.
Run: python3 tools/runner/test_5068_reload_order.py"""
import ast, os, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"      # the repo rule for every test (test_watchdog_guard), though this one imports no runner module
from pathlib import Path
HERE = Path(__file__).resolve().parent
src = (HERE / "watchdog.py").read_text(encoding="utf-8"); ns = {"Path": Path, "HERE": HERE, "_IMPORTS": {}}
for f in ast.parse(src).body:
    if isinstance(f, ast.FunctionDef) and f.name in ("_imports", "dep_order"): exec(ast.get_source_segment(src, f), ns)
order, imports = ns["dep_order"], ns["_imports"]

d = Path(tempfile.mkdtemp(prefix="order-"))
def put(**files):
    for n, t in files.items(): (d / f"{n}.py").write_text(t, encoding="utf-8")
put(a_hub="import z_low\ntry: import y_try\nexcept ImportError: pass\n", z_low="def f():\n    import a_hub\n", y_try="", m_user="def f():\n    import n_late\n", n_late="", b_broken="def (")
assert imports(d / "a_hub.py") == ({"z_low", "y_try"}, set()) and imports(d / "z_low.py") == (set(), {"a_hub"}) and imports(d / "b_broken.py") == (set(), set())
for names in (["a_hub", "b_broken", "m_user", "n_late", "y_try", "z_low"], ["z_low", "y_try", "n_late", "m_user", "b_broken", "a_hub"]):
    o = order(names, d)
    assert sorted(o) == sorted(names), o                                   # every module exactly once
    assert o.index("z_low") < o.index("a_hub") and o.index("y_try") < o.index("a_hub"), o      # the cycle: the late import never wins over the top-level one
    assert o.index("n_late") < o.index("m_user"), o                        # no cycle: a late import still comes first

names = sorted(p.stem for p in HERE.glob("*.py") if not p.stem.startswith("test_") and p.stem not in ("watchdog", "conftest"))
o = order(names); pos = {n: i for i, n in enumerate(o)}
assert sorted(o) == names
top = {n: {x for x in imports(HERE / f"{n}.py")[0] if x in pos and x != n} for n in names}
def reach(n):
    out, todo = set(), [n]
    while todo:
        for x in top[todo.pop()] - out: out.add(x); todo.append(x)
    return out
late = [(n, x) for n in names for x in top[n] if pos[x] > pos[n] and n not in reach(x)]      # n in reach(x) = both import each other at the top level: no order can serve both
assert not late, f"reloaded before a module it needs at its top level (module, needs): {late}"
assert pos["ghcache"] < pos["runner"]
(d / "y_try.py").write_text("import n_late  # changed\n", encoding="utf-8")
assert imports(d / "y_try.py")[0] == {"n_late"}                             # a changed file is read again
print(f"ok #5068 reload order: {len(names)} modules, each one after what it imports at its top level")
