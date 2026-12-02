"""#829 interaction-limit reminder: 20 days left = quiet, 13 days = one alarm (then daily), gone = alarm, renewed = cleared.
Run: python3 tools/runner/test_interaction_limit.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import json, time
import interaction_limit as L

D = 86400; NOW = 1_800_000_000
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def gh(exp):          # fake `gh api .../interaction-limits` answer: fetch(repo, login) -> (rc, out), like runner.run
    return lambda repo, login: (0, json.dumps({"limit": "collaborators_only", "origin": "repository", "expires_at": iso(exp)}) if exp else "{}")
def run(exp, now, repos=("o/infra",)):
    told, sent = [], []
    L.tick(told.append, lambda *_: None, now=now, send=sent.append, fetch=gh(exp), repos=repos)
    return told, sent

# 20 days left: quiet
t, s = run(NOW + 20 * D, NOW); assert t == [] and s == [], t
# 13 days: ONE alarm naming repo, date, exact command; same day again: quiet
t, s = run(NOW + 13 * D, NOW + 1); assert len(t) == 1 and len(s) == 1, t
for need in ("o/infra", iso(NOW + 13 * D)[:10], "gh api -X PUT repos/o/infra/interaction-limits -f limit=collaborators_only -f expiry=six_months"):
    assert need in t[0], (need, t[0])
t, _ = run(NOW + 13 * D, NOW + 3600); assert t == []
# next day: repeats
t, _ = run(NOW + 13 * D, NOW + 1 + D + 60); assert len(t) == 1, t
# renewed (far expiry): cleared, and a later new window starts fresh
t, _ = run(NOW + 180 * D, NOW + 2 * D); assert t == []
assert json.loads((L.RUNS / L.STATE).read_text()).get("sent") == {}
# gone (empty answer): immediate alarm; two repos alarm separately
t, _ = run(None, NOW + 3 * D, repos=("o/infra", "o/game")); assert len(t) == 2 and "gone" in t[0].lower(), t
# a gh failure is not an alarm
told = []; L.tick(told.append, lambda *_: None, now=NOW + 9 * D, send=told.append, fetch=lambda r, login: (1, "HTTP 502"), repos=("o/x",)); assert told == []

# #1388: the limit is read with a login that is allowed to: the App first, the owner login when the App is refused (fake answer per login)
def per_login(answers, calls):
    """answers: {repo: {login: (rc, out)}}; a login with no entry is refused (403)."""
    def f(repo, login):
        calls.append((repo, login)); return answers.get(repo, {}).get(login, (1, "HTTP 403: Resource not accessible by integration"))
    return f
ok13 = (0, json.dumps({"expires_at": iso(NOW + 13 * D)}))
calls = []; told, sent = [], []
L.tick(told.append, lambda *_: None, now=NOW + 40 * D, send=sent.append, fetch=per_login({"o/a": {"app": ok13}, "o/b": {"owner": ok13}, "o/c": {"app": ok13, "owner": ok13}}, calls), repos=("o/a", "o/b", "o/c"))
assert len(told) == 3 and all(f"o/{x}" in " ".join(told) for x in "abc"), told                    # all three repos are read and alarm on their 13 days: the owner login answered for o/b
assert [c for c in calls if c[0] == "o/a"] == [("o/a", "app")] and [c for c in calls if c[0] == "o/b"] == [("o/b", "app"), ("o/b", "owner")], calls   # owner login only when the App is refused
assert json.loads((L.RUNS / L.STATE).read_text()).get("unreadable") == {}, "readable repos leave no unreadable record"

# #1388: a repo that stays unreadable for 24 hours gives ONE alarm to the orchestrator (tell, never the owner) naming the repo and the error
T0 = NOW + 100 * D; calls = []; told, sent = [], []
dead = per_login({}, calls)
tick = lambda now: L.tick(told.append, lambda *_: None, now=now, send=sent.append, fetch=dead, repos=("o/x",))
tick(T0); tick(T0 + 12 * 3600); tick(T0 + 23 * 3600); assert told == [], told                      # under 24 h: quiet
tick(T0 + 24 * 3600 + 60)
assert len(told) == 1 and "o/x" in told[0] and "403" in told[0] and "unreadable" in told[0].lower() and sent == [], (told, sent)
assert "gh api" not in told[0] or "interaction-limits" in told[0]                                   # no setting is changed by the code; the text only says what to look at
tick(T0 + 30 * 3600); tick(T0 + 60 * 3600); assert len(told) == 1, "one alarm, not one per hour"
# it recovers: the record clears, and a new outage starts a new 24 h clock
good = per_login({"o/x": {"owner": (0, json.dumps({"expires_at": iso(T0 + 150 * D)}))}}, [])
L.tick(told.append, lambda *_: None, now=T0 + 61 * 3600, send=sent.append, fetch=good, repos=("o/x",)); assert json.loads((L.RUNS / L.STATE).read_text()).get("unreadable") == {} and len(told) == 1
tick(T0 + 62 * 3600); tick(T0 + 80 * 3600); assert len(told) == 1, "a fresh outage is quiet again until it lasts 24 h"
tick(T0 + 86 * 3600 + 120); assert len(told) == 2, told
# an unparsable answer counts as unreadable too (not as 'fine')
T1 = T0 + 200 * D; told2 = []
junk = lambda repo, login: (0, "not json")
L.tick(told2.append, lambda *_: None, now=T1, send=lambda x: None, fetch=junk, repos=("o/y",)); L.tick(told2.append, lambda *_: None, now=T1 + 25 * 3600, send=lambda x: None, fetch=junk, repos=("o/y",))
assert len(told2) == 1 and "o/y" in told2[0], told2
print("ok")
