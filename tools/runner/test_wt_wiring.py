"""#5251: the watchdog runs tools/wt_clean.py --apply once a day; only folders the cleaner calls CLEAN go. Run: python3 tools/runner/test_wt_wiring.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys, time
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
assert 'bg_run("wtclean_tick", wtclean_tick)' in open(W.__file__, encoding="utf-8").read(), "the main loop runs it"
print("test_wt_wiring: ok")
