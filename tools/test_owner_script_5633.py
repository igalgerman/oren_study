"""#5633: the owner script that lets a source-editing heredoc with a path variable and a helper function pass the command guard, on top of the #5449 fixes.
On a fake repo: --check changes nothing, backup first, #5449 not on main yet or an unexpected guard = nothing changed, already done = untouched, unknown flag = exit 2,
the live files are never written. The patched guard passes the whole tools/runner/test_guard.py (old rows, the edit scripts that now pass, the merges still refused);
the #5449 guard alone fails the new rows, so #5449 does not cover this. Everything runs in temp folders. Run: python3 tools/test_owner_script_5633.py"""
import contextlib, importlib.util, io, json, shutil, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; REPO = HERE.parent; SCRIPTS = HERE / "owner_scripts"; SCRIPT = SCRIPTS / "5633_guard_edit_scripts.py"

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod
m = load("owner5633", SCRIPT); first_fix = load("owner5449", SCRIPTS / "5449_guard_fixes.py")
FILES = (m.GUARD, m.GUARD_TEST); SETTINGS = ".claude/settings.json"
real = {f: (REPO / f).read_text(encoding="utf-8") for f in FILES}
tmp = Path(tempfile.mkdtemp(prefix="t5633-")); count = iter(range(99))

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
def refused(files, name):
    """Nothing changed on these files: exit 1, no branch, no backup."""
    co = fake(files); before = state(co); rc, opened, out = go(co, tmp / name)
    assert rc == 1 and not opened and state(co) == before and not (tmp / name).exists() and "Nothing changed" in out, (name, out)
    return out

done = m.plan(real)[0] == "done"
if not done:
    # the input is the guard WITH the #5449 fixes: main today (after the owner ran that script) or the real files put through it
    status, fixed = first_fix.plan(real)
    base = fixed if status == "change" else real
    if status == "change":   # #5449 not run yet: nothing changed, and the owner is told what to run first
        assert "5449" in refused(real, "n")
    status, new = m.plan(base)
    assert status == "change", status
    co = fake(base); before = state(co)
    # a. --check changes nothing
    rc, opened, out = go(co, tmp / "b0", check=True)
    assert rc == 0 and not opened and "Nothing changed" in out and state(co) == before and not (tmp / "b0").exists(), out
    # b. the real run: backup of the old bytes, one branch with exactly the two files, main and the checkout untouched, one PR, the undo is printed
    rc, opened, out = go(co, tmp / "b1")
    assert rc == 0 and opened == [m.BRANCH] and "Backup" in out and "Undo" in out, out
    for f in FILES:
        assert (tmp / "b1" / Path(f).name).read_text(encoding="utf-8") == base[f] and (co / f).read_text(encoding="utf-8") == base[f], f
        assert git(co, "show", f"origin/{m.BRANCH}:{f}") == new[f], f
    assert set(git(co, "diff", "--name-only", "origin/main", f"origin/{m.BRANCH}").split()) == set(FILES)
    assert git(co, "rev-parse", "origin/main") == git(co, "rev-parse", "main") and git(co, "status", "--porcelain") == "" and len(git(co, "worktree", "list").splitlines()) == 1
    # c. a second run while that branch is there; d. the PR could not be opened: exit 2 and how to undo
    snap = state(co); rc, opened, out = go(co, tmp / "b2"); assert rc == 1 and not opened and state(co) == snap and m.BRANCH in out, out
    rc, opened, out = go(fake(base), tmp / "b3", pr_rc=1); assert rc == 2 and "Undo" in out, out
    # e. a guard that is not as expected (an anchor changed or there twice, a missing file)
    anchor = m.EDITS[m.GUARD][0][0]
    for i, bad in enumerate(({**base, m.GUARD: base[m.GUARD].replace(anchor, "# gone\n")}, {**base, m.GUARD: base[m.GUARD] + anchor},
                             {**base, m.GUARD_TEST: "print(1)\n"}, {m.GUARD: base[m.GUARD]}, {**base, m.GUARD: new[m.GUARD]})):
        refused(bad, f"e{i}")
    patched = new
else: patched = real
# f. already on main: nothing to do
assert m.plan(patched)[0] == "done"
co = fake(patched); before = state(co); rc, opened, out = go(co, tmp / "f"); assert rc == 0 and not opened and state(co) == before, out
# g. an unknown flag: exit 2
assert subprocess.run([sys.executable, str(SCRIPT), "--bogus"], capture_output=True).returncode == 2
# h. the patched guard passes the whole guard test: the edit scripts pass, a real merge command and every way to hide one stay refused
tree = tmp / "tree"; write(tree, {**patched, SETTINGS: (REPO / SETTINGS).read_text(encoding="utf-8")})
p = subprocess.run([sys.executable, str(tree / m.GUARD_TEST)], capture_output=True, text=True, encoding="utf-8"); assert p.returncode == 0, p.stderr[-3000:]
# i. the #5449 fixes alone do not cover this case: that guard with the new rows is red, on the edit scripts
if not done:
    write(tree, {m.GUARD: base[m.GUARD]})
    p = subprocess.run([sys.executable, str(tree / m.GUARD_TEST)], capture_output=True, text=True, encoding="utf-8"); assert p.returncode != 0 and "AssertionError" in p.stderr, p.stderr[-3000:]
# j. the owner's only, never run by an agent
e = next(x for x in json.loads((SCRIPTS / "registry.json").read_text(encoding="utf-8"))["scripts"] if x["id"] == "5633")
assert e["kind"] == "owner-only" and e["file"] == SCRIPT.name, e
assert {f: (REPO / f).read_text(encoding="utf-8") for f in FILES} == real, "the live files are never written"
shutil.rmtree(tmp, ignore_errors=True)
print("ok #5633 owner script")
