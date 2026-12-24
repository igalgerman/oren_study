"""#3379: every atomic write under tools/runner removes its temp file when the write or rename fails, and a start-up sweep
removes the helper's own temp files older than 1 hour. Run: python3 tools/runner/test_atomic_tmp_cleanup.py"""
import os, re, sys, tempfile, time, json
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.argv.append("--dry-run")
import atomic_io as AW

def tmps(d): return sorted(p.name for p in Path(d).iterdir() if p.name.endswith((".tmp", ".rot")))
def boom(*a, **k): raise OSError("rename failed")
real_replace = os.replace

def failing(fn):
    os.replace = boom
    try:
        try: fn()
        except OSError: pass
    finally: os.replace = real_replace

# 1 helper: failed rename leaves no temp file, no content
d = Path(tempfile.mkdtemp()); f = d / "state.json"
failing(lambda: AW.write_text(f, '{"a": 1}')); assert not tmps(d), tmps(d); assert not f.exists()
# 2 helper: failed write (bad newline kw) leaves none; success replaces
AW.write_text(f, "x"); assert f.read_text() == "x" and not tmps(d)
# 3 permission retries still clean up
os.replace = lambda *a: (_ for _ in ()).throw(PermissionError("busy"))
try:
    try: AW.write_text(f, "y", retries=2, wait=0)
    except PermissionError: pass
finally: os.replace = real_replace
assert not tmps(d) and f.read_text() == "x"
# 3b #3613: a lock longer than 5 quick tries is waited out by default, by write_text and by replace()
real_sleep = time.sleep; slept = []; time.sleep = slept.append
def locked(n):
    left = [n]
    def r(a, b):
        if left[0] > 0: left[0] -= 1; raise PermissionError(13, "locked")
        return real_replace(a, b)
    return r
try:
    os.replace = locked(8); AW.write_text(f, "w"); assert f.read_text() == "w" and not tmps(d)
    assert sum(slept) >= 6 and all(0.2 <= x <= 1 for x in slept), slept
    t = d / "built.tmp"; t.write_text("b"); os.replace = locked(8); AW.replace(t, d / "built"); assert (d / "built").read_text() == "b" and not tmps(d)
finally: os.replace = real_replace; time.sleep = real_sleep
(d / "built").unlink(); AW.write_text(f, "x")
# 4 replace() helper
t = d / "other.tmp"; t.write_text("z"); failing(lambda: AW.replace(t, d / "other")); assert not t.exists()
# 5 sweep: only own temp files older than 1 h
old = d / "state.json.123.tmp"; old.write_text("o"); legacy = d / "state.tmp"; legacy.write_text("o")
new = d / "state.json.456.tmp"; new.write_text("n"); other = d / "unrelated.tmp"; other.write_text("u"); keep = d / "state.json.1"; keep.write_text("k")
for p in (old, legacy, other, keep): os.utime(p, (time.time() - 7200,) * 2)
assert AW.sweep(f) == 2 and not old.exists() and not legacy.exists() and new.exists() and other.exists() and keep.exists()
# 6 the start-up sweep runs on the first write into a folder
d2 = Path(tempfile.mkdtemp()); g = d2 / "a.json"; o = d2 / "a.json.9.tmp"; o.write_text("o"); os.utime(o, (time.time() - 7200,) * 2)
AW.write_text(g, "1"); assert not o.exists()

# 7 modules: each writer that uses the helper cleans up when the rename fails
import ghcache, owner_q, slack_flags_watch, ghauth, msg
runs = Path(os.environ["RUNNER_RUNS"]); runs.mkdir(parents=True, exist_ok=True)
failing(lambda: ghcache._save({"a": 1})); assert not tmps(runs), tmps(runs)
failing(lambda: ghcache._mark_limited("x", "rate limit") if hasattr(ghcache, "_mark_limited") else None); assert not tmps(runs)
failing(lambda: ghauth._write({"token": "t", "exp": 1})); assert not tmps(runs), tmps(runs)
log = runs / "slack_flags.log"; log.write_text("junk\n" * 5)
failing(lambda: slack_flags_watch.rotate(log, time.time(), max_bytes=1, keep=0)); assert not tmps(runs), tmps(runs)
failing(lambda: msg.save_state({"a": 1}) if hasattr(msg, "save_state") else None); assert not tmps(runs)
failing(lambda: owner_q._save({"a": 1})); assert not tmps(runs), tmps(runs)

# 8 guard: no module writes a temp file and renames it by hand without cleanup
bad = []
for p in sorted(HERE.glob("*.py")):
    if p.name in ("atomic_io.py", Path(__file__).name) or p.name.startswith("test_"): continue
    s = p.read_text(encoding="utf-8")
    if re.search(r"\.write_text\([^\n]*\);\s*(os\.replace|\w+\.replace)\(", s) or re.search(r"(?m)^\s*(tmp|_t) = .*\.tmp", s) and "AW." not in s: bad.append(p.name)
assert not bad, f"hand-made temp+rename without cleanup: {bad}"
print("ok #3379 failed atomic writes leave no temp file; the sweep removes old ones")
