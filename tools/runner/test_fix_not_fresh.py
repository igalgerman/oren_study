"""#4846: FIX-NOT-FRESH alarm text when a cloud fix round did not run fresh. Run: python3 tools/runner/test_fix_not_fresh.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-4846-"); os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys; sys.argv.append("--dry-run")
import runner as r

f = r.fix_not_fresh
assert f(7, "remote", {"fix_session": "fresh"}) == "", "a fresh cloud round is silent"
assert f(7, "local", {}) == "" and f(7, "pc", None) == "", "a local round is never alarmed"
t = f(7, "remote", {"fix_session": "resumed"})
assert t.startswith("#7: ") and "fix_session=resumed" in t and "fix_fresh_session" in t, t
assert "fix_session=missing" in f(7, "remote", {}), "a cloud round that did not say how it ran is alarmed too"
import alarm_names as AN
assert AN.name_he("FIX-NOT-FRESH|#7") == AN.RULE_HE["FIX-NOT-FRESH"] + " #7"
print("test_fix_not_fresh ok")
