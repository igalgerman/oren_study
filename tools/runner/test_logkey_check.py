# #1567 python3 tools/runner/test_logkey_check.py  (fake HTTP status, fake owner channel, temp state)
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, logkey_check as L
st = os.path.join(tempfile.mkdtemp(), "s.json"); asked = []
ask = asked.append
assert L.run(lambda u: 200, ask, st, 1e6) == (0, "log key ok") and not asked
assert "days=1" in L.URL and "key" not in L.URL
rc, line = L.run(lambda u: 401, ask, st, 1e6)
assert (rc, line) == (1, "cloud log key missing") and len(asked) == 1
q = asked[0]; assert "oren-game.pages.dev" in q and "x-admin-key" in q and "LOG_READ_KEY" in q and "DIAG_KEY" in q
assert L.run(lambda u: 401, ask, st, 1e6 + 3600)[0] == 1 and len(asked) == 1      # reminded at most once a day
assert L.run(lambda u: 401, ask, st, 1e6 + 86400 + 1)[0] == 1 and len(asked) == 2
assert L.run(lambda u: 503, ask, st, 9e9) == (0, "log key not checked (status 503)") and len(asked) == 2   # not a key problem
assert L.run(lambda u: 0, ask, st, 9e9)[0] == 0
print("RESULT logkey_check ok")
