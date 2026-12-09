"""#3200: idle lanes with nothing independent to start -> one alarm with cause and counts."""
import os; os.environ["OREN_TEST"] = "1"
import nowork as N
st = {}
assert N.check(st, 0, 3, 0, 4, 0) is None                       # just started
m = N.check(st, 0, 3, 0, 4, 20 * 60)                            # all PRs wait on owner cards, no independent issue
assert m and "waiting on owner cards" in m and "4 item(s) wait on owner cards" in m and "0 independent" in m, m
assert N.check(st, 0, 3, 0, 4, 40 * 60) is None                 # one per episode
st = {}; N.check(st, 0, 3, 0, 0, 0); m = N.check(st, 0, 3, 0, 0, 16 * 60); assert "no ready work" in m, m
st = {}; N.check(st, 1, 3, 1, 0, 0); m = N.check(st, 1, 3, 1, 0, 16 * 60); assert "other" in m, m
st = {}; N.check(st, 0, 3, 0, 2, 0); assert N.check(st, 3, 3, 0, 2, 20 * 60) is None and st == {}   # lanes full: no alarm, episode reset
st = {}; N.check(st, 0, 3, 3, 0, 0); assert N.check(st, 0, 3, 3, 0, 20 * 60) is None   # enough work: starve alarm's job
print("ok #3200 nowork")
