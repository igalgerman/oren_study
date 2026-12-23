"""#5251: the watchdog runs tools/wt_clean.py --apply once a day; only folders the cleaner calls CLEAN go. Run: python3 tools/runner/test_wt_wiring.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import subprocess, sys, time
from pathlib import Path
sys.argv.append("--dry-run")
import watchdog as W
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wt_clean

tmp = Path(tempfile.mkdtemp(prefix="wt-wiring-"))
clean, fresh = tmp / "wt-old", tmp / "wt-new"
for d in (clean, fresh): d.mkdir(); (d / "f.txt").write_text("x")
old = time.time() - 3 * 86400
for p in (clean / "f.txt", clean): os.utime(p, (old, old))
orig = wt_clean.default_root; wt_clean.default_root = lambda: tmp
try:
    W.wtclean_tick()
    assert not clean.exists() and fresh.exists(), "the CLEAN folder is deleted, the KEPT one stays"
    clean.mkdir(); os.utime(clean, (old, old))
    W.wtclean_tick(); assert clean.exists(), "once a day"
finally: wt_clean.default_root = orig
# the daily step over real git folders with local-only work: every one stays, only the fully pushed one goes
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
clone("wt-pushed")
for p in sorted(root.rglob("*"), reverse=True): os.utime(p, (old, old))
kept = {"wt-dirty", "wt-untracked", "wt-untracked-hidden", "wt-stash", "wt-detached", "wt-unpushed", "wt-tag", "wt-nested"}
(W.R.RUNS / "wt_clean.day").unlink(); wt_clean.default_root = lambda: root
try: W.wtclean_tick()
finally: wt_clean.default_root = orig
assert {p.name for p in root.iterdir()} == kept, sorted(p.name for p in root.iterdir())

# a cleaner error is logged, not raised; one folder that cannot be deleted does not stop the others
lines, W_log, W_main = [], W.log, wt_clean.main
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
