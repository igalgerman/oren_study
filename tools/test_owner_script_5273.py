"""#5273: the owner script makes `Blocked by` mean a real dependency only, in the instruction files, through a PR from main: --check/--diff change
nothing, backup first, unexpected text = nothing changed, already done = untouched, unknown flag = exit 2, and it applies to the REAL files.
Run: python3 tools/test_owner_script_5273.py"""
import contextlib, importlib.util, io, os, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; REPO = HERE.parent; SCRIPT = HERE / "owner_scripts" / "5273_blocked_by_wording.py"
spec = importlib.util.spec_from_file_location("owner5273", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
os.environ.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
FILES = ["CLAUDE.md", ".claude/commands/bug.md", ".claude/commands/idea.md", ".claude/commands/task.md", ".claude/skills/play-review/SKILL.md"]
STALE = ("Blocked by for overlaps", "so they run one after the other", "Overlap with an open issue = `Blocked by")

def git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True, encoding="utf-8", check=True).stdout

def repo(texts):
    """A repo whose origin (a local bare clone of it) has a main branch holding `texts`."""
    d = Path(tempfile.mkdtemp(prefix="r5273-")); r = d / "work"; o = d / "origin.git"
    subprocess.run(["git", "init", "-q", "-b", "main", str(r)], check=True)
    for name, t in texts.items():
        (r / name).parent.mkdir(parents=True, exist_ok=True); (r / name).write_bytes(t.encode("utf-8"))
    git(r, "config", "core.autocrlf", "false"); git(r, "add", "-A"); git(r, "commit", "-q", "-m", "x")
    subprocess.run(["git", "clone", "-q", "--bare", str(r), str(o)], check=True)
    git(r, "remote", "add", "origin", str(o)); git(r, "fetch", "-q", "origin")
    return r

def run(**kw):
    out = io.StringIO()
    with contextlib.redirect_stdout(out): rc = m.main(**kw)
    return rc, out.getvalue()

def heads(r): return git(r, "ls-remote", "--heads", "origin")

# the fixture: the real files; where this checkout already holds the new wording, the old one is put back
assert list(m.EDITS) == FILES
real = {f: (REPO / f).read_bytes().decode("utf-8").replace("\r\n", "\n") for f in FILES}
old = {}
for f, (a, b) in m.EDITS.items():
    assert real[f].count(a) == 1 or (b in real[f] and a not in real[f]), f"real {f}: old text once, or already done"
    old[f] = real[f] if a in real[f] else real[f].replace(b, a)
    assert "real dependency" in b, f
assert len(m.EDITS["CLAUDE.md"][1]) <= len(m.EDITS["CLAUDE.md"][0]), "CLAUDE.md is at its size cap: it must not grow"

# a. --check and --diff change nothing
r = repo(old); before = heads(r)
rc, out = run(root=r, check=True); assert rc == 0 and "CHECK:" in out and heads(r) == before and git(r, "status", "--porcelain") == ""
rc, out = run(root=r, diff=True); assert rc == 0 and all(f"+++ b/{f}" in out for f in FILES) and heads(r) == before

# b. real run: one branch from main with the five files changed, a backup of the old ones, the working copy untouched, a PR opened
opened = []; tmp = Path(tempfile.mkdtemp(prefix="t5273-"))
rc, out = run(root=r, tmp=tmp, open_pr=lambda root, br: opened.append(br) or 0)
assert rc == 0 and opened == [m.BASE] and "Undo:" in out, out
assert git(r, "status", "--porcelain") == "" and (r / "CLAUDE.md").read_bytes().decode("utf-8") == old["CLAUDE.md"]
git(r, "fetch", "-q", "origin")
assert sorted(git(r, "diff", "--name-only", "origin/main", f"origin/{m.BASE}").split()) == sorted(FILES)
for f in FILES:
    new = git(r, "show", f"origin/{m.BASE}:{f}")
    assert m.EDITS[f][1] in new and not any(s in new for s in STALE), f
    assert (tmp / "backup" / f).read_bytes() == old[f].encode("utf-8"), f"backup of {f}"
assert len(git(r, "show", f"origin/{m.BASE}:CLAUDE.md")) <= 10500

# c. already done: nothing new
r = repo({f: old[f].replace(*m.EDITS[f]) for f in FILES}); before = heads(r)
rc, out = run(root=r); assert rc == 0 and "Already done" in out and heads(r) == before

# d. unexpected text in any one file (missing, or twice): nothing changed at all
for f in FILES:
    for bad in ("# nothing here\n", old[f] + m.EDITS[f][0] + "\n"):
        r = repo({**old, f: bad}); before = heads(r)
        rc, out = run(root=r); assert rc == 1 and "Nothing changed" in out and f in out and heads(r) == before, (f, out)

# e. not a repo root
rc, out = run(root=Path(tempfile.mkdtemp(prefix="e5273-"))); assert rc == 1
# f. unknown flag: exit 2 before any change
p = subprocess.run([sys.executable, str(SCRIPT), "--bogus"], capture_output=True, text=True); assert p.returncode == 2, p.returncode
print("ok #5273 owner script")
