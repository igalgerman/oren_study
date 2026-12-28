"""#5370 (also #5397, #5499, #5494 and what was left of #5311): the owner script that stops the command guard from reading the text of a file as commands works on a fake repo:
--check changes nothing, backup first, an unexpected file = nothing changed, already done = untouched, --undo deletes only what the script made, unknown flag = exit 2, the live files are
never written. The patched guard then passes the whole tools/runner/test_guard.py and the dangerous-commands test in a fake tree, and still holds the changes of #5888 and #5623;
today's guard refuses every new allowed row. Everything runs in temp folders. Run: python3 tools/test_owner_script_5370.py"""
import contextlib, importlib.util, io, json, shutil, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; REPO = HERE.parent; SCRIPTS = HERE / "owner_scripts"; SCRIPT = SCRIPTS / "5370_guard_file_text.py"
def load(path, name):
    s = importlib.util.spec_from_file_location(name, path); x = importlib.util.module_from_spec(s); s.loader.exec_module(x); return x
m = load(SCRIPT, "owner5370")
FILES = tuple(m.EDITS); SETTINGS, DANGER_TEST = ".claude/settings.json", "tools/runner/test_guard_dangerous.py"
read = lambda f: (REPO / f).read_text(encoding="utf-8")
real = {f: read(f) for f in (*FILES, DANGER_TEST)}
tmp = Path(tempfile.mkdtemp(prefix="t5370-")); count = iter(range(99)); lane = lambda: "lane/1"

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
def undo(co):
    out = io.StringIO()
    with contextlib.redirect_stdout(out): rc = m.undo(root=co)
    return rc, out.getvalue()
def state(co): return git(co, "for-each-ref"), git(co / ".." / "hub.git", "for-each-ref"), git(co, "status", "--porcelain"), git(co, "worktree", "list")
def tests_pass(files, why):
    """The whole guard test and the dangerous-commands test, on a tree with these files."""
    tree = tmp / f"tree{next(count)}"; write(tree, {**files, SETTINGS: read(SETTINGS)})
    for f in (m.GUARD_TEST, DANGER_TEST):
        p = subprocess.run([sys.executable, str(tree / f)], capture_output=True, text=True, encoding="utf-8"); assert p.returncode == 0, (why, f, p.stderr[-3000:])
    return tree
def rows(test_text):
    """(must stay refused, must pass) of a guard test text, without running its asserts."""
    space = {"__name__": "rows", "__file__": str(REPO / m.GUARD_TEST)}
    exec(compile(test_text.split("\nbad = [c for c in BYPASS")[0], "test_guard_rows", "exec"), space)
    folder = Path(space["_F"]).parent.name          # a temp folder with a random name: one fixed name, so rows of two runs can be compared
    fixed = lambda cmds: [c.replace(folder, "guard-test-x") for c in cmds]
    return fixed(space["BLOCK"] + space["BYPASS"]), fixed(space["ALLOW"] + space["OK_STILL"]), fixed(space.get("_ALONE", []))

# before the owner ran it: the real files are the input. After (the fix is on main): only the guard tests below are checked, so a later reviewed edit of the guard does not turn this test red.
only = lambda files: {f: files[f] for f in FILES}
status, new = m.plan(only(real))
if "def python_text(" in real[m.GUARD]: status = "in"
assert status in ("change", "in"), ("the real guard: the script applies, or it is already in", status)
if status == "change":
    base = only(real)
    co = fake(base); before = state(co)
    # a. --check changes nothing
    rc, opened, out = go(co, tmp / "b0", check=True)
    assert rc == 0 and not opened and "Nothing changed" in out and state(co) == before and not (tmp / "b0").exists(), out
    # b. the real run: backup of the old bytes, one branch with exactly the script's files, main and the checkout untouched, one PR, the undo is printed
    rc, opened, out = go(co, tmp / "b1")
    assert rc == 0 and opened == [m.BRANCH] and "Backup" in out and "5370_guard_file_text.py --undo" in out and "when that PR is merged" in out, out
    for f in FILES:
        for at in (tmp / "b1" / Path(f).name, co / f): assert at.read_text(encoding="utf-8") == real[f], f
        assert git(co, "show", f"origin/{m.BRANCH}:{f}") == new[f], f
    assert set(git(co, "diff", "--name-only", "origin/main", f"origin/{m.BRANCH}").split()) == set(FILES)
    assert git(co, "rev-parse", "origin/main") == git(co, "rev-parse", "main") and git(co, "status", "--porcelain") == "" and len(git(co, "worktree", "list").splitlines()) == 1
    # c. a second run while that branch is there: nothing more
    snap = state(co); rc, opened, out = go(co, tmp / "b2"); assert rc == 1 and not opened and state(co) == snap and m.BRANCH in out, out
    # d. --undo: a branch somebody added to stays; the script's own commit goes, here and on GitHub
    git(co, "checkout", "-q", m.BRANCH); write(co, {"other.txt": "x"}); git(co, "add", "-A"); git(co, "commit", "-q", "-m", "more"); git(co, "push", "-q", "origin", m.BRANCH); snap = state(co)
    rc, out = undo(co); assert rc == 1 and "Nothing changed" in out and state(co) == snap, out
    co = fake(base); before = state(co); rc, out = undo(co); assert rc == 1 and state(co) == before, out
    go(co, tmp / "u"); assert state(co) != before; rc, out = undo(co); assert rc == 0 and state(co) == before, out
    # e. after the merge --undo changes nothing and says to revert
    assert go(co, tmp / "u2")[0] == 0; git(co, "merge", "-q", "--ff-only", m.BRANCH); git(co, "push", "-q", "origin", "main"); snap = state(co)
    rc, out = undo(co); assert rc == 1 and "evert" in out and state(co) == snap, out
    # f. the PR could not be opened, or GitHub refuses the push: exit 2, and the printed --undo works
    for i, pushed in enumerate((True, False)):
        co = fake(base); before = state(co)
        if not pushed: git(co, "config", "remote.origin.pushurl", str(tmp / "no-such-hub.git"))
        rc, opened, out = go(co, tmp / f"b3{i}", pr_rc=1); assert rc == 2 and bool(opened) == pushed and "--undo" in out, out
        rc, out = undo(co); assert rc == 0 and state(co) == before, out
    # g. a file that is not as expected (an anchor gone or there twice, a half applied change): nothing changed, no backup
    first = m.EDITS[m.GUARD][0][0]
    for i, bad in enumerate(({**base, m.GUARD: real[m.GUARD].replace(first, "# gone\n")}, {**base, m.GUARD: real[m.GUARD] + first}, {**base, m.GUARD_TEST: "print(1)\n"}, {**base, m.GUARD: new[m.GUARD]})):
        co = fake(bad); before = state(co); rc, opened, out = go(co, tmp / f"e{i}")
        assert rc == 1 and not opened and state(co) == before and not (tmp / f"e{i}").exists() and "Nothing changed" in out, (i, out)
    # h. already on main: nothing to do
    assert m.plan(new)[0] == "done"
    co = fake(new); before = state(co); rc, opened, out = go(co, tmp / "f"); assert rc == 0 and not opened and state(co) == before, out
    patched = {**real, **new}
else: patched = real
# i. an unknown flag: exit 2
for flags in (["--bogus"], ["--check", "--undo"]): assert subprocess.run([sys.executable, str(SCRIPT), *flags], capture_output=True).returncode == 2, flags
# j. the patched guard passes the whole guard test and refuses every dangerous command
tree = tests_pass(patched, "patched")
if status == "change":
    # k. no old row is dropped or weakened, and every new allowed row is a false stop of today's guard, but for the few that must keep passing (_ALONE)
    (old_no, old_ok, _), (no, ok, alone) = rows(real[m.GUARD_TEST]), rows(patched[m.GUARD_TEST])
    assert not set(old_no) - set(no) and not set(old_ok) - set(ok) and len(no) > len(old_no) and len(ok) > len(old_ok)
    assert not set(real[m.GUARD_TEST].splitlines()) - set(patched[m.GUARD_TEST].splitlines())
    today = load(REPO / m.GUARD, "guard_today"); passes = [c for c in ok if c not in old_ok and not today.check(c, branch=lane)]; assert alone and passes == alone, ("no false stop today", passes)
    # l. the guard changes of #5888 and #5623 (on main) are still whole after this one: their scripts find their work done
    for name in ("5888_guard_wrapped_inline.py", "5623_guard_test_file.py"):
        o = load(SCRIPTS / name, "other_" + name[:4]); assert o.plan({f: patched[f] for f in o.EDITS})[0] == "done", name
# m. the owner's only, never run by an agent
e = json.loads((SCRIPTS / "registry" / "5370.json").read_text(encoding="utf-8"))
assert e["kind"] == "owner-only" and e["reason"] == "settings" and e["file"] == SCRIPT.name, e
assert {f: read(f) for f in real} == real, "the live files are never written"
shutil.rmtree(tmp, ignore_errors=True)
print("ok #5370 owner script")
