"""#5494: the owner script that makes the guard judge continued lines as one command works on a fake repo: --check changes nothing, backup first, an unexpected guard (also: the #5449
fixes not in yet) = nothing changed, already done = untouched, unknown flag = exit 2, the live files are never written. The before text is fixed in this test, so the dry run, the
backup, the real run and the undo always run. The guard on main passes the whole
tools/runner/test_guard.py (old rows and the new ones) in a fake tree. Everything runs in temp folders. Run: python3 tools/test_owner_script_5494.py"""
import contextlib, importlib.util, io, json, shutil, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; REPO = HERE.parent; SCRIPT = HERE / "owner_scripts" / "5494_guard_continued_lines.py"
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

# the input: a FIXED before text (the #5449 fixes in, #5494 not), so parts a to f run whatever main holds (PR 6262 put the change on main)
base = {
    m.GUARD: r'''import re

def check(cmd, branch=current_branch, depth=0):
    if not depth: cmd = drop_lane_push(drop_data_heredoc(cmd))          # #5449: only on the command as it was typed
    expanded = re.sub(r"\$\(|<\(|>\(|[()`]", ";", cmd)          # a `$(...)`, a subshell, a process substitution, backticks: their inside is a command too
    for text in dict.fromkeys((cmd, expanded)):
        pass
''',
    m.GUARD_TEST: '''BYPASS, OK_STILL = [], []
# ---------- #5449: false stops that pass now
print("ok")
'''}
status, new = m.plan(base); assert status == "change", status
# a. the #5449 fixes are not in yet: nothing changed
untouched({**base, m.GUARD: base[m.GUARD].replace(m.NEEDS, "")}, "z", "5449")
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
# the printed undo works: the branch is gone on both sides, everything is as before (checked on a second fake repo)
co2 = fake(base); before2 = state(co2); rc, _, out = go(co2, tmp / "b4"); assert rc == 0 and state(co2) != before2, out
undo = f"git branch -D {m.BRANCH} and git push origin --delete {m.BRANCH}"; assert undo in out, out
for step in undo.split(" and "): git(co2, *step.split()[1:])
assert state(co2) == before2
# d. a second run while that branch is there: nothing more
snap = state(co); rc, opened, out = go(co, tmp / "b2"); assert rc == 1 and not opened and state(co) == snap and m.BRANCH in out, out
# e. the PR could not be opened: exit 2 and how to undo
rc, opened, out = go(fake(base), tmp / "b3", pr_rc=1); assert rc == 2 and "Undo" in out, out
# f. a guard that is not as expected (an anchor changed, or there twice; a missing file; only half in): nothing changed, no backup
first = m.EDITS[m.GUARD][0][0]
for i, bad in enumerate(({**base, m.GUARD: base[m.GUARD].replace(first, "# gone\n")}, {**base, m.GUARD: base[m.GUARD] + first},
                         {**base, m.GUARD_TEST: "print(1)\n"}, {m.GUARD: base[m.GUARD]}, {**base, m.GUARD: new[m.GUARD]})): untouched(bad, f"e{i}", "")
# g. already on main: nothing to do, including when the combined #5449 delivery installed it
assert m.plan(new) == ("done", None) and m.plan(real) == ("done", None)
partial_status, partial_plan = m.plan({**real, m.GUARD_TEST: real[m.GUARD_TEST].replace(m.ROWS, "")})
assert partial_status not in ("done", "change") and partial_plan is None
for i, files in enumerate((new, real)):
    co = fake(files); before = state(co); rc, opened, out = go(co, tmp / f"f{i}")
    assert rc == 0 and not opened and state(co) == before and not (tmp / f"f{i}").exists() and out.startswith("Already done"), out          # owner_run.py is_done_output reads this start
# h. an unknown flag: exit 2
assert subprocess.run([sys.executable, str(SCRIPT), "--bogus"], capture_output=True).returncode == 2
# i. the guard with the change (now the one on main) passes the whole guard test: every old row and the new ones
tree = tmp / "tree"; write(tree, {**real, SETTINGS: (REPO / SETTINGS).read_text(encoding="utf-8")})
p = subprocess.run([sys.executable, str(tree / m.GUARD_TEST)], capture_output=True, text=True, encoding="utf-8"); assert p.returncode == 0, p.stderr[-3000:]
# j. the new rows bite: the same guard with only the joining switched off (in memory, on the copy) lets EVERY new refused row through
old = load("guard_before", tree / m.GUARD); rows = {"BYPASS": [], "OK_STILL": []}; exec(m.ROWS, rows); assert rows["BYPASS"]
passed = [c for c in rows["BYPASS"] if not old.check(c, branch=lambda: "lane/1")]; assert not passed, ("not refused with the change", passed)
old.joined = lambda cmd: []
refused = [c for c in rows["BYPASS"] if old.check(c, branch=lambda: "lane/1")]; assert not refused, ("refused without the change, so the row proves nothing", refused)
# k. the owner's only, never run by an agent; done, so nobody is asked to run it
e = json.loads((HERE / "owner_scripts" / "registry" / "5494.json").read_text(encoding="utf-8"))
assert e["kind"] == "owner-only" and e["status"] == "done" and e["file"] == SCRIPT.name, e
assert {f: (REPO / f).read_text(encoding="utf-8") for f in FILES} == real, "the live files are never written"
shutil.rmtree(tmp, ignore_errors=True)
print("ok #5494 owner script")
