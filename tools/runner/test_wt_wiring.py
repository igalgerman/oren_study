"""#5251: once a day the watchdog LISTS the stale wt- folders in its log and deletes nothing (owner-q:97f5d4078e75). Run: python3 tools/runner/test_wt_wiring.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import subprocess, sys, time
from pathlib import Path
sys.argv.append("--dry-run")
import watchdog as W
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wt_clean

old = time.time() - 3 * 86400
orig = wt_clean.default_root
# real folders: the daily step removes none of them; by hand (--apply) the cleaner still keeps every one with local-only work
def sh(d, *a):
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
    subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, env=env, timeout=60)
def write(d, name, text): (d / name).write_text(text, encoding="utf-8")
def commit(d, text): write(d, "a.txt", text); sh(d, "add", "a.txt"); sh(d, "commit", "-m", text)

top = Path(tempfile.mkdtemp(prefix="wt-daily-")); root = top / "work"; root.mkdir()
seed = top / "seed"; sh(top, "init", "-b", "main", str(seed)); commit(seed, "one")
remote = top / "remote.git"; sh(top, "clone", "--bare", str(seed), str(remote))
def clone(name, where=root): d = where / name; sh(top, "clone", str(remote), str(d)); return d
dirty = clone("wt-dirty"); write(dirty, "a.txt", "changed")
untracked = clone("wt-untracked"); write(untracked, "new.txt", "new")
hidden = clone("wt-untracked-hidden"); sh(hidden, "config", "status.showUntrackedFiles", "no"); write(hidden, "new.txt", "new")
stash = clone("wt-stash"); write(stash, "a.txt", "stashed"); sh(stash, "stash")
detached = clone("wt-detached"); sh(detached, "checkout", "--detach"); commit(detached, "local")
unpushed = clone("wt-unpushed"); commit(unpushed, "local")
tagged = clone("wt-tag"); sh(tagged, "checkout", "--detach"); commit(tagged, "tagged"); sh(tagged, "tag", "keep"); sh(tagged, "checkout", "main")
(root / "wt-nested").mkdir(); inner = clone("inner", root / "wt-nested"); commit(inner, "local")   # no .git on top, a clone inside
pushed = clone("wt-pushed")
write(pushed / ".git" / "info", "exclude", "secret.env\n"); write(pushed, "secret.env", "only copy")   # git-ignored file in a pushed clone
(root / "wt-loose").mkdir(); write(root / "wt-loose", "notes.txt", "only copy")                        # loose files, no git repo
for p in sorted(root.rglob("*"), reverse=True): os.utime(p, (old, old))
kept = {"wt-dirty", "wt-untracked", "wt-untracked-hidden", "wt-stash", "wt-detached", "wt-unpushed", "wt-tag", "wt-nested"}
listed_clean = {"wt-pushed", "wt-loose"}
def files(): return {p.relative_to(root).as_posix() for p in root.rglob("*") if ".git" not in p.relative_to(root).parts}
before, logged, W_log = files(), [], W.log
assert {"wt-pushed/secret.env", "wt-loose/notes.txt"} <= before
wt_clean.default_root, W.log = lambda: root, logged.append
try:
    W.wtclean_tick()
    assert files() == before, "the daily step deletes nothing: " + str(sorted(before - files()))
    for n in kept: assert any(f"KEPT  {n} " in l for l in logged), (n, logged)
    for n in listed_clean: assert any(f"CLEAN {n} " in l for l in logged), (n, logged)
    n = len(logged); W.wtclean_tick(); assert len(logged) == n, "once a day"
finally: wt_clean.default_root, W.log = orig, W_log
assert wt_clean.main(["--apply", "--root", str(root), "--checkout", str(W.R.ROOT)], out=lambda t: None) == 0
assert {p.name for p in root.iterdir()} == kept, sorted(p.name for p in root.iterdir())

# a cleaner error is logged, not raised; one folder that cannot be deleted does not stop the others
lines, W_main = [], wt_clean.main
W.log = lines.append
def boom(*a, **k): raise PermissionError("locked")
try:
    (W.R.RUNS / "wt_clean.day").unlink(); wt_clean.main = boom
    W.wtclean_tick()
finally: W.log, wt_clean.main = W_log, W_main
assert any("wt_clean tick" in l and "locked" in l for l in lines), lines
two = top / "two"; two.mkdir()
for n in ("wt-a", "wt-b"): (two / n).mkdir(); os.utime(two / n, (old, old))
rm, out = wt_clean.remove, []
wt_clean.remove = lambda d: boom() if d.name == "wt-a" else rm(d)
try: assert wt_clean.main(["--apply", "--root", str(two), "--checkout", str(W.R.ROOT)], out=out.append) == 1
finally: wt_clean.remove = rm
assert (two / "wt-a").exists() and not (two / "wt-b").exists(), out

assert 'bg_run("wtclean_tick", wtclean_tick)' in open(W.__file__, encoding="utf-8").read(), "the main loop runs it"
print("test_wt_wiring: ok")
