"""#5542: the owner script renames the owner script registry in CLAUDE.md through a PR from main: --check changes nothing, backup first,
unexpected text = nothing changed, already done = untouched, --undo works before and after the merge, unknown flag = exit 2.
Run: python3 tools/test_owner_script_5542.py"""
import contextlib, importlib.util, io, os, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; REPO = HERE.parent; SCRIPT = HERE / "owner_scripts" / "5542_registry_path_rule.py"
spec = importlib.util.spec_from_file_location("owner5542", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
os.environ.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")

def git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True, encoding="utf-8", check=True).stdout

def repo(text):
    """A repo whose origin (a local bare clone of it) has a main branch holding CLAUDE.md = `text`."""
    d = Path(tempfile.mkdtemp(prefix="r5542-")); r = d / "work"; o = d / "origin.git"
    subprocess.run(["git", "init", "-q", "-b", "main", str(r)], check=True)
    (r / "CLAUDE.md").write_bytes(text.encode("utf-8"))
    git(r, "config", "core.autocrlf", "false"); git(r, "add", "-A"); git(r, "commit", "-q", "-m", "x")
    subprocess.run(["git", "clone", "-q", "--bare", str(r), str(o)], check=True)
    git(r, "remote", "add", "origin", str(o)); git(r, "fetch", "-q", "origin")
    return r

def run(**kw):
    out = io.StringIO()
    with contextlib.redirect_stdout(out): rc = m.main(**kw)
    return rc, out.getvalue()

def heads(r): return git(r, "ls-remote", "--heads", "origin")

def tmpdir(): return Path(tempfile.mkdtemp(prefix="t5542-"))

opened = []
def open_pr(root, branch, title, body): opened.append(branch); return 0

def merge(r, branch):
    git(r, "push", "-q", "origin", f"{branch}:main"); git(r, "fetch", "-q", "origin")

# the fixture: the real CLAUDE.md; where this checkout already holds the new name, the old one is put back
real = (REPO / "CLAUDE.md").read_bytes().decode("utf-8").replace("\r\n", "\n")
assert real.count(m.OLD) + real.count(m.NEW) == 1, "real CLAUDE.md: the old or the new name, exactly once"
old = real.replace(m.NEW, m.OLD); new = old.replace(m.OLD, m.NEW)

# a. --check changes nothing
r = repo(old); before = heads(r)
rc, out = run(root=r, check=True)
assert rc == 0 and "CHECK:" in out and heads(r) == before and git(r, "status", "--porcelain") == "" and m.BRANCH not in git(r, "branch"), out

# b. real run: one branch from main with that one name changed, a backup of the old file, the working copy untouched, one PR
tmp = tmpdir()
rc, out = run(root=r, tmp=tmp, open_pr=open_pr)
assert rc == 0 and opened == [m.BRANCH] and "Undo:" in out, out
assert git(r, "status", "--porcelain") == "" and (r / "CLAUDE.md").read_bytes().decode("utf-8") == old
git(r, "fetch", "-q", "origin")
assert git(r, "diff", "--name-only", "origin/main", f"origin/{m.BRANCH}").split() == ["CLAUDE.md"]
assert git(r, "show", f"origin/{m.BRANCH}:CLAUDE.md") == new
assert (tmp / "backup" / "CLAUDE.md").read_bytes() == old.encode("utf-8")

# c. the branch already exists: nothing changed
before = heads(r); rc, out = run(root=r, open_pr=open_pr)
assert rc == 1 and "already exists" in out and heads(r) == before and opened == [m.BRANCH], out

# d. --undo before the merge: the branch is gone here and on origin
rc, out = run(root=r, undo=True, open_pr=open_pr)
assert rc == 0 and m.BRANCH not in heads(r) and m.BRANCH not in git(r, "branch"), out
rc, out = run(root=r, undo=True, open_pr=open_pr); assert rc == 0 and "Nothing to undo" in out, out

# e. --undo after the merge: a second branch and PR that put the old name back
rc, out = run(root=r, tmp=tmpdir(), open_pr=open_pr); assert rc == 0, out
merge(r, m.BRANCH); opened.clear()
rc, out = run(root=r, undo=True, tmp=tmpdir(), open_pr=open_pr)
assert rc == 0 and opened == [m.BRANCH + "-undo"], out
git(r, "fetch", "-q", "origin")
assert git(r, "show", f"origin/{m.BRANCH}-undo:CLAUDE.md") == old

# f. already done: nothing new
r = repo(new); before = heads(r)
rc, out = run(root=r, open_pr=open_pr); assert rc == 0 and "Already done" in out and heads(r) == before, out

# g. unexpected text (missing, twice, or both names): nothing changed
for bad in ("# nothing here\n", old + m.OLD + "\n", old + m.NEW + "\n"):
    r = repo(bad); before = heads(r)
    rc, out = run(root=r, open_pr=open_pr); assert rc == 1 and "Nothing changed" in out and heads(r) == before, out

# h. the PR does not open: says so and how to undo
r = repo(old); rc, out = run(root=r, tmp=tmpdir(), open_pr=lambda *a: 1); assert rc == 2 and "--delete" in out, out

# i. not a repo root
rc, out = run(root=Path(tempfile.mkdtemp(prefix="e5542-"))); assert rc == 1, out
# j. unknown flag: exit 2 before any change
p = subprocess.run([sys.executable, str(SCRIPT), "--bogus"], capture_output=True, text=True); assert p.returncode == 2, p.returncode
# k. together with script 4119 (it rewrites the same line), in both orders: CLAUDE.md ends up with the new name
spec = importlib.util.spec_from_file_location("owner4119", HERE / "owner_scripts" / "4119_pc_setting_rule.py")
o = importlib.util.module_from_spec(spec); spec.loader.exec_module(o)
if o.MARK not in real:
    # 5542 first, then 4119
    first, err = o.apply(new); assert not err and first.count(m.NEW) == 1 and m.OLD not in first and len(first) <= o.CAP, err
    # 4119 first, then 5542: already done, not "Not as expected"
    first, err = o.apply(old); assert not err and first.count(m.NEW) == 1 and m.OLD not in first, err
    assert m.plan(first) == ("done", None), m.plan(first)
    r = repo(first); before = heads(r)
    rc, out = run(root=r, open_pr=open_pr); assert rc == 0 and "Already done" in out and heads(r) == before, out
# the line as the earlier 4119 wrote it: 5542 still puts the new name in
status, text = m.plan(f"x, {m.SHORT} in the same PR.\n")
assert status == "change" and text == f"x, register it in `{m.NEW}` in the same PR.\n", (status, text)
print("ok #5542 owner script")
