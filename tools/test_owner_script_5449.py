"""#5449: the owner script that brings the guard fixes (PR 5400, #5311) works on a fake repo: --check changes nothing, backup first, an unexpected guard = nothing
changed, already done = untouched, unknown flag = exit 2, the live files are never written. The patched guard then passes the whole tools/runner/test_guard.py (old rows and
the new ones) in a fake tree. Everything runs in temp folders. Run: python3 tools/test_owner_script_5449.py"""
import contextlib, importlib.util, io, json, shutil, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; REPO = HERE.parent; SCRIPT = HERE / "owner_scripts" / "5449_guard_fixes.py"
spec = importlib.util.spec_from_file_location("owner5449", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
FILES = (m.GUARD, m.GUARD_TEST); SETTINGS = ".claude/settings.json"
real = {f: (REPO / f).read_text(encoding="utf-8") for f in FILES}
tmp = Path(tempfile.mkdtemp(prefix="t5449-")); count = iter(range(99))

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

# before the owner ran it: the real files are the input. After (already on main): they already hold the fixes, and only that state is checked.
later = "def script_names(" in real[m.GUARD]   # #5633 is built on these fixes: the guard then holds a newer form of them
status, new = ("done", None) if later else m.plan(real)
assert status in ("change", "done"), ("the real guard: the script applies, or it is already in", status)
if status == "change":
    co = fake(real); before = state(co)
    # a. --check changes nothing: no branch, no backup, nothing on the fake GitHub
    rc, opened, out = go(co, tmp / "b0", check=True)
    assert rc == 0 and not opened and "Nothing changed" in out and state(co) == before and not (tmp / "b0").exists(), out
    # b. the real run: backup of the old bytes, one branch with exactly the two files, main and the checkout untouched, one PR, the undo is printed
    rc, opened, out = go(co, tmp / "b1")
    assert rc == 0 and opened == [m.BRANCH] and "Backup" in out and "Undo" in out, out
    for f in FILES:
        assert (tmp / "b1" / Path(f).name).read_text(encoding="utf-8") == real[f] and (co / f).read_text(encoding="utf-8") == real[f], f
        assert git(co, "show", f"origin/{m.BRANCH}:{f}") == new[f], f
    assert set(git(co, "diff", "--name-only", "origin/main", f"origin/{m.BRANCH}").split()) == set(FILES)
    assert git(co, "rev-parse", "origin/main") == git(co, "rev-parse", "main") and git(co, "status", "--porcelain") == "" and len(git(co, "worktree", "list").splitlines()) == 1
    # c. a second run while that branch is there: nothing more
    snap = state(co); rc, opened, out = go(co, tmp / "b2"); assert rc == 1 and not opened and state(co) == snap and m.BRANCH in out, out
    # d. the PR could not be opened: exit 2 and how to undo
    rc, opened, out = go(fake(real), tmp / "b3", pr_rc=1); assert rc == 2 and "Undo" in out, out
    # e. a guard that is not as expected (an anchor changed, or there twice; a missing file): nothing changed, no backup
    first = m.EDITS[m.GUARD][0][0]
    for i, bad in enumerate(({**real, m.GUARD: real[m.GUARD].replace(first, "# gone\n")}, {**real, m.GUARD: real[m.GUARD] + first},
                             {**real, m.GUARD_TEST: "print(1)\n"}, {m.GUARD: real[m.GUARD]}, {**real, m.GUARD: new[m.GUARD]})):
        co = fake(bad); before = state(co); rc, opened, out = go(co, tmp / f"e{i}")
        assert rc == 1 and not opened and state(co) == before and not (tmp / f"e{i}").exists() and "Nothing changed" in out, (i, out)
    patched = new
else: patched = real
# f. already on main: nothing to do
if not later:
    assert m.plan(patched)[0] == "done"
    co = fake(patched); before = state(co); rc, opened, out = go(co, tmp / "f"); assert rc == 0 and not opened and state(co) == before, out
# g. an unknown flag: exit 2
assert subprocess.run([sys.executable, str(SCRIPT), "--bogus"], capture_output=True).returncode == 2
# h. the patched guard passes the whole guard test: every old row, the five false stops and the two holes of the PR 5400 review
tree = tmp / "tree"; write(tree, {**patched, SETTINGS: (REPO / SETTINGS).read_text(encoding="utf-8")})
p = subprocess.run([sys.executable, str(tree / m.GUARD_TEST)], capture_output=True, text=True, encoding="utf-8"); assert p.returncode == 0, p.stderr[-3000:]
# i. the new rows bite: today's guard with the new test is red
if status == "change":
    write(tree, {m.GUARD: real[m.GUARD]}); assert subprocess.run([sys.executable, str(tree / m.GUARD_TEST)], capture_output=True).returncode != 0
# j. the owner's only, never run by an agent
e = next(x for x in json.loads((HERE / "owner_scripts" / "registry.json").read_text(encoding="utf-8"))["scripts"] if x["id"] == "5449")
assert e["kind"] == "owner-only" and e["file"] == SCRIPT.name, e
assert {f: (REPO / f).read_text(encoding="utf-8") for f in FILES} == real, "the live files are never written"
shutil.rmtree(tmp, ignore_errors=True)
print("ok #5449 owner script")
