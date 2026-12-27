"""#5449: the owner script that brings the guard fixes (PR 5400, #5311, #5494, #5633) works on a fake repo: --check changes nothing, backup first, an unexpected guard = nothing
changed, already done = untouched, --undo deletes only what the script made, unknown flag = exit 2, the live files are never written. The patched guard then passes the whole
tools/runner/test_guard.py (old rows and the new ones) and the dangerous-commands test in a fake tree; today's guard refuses the dangerous rows marked ALWAYS too.
Everything runs in temp folders. Run: python3 tools/test_owner_script_5449.py"""
import contextlib, importlib.util, io, json, shutil, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; REPO = HERE.parent; SCRIPT = HERE / "owner_scripts" / "5449_guard_fixes.py"
spec = importlib.util.spec_from_file_location("owner5449", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
FILES = tuple(m.EDITS); SETTINGS = ".claude/settings.json"
read = lambda f: (REPO / f).read_text(encoding="utf-8") if (REPO / f).exists() else None
real = {f: read(f) for f in FILES}
tmp = Path(tempfile.mkdtemp(prefix="t5449-")); count = iter(range(99))

def git(cwd, *a):
    p = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *a], cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 0, (a, p.stderr); return p.stdout
def write(root, files):
    for f, text in files.items():
        if text is None: continue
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
def undo(co):
    out = io.StringIO()
    with contextlib.redirect_stdout(out): rc = m.undo(root=co)
    return rc, out.getvalue()
def state(co): return git(co, "for-each-ref"), git(co / ".." / "hub.git", "for-each-ref"), git(co, "status", "--porcelain"), git(co, "worktree", "list")

# before the owner ran it: the real files are the input. After (the fixes are on main): only the guard tests below are checked, so a later reviewed edit of the guard does not turn this test red.
status, new = m.plan(real)
if "def drop_data_heredoc(" in real[m.GUARD]: status = "in"
assert status in ("change", "in"), ("the real guard: the script applies, or it is already in", status)
if status == "change":
    co = fake(real); before = state(co)
    # a. --check changes nothing: no branch, no backup, nothing on the fake GitHub
    rc, opened, out = go(co, tmp / "b0", check=True)
    assert rc == 0 and not opened and "Nothing changed" in out and state(co) == before and not (tmp / "b0").exists(), out
    # b. the real run: backup of the old bytes, one branch with exactly the script's files, main and the checkout untouched, one PR, the undo is printed
    rc, opened, out = go(co, tmp / "b1")
    assert rc == 0 and opened == [m.BRANCH] and "Backup" in out and "Undo" in out, out
    for f in FILES:
        for at in (tmp / "b1" / Path(f).name, co / f): assert (at.read_text(encoding="utf-8") if at.exists() else None) == real[f], f
        assert git(co, "show", f"origin/{m.BRANCH}:{f}") == new[f], f
    assert set(git(co, "diff", "--name-only", "origin/main", f"origin/{m.BRANCH}").split()) == set(FILES)
    assert git(co, "rev-parse", "origin/main") == git(co, "rev-parse", "main") and git(co, "status", "--porcelain") == "" and len(git(co, "worktree", "list").splitlines()) == 1
    # c. a second run while that branch is there: nothing more
    snap = state(co); rc, opened, out = go(co, tmp / "b2"); assert rc == 1 and not opened and state(co) == snap and m.BRANCH in out, out
    # c2. --undo: a branch somebody added to stays; the script's own commit goes, here and on GitHub, and only that; then the script can run again
    git(co, "checkout", "-q", m.BRANCH); write(co, {"other.txt": "x"}); git(co, "add", "-A"); git(co, "commit", "-q", "-m", "more"); git(co, "push", "-q", "origin", m.BRANCH); snap = state(co)
    rc, out = undo(co); assert rc == 1 and "Nothing changed" in out and state(co) == snap, out
    git(co, "reset", "-q", "--hard", "HEAD~1"); write(co, {m.SHEET: "somebody else's text\n"}); git(co, "commit", "-q", "-a", "--amend", "--no-edit"); snap = state(co)      # the same title and files, another content
    rc, out = undo(co); assert rc == 1 and "Nothing changed" in out and state(co) == snap, out
    git(co, "checkout", "-q", "main"); co = fake(real); before = state(co); rc, out = undo(co); assert rc == 1 and state(co) == before, out
    go(co, tmp / "u"); assert state(co) != before; rc, out = undo(co); assert rc == 0 and state(co) == before, out
    assert go(co, tmp / "u2")[0] == 0
    # c4. #5874: the branches of the earlier runs are still there: the script works next to them and leaves them alone
    old = fake(real); earlier = ("owner/5449-guard-fixes", "owner/5449-guard-fixes-2"); assert m.BRANCH not in earlier
    for b in earlier: git(old, "push", "-q", "origin", f"main:refs/heads/{b}")
    before = state(old); rc, opened, out = go(old, tmp / "o0", check=True); assert rc == 0 and "would" in out and state(old) == before, out
    rc, opened, out = go(old, tmp / "o1"); assert rc == 0 and opened == [m.BRANCH], out
    for b in earlier: assert git(old, "ls-remote", "origin", f"refs/heads/{b}").split()[0] == git(old, "rev-parse", "main").strip(), b
    # c3. after the merge --undo changes nothing and says to revert
    git(co, "merge", "-q", "--ff-only", m.BRANCH); git(co, "push", "-q", "origin", "main"); snap = state(co); rc, out = undo(co); assert rc == 1 and "evert" in out and state(co) == snap, out
    # d. the PR could not be opened: exit 2 and how to undo
    rc, opened, out = go(fake(real), tmp / "b3", pr_rc=1); assert rc == 2 and "Undo" in out, out
    # e. a guard that is not as expected (an anchor changed, or there twice; a missing file): nothing changed, no backup
    first = m.EDITS[m.GUARD][0][0]
    for i, bad in enumerate(({**real, m.GUARD: real[m.GUARD].replace(first, "# gone\n")}, {**real, m.GUARD: real[m.GUARD] + first},
                             {**real, m.GUARD_TEST: "print(1)\n"}, {m.GUARD: real[m.GUARD]}, {**real, m.GUARD: new[m.GUARD]}, {**real, m.DANGER_TEST: "x = 1\n"})):
        co = fake(bad); before = state(co); rc, opened, out = go(co, tmp / f"e{i}")
        assert rc == 1 and not opened and state(co) == before and not (tmp / f"e{i}").exists() and "Nothing changed" in out, (i, out)
    patched = new
    # f. already on main: nothing to do
    assert m.plan(patched)[0] == "done"
    co = fake(patched); before = state(co); rc, opened, out = go(co, tmp / "f"); assert rc == 0 and not opened and state(co) == before, out
else: patched = real
# g. an unknown flag: exit 2
for flags in (["--bogus"], ["--check", "--undo"]): assert subprocess.run([sys.executable, str(SCRIPT), *flags], capture_output=True).returncode == 2, flags
# h. the patched guard passes the whole guard test (every old row, the false stops, the holes the reviews found) and refuses every dangerous command
tree = tmp / "tree"; write(tree, {**patched, SETTINGS: (REPO / SETTINGS).read_text(encoding="utf-8")})
def passes(f): return subprocess.run([sys.executable, str(tree / f)], capture_output=True, text=True, encoding="utf-8")
for f in (m.GUARD_TEST, m.DANGER_TEST): p = passes(f); assert p.returncode == 0, (f, p.stderr[-3000:])
if status == "change":
    # i. today's guard: it refuses every ALWAYS row too (nothing dangerous was opened or left out), the SINCE rows are what this closes, and the new rows of test_guard.py bite
    write(tree, {m.GUARD: real[m.GUARD]}); assert passes(m.GUARD_TEST).returncode != 0
    spec = importlib.util.spec_from_file_location("danger", tree / m.DANGER_TEST); d = importlib.util.module_from_spec(spec); spec.loader.exec_module(d); old = d.load(tree / m.GUARD)
    assert not d.through(old, d.ALWAYS), ("today's guard lets through", d.through(old, d.ALWAYS)[:10]); refused = [c for c in d.SINCE if c not in d.through(old, d.SINCE)]; assert not refused, ("already refused today", refused[:10])
    assert {f: m.plan({**real, f: patched[f]})[0] == "change" for f in FILES} == {f: False for f in FILES}, "half applied = not as expected"
# j. the owner's only, never run by an agent
e = next(x for x in json.loads((HERE / "owner_scripts" / "registry.json").read_text(encoding="utf-8"))["scripts"] if x["id"] == "5449")
assert e["kind"] == "owner-only" and e["file"] == SCRIPT.name, e
assert {f: read(f) for f in FILES} == real, "the live files are never written"
shutil.rmtree(tmp, ignore_errors=True)
print("ok #5449 owner script")
