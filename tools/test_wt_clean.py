"""#878 tools/wt_clean.py with a temp dir. Run: python3 tools/test_wt_clean.py"""
import os, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import wt_clean as W

NOW = time.time(); OLD = NOW - 3 * 86400
def mk(root, name, files=("a.txt",), age=3 * 86400, git=False):
    d = Path(root) / name; d.mkdir(parents=True)
    for f in files: (d / f).write_text("x", encoding="utf-8")
    if git: (d / ".git").write_text("gitdir: nowhere", encoding="utf-8")
    for p in sorted(d.rglob("*"), reverse=True) + [d]: os.utime(p, (NOW - age, NOW - age))
    return d

def fake_git(registered_dirs, dirty=(), unpushed=(), unreadable=()):
    def run(checkout, *a):
        c = Path(checkout)
        if a[:2] == ("worktree", "list"): return 0, "".join(f"worktree {d}\nHEAD abc\n\n" for d in registered_dirs)
        if a[:2] == ("worktree", "prune"): run.pruned = True; return 0, ""
        if c.name in unreadable: return 128, "fatal: not a git repository"
        if a[0] == "status": return 0, " M f\n" if c.name in dirty else ""
        if a[0] == "log": return 0, "abc1234 x\n" if c.name in unpushed else ""
        return 1, "?"
    run.pruned = False
    return run

with tempfile.TemporaryDirectory() as t:
    root = Path(t) / "work"; root.mkdir(); checkout = Path(t) / "checkout"; checkout.mkdir()
    reg = mk(root, "wt-1", git=True)                                  # registered worktree: never touched
    clean_nogit = mk(root, "wt-2")                                    # unregistered, no .git, old
    clean_git = mk(root, "wt-3", git=True)                            # unregistered, .git, nothing to commit or push
    dirty = mk(root, "wt-4", git=True)                                # uncommitted
    unpushed = mk(root, "wt-5", git=True)                             # unpushed commit
    recent = mk(root, "wt-6", age=3600)                               # modified 1 h ago
    broken = mk(root, "wt-7", git=True)                               # git cannot read it: kept
    other = mk(root, "keep-me")                                       # not wt-*: ignored
    nm = mk(root, "wt-8"); real = Path(t) / "real_modules"; real.mkdir(); (real / "m.js").write_text("x", encoding="utf-8")
    os.symlink(real, nm / "node_modules"); os.utime(nm, (OLD, OLD)); os.utime(nm / "a.txt", (OLD, OLD))   # node_modules link must not be followed
    run = fake_git([reg], dirty={"wt-4"}, unpushed={"wt-5"}, unreadable={"wt-7"})

    assert [p.name for p in W.stale(root, checkout, run)] == ["wt-2", "wt-3", "wt-4", "wt-5", "wt-6", "wt-7", "wt-8"]
    v = {p.name: W.verdict(p, NOW, run) for p in W.stale(root, checkout, run)}
    assert v["wt-2"][0] and v["wt-3"][0] and v["wt-8"][0], v
    assert v["wt-4"] == (False, "uncommitted changes") and v["wt-5"] == (False, "unpushed commits"), v
    assert not v["wt-6"][0] and "modified" in v["wt-6"][1] and not v["wt-7"][0] and "cannot read" in v["wt-7"][1], v

    # without --apply: only lists, deletes nothing, no prune
    lines = []
    assert W.main(["--root", str(root), "--checkout", str(checkout)], now=NOW, run=run, out=lines.append) == 0
    assert all(p.exists() for p in [reg, clean_nogit, clean_git, dirty, unpushed, recent, broken, nm]) and not run.pruned
    assert any(l.startswith("CLEAN wt-2") for l in lines) and any(l.startswith("KEPT  wt-4") for l in lines) and "3 clean, 4 kept" in lines[-2], lines

    # --apply: deletes only the clean ones, then prunes; the real modules behind the link stay
    lines = []
    assert W.main(["--root", str(root), "--checkout", str(checkout), "--apply"], now=NOW, run=run, out=lines.append) == 0, lines
    assert not clean_nogit.exists() and not clean_git.exists() and not nm.exists(), lines
    assert all(p.exists() for p in [reg, dirty, unpushed, recent, broken, other]) and run.pruned
    assert (real / "m.js").exists()
    assert "deleted 3" in lines[-1]

    # git worktree list failing: nothing listed, nothing deleted, exit 1
    bad = lambda c, *a: (1, "fatal")
    lines = []
    assert W.main(["--root", str(root), "--checkout", str(checkout), "--apply"], now=NOW, run=bad, out=lines.append) == 1 and dirty.exists()

# #5483: a real git in a temp dir (the fake cannot show what git reports): local work outside the branches is KEPT
def sh(d, *a):
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
    subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, env=env, timeout=60)

def commit(d, text):
    (d / "a.txt").write_text(text, encoding="utf-8"); sh(d, "add", "a.txt"); sh(d, "commit", "-m", text)

with tempfile.TemporaryDirectory() as t:
    t = Path(t); root = t / "work"; root.mkdir(); checkout = t / "checkout"
    seed = t / "seed"; sh(t, "init", "-b", "main", str(seed)); commit(seed, "one")
    remote = t / "remote.git"; sh(t, "clone", "--bare", str(seed), str(remote)); sh(t, "clone", str(remote), str(checkout))
    def clone(name):
        d = root / name; sh(t, "clone", str(remote), str(d)); return d
    detached = clone("wt-detached"); sh(detached, "checkout", "--detach"); commit(detached, "local")
    stash = clone("wt-stash"); (stash / "a.txt").write_text("stashed", encoding="utf-8"); sh(stash, "stash")
    tagged = clone("wt-tag"); sh(tagged, "checkout", "--detach"); commit(tagged, "tagged"); sh(tagged, "tag", "keep"); sh(tagged, "checkout", "main")
    pushed = clone("wt-pushed")
    pushed_detached = clone("wt-pushed-detached"); sh(pushed_detached, "checkout", "--detach")
    # #5260: a bare repo inside a wt- folder has no `.git`: seen all the same, so kept
    (root / "wt-bare").mkdir(); sh(t, "clone", "--bare", str(detached), str(root / "wt-bare" / "x.git"))
    for p in sorted(root.rglob("*"), reverse=True): os.utime(p, (NOW - 3 * 86400, NOW - 3 * 86400))
    bare = W.verdict(root / "wt-bare", NOW); assert not bare[0] and "bare repo" in bare[1], bare
    v = {p.name: W.verdict(p, NOW) for p in W.stale(root, checkout)}
    assert v == {"wt-detached": (False, "unpushed commits"), "wt-stash": (False, "unpushed commits"), "wt-tag": (False, "unpushed commits"),
                 "wt-pushed": (True, "clean"), "wt-pushed-detached": (True, "clean"), "wt-bare": bare}, v
    lines = []
    assert W.main(["--root", str(root), "--checkout", str(checkout), "--apply"], now=NOW, out=lines.append) == 0, lines
    assert all(p.exists() for p in [detached, stash, tagged]) and not pushed.exists() and not pushed_detached.exists(), lines

# #5644: a CLEAN folder that may hold the only copy of files says so in the listed reason
with tempfile.TemporaryDirectory() as t:
    t = Path(t); root = t / "work"; root.mkdir(); checkout = t / "checkout"
    seed = t / "seed"; sh(t, "init", "-b", "main", str(seed))
    (seed / ".gitignore").write_text("*.log\nnode_modules/\n", encoding="utf-8"); sh(seed, "add", ".gitignore"); commit(seed, "one")
    remote = t / "remote.git"; sh(t, "clone", "--bare", str(seed), str(remote)); sh(t, "clone", str(remote), str(checkout))
    loose = root / "wt-loose"; loose.mkdir(); (loose / "notes.txt").write_text("only copy", encoding="utf-8")
    (root / "wt-empty").mkdir()
    ignored = root / "wt-ignored"; sh(t, "clone", str(remote), str(ignored)); (ignored / "run.log").write_text("only copy", encoding="utf-8")
    modules = root / "wt-modules"; sh(t, "clone", str(remote), str(modules)); (modules / "node_modules").mkdir(); (modules / "node_modules" / "m.js").write_text("x", encoding="utf-8")
    for p in sorted(root.rglob("*"), reverse=True) + list(root.iterdir()): os.utime(p, (NOW - 3 * 86400, NOW - 3 * 86400))
    lines = []
    assert W.main(["--root", str(root), "--checkout", str(checkout)], now=NOW, out=lines.append) == 0
    got = {l.split()[1]: l.split("(", 1)[1][:-1] for l in lines if l.startswith("CLEAN")}
    assert got == {"wt-empty": "clean", "wt-ignored": "holds git-ignored files", "wt-loose": "no git repo, holds files", "wt-modules": "clean"}, lines

# #5260: Windows refuses to delete a read-only file (git's object files): the flag is cleared and the delete tried again; any other refusal still fails
with tempfile.TemporaryDirectory() as t:
    real_unlink = os.unlink
    def win_unlink(p, *a, **k):
        if not os.stat(p, **k).st_mode & 0o200: raise PermissionError(13, "Access is denied", str(p))
        return real_unlink(p, *a, **k)
    d = mk(t, "wt-ro"); (d / "a.txt").chmod(0o444)
    os.unlink = win_unlink
    try: assert W.remove(d) and not d.exists()
    finally: os.unlink = real_unlink
    d = mk(t, "wt-locked")
    def locked(p, *a, **k): raise PermissionError(13, "in use", str(p))
    os.unlink = locked
    try: W.remove(d); raise SystemExit("a locked file must fail")
    except PermissionError: pass
    finally: os.unlink = real_unlink

# unknown flag: exit 2, nothing runs
p = subprocess.run([sys.executable, str(Path(W.__file__)), "--nope"], capture_output=True, text=True, encoding="utf-8")
assert p.returncode == 2, p
# #878: psutil is in a requirements file and the setup script installs that file
root_ = Path(__file__).resolve().parent
assert "psutil" in [l.strip() for l in (root_ / "requirements.txt").read_text(encoding="utf-8").splitlines() if not l.startswith("#")]
assert "requirements.txt" in (root_ / "setup" / "setup.ps1").read_text(encoding="utf-8")
print("wt_clean tests OK")
