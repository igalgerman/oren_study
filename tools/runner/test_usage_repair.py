"""#3602: a stale usage read is asked again 3 times (5 min apart), then ONE alarm; a fresh read clears it. Run: python3 tools/runner/test_usage_repair.py"""
import os, sys, tempfile, json; os.environ["OREN_TEST"] = "1"; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import usage_repair as U
N = 100000
fresh, old = {"checked_at": N - 60}, {"checked_at": N - 3600}
assert U.step(fresh, N, {}) == (None, {})                                   # fresh: nothing
assert U.step(None, N, {}) == (None, {})                                    # no file: the panel health row says it; nothing to ask
a, st = U.step(old, N, {}); assert a == "retry" and st["asks"] == 1, (a, st)
assert U.step(old, N + 60, st)[0] is None                                   # not twice inside 5 min
a, st = U.step(old, N + 301, st); assert a == "retry" and st["asks"] == 2
a, st = U.step(old, N + 602, st); assert a == "retry" and st["asks"] == 3
assert U.step(old, N + 700, st)[0] is None                                  # the third ask still has its 5 min
a, st = U.step(old, N + 903, st); assert a == "alarm", a                    # still stale: ONE alarm
assert U.step(old, N + 1500, st)[0] is None                                 # never twice
a, st = U.step({"checked_at": N + 1600}, N + 1700, st); assert a == "clear" and st == {}   # a fresh read clears the repair
assert U.step({"checked_at": "2026-01-01T00:00:00Z"}, 1767225600 + 4000, {})[0] == "retry"   # the panel's ISO string
# the false alarm of the review: the numbers did not change all night (read_at old) but the reader checked a minute ago (checked_at fresh) = healthy, nothing asked
quiet = {"read_at": N - 8 * 3600, "checked_at": N - 60, "at": N - 60}
assert U.step(quiet, N, {}) == (None, {}), "a quiet night is not a stuck reader"
assert U.read_at_of({"read_at": N - 8 * 3600}) is None, "read_at alone is never the reader's health"
assert U.step({"read_at": N - 8 * 3600, "at": N - 3600}, N, {})[0] == "retry", "an older file without checked_at: judged by its write time"
d = tempfile.mkdtemp(); U.ask(d, N, {"asks": 2}); assert json.load(open(os.path.join(d, "usage_reread.request"))) == {"at": N, "n": 2}
print("test_usage_repair: ok")
