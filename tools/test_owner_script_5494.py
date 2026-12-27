"""#5494: the owner script that makes the guard judge continued lines as one command works on a fake repo: --check changes nothing, backup first, an unexpected guard (also: the #5449
fixes not in yet) = nothing changed, already done = untouched, unknown flag = exit 2, the live files are never written. The patched guard then passes the whole
tools/runner/test_guard.py (old rows and the new ones) in a fake tree. Everything runs in temp folders. Run: python3 tools/test_owner_script_5494.py"""
import contextlib, importlib.util, io, json, shutil, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; REPO = HERE.parent; SCRIPT = HERE / "owner_scripts" / "5494_guard_continued_lines.py"; BEFORE = HERE / "owner_scripts" / "5449_guard_fixes.py"
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod
m = load("owner5494", SCRIPT)
FILES = (m.GUARD, m.GUARD_TEST); SETTINGS = ".claude/settings.json"
real = {f: (REPO / f).read_text(encoding="utf-8") for f in FILES}
tmp = Path(tempfile.mkdtemp(prefix="t5494-")); count = iter(range(99))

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
def untouched(files, name, word):
    co = fake(files); before = state(co); rc, opened, out = go(co, tmp / name)
    assert rc == 1 and not opened and state(co) == before and not (tmp / name).exists() and "Nothing changed" in out and word in out, (name, out)

# the input: the guard with the #5449 fixes in. Until the owner ran that script, they are applied here in memory.
s5449 = load("owner5449", BEFORE) if BEFORE.exists() else None
status, base = s5449.plan(real) if s5449 and m.plan(real)[0] != "done" else ("done", None)
if status == "change":
    untouched(real, "z", "5449")                         # a. today's guard: the #5449 fixes are not in yet
else: base = real
status, new = m.plan(base)
assert status in ("change", "done"), ("the script applies on top of #5449, or it is already in", status)
if status == "change":
    co = fake(base); before = state(co)
    # b. --check changes nothing: no branch, no backup, nothing on the fake GitHub
    rc, opened, out = go(co, tmp / "b0", check=True)
    assert rc == 0 and not opened and "Nothing changed" in out and state(co) == before and not (tmp / "b0").exists(), out
    # c. the real run: backup of the old bytes, one branch with exactly the two files, main and the checkout untouched, one PR, the undo is printed
    rc, opened, out = go(co, tmp / "b1")
    assert rc == 0 and opened == [m.BRANCH] and "Backup" in out and "Undo" in out, out
    for f in FILES:
        assert (tmp / "b1" / Path(f).name).read_text(encoding="utf-8") == base[f] and (co / f).read_text(encoding="utf-8") == base[f], f
        assert git(co, "show", f"origin/{m.BRANCH}:{f}") == new[f], f
    assert set(git(co, "diff", "--name-only", "origin/main", f"origin/{m.BRANCH}").split()) == set(FILES)
    assert git(co, "rev-parse", "origin/main") == git(co, "rev-parse", "main") and git(co, "status", "--porcelain") == "" and len(git(co, "worktree", "list").splitlines()) == 1
    # d. a second run while that branch is there: nothing more
    snap = state(co); rc, opened, out = go(co, tmp / "b2"); assert rc == 1 and not opened and state(co) == snap and m.BRANCH in out, out
    # e. the PR could not be opened: exit 2 and how to undo
    rc, opened, out = go(fake(base), tmp / "b3", pr_rc=1); assert rc == 2 and "Undo" in out, out
    # f. a guard that is not as expected (an anchor changed, or there twice; a missing file; only half in): nothing changed, no backup
    first = m.EDITS[m.GUARD][0][0]
    for i, bad in enumerate(({**base, m.GUARD: base[m.GUARD].replace(first, "# gone\n")}, {**base, m.GUARD: base[m.GUARD] + first},
                             {**base, m.GUARD_TEST: "print(1)\n"}, {m.GUARD: base[m.GUARD]}, {**base, m.GUARD: new[m.GUARD]})): untouched(bad, f"e{i}", "")
    untouched({**base, m.GUARD: base[m.GUARD].replace(m.NEEDS, "    pass\n")}, "e9", "5449")
    patched = new
else: patched = base
# g. already on main: nothing to do, including when the combined #5449 delivery installed it
assert m.plan(patched) == ("done", None)
partial_status, partial_plan = m.plan({**patched, m.GUARD_TEST: patched[m.GUARD_TEST].replace(m.ROWS, "")})
assert partial_status not in ("done", "change") and partial_plan is None
co = fake(patched); before = state(co); rc, opened, out = go(co, tmp / "f"); assert rc == 0 and not opened and state(co) == before, out
# h. an unknown flag: exit 2
assert subprocess.run([sys.executable, str(SCRIPT), "--bogus"], capture_output=True).returncode == 2
# i. the patched guard passes the whole guard test: every old row and the new ones
tree = tmp / "tree"; write(tree, {**patched, SETTINGS: (REPO / SETTINGS).read_text(encoding="utf-8")})
p = subprocess.run([sys.executable, str(tree / m.GUARD_TEST)], capture_output=True, text=True, encoding="utf-8"); assert p.returncode == 0, p.stderr[-3000:]
# j. the new rows bite: the guard without this change lets EVERY new refused row through
if status == "change":
    write(tree, {m.GUARD: base[m.GUARD]}); old = load("guard_before", tree / m.GUARD)
    rows = {"BYPASS": [], "OK_STILL": []}; exec(m.ROWS, rows)
    refused = [c for c in rows["BYPASS"] if old.check(c, branch=lambda: "lane/1")]; assert rows["BYPASS"] and not refused, ("already refused today, so the row proves nothing", refused)
    assert subprocess.run([sys.executable, str(tree / m.GUARD_TEST)], capture_output=True).returncode != 0
# k. the owner's only, never run by an agent
e = next(x for x in json.loads((HERE / "owner_scripts" / "registry.json").read_text(encoding="utf-8"))["scripts"] if x["id"] == "5494")
assert e["kind"] == "owner-only" and e["file"] == SCRIPT.name, e
assert {f: (REPO / f).read_text(encoding="utf-8") for f in FILES} == real, "the live files are never written"
shutil.rmtree(tmp, ignore_errors=True)
print("ok #5494 owner script")
