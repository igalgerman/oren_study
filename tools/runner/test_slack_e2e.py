"""#1906 #1889 the Slack/dot e2e script: cases 1-5, 8, 10, 12, 13-18 pass on fakes, 9 passes or waits (PENDING) for its PR, a FAIL is a failing test, the report is written.
Run: python3 tools/runner/test_slack_e2e.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"   # #325/#229: tests never touch the live .runs or start real side jobs
sys.path.insert(0, str(Path(__file__).resolve().parent))
import slack_e2e as E

res = {n: (st, d) for n, _, st, _, d in E.run()}
assert set(res) == {1, 2, 3, 4, 5, 8, 9, 10, 12, 13, 14, 15, 16, 17, 18}, res
for n in (1, 2, 3, 4, 5, 8, 10, 12, 13, 14, 15, 16, 17, 18): assert res[n][0] == "PASS", (n, res[n])
for n in (9,): assert res[n][0] in ("PASS", "PENDING"), (n, res[n])
assert not [n for n, (st, _) in res.items() if st == "FAIL"], res

def boom(): raise AssertionError("broken on purpose")
bad = E.run([(99, "x", boom)]); assert bad[0][2] == "FAIL" and "broken on purpose" in bad[0][4], "an assertion in a case is a FAIL, not a crash"
def pend(): raise E.Pending("waits")
assert E.run([(98, "x", pend)])[0][2] == "PENDING", "PENDING is its own status, never PASS"

rp = Path(tempfile.mkdtemp()) / "sub" / "r.md"
assert E.main(["--report", str(rp)]) == 0 and rp.exists(), "the script exits 0 without FAIL and writes the report"
t = rp.read_text(encoding="utf-8"); assert "| 1 |" in t and "PASS" in t and "seconds" in t, "the report has a row per case with timings"
try: E.main(["--nope"]); raise AssertionError("unknown flag must exit 2")
except SystemExit as e: assert e.code == 2
print("ok")
