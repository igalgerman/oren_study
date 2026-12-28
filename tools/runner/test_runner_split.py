# Guard test for the runner split (#4912 plan, move 1 #5050): python tools/runner/test_runner_split.py
# (a) a runner_*.py module never calls a name the tests patch on runner (R.gh = fake ...) directly: it reads it through _R() at call time,
#     so the fake still reaches the moved code. The patch list is computed from the tests, not typed.
# (b) runner.py stays under a size ceiling; each move PR lowers it to its new size (the last move: 2,000).
# (c) #5450: a PR may not make runner.py longer than at its merge base with main, unless it changes CEILING: two PRs that each fit can be over it together.
import os; os.environ["OREN_TEST"] = "1"   # house rule (test_watchdog_guard): set before anything could import runner
import ast, re, subprocess, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent
ROOT = TOOLS.parent
RUNNER, GUARD = "tools/runner/runner.py", "tools/runner/test_runner_split.py"
CEILING = 4606          # runner.py lines after move 1 (runner_rungs.py), #4870 (runner_grace.py), the stack rules (runner_stack.py, #5066), the spent-budget start checks (runner_spent.py, #5047), pr_resume_info (runner_resume.py, #5149) and auto_resume, orphan_resumes (same module, #5418), the cloud skill check (runner_skills.py, #5390), the cloud start pause (runner_pause.py, #5596) and move 2, the pick code (runner_picks.py, #5675), the CI wait (runner_ci.py, #5829) and the owner gate and the tests hold (runner_ownerok.py, runner_tests_hold.py, #5593) and plan move 6, the governor rules (runner_gov.py, #5738), and the merge gate (merge.py, #5713) and the tests gate (runner_gate.py, #5019) and plan move 7, the governor pass (runner_gov_pass.py, #6403); the last move sets 2000

def _git(root, *a):
    return subprocess.run(["git", "-C", str(root), *a], capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

def _ceiling_in(src):
    m = re.search(r"^CEILING = (\d+)", src, re.M)
    return int(m[1]) if m else None

def check_growth(root, ceiling, base="origin/main", in_ci=False, fail=True):
    """#5450: '' when runner.py is not longer than at the merge base of HEAD and `base`, or CEILING changed since then. Longer: AssertionError
    (fail=False: the message is returned). Merge base unreadable: AssertionError in CI, else the 'not checked' note is returned.
    The working file is measured, so a tree with the PR merged but not committed is judged too."""
    mb = _git(root, "merge-base", base, "HEAD")
    old, guard = (_git(root, "show", f"{mb.stdout.strip()}:{f}") for f in (RUNNER, GUARD))
    if mb.returncode or old.returncode or guard.returncode:
        why = f"cannot read {RUNNER} at the merge base of HEAD and {base} (CI needs a checkout with fetch-depth: 0)"
        assert not in_ci, why
        return f"runner.py growth rule not checked: {why}"
    before = len(old.stdout.splitlines())
    now = len((Path(root) / RUNNER).read_text(encoding="utf-8").splitlines())
    if now <= before or _ceiling_in(guard.stdout) != ceiling: return ""
    why = (f"runner.py has {now} lines, {before} at the merge base with main: a PR may not make it longer (#5450). "
           "Move code into a runner_*.py module (or cut as many lines), or raise CEILING where the reviewer sees it")
    assert not fail, why
    return why

def patch_list(files=None):
    """Every name a test replaces on runner: `<alias>.<name> =` (also in a tuple), setattr(<alias>, "<name>" (monkeypatch too),
    patch.object(<alias>, "<name>" and patch("runner.<name>"), where <alias> is how that file imports runner."""
    names = set()
    for f in files if files is not None else sorted(TOOLS.rglob("test_*.py")):
        try: src = f.read_text(encoding="utf-8") if isinstance(f, Path) else f
        except (OSError, UnicodeDecodeError): continue
        names |= set(re.findall(r"""patch\(\s*["']runner\.(\w+)""", src))
        aliases = set(re.findall(r"\bimport runner as (\w+)", src)) | ({"runner"} if re.search(r"^\s*import runner\s*$", src, re.M) else set())
        for a in aliases:
            e = re.escape(a)
            names |= set(re.findall(rf"""setattr\(\s*{e}\s*,\s*["'](\w+)""", src))
            names |= set(re.findall(rf"""patch\.object\(\s*{e}\s*,\s*["'](\w+)""", src))
            for line in src.splitlines():
                m = re.match(r"^\s*(.*?[^=!<>+\-*/%&|^:])=(?!=)", line)
                if m: names |= set(re.findall(rf"(?<![\w.]){e}\.(\w+)", m.group(1)))
    return names

def _bound(fn):
    """Names a function binds itself (its args and assignments): a local, not runner's patched one."""
    a = fn.args
    out = {x.arg for x in a.args + a.kwonlyargs + a.posonlyargs} | {x.arg for x in (a.vararg, a.kwarg) if x}
    for node in ast.walk(fn):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store): out.add(node.id)
    return out

def direct_calls(src, patched):
    """[(line, name)]: a bare use of a patch-list name in module source src (not through _R())."""
    tree, out = ast.parse(src), []
    def walk(node, local):
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                walk(ch, local | (_bound(ch) if not isinstance(ch, ast.Lambda) else {x.arg for x in ch.args.args}))
            elif isinstance(ch, ast.Name) and isinstance(ch.ctx, ast.Load) and ch.id in patched and ch.id not in local:
                out.append((ch.lineno, ch.id))
            else:
                walk(ch, local)
    walk(tree, set())
    return out

# the guard itself: it sees a test's patches and catches a direct call, and lets _R() and locals pass
fake_test = "import runner as R\nR.gh = lambda *a: ''\nR.RUNS, R.CFG = 1, 2\nmonkeypatch.setattr(R, 'hc', None)\n"
assert {"gh", "RUNS", "CFG", "hc"} <= patch_list([fake_test]), patch_list([fake_test])
P = {"gh", "RUNS"}
assert direct_calls("def f(n):\n    return gh('issue', n)\n", P) == [(2, "gh")], "a direct call of a patched name is caught"
assert direct_calls("def f():\n    return RUNS / 'x'\n", P) == [(2, "RUNS")], "a direct read of a patched constant is caught"
assert direct_calls("def f(n):\n    return _R().gh('issue', n), _R().RUNS\n", P) == [], "through _R(): fine"
assert direct_calls("def f(gh):\n    return gh()\n", P) == [], "a parameter of the same name is local"

# (c) #5450: a temporary repo, ceiling 14, runner.py 10 lines: branches a and b are each under the ceiling (13) but over it together (16)
def _demo():
    d = Path(tempfile.mkdtemp(prefix="split-grow-"))
    def git(*a):
        p = _git(d, "-c", "user.email=t@t", "-c", "user.name=t", *a)
        assert p.returncode == 0, (a, p.stderr)
    def commit(msg, lines=None, ceiling=None, extra=None):
        if lines is not None: (d / RUNNER).write_text("".join(f"x{i} = 0\n" for i in lines), encoding="utf-8")
        if ceiling: (d / GUARD).write_text(f"CEILING = {ceiling}          # note\n", encoding="utf-8")
        if extra: (d / extra).write_text("y = 1\n", encoding="utf-8")
        git("add", "-A"); git("commit", "-qm", msg)
    (d / "tools" / "runner").mkdir(parents=True)
    git("init", "-q", "-b", "main")
    base = list(range(10))
    commit("base", base, ceiling=14)
    for name, added in (("a", [100, 101, 102]), ("b", [200, 201, 202])):
        git("checkout", "-q", "-b", name, "main")
        commit(name, added + base if name == "a" else base + added)
        why = check_growth(d, 14, base="main", in_ci=True, fail=False)
        assert "13 lines" in why and "10 at the merge base" in why and "runner_*.py" in why, why
    git("checkout", "-q", "a"); commit("raise", ceiling=16)
    assert check_growth(d, 16, base="main", in_ci=True) == "", "a PR that changes CEILING may grow runner.py"
    git("checkout", "-q", "-b", "keep", "main"); commit("keep", extra="other.py")
    git("checkout", "-q", "-b", "cut", "main"); commit("cut", base[:8])
    git("checkout", "-q", "main"); commit("main grows", [300, 301] + base, ceiling=20)
    for br in ("keep", "cut"):
        git("checkout", "-q", br)
        assert check_growth(d, 14, base="main", in_ci=True) == "", f"{br}: behind main"
        git("merge", "-q", "--no-edit", "main")
        assert check_growth(d, 20, base="main", in_ci=True) == "", f"{br}: main merged in"
    # a merge base that cannot be read: red in CI, said out loud elsewhere, never silent
    try: check_growth(d, 14, base="no/such", in_ci=True)
    except AssertionError as e: assert "merge base" in str(e) and "fetch-depth: 0" in str(e), e
    else: raise AssertionError("an unreadable merge base passed in CI")
    note = check_growth(d, 14, base="no/such", in_ci=False)
    assert "not checked" in note and "merge base" in note, note
_demo()

# (a) the real modules
patched = patch_list()
assert len(patched) > 50, f"patch list looks empty ({len(patched)} names): the scan is broken"
mods = sorted(HERE.glob("runner_*.py")) + [HERE / "merge.py"]      # #5713: the merge gate too
assert mods, "no runner_*.py module found"
# merge.py's own: modules and one alias it binds itself (imported in the function around a nested one, or at the top), not runner names a test must be able to swap there
MERGE_OWN = {"__file__", "time", "trust", "mechsync", "_MO", "_approver_stuck"}
bad = [f"{m.name}:{ln} {name}" for m in mods for ln, name in direct_calls(m.read_text(encoding="utf-8"), patched - (MERGE_OWN if m.name == "merge.py" else set()))]
assert not bad, "call these through _R() (tests patch them on runner):\n  " + "\n  ".join(bad)
for m in mods:
    src = m.read_text(encoding="utf-8")
    assert "__all__" in src, f"{m.name}: needs an __all__ list (runner.py re-exports it with `from {m.stem} import *`)"
    assert f"from {m.stem} import *" in (HERE / "runner.py").read_text(encoding="utf-8"), f"runner.py must re-export {m.stem}"

# (b) the size line
lines = len((HERE / "runner.py").read_text(encoding="utf-8").splitlines())
assert lines <= CEILING, f"runner.py has {lines} lines, ceiling {CEILING} (#4912: move code into a runner_*.py module, do not grow runner.py)"
note = check_growth(ROOT, CEILING, in_ci=bool(os.environ.get("CI")))      # (c): the real tree
if note: print(note)
print(f"test_runner_split: OK ({len(mods)} module(s), {len(patched)} patched names, runner.py {lines}/{CEILING} lines)")
