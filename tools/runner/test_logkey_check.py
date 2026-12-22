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
assert asked[0] != asked[1] and "תזכורת" in asked[0]       # the text differs per Israel day

# the daily reminder through the REAL owner_q duplicate check (fake gh): a second post after 24 h, none within 24 h
import owner_q as OQ, tempfile
from pathlib import Path
class FakeGH:
    def __init__(self): self.comments, self.issue = [], {"state": "OPEN", "labels": []}; self.calls = []
    def __call__(self, *a, **kw):
        self.calls.append(a)
        if a[:2] == ("issue", "list"): return 0, json.dumps([{"number": 900, "title": OQ.TITLE}])
        if a[:2] == ("issue", "view") and a[2] == "1567":
            return 0, json.dumps({"state": self.issue["state"], "labels": [{"name": l} for l in self.issue["labels"]]})
        if a[:2] == ("issue", "view"): return 0, json.dumps({"comments": self.comments})
        if a[:2] == ("api", "graphql"):
            return 0, json.dumps({"data": {"repository": {"issue": {"comments": {"pageInfo": {"hasNextPage": False, "endCursor": ""}, "nodes": self.comments}}}}})
        if a[:2] == ("issue", "comment") and a[2] == "900":
            self.comments.append({"body": a[a.index("--body") + 1], "url": "https://x/y/issues/900#c", "reactionGroups": []}); return 0, "https://x/y/issues/900#c\n"
        if a[:2] == ("issue", "reopen"): self.issue["state"] = "OPEN"
        if a[:2] == ("issue", "close"): self.issue["state"] = "CLOSED"
        if a[:2] == ("issue", "edit"):
            if "--add-label" in a: self.issue["labels"].append(a[a.index("--add-label") + 1])
            if "--remove-label" in a: self.issue["labels"].remove(a[a.index("--remove-label") + 1])
        return 0, ""
g = FakeGH(); OQ.GH = g; OQ.STATE = Path(tempfile.mkdtemp()) / "oq.json"; OQ.TRANSLATE = None
real_ask = lambda q: OQ.post("#1567", q, gh=g)
st2 = os.path.join(tempfile.mkdtemp(), "s2.json"); DAY = 86400; t0 = 1.7e9
n_posts = lambda: sum(1 for c in g.comments if "owner-q:" in c["body"])
L.run(lambda u: 401, real_ask, st2, t0, g);              assert n_posts() == 1
L.run(lambda u: 401, real_ask, st2, t0 + 3600, g);       assert n_posts() == 1       # none within 24 h
L.run(lambda u: 401, real_ask, st2, t0 + DAY + 1, g);    assert n_posts() == 2       # a fresh one after 24 h
assert g.comments[0]["body"] != g.comments[1]["body"]

# #1567 stays open with ready-for-human while the key is missing; closed when the check returns 200
g = FakeGH(); g.issue = {"state": "CLOSED", "labels": []}                      # the merge closed it
asked.clear(); st3 = os.path.join(tempfile.mkdtemp(), "s3.json")
L.run(lambda u: 401, ask, st3, t0, g)
assert g.issue == {"state": "OPEN", "labels": ["ready-for-human"]}, g.issue
import stats; assert [(e["issue"], e["event"]) for e in stats.read_events()] == [(1567, "reopen")]      # #4213: marked for health Q5
g.issue = {"state": "OPEN", "labels": ["ready-for-human"]}; g.calls.clear()
L.run(lambda u: 401, ask, st3, t0 + DAY + 1, g)
assert g.issue == {"state": "OPEN", "labels": ["ready-for-human"]} and not [c for c in g.calls if c[1] in ("edit", "reopen")]   # nothing to change
assert L.run(lambda u: 200, ask, st3, t0, g) == (0, "log key ok")
assert g.issue == {"state": "CLOSED", "labels": []}, g.issue
g.calls.clear(); L.run(lambda u: 200, ask, st3, t0, g)
assert not [c for c in g.calls if c[1] in ("close", "edit", "reopen")]          # a closed issue stays closed

# #1625: in a cloud session the GitHub App JWT path can crash (the cryptography module fails to load; a pyo3 panic is a BaseException, not an
# Exception). The check falls back to the plain gh login, or skips only the issue part, exits 0 and says which.
class Panic(BaseException): pass
def jwt_boom(*a, **kw): raise Panic("cryptography failed to load")
g = FakeGH(); g.issue = {"state": "OPEN", "labels": ["ready-for-human"]}
rc, line = L.run(lambda u: 200, ask, st3, t0, jwt_boom, plain=g)            # App path dies, plain gh login works: issue still closed
assert rc == 0 and line.startswith("log key ok") and "plain gh login" in line, (rc, line)
assert g.issue == {"state": "CLOSED", "labels": []}, g.issue
dead = lambda *a, **kw: (1, "gh: not logged in")
g = FakeGH(); g.issue = {"state": "OPEN", "labels": ["ready-for-human"]}
rc, line = L.run(lambda u: 200, ask, st3, t0, jwt_boom, plain=dead)         # both fail: only the issue-close part is skipped
assert rc == 0 and line.startswith("log key ok") and "skipped" in line and "issue" in line, (rc, line)
rc, line = L.run(lambda u: 200, ask, st3, t0, lambda *a, **kw: (1, "boom"), plain=dead); assert rc == 0 and line.startswith("log key ok")   # a plain gh error never crashes it
asked.clear(); rc, line = L.run(lambda u: 401, ask, os.path.join(tempfile.mkdtemp(), "s9.json"), t0, jwt_boom, plain=dead)
assert rc == 1 and line.startswith(L.MSG) and len(asked) == 1, (rc, line)     # a missing key still says so and asks (the issue part is skipped)
for ex in (KeyboardInterrupt, SystemExit):                                  # a real stop is never swallowed
    def stop(*a, **kw): raise ex()
    try: L.run(lambda u: 200, ask, st3, t0, stop, plain=dead); raise AssertionError("swallowed " + ex.__name__)
    except ex: pass
print("RESULT logkey_check ok")
