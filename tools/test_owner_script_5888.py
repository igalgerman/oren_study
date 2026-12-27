"""#5888: the owner script that makes a wrapped inline script judged whole works on a fake repo: --check changes nothing, backup first, an unexpected file = nothing changed,
already done = untouched, --undo deletes only what the script made, unknown flag = exit 2, the live files are never written. The patched guard then passes the whole
tools/runner/test_guard.py and the dangerous-commands test (old rows and the new ones) in a fake tree; today's guard lets the new rows through.
Everything runs in temp folders. Run: python3 tools/test_owner_script_5888.py"""
import contextlib, importlib.util, io, json, shutil, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; REPO = HERE.parent; SCRIPT = HERE / "owner_scripts" / "5888_guard_wrapped_inline.py"
spec = importlib.util.spec_from_file_location("owner5888", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
FILES = tuple(m.EDITS); SETTINGS = ".claude/settings.json"
read = lambda f: (REPO / f).read_text(encoding="utf-8")
real = {f: read(f) for f in FILES}
tmp = Path(tempfile.mkdtemp(prefix="t5888-")); count = iter(range(99))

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

# before the owner ran it: the real files are the input. After (the fix is on main): only the guard tests below are checked, so a later reviewed edit of the guard does not turn this test red.
status, new = m.plan(real)
if "def quoted_parts(" in real[m.GUARD]: status = "in"
assert status in ("change", "in"), ("the real guard: the script applies, or it is already in", status)
if status == "change":
    co = fake(real); before = state(co)
    # a. --check changes nothing
    rc, opened, out = go(co, tmp / "b0", check=True)
    assert rc == 0 and not opened and "Nothing changed" in out and state(co) == before and not (tmp / "b0").exists(), out
    # b. the real run: backup of the old bytes, one branch with exactly the script's files, main and the checkout untouched, one PR, the undo is printed
    rc, opened, out = go(co, tmp / "b1")
    assert rc == 0 and opened == [m.BRANCH] and "Backup" in out and "Undo" in out, out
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
    co = fake(real); before = state(co); rc, out = undo(co); assert rc == 1 and state(co) == before, out
    go(co, tmp / "u"); assert state(co) != before; rc, out = undo(co); assert rc == 0 and state(co) == before, out
    # e. after the merge --undo changes nothing and says to revert
    assert go(co, tmp / "u2")[0] == 0; git(co, "merge", "-q", "--ff-only", m.BRANCH); git(co, "push", "-q", "origin", "main"); snap = state(co)
    rc, out = undo(co); assert rc == 1 and "evert" in out and state(co) == snap, out
    # f. the PR could not be opened: exit 2 and how to undo
    rc, opened, out = go(fake(real), tmp / "b3", pr_rc=1); assert rc == 2 and "Undo" in out, out
    # g. a file that is not as expected (an anchor gone or there twice, a half applied change): nothing changed, no backup
    first = m.EDITS[m.GUARD][1][0]
    for i, bad in enumerate(({**real, m.GUARD: real[m.GUARD].replace(first, "# gone\n")}, {**real, m.GUARD: real[m.GUARD] + first},
                             {**real, m.GUARD_TEST: "print(1)\n"}, {**real, m.GUARD: new[m.GUARD]}, {**real, m.DANGER_TEST: "x = 1\n"})):
        co = fake(bad); before = state(co); rc, opened, out = go(co, tmp / f"e{i}")
        assert rc == 1 and not opened and state(co) == before and not (tmp / f"e{i}").exists() and "Nothing changed" in out, (i, out)
    # h. already on main: nothing to do
    assert m.plan(new)[0] == "done"
    co = fake(new); before = state(co); rc, opened, out = go(co, tmp / "f"); assert rc == 0 and not opened and state(co) == before, out
    patched = new
else: patched = real
# i. an unknown flag: exit 2
for flags in (["--bogus"], ["--check", "--undo"]): assert subprocess.run([sys.executable, str(SCRIPT), *flags], capture_output=True).returncode == 2, flags
# j. the patched guard passes the whole guard test and refuses every dangerous command
tree = tmp / "tree"; write(tree, {**patched, SETTINGS: read(SETTINGS)})
def passes(f): return subprocess.run([sys.executable, str(tree / f)], capture_output=True, text=True, encoding="utf-8")
for f in (m.GUARD_TEST, m.DANGER_TEST): p = passes(f); assert p.returncode == 0, (f, p.stderr[-3000:])
def load(path, name):
    s = importlib.util.spec_from_file_location(name, path); x = importlib.util.module_from_spec(s); s.loader.exec_module(x); return x
if status == "change":
    # k. no old row is dropped or weakened: the script only adds to the tests
    d = load(tree / m.DANGER_TEST, "danger_new"); write(tree, {"old/" + m.DANGER_TEST: real[m.DANGER_TEST]}); o = load(tree / "old" / m.DANGER_TEST, "danger_old")
    assert d.ALWAYS == o.ALWAYS and d.ON_MAIN == o.ON_MAIN and d.SINCE[:len(o.SINCE)] == o.SINCE and len(d.SINCE) > len(o.SINCE)
    for f in (m.GUARD_TEST, m.DANGER_TEST): assert not (set(real[f].splitlines()) - set(patched[f].splitlines()) - {l for l in real[f].splitlines() if m._SINCE_END in l}), f
    # l. today's guard lets new rows through, for every separator and inside `bash -c` and `eval`
    write(tree, {m.GUARD: real[m.GUARD]}); g = d.load(tree / m.GUARD)
    for mark in ("os; os", "os && os", "os || os", "os | os", "os & os", "os\nos", "bash -c", "eval "):
        forms = [c for c in d.rows(d.WRAPPED_INLINE, d.STEPS) if mark in c]
        assert d.through(g, forms), ("today's guard already refuses", mark)
# m. the owner's only, never run by an agent
e = next(x for x in json.loads((HERE / "owner_scripts" / "registry.json").read_text(encoding="utf-8"))["scripts"] if x["id"] == "5888")
assert e["kind"] == "owner-only" and e["reason"] == "settings" and e["file"] == SCRIPT.name, e
assert {f: read(f) for f in FILES} == real, "the live files are never written"
shutil.rmtree(tmp, ignore_errors=True)
print("ok #5888 owner script")
