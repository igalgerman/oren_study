"""#5623: a command that only writes a test file, whose text sends to main of a throwaway repo, passes the guard; a real send to main stays refused.
The #5449 fixes cover the python edit step; `cat >> tools/test_x.py <<'EOF'` needs the owner script of #5623, on top of them. Everything runs in temp folders:
the live guard is never written. Run: python3 tools/test_owner_script_5623.py
Pass --guard-only to exercise the guard and patch plan without running Git or the owner script."""
import contextlib, importlib.util, io, json, shutil, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; REPO = HERE.parent; SCRIPTS = HERE / "owner_scripts"; SCRIPT = SCRIPTS / "5623_guard_test_file.py"

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod
m, base = load("owner5623", SCRIPT), load("owner5449", SCRIPTS / "5449_guard_fixes.py")
FILES = (m.GUARD, m.GUARD_TEST); SETTINGS = ".claude/settings.json"
real = {f: (REPO / f).read_text(encoding="utf-8") for f in FILES}
tmp = Path(tempfile.mkdtemp(prefix="t5623-")); count = iter(range(99))

def git(cwd, *a):
    p = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *a], cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 0, (a, p.stderr); return p.stdout
def write(root, files):
    for f, text in files.items():
        (root / f).parent.mkdir(parents=True, exist_ok=True); (root / f).write_text(text, encoding="utf-8", newline="\n")
def fake(files):
    """A fake GitHub (bare repo) and a checkout of it with these files on main."""
    d = tmp / f"r{next(count)}"; d.mkdir(); git(d, "init", "-q", "--bare", "-b", "main", "hub.git"); git(d, "clone", "-q", "hub.git", "co")
    co = d / "co"; git(co, "checkout", "-q", "-B", "main"); git(co, "config", "user.name", "t"); git(co, "config", "user.email", "t@example.com"); git(co, "config", "commit.gpgsign", "false")
    write(co, files); git(co, "add", "-A"); git(co, "commit", "-q", "-m", "base"); git(co, "push", "-q", "origin", "main"); return co
def go(co, bak, **k):
    opened = []; out = io.StringIO()
    with contextlib.redirect_stdout(out): rc = m.main(root=co, tmp=bak, open_pr=lambda root, branch: opened.append(branch) or k.get("pr_rc", 0), check=k.get("check", False))
    return rc, opened, out.getvalue()
def state(co): return git(co, "for-each-ref"), git(co / ".." / "hub.git", "for-each-ref"), git(co, "status", "--porcelain"), git(co, "worktree", "list")
def guard(files):
    d = tmp / f"g{next(count)}"; write(d, {m.GUARD: files[m.GUARD]}); return load(f"g5623_{d.name}", d / m.GUARD)

# the guard with the #5449 fixes (the owner may or may not have run that script yet, or this one)
if m.plan(real)[0] == "done": fixed, patched = None, real
else:
    status, new = base.plan(real); assert status in ("change", "done"), status
    fixed = new if status == "change" else real
    status, patched = m.plan(fixed); assert status == "change", status

# the command of the issue: it only writes a test whose text sends to main of a temporary bare repo
TEXT = """def test_local_push(other):
    \"\"\"Shell equivalent for the temporary repository:
    git push origin main
    \"\"\"
    git(other, 'push', '-q', 'origin', 'HEAD:main')
"""
compile(TEXT, "tools/test_x.py", "exec")
EDIT = (
    "python3 - <<'EOF'\nfrom pathlib import Path\np = Path('tools/test_x.py')\n"
    f"p.write_text(p.read_text() + {TEXT!r})\nEOF"
)
CAT = [f"cat {op} {path} <<'EOF'\n{TEXT}EOF{after}" for op, path, after in ((">>", "tools/test_x.py", ""), (">", "tools/runner/test_x.py", "\ngit add tools/runner/test_x.py"))]
REFUSED = ["git push origin main", "git push origin HEAD:main", CAT[0] + "\ngit push origin main", CAT[0] + "\npython3 tools/test_x.py",
           f"cat > tools/x.py <<'EOF'\n{TEXT}EOF", f"cat > .claude/hooks/test_x.py <<'EOF'\n{TEXT}EOF", f"cat > tools/../test_x.py <<'EOF'\n{TEXT}EOF",
           f"cat > tools/test_x.py <<EOF\n$(git push origin main)\nEOF", f"cat <<'EOF' > tools/test_x.py | bash\n{TEXT}EOF"]
G = guard(patched)
for c in (EDIT, *CAT): assert not G.check(c, branch=lambda: "lane/1"), ("passes", c)
for c in REFUSED: assert G.check(c, branch=lambda: "lane/1"), ("refused", c)
assert "protected branch" in G.check("git push origin main", branch=lambda: "lane/1")
if fixed:   # what #5449 alone does: the edit step passes already, the `cat` form is why this script exists
    F = guard(fixed)
    assert not F.check(EDIT, branch=lambda: "lane/1")
    assert all(F.check(c, branch=lambda: "lane/1") for c in CAT)

assert m.plan(patched)[0] == "done" and base.plan(patched)[0] == "done"
assert m.plan({m.GUARD: patched[m.GUARD]})[1] is None
entry = next(
    entry for entry in json.loads((SCRIPTS / "registry.json").read_text(encoding="utf-8"))["scripts"]
    if entry["id"] == "5623"
)
assert entry["kind"] == "owner-only" and entry["file"] == SCRIPT.name, entry
if sys.argv[1:] == ["--guard-only"]:
    print("ok #5623 guard decisions and patch plan")
    sys.exit(0)

if fixed:
    co = fake(fixed); before = state(co)
    # --check changes nothing
    rc, opened, out = go(co, tmp / "b0", check=True)
    assert rc == 0 and not opened and "Nothing changed" in out and state(co) == before and not (tmp / "b0").exists(), out
    # the real run: backup, one branch with exactly the two files, main and the checkout untouched, one PR, the undo is printed
    rc, opened, out = go(co, tmp / "b1")
    assert rc == 0 and opened == [m.BRANCH] and "Backup" in out and "Undo" in out, out
    for f in FILES:
        assert (tmp / "b1" / Path(f).name).read_text(encoding="utf-8") == fixed[f] == (co / f).read_text(encoding="utf-8"), f
        assert git(co, "show", f"origin/{m.BRANCH}:{f}") == patched[f], f
    assert set(git(co, "diff", "--name-only", "origin/main", f"origin/{m.BRANCH}").split()) == set(FILES)
    assert git(co, "status", "--porcelain") == "" and len(git(co, "worktree", "list").splitlines()) == 1
    snap = state(co); rc, opened, out = go(co, tmp / "b2"); assert rc == 1 and not opened and state(co) == snap and m.BRANCH in out, out
    rc, opened, out = go(fake(fixed), tmp / "b3", pr_rc=1); assert rc == 2 and "Undo" in out, out
    # not as expected (the #5449 fixes are not on main; a file is missing): nothing changed, no backup
    bare = {**fixed, m.GUARD: fixed[m.GUARD].replace("TO_DOC", "OTHER")}
    for i, bad in enumerate((bare, {m.GUARD: fixed[m.GUARD]}, {**fixed, m.GUARD_TEST: "print(1)\n"})):
        co = fake(bad); before = state(co); rc, opened, out = go(co, tmp / f"e{i}")
        assert rc == 1 and not opened and state(co) == before and not (tmp / f"e{i}").exists() and "Nothing changed" in out and "5449" in out, (i, out)

# already on main: nothing to do; the #5449 script still sees its own fixes there
co = fake(patched); before = state(co); rc, opened, out = go(co, tmp / "f"); assert rc == 0 and not opened and state(co) == before, out
assert subprocess.run([sys.executable, str(SCRIPT), "--bogus"], capture_output=True).returncode == 2
# the patched guard passes the whole guard test, old rows and new
tree = tmp / "tree"; write(tree, {**patched, SETTINGS: (REPO / SETTINGS).read_text(encoding="utf-8")})
p = subprocess.run([sys.executable, str(tree / m.GUARD_TEST)], capture_output=True, text=True, encoding="utf-8"); assert p.returncode == 0, p.stderr[-3000:]
if fixed:   # the new rows bite
    write(tree, {m.GUARD: fixed[m.GUARD]}); assert subprocess.run([sys.executable, str(tree / m.GUARD_TEST)], capture_output=True).returncode != 0
assert {f: (REPO / f).read_text(encoding="utf-8") for f in FILES} == real, "the live files are never written"
shutil.rmtree(tmp, ignore_errors=True)
print("ok #5623 owner script")
