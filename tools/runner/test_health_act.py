"""#1223 System health build 2 (H5-H8 of docs/design/1068-system-health.md): red alarm + dead-man, healing ladder, the missing A actions,
the 'system OK' card and the daily line. Fake clock, fake gh, fake alarm, fake HTTP. Run: python3 tools/runner/test_health_act.py"""
import json, os, re, tempfile, time
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
from pathlib import Path
import health as H
import health_act as A
import beatcheck as B

T0 = 1_800_000_000; M = 60; HR = 3600
def ms_(**kw):
    """{id: colour or (colour, value)} -> the `metrics` table of state.json."""
    return {k: {"c": (v[0] if isinstance(v, tuple) else v), "v": (v[1] if isinstance(v, tuple) else 1.0), "since": T0} for k, v in kw.items()}

# ================= H5: red alarm =================
sent = []
alarm = lambda rule, subject, text, **kw: sent.append((rule, subject, text))
st = {}
A.alarm_reds(st, ms_(F2=("r", 120), F1="g", Q4="y"), T0, alarm)
assert [s[1] for s in sent] == ["F2"] and sent[0][0] == "HEALTH", sent                     # only red alarms; yellow and green never
A.alarm_reds(st, ms_(F2=("r", 120)), T0 + 5 * M, alarm)
assert len(sent) == 1, "one notice per red episode"
for t in (181 * M, 6 * HR, 23 * HR): A.alarm_reds(st, ms_(F2=("r", 120)), T0 + t, alarm)
assert len(sent) == 1, "silent for 24 h while it stays red (design 6.3)"
A.alarm_reds(st, ms_(F2=("r", 120)), T0 + 24 * HR + M, alarm)
assert len(sent) == 2 and "24 h" in sent[1][2], "still red after 24 h: one reminder"
A.alarm_reds(st, ms_(F2="g"), T0 + 25 * HR, alarm); A.alarm_reds(st, ms_(F2="r"), T0 + 25 * HR + M, alarm)
assert len(sent) == 3, "green then red again = a new episode"
sent.clear(); st = {"ladder": {k: {"stage": "failed", "tries": [{"action": "x", "result": "y"}] * 2} for k in A.OBSERVERS}}
A.alarm_reds(st, ms_(**{k: "r" for k in A.OBSERVERS}), T0, alarm)
assert sent == [], "observer metrics (own mechanism, own alarm) never get a HEALTH notice, even failed (design section 10)"
sent.clear(); st = {}
A.alarm_reds(st, ms_(C4="r", C5="r", Q7="r", O1="r", I5="r", F2="n"), T0, alarm)
assert sent == [], "metrics that have their own alarm (or are shown only) never get a second one; grey is never red"
sent.clear(); st = {"ladder": {"F2": {"stage": "acted"}, "F3": {"stage": "filed"}, "F4": {"stage": "failed"}, "F5": {"stage": "unfiled"}}}
A.alarm_reds(st, ms_(F2="r", F3="r", F4="r", F5="r"), T0, alarm)
assert sorted(s[1] for s in sent) == ["F4", "F5"], "no notice while an action is working or an issue is filed; only failed-twice / unfiled"
A.alarm_reds(st, ms_(F2="r", F3="r", F4="r", F5="r"), T0 + 3 * HR, alarm); assert len(sent) == 2, "failed / unfiled: one notice, not every 3 h"

# #6240: the existing live-site probe must alarm even when the ladder is quiet.
site = "https://game.example/"
probes = {}
sent.clear()
st = {"ladder": {"G1": {"stage": "waiting", "issue": 4766}}}

def site_reading(now, status):
    H.probe_site(probes, now, site, lambda url: status if url == site else 200)
    value, colour = H.g1(probes)
    A.alarm_reds(st, ms_(G1=(colour, value)), now, alarm)

for i in range(3):
    H.probe_site(probes, T0 + i * 5 * M, site, lambda url: 200)
site_reading(T0 + 15 * M, 404)
assert sent == [], "one failed probe stays yellow"
site_reading(T0 + 20 * M, 404)
assert len(sent) == 1 and sent[0][:2] == ("HEALTH", "G1"), "live outage alarms despite the waiting issue"
site_reading(T0 + 25 * M, 404)
assert len(sent) == 1, "continued outage stays quiet"
site_reading(T0 + 30 * M, 200)
site_reading(T0 + 35 * M, 200)
site_reading(T0 + 40 * M, 404)
assert len(sent) == 1, "recovery clears the alarm without sending another"
site_reading(T0 + 45 * M, 404)
assert len(sent) == 2, "a new outage alarms again after recovery"

# ================= H5: dead-man (beatcheck reads health.beat) =================
assert B.decide_health(None, T0, T0, {}) == ([], {}), "no health beat yet = nothing"
assert B.decide_health(T0 - 14 * M, T0 - 10, T0, {})[0] == [], "fresh enough (< 15 min)"
acts, hs = B.decide_health(T0 - 16 * M, T0 - 10, T0, {})
assert acts == ["alarm"] and hs["beat"] == T0 - 16 * M, "health silent 15 min while the watchdog is fresh = ONE alarm"
assert B.decide_health(T0 - 16 * M, T0 - 10, T0 + 5 * M, hs)[0] == [], "one alarm per stale beat"
assert B.decide_health(T0 - 16 * M, T0 - 20 * M, T0, {})[0] == [], "a dead watchdog explains a silent health job: the #365 path runs first"
assert B.decide_health(T0 - 16 * M, None, T0, {})[0] == [], "no watchdog beat: not this alarm either"
assert B.decide_health(T0 - 1, T0, T0 + 1, hs) == ([], {}), "a fresh beat resets"
told, st_ = [], {}
base = dict(beat=lambda: T0 - 10, now=lambda: T0, state=st_, terminals=lambda: [], kill=lambda a: 0, rm=lambda a: 0, lock_pid=lambda: None,
            stop_pid=lambda p: 0, start=lambda: 0, tell=lambda t: told.append(t) or 0, comment=lambda t: told.append("C:" + t), log=lambda m: None)
assert B.check({**base, "health_beat": lambda: T0 - 16 * M}) == [] and len(told) == 1 and "health" in told[0].lower(), told
B.check({**base, "health_beat": lambda: T0 - 16 * M}); assert len(told) == 1, "beatcheck state keeps the one-alarm rule between runs"
told.clear(); st2 = {}
B.check({**base, "state": st2, "beat": lambda: T0 - 20 * M, "health_beat": lambda: T0 - 16 * M})
assert told == [], "#2033: the first stale watchdog read only notes it (maybe sleep/wake); nothing is sent yet"
B.check({**base, "state": st2, "beat": lambda: T0 - 20 * M, "health_beat": lambda: T0 - 16 * M, "terminals": lambda: [{"name": "orchestrator", "state": "live"}]})
assert len(told) == 1 and "WATCHDOG STALE" in told[0], "stale watchdog: only the restart path"
assert "health_beat" in Path(B.__file__).read_text(encoding="utf-8") and "health.beat" in Path(B.__file__).read_text(encoding="utf-8")

# ================= H6: ladder =================
calls, issues = [], []
def mk_actions(results):
    it = iter(results)
    def f(env): calls.append(env["now"]); return next(it)
    return {"Q3": f}
def filer(id, title, body):
    if len(issues) >= 99: raise RuntimeError("down")
    issues.append((id, title, body)); return "created", 1000 + len(issues)
def step(st, ms, now, actions, **kw):
    return A.ladder(st, ms, now, actions, filer, env={"now": now}, log=lambda *a: None, **kw)

# success: act once, verify after 10 min, green = counted as fixed by itself
st = {}; acts = mk_actions([(True, "rerun 7")])
step(st, ms_(Q3="r"), T0, acts)
assert calls == [T0] and st["ladder"]["Q3"]["stage"] == "acted"
step(st, ms_(Q3="r"), T0 + 5 * M, acts); assert calls == [T0], "verify waits verify_min (10 min)"
step(st, ms_(Q3="g"), T0 + 11 * M, acts)
assert "Q3" not in st["ladder"] and st["fixed"][-1]["id"] == "Q3" and st["fixed"][-1]["ts"] == T0 + 11 * M, st
st = {}; calls.clear(); acts = mk_actions([(True, "rerun 7")])
step(st, ms_(Q3="r"), T0, acts); step(st, ms_(Q3="y"), T0 + 11 * M, acts)
assert "Q3" not in st["ladder"] and not st.get("fixed"), "yellow ends the episode but is not counted as fixed (green = done)"
calls.clear()
# retry: still red after verify -> ONE retry after 1 hour; failed again = failed twice (one notice, silent after)
st = {}; calls.clear(); acts = mk_actions([(True, "a1"), (True, "a2")])
step(st, ms_(Q3="r"), T0, acts); step(st, ms_(Q3="r"), T0 + 11 * M, acts)
assert st["ladder"]["Q3"]["stage"] == "retry_wait" and len(calls) == 1
step(st, ms_(Q3="r"), T0 + 59 * M, acts); assert len(calls) == 1, "the retry is 1 hour after the first attempt"
step(st, ms_(Q3="r"), T0 + 61 * M, acts); assert len(calls) == 2 and st["ladder"]["Q3"]["stage"] == "retried"
step(st, ms_(Q3="r"), T0 + 72 * M, acts)
l = st["ladder"]["Q3"]; assert l["stage"] == "failed" and len(l["tries"]) == 2, l
sent.clear(); A.alarm_reds(st, ms_(Q3="r"), T0 + 72 * M, alarm)
assert len(sent) == 1 and "a1" in sent[0][2] and "a2" in sent[0][2], "ONE owner notice naming the metric and both attempts"
n = len(calls); step(st, ms_(Q3="r"), T0 + 30 * HR, acts); assert len(calls) == n and st["ladder"]["Q3"]["stage"] == "failed", "silent until green"
step(st, ms_(Q3="g"), T0 + 31 * HR, acts); step(st, ms_(Q3="r"), T0 + 32 * HR, mk_actions([(True, "x")]))
assert st["ladder"]["Q3"]["stage"] == "acted", "green and red again starts the ladder again"
# one auto-fix per rule per hour (hard limit): two metrics with the same action name
st = {}; calls.clear()
same = lambda env: (calls.append(1), (True, "r"))[1]
two = {"Q3": same, "Q2": same}; A.ACTION_NAME.update({"Q3": "rerun-tests", "Q2": "rerun-tests"})
step(st, ms_(Q3="r", Q2="r"), T0, two)
assert len(calls) == 1 and "Q2" not in st.get("ladder", {}), "the second metric of the same rule waits (1 per rule per hour)"
step(st, ms_(Q3="r", Q2="r"), T0 + 61 * M, two); assert len(calls) == 2
# no A -> ONE express issue (title key, body without play data), cap 3 new per day, then 'unfiled' = notice
st = {}; issues.clear()
step(st, ms_(F2=("r", 120.5)), T0, {})
assert len(issues) == 1 and issues[0][1].startswith("Health: F2 ") and "120.5" in issues[0][2] and st["ladder"]["F2"]["stage"] == "filed"
step(st, ms_(F2=("r", 120.5)), T0 + 20 * M, {}); assert len(issues) == 1, "filed once while red"
step(st, ms_(F3="r", F4="r", F6="r"), T0 + 30 * M, {})
assert len(issues) == 3 and st["ladder"]["F6"]["stage"] == "unfiled", "at most 3 new health issues a day"
sent.clear(); A.alarm_reds(st, ms_(F6="r"), T0 + 31 * M, alarm); assert len(sent) == 1, "cannot be filed = the owner side is told"
step(st, ms_(F6="r"), T0 + 25 * HR, {}); assert st["ladder"]["F6"]["stage"] in ("filed", "unfiled") and len(issues) in (3, 4)
# an action that has no path here (False) goes to the express issue; a broken action never stops the others
st = {}; issues.clear()
def boom(env): raise RuntimeError("x")
step(st, ms_(Q3="r", Q2="r", F2="r"), T0, {"Q3": lambda env: (False, "skip: tier R"), "Q2": boom})
assert st["ladder"]["Q3"]["stage"] == "filed" and "F2" in st["ladder"], st
st = {}; issues.clear(); step(st, ms_(O1="r", C4="r", I5="r", Q7="r"), T0, {}); assert issues == [] and not st.get("ladder"), "owner-only and own-alarm metrics are not laddered"
# the finder: open -> comment, closed -> reopen, none -> create (search open AND closed first), never play data
rest = []
def fake_gh(path, method="GET", fields=None):
    rest.append((method, path, fields))
    if path.startswith("search/issues"): return {"items": fake_gh.items}
    return {"number": 77, "html_url": "u"}
fake_gh.items = []
rest.clear()
assert A.file_express("F2", "Health: F2 start to PR", "body", fake_gh, "o/r")[0] == "created"
# #3845: a created health issue has an Acceptance list, a lane, model, effort and ready-for-agent
_c = [f for m, p, f in rest if m == "POST" and p == "repos/o/r/issues"][0]
assert "## Acceptance" in _c["body"] and {"pack", "model:sonnet", "effort:medium", "ready-for-agent"} <= set(_c["labels[]"]), _c
rest.clear(); A.file_express("F2", "Health regression: F2 x", "body", fake_gh, "o/r", key="Health regression: ", labels=("pack", "P2"))
_c = [f for m, p, f in rest if m == "POST" and p == "repos/o/r/issues"][0]
assert "## Acceptance" in _c["body"] and {"pack", "model:sonnet", "effort:medium", "ready-for-agent", "P2"} <= set(_c["labels[]"]), _c
fake_gh.items = [{"number": 5, "title": "Health: F2 start to PR", "state": "closed"}]; rest.clear()
assert A.file_express("F2", "Health: F2 start to PR", "body", fake_gh, "o/r") == ("reopened", 5)
assert any(m == "PATCH" and p.endswith("/issues/5") for m, p, f in rest) and any(p.endswith("/issues/5/comments") for m, p, f in rest)
fake_gh.items = [{"number": 5, "title": "Health: F2 start to PR", "state": "open"}]; rest.clear()
assert A.file_express("F2", "Health: F2 start to PR", "body", fake_gh, "o/r") == ("commented", 5)
# #4037: a closed issue is reopened only after the metric's OWN window has passed since it closed (F2 = 24 h, Q5 = 7 days, no window in the label = 1 h)
assert A.window_s("F2") == 24 * 3600 and A.window_s("Q5") == 7 * 24 * 3600 and A.window_s("T1") == 6 * 3600 and A.window_s("F1") == 3600 and A.window_s("nope") == 3600
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
NOW_ = int(time.time())
fake_gh.items = [{"number": 5, "title": "Health: F2 start to PR", "state": "closed", "closed_at": iso(NOW_ - 3 * 3600)}]; rest.clear()
assert A.file_express("F2", "Health: F2 start to PR", "body", fake_gh, "o/r", now=NOW_) == ("wait", 5), "closed 3 h ago, window 24 h: wait"
assert not any(m == "PATCH" or m == "POST" for m, p, f in rest), rest
fake_gh.items = [{"number": 5, "title": "Health: F2 start to PR", "state": "closed", "closed_at": iso(NOW_ - 25 * 3600)}]; rest.clear()
assert A.file_express("F2", "Health: F2 start to PR", "body", fake_gh, "o/r", now=NOW_) == ("reopened", 5), "past the window: reopened as before"
# #5276: one card per red metric: an open `Health:` card takes the drift/step comment; no `Health regression:` card is created or reopened
both = [{"number": 2161, "title": "Health regression: C2 x", "state": "closed"}, {"number": 2294, "title": "Health: C2 x", "state": "open"}]
def two(path, method="GET", fields=None):
    rest.append((method, path, fields))
    if path.startswith("search/issues"):
        key = "Health regression: " if "Health%20regression" in path else "Health: "
        return {"items": [i for i in two.items if i["title"].startswith(key)]}
    return {"number": 99}
two.items = both; rest.clear()
assert A.file_express("C2", "Health regression: C2 x (drift)", "drift body", two, "o/r", key="Health regression: ") == ("commented", 2294)
assert [(m, p, f) for m, p, f in rest if m != "GET"] == [("POST", "repos/o/r/issues/2294/comments", {"body": "drift body"})], rest
two.items = both[:1]; rest.clear()
assert A.file_express("C2", "Health regression: C2 x", "b", two, "o/r", key="Health regression: ") == ("reopened", 2161), "no open Health: card: as before"
# #5388: the other direction: an open `Health regression:` card takes a red reading (with express + P1); no second `Health:` card is created or reopened
for old in ([], [{"number": 2161, "title": "Health: C2 x", "state": "closed"}]):
    two.items = [{"number": 2294, "title": "Health regression: C2 x (drift)", "state": "open"}, *old]; rest.clear()
    assert A.file_express("C2", "Health: C2 x", "red body", two, "o/r") == ("commented", 2294), rest
    assert [(m_, p_, f) for m_, p_, f in rest if m_ != "GET"] == [("POST", "repos/o/r/issues/2294/labels", {"labels[]": ["express", "P1"]}),
                                                              ("POST", "repos/o/r/issues/2294/comments", {"body": "red body"})], rest
two.items = [{"number": 2161, "title": "Health regression: C2 x", "state": "closed"}]; rest.clear()
assert A.file_express("C2", "Health: C2 x", "b", two, "o/r") == ("created", 99), "a closed regression card: as before"
# #5276: a reopened card loses its past Due line; a future one stays
old_body = "text\n\nDue: 2020-01-06 10:00\n**Due:** 2099-01-01 10:00\nmore"
def due_gh(path, method="GET", fields=None):
    rest.append((method, path, fields))
    if path.startswith("search/issues"): return {"items": [{"number": 5, "title": "Health: T1 x", "state": "closed"}]}
    return {"number": 5, "body": due_gh.body}
due_gh.body = old_body; rest.clear()
assert A.file_express("T1", "Health: T1 x", "b", due_gh, "o/r") == ("reopened", 5)
assert [f for m, p, f in rest if m == "PATCH"] == [{"state": "open", "body": "text\n\n**Due:** 2099-01-01 10:00\nmore"}], rest
due_gh.body = "no due line"; rest.clear(); A.file_express("T1", "Health: T1 x", "b", due_gh, "o/r")
assert [f for m, p, f in rest if m == "PATCH"] == [{"state": "open"}], "body untouched when there is nothing to remove"
# the ladder keeps a waiting filing in its own quiet stage and tries again next tick (no alarm, no `filed`)
waiting = lambda id, t, b: ("wait", 5)
stw = {}; A.ladder(stw, ms_(I4=("r", 94)), T0, {}, waiting, env={"now": T0}, log=lambda *a: None, sleep=lambda s: None)
assert stw["ladder"]["I4"]["stage"] == "waiting" and stw["issues_new"] == [], stw
al = []; A.alarm_reds(stw, ms_(I4=("r", 94)), T0, lambda *a: al.append(a)); assert al == [], "waiting is quiet"
A.ladder(stw, ms_(I4=("r", 94)), T0 + 60, {}, lambda id, t, b: ("reopened", 5), env={"now": T0 + 60}, log=lambda *a: None, sleep=lambda s: None)
assert stw["ladder"]["I4"]["stage"] == "filed" and stw["ladder"]["I4"]["issue"] == 5, stw
# #3868: filed -> its issue closes -> still red -> back through the filer (reopened, inside the cap); an open issue is left alone; green clears
state_of = {"v": "open"}; env3 = {"now": T0, "issue_closed": lambda n: state_of["v"] == "closed"}
calls3 = []; f3 = lambda id, t, b: (calls3.append(id), ("reopened", 7))[1]
s3 = {"ladder": {"Q5": {"stage": "filed", "issue": 7, "tries": []}}}
A.ladder(s3, ms_(Q5=("r", 34)), T0, {}, f3, env=env3, log=lambda *a: None, sleep=lambda s: None); assert calls3 == [], "issue still open: nothing"
state_of["v"] = "closed"
A.ladder(s3, ms_(Q5=("r", 34)), T0 + 60, {}, f3, env=env3, log=lambda *a: None, sleep=lambda s: None)
assert calls3 == ["Q5"] and s3["ladder"]["Q5"]["stage"] == "filed" and len(s3["issues_new"]) == 1, s3
s3["ladder"]["Q5"]["stage"] = "filed"; s3["issues_new"] = [T0] * 3
A.ladder(s3, ms_(Q5=("r", 34)), T0 + 120, {}, f3, env=env3, log=lambda *a: None, sleep=lambda s: None)
assert s3["ladder"]["Q5"]["stage"] == "unfiled", "daily cap holds"
A.ladder(s3, ms_(Q5=("g", 1)), T0 + 180, {}, f3, env=env3, log=lambda *a: None, sleep=lambda s: None); assert "Q5" not in s3["ladder"], "green clears the state"
# #1995: a failed filing logs the exact reason (never the bare 'could not be filed'), retries once after a delay, never files twice
attempts = []; slept = []
def flaky(path, method="GET", fields=None):
    attempts.append((method, path))
    if path.startswith("search/issues"): return {"items": []}
    if len([a for a in attempts if a[0] == "POST"]) == 1: raise RuntimeError("gh api repos/o/r/issues POST rc=1: HTTP 502 bad gateway")
    return {"number": 88}
st = {}
A.ladder(st, ms_(I4=("r", 94)), T0, {}, lambda id, t, b: A.file_express(id, t, b, flaky, "o/r"), env={"now": T0}, log=lambda *a: None, sleep=slept.append)
assert st["ladder"]["I4"]["stage"] == "filed" and st["ladder"]["I4"]["issue"] == 88 and len(slept) == 1, "one retry after a delay files it"
assert len([a for a in attempts if a[0] == "POST"]) == 2, "exactly one create call per successful filing"
def down(path, method="GET", fields=None): raise RuntimeError("gh api search/issues rc=1: HTTP 403 rate limit")
st = {}; slept.clear()
A.ladder(st, ms_(Q2=("r", 40)), T0, {}, lambda id, t, b: A.file_express(id, t, b, down, "o/r"), env={"now": T0}, log=lambda *a: None, sleep=slept.append)
l = st["ladder"]["Q2"]; assert l["stage"] == "unfiled" and "rate limit" in l["error"] and "rc=1" in l["error"] and len(slept) == 1, l
sent.clear(); A.alarm_reds(st, ms_(Q2=("r", 40)), T0 + M, alarm)
assert len(sent) == 1 and "rate limit" in sent[0][2] and not sent[0][2].endswith("could not be filed"), "the digest line carries the exact reason"
good = []
def okgh(path, method="GET", fields=None):
    if path.startswith("search/issues"): return {"items": [{"number": 9, "title": "Health: Q2 x", "state": "open"}] if good else []}
    if method == "POST" and path.endswith("/issues"): good.append(1); return {"number": 9}
    return {}
A.ladder(st, ms_(Q2=("r", 40)), T0 + 10 * M, {}, lambda id, t, b: A.file_express(id, t, b, okgh, "o/r"), env={"now": T0 + 10 * M}, log=lambda *a: None, sleep=slept.append)
assert st["ladder"]["Q2"]["stage"] == "filed" and "error" not in st["ladder"]["Q2"] and len(good) == 1
sent.clear(); A.alarm_reds({"ladder": {"Q2": st["ladder"]["Q2"]}, "alarm": {}}, ms_(Q2=("r", 40)), T0 + HR, alarm); assert sent == [], "filed = no 'could not be filed' line"
st = {"issues_new": [T0] * 3}; A.ladder(st, ms_(I4="r"), T0 + M, {}, filer, env={"now": T0 + M}, log=lambda *a: None, sleep=slept.append)
assert "cap" in st["ladder"]["I4"]["error"], st
# never-list (static): the module has no forbidden call
src = Path(A.__file__).read_text(encoding="utf-8")
for bad in ("push --force", "--force", "push -f", "pr merge", "/merge", "auto_merge", "taskkill", "pkill", "killall", "settings.json", "--admin", "--no-verify", "git push", "refs/heads/main\""):
    assert bad not in src, f"forbidden call in health_act.py: {bad}"

# ================= H7: the missing A actions =================
class FakeGH:
    def __init__(s, data=None, refuse=None, heads=None): s.data, s.log, s.refuse, s.heads = data or {}, [], refuse, heads
    def __call__(s, path, method="GET", fields=None, owner=False):
        if "/pulls/" in path: return {"head": {"sha": (s.heads or {}).get(int(path.rsplit("/", 1)[1]), "s1")}}     # #6547: the PR's current head
        s.log.append((method, path, fields) if not owner else (method, path, fields, "owner"))
        if s.refuse and (not owner or s.refuse == "all"): raise RuntimeError("gh api POST rc=1: HTTP 403 Resource not accessible by integration")
        for k, v in s.data.items():
            if path.startswith(k): return v
        return {}
def run_(id, name, branch, event, concl, attempt=1, sha="s1"):
    return {"id": id, "name": name, "head_branch": branch, "event": event, "conclusion": concl, "run_attempt": attempt, "head_sha": sha, "status": "completed"}
def env_(runs, gh, st=None, cache=None, now=T0):
    return {"now": now, "gh": gh, "runs": runs, "cache": cache or {}, "st": st if st is not None else {}, "repo": "o/r", "start_pass": lambda: "started"}
ACT = A.default_actions()
# Q3 main red: rerun-failed-jobs once
g = FakeGH(); e = env_([run_(11, "tests", "main", "push", "failure")], g)
ok, txt = ACT["Q3"](e); assert ok and g.log == [("POST", "repos/o/r/actions/runs/11/rerun-failed-jobs", None)], g.log
ok, txt = ACT["Q3"](e); assert not ok and len(g.log) == 1, "a run is re-run only once (state)"
g = FakeGH(); assert ACT["Q3"](env_([run_(11, "tests", "main", "push", "failure", attempt=2)], g))[0] is False and g.log == [], "an attempt-2 failure is not re-run again"
# #3914: refused rerun -> logged, not remembered, retried as the owner login
logs = []; lg = lambda *a: logs.append(a)
g = FakeGH(refuse="app"); e = {**env_([run_(11, "tests", "main", "push", "failure")], g), "log": lg, "metric": "Q3"}
ok, _ = ACT["Q3"](e); assert ok and [x[1:] if len(x) < 4 else x[-1] for x in g.log] == [("repos/o/r/actions/runs/11/rerun-failed-jobs", None), "owner"], g.log
assert len(logs) == 1 and logs[0][0] == "Q3" and "11" in logs[0][2] and "403" in logs[0][2], logs
assert ACT["Q3"](e)[0] is False and len(g.log) == 2, "accepted (as owner) rerun is sent once"
logs.clear(); g = FakeGH(refuse="all"); e = {**env_([run_(11, "tests", "main", "push", "failure")], g), "log": lg, "metric": "Q3"}
try: ACT["Q3"](e); raise SystemExit("must raise")
except RuntimeError: pass
assert len(logs) == 2 and "11" in logs[0][2] and "reran" not in e["st"] or "run:11" not in e["st"].get("reran", {}), (logs, e["st"])
g.refuse = None; assert ACT["Q3"](e)[0] is True and g.log[-1][1].endswith("11/rerun-failed-jobs"), "a refused rerun is sent again"
for mid, runs_, cache_ in (("Q2", [run_(22, "tests", "lane/6", "pull_request", "failure")], {"prs": [{"number": 6, "headRefName": "lane/6", "labels": []}]}),
                           ("Q8", [run_(31, "deploy", "main", "workflow_run", "failure")], None)):
    g = FakeGH(refuse="all"); e = {**env_(runs_, g, cache=cache_), "log": lg, "metric": mid}
    try: ACT[mid](e); raise SystemExit("must raise")
    except RuntimeError: pass
    assert not e["st"].get("reran"), (mid, e["st"]); g.refuse = None; assert ACT[mid](e)[0], mid
# Q2 PR failures: once per PR, never on a Tier R PR
runs = [run_(21, "tests", "lane/5", "pull_request", "failure"), run_(22, "tests", "lane/6", "pull_request", "failure")]
cache = {"prs": [{"number": 5, "headRefName": "lane/5", "labels": [{"name": "owner-merge"}]}, {"number": 6, "headRefName": "lane/6", "labels": []}]}
g = FakeGH(); ok, _ = ACT["Q2"](env_(runs, g, cache=cache)); assert ok and [x[1] for x in g.log] == ["repos/o/r/actions/runs/22/rerun-failed-jobs"], g.log
g = FakeGH(); assert ACT["Q2"](env_(runs[:1], g, cache=cache))[0] is False and g.log == [], "never on a Tier R path"
# #6547: a failed run of an old commit is never run again (it would cancel the new commit's run); the current head's still is, once
old, cur = run_(22, "tests", "lane/6", "pull_request", "failure", sha="s0"), run_(23, "tests", "lane/6", "pull_request", "failure")
g = FakeGH(); s_ = {}; ok, _ = ACT["Q2"](env_([old], g, st=s_, cache=cache)); assert not ok and g.log == [] and not s_.get("reran"), (g.log, s_)
g = FakeGH(); s_ = {}; e = env_([old, cur], g, st=s_, cache=cache)
assert ACT["Q2"](e)[0] and [x[1] for x in g.log] == ["repos/o/r/actions/runs/23/rerun-failed-jobs"], g.log
assert ACT["Q2"](e)[0] is False and len(g.log) == 1, "once"
def no_head(path, method="GET", fields=None, owner=False):
    assert method == "GET", "no rerun when the head cannot be read"
    raise RuntimeError("HTTP 503")
assert ACT["Q2"](env_([cur], no_head, cache=cache))[0] is False, "an unreadable head is not guessed"
# Q8 / G1 deploy rerun once; G2 / G3 dispatch the deploy workflow (pregen is a job of it)
g = FakeGH(); ok, _ = ACT["Q8"](env_([run_(31, "deploy", "main", "workflow_run", "failure")], g)); assert ok and g.log[0][1] == "repos/o/r/actions/runs/31/rerun", g.log
g = FakeGH(); ok, _ = ACT["G1"](env_([run_(32, "deploy", "main", "workflow_run", "failure"), run_(33, "deploy", "main", "schedule", "success", sha="s0")], g)); assert ok and g.log[0][1] == "repos/o/r/actions/runs/33/rerun", g.log
for id in ("G2", "G3"):
    g = FakeGH(); s_ = {}; e = env_([], g, st=s_); ok, _ = ACT[id](e)
    assert ok and g.log == [("POST", "repos/o/r/actions/workflows/deploy.yml/dispatches", {"ref": "main"})], g.log
    assert ACT[id](e)[0] is False and len(g.log) == 1, "dispatch once"
# I2: one runner pass through the normal entry
sp = []; e = env_([], FakeGH()); e["start_pass"] = lambda: sp.append(1) or "started"; assert ACT["I2"](e)[0] and sp == [1]
assert "Q6" not in ACT, "Q6 has no A action: it takes the express-issue path"
# every A action is logged to actions.log by the ladder; existing mechanisms are wired as observers (they act by themselves)
for id in ("C3", "S1", "S2", "S3", "I1", "I3"): assert id in ACT and ACT[id](env_([], FakeGH()))[0] is True, id
d = Path(tempfile.mkdtemp(prefix="hact-")); A.actions_log(d, T0, "Q3", "rerun-tests", "ok rerun 7")
assert re.match(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d Q3 rerun-tests ok rerun 7$", (d / "actions.log").read_text().strip()), (d / "actions.log").read_text()

# ================= H8: card + daily line =================
ms = {f"F{i}": {"c": "g", "v": 1.0, "since": T0} for i in range(1, 9)}
ms.update({"Q3": {"c": "r", "v": 40.0, "since": T0}, "Q4": {"c": "y", "v": 1.0, "since": T0}, "G3": {"c": "n", "v": None, "since": T0}, "Q6": {"c": "r", "v": 3.0, "since": T0}, "F9": {"c": "r", "v": 2.0, "since": T0}})
astate = {"ladder": {"Q3": {"stage": "acted"}, "Q6": {"stage": "filed"}, "F9": {"stage": "failed"}}, "fixed": [{"id": "I2", "ts": T0 - HR, "action": "start-pass"}, {"id": "Q8", "ts": T0 - 30 * HR, "action": "rerun-deploy"}]}
c = A.build_card(ms, astate, T0)
assert c["word"] == "יש בעיות" and c["counts"] == "8 מתוך 12 תקינים" and c["fixes_24h"] == 1 and c["at"] == T0, c
assert {r["id"]: r["state"] for r in c["reds"]} == {"Q3": "מתקן", "Q6": "נפתחה משימה", "F9": "צריך אותך"}, c["reds"]
assert A.build_card({k: v for k, v in ms.items() if v["c"] == "g"}, {}, T0)["word"] == "הכל תקין"
assert len(json.dumps(A.build_card({f"X{i}": {"c": "r", "v": 1.0, "since": T0} for i in range(400)}, {}, T0), ensure_ascii=False).encode("utf-8")) <= 10 * 1024, "card <= 10 KB"
assert A.stale_line(T0, T0 + 29 * M) is None and A.stale_line(T0, T0 + 31 * M) == "ישן: אולי המחשב כבוי"
assert A.ago_he(0) == "פחות מדקה" and A.ago_he(5 * M) == "5 דקות" and A.ago_he(3 * HR) == "3 שעות" and A.ago_he(M) == "דקה"
# push: only when the card changed (or 10 min), with the push key, never a failing push stops the tick; off unless the config says so
posts = []
def fake_http(method, url, key, body=None): posts.append((method, url, key, body)); return 200, {}
REPO = "o/r"
cs = {}; conf = {"url": "https://x.example", "push_key": "K"}
assert A.push_card(c, T0, cs, conf, fake_http, enabled=False) is None and posts == [], "off by default (the Worker side is #888 part A)"
assert A.push_card(c, T0, cs, conf, fake_http, enabled=True, repo=REPO) is True and posts[0][1] == "https://x.example/api/console/state" and posts[0][2] == "K"
# #1726: the Worker reads the card from `state` (not `json`), checks `repo` as owner/name, and sets the push time itself (no `at`)
assert posts[0][3]["project"] == "health" and posts[0][3]["state"]["word"] == c["word"] and "json" not in posts[0][3] and "at" not in posts[0][3] and len(json.dumps(posts[0][3], ensure_ascii=False).encode("utf-8")) <= 11 * 1024
assert re.fullmatch(r"[\w.-]+/[\w.-]+", posts[0][3]["repo"]), "the Worker refuses a push without an owner/name repo: %r" % posts[0][3]["repo"]
A.push_card({**c, "at": T0 + 60}, T0 + 60, cs, conf, fake_http, enabled=True, repo=REPO); assert len(posts) == 1, "unchanged = no push (the time field is not a change)"
A.push_card({**c, "at": T0 + 601}, T0 + 601, cs, conf, fake_http, enabled=True, repo=REPO); assert len(posts) == 2, "at least every 10 min"
A.push_card({**c, "word": "הכל תקין", "at": T0 + 700}, T0 + 700, cs, conf, lambda *a, **k: (500, {}), enabled=True, repo=REPO)
assert A.push_card({**c, "word": "הכל תקין", "at": T0 + 701}, T0 + 701, cs, conf, fake_http, enabled=True, repo=REPO) is True and len(posts) == 3, "a failed push is retried"
assert A.push_card(c, T0, {}, None, fake_http, enabled=True, repo=REPO) is None, "no console config = nothing"
# #2709: no real repo = no push (no health/health fallback); the push goes through console_state.post
assert A.push_card(c, T0 + 5000, {}, conf, fake_http, enabled=True) is None and A.push_card(c, T0 + 5000, {}, conf, fake_http, enabled=True, repo="bad repo") is None and len(posts) == 3
seen = []; _post = A.CS.post; A.CS.post = lambda conf_, body, http_: (seen.append(body), (200, {}))[1]
try: assert A.push_card(c, T0 + 6000, {}, conf, fake_http, enabled=True, repo=REPO) is True and len(seen) == 1 and seen[0]["repo"] == REPO and len(posts) == 3, seen
finally: A.CS.post = _post
# daily line (08:00 Israel), once a day; the text on fixtures
rd = Path(tempfile.mkdtemp(prefix="hdl-"))
roll = [{"hour": T0 - 30 * HR - i * HR, "id": "T1", "p50": 2.0, "p95": 2.0, "min": 2, "max": 2, "n": 12} for i in range(5)] + [{"hour": T0 - i * HR, "id": "T1", "p50": 3.0, "p95": 3.0, "min": 3, "max": 3, "n": 12} for i in range(5)]
H.append_rows(rd, roll, "rollup.jsonl")
line = A.daily_line(ms, astate, T0, rd)
assert line.startswith("בריאות המערכת: יש בעיות") and "תוקנו לבד: 1" in line and "I2" in line and "Q3" in line and "T1" in line, line
assert "\n" not in line and not re.search(r"https?://|play", line), "one paragraph, no play data"
day0 = (T0 // 86400) * 86400                                                                  # a UTC midnight
def at_il(h, m=0, base=day0): return base + (h - A.IT.offset_hours(base)) * HR + m * M
assert A.daily_due(at_il(7, 59), {}) is False and A.daily_due(at_il(8, 0), {}) is True and A.daily_due(at_il(8, 0), {"daily_day": A.il_day(at_il(8, 0))}) is False
assert A.daily_due(at_il(8, 0, day0 + 86400), {"daily_day": A.il_day(at_il(8, 0))}) is True, "next day again"
# run(): the whole thing on fakes; a failing card push or alarm never stops the rest; the watchdog calls it
runs_d = Path(tempfile.mkdtemp(prefix="hrun-")); hd = H.hdir(runs_d)
(hd / "state.json").write_text(json.dumps({"last": T0, "metrics": {"Q3": {"c": "r", "v": 40.0, "since": T0}, "F1": {"c": "g", "v": 1.0, "since": T0}}, "track": {"runs": [run_(11, "tests", "main", "push", "failure")]}}))
g = FakeGH(); evs = []
r = A.run(T0 + 1, runs=runs_d, gh=g, alarm=lambda *a, **k: evs.append(a), http=fake_http, conf={}, cache={}, start_pass=lambda: "started", filer=filer, daily=lambda t: evs.append(("daily", t)))
assert any("rerun-failed-jobs" in p for m, p, f in g.log), g.log
assert (hd / "card.json").exists() and json.loads((hd / "card.json").read_text(encoding="utf-8"))["word"] == "יש בעיות"
assert "Q3 " in (hd / "actions.log").read_text() and (hd / "act.json").exists()
n0 = len(g.log); A.run(T0 + 2, runs=runs_d, gh=g, alarm=lambda *a, **k: None, http=fake_http, conf={}, cache={}, start_pass=lambda: "", filer=filer, daily=lambda t: None)
assert len(g.log) == n0, "the ladder works once per health tick (state.json `last` unchanged = nothing new)"
bad = A.run(T0 + 3, runs=Path(tempfile.mkdtemp(prefix="hnone-")), gh=g, alarm=lambda *a, **k: 1 / 0, http=fake_http, conf={}, cache={}, start_pass=lambda: "", filer=filer, daily=lambda t: None)
# #1224 (H9, H10, H12, H13) wired into run(): the daily line has the better/worse part; regress + weekly parts exist and one failing part stops nothing
assert "הידרדרו" in A.daily_line(ms, astate, T0, (lambda r: (H.append_rows(r, [{"hour": T0 - (i + 1) * HR, "id": "F2", "p50": 150.0 if i < 24 else 100.0, "p95": 1, "min": 1, "max": 1, "n": 12} for i in range(48)], "rollup.jsonl"), r)[1])(Path(tempfile.mkdtemp(prefix="hdm-")))), "the daily line carries the worse/better part"
src_run = Path(__file__).with_name("health_act.py").read_text(encoding="utf-8")
for name in ("p_regress", "p_weekly"): assert name in src_run, name
assert "p_revert" not in src_run and "revert_state" not in src_run   # #3377: revert = /undo
r = A.run(T0 + 4000, runs=runs_d, gh=g, alarm=lambda *a, **k: None, http=fake_http, conf={}, cache={}, start_pass=lambda: "", filer=filer, daily=lambda t: None)
assert set(r) >= {"ladder", "alarm", "card", "daily", "regress", "weekly"} and not any(str(v).startswith("error") for k, v in r.items() if k in ("regress", "weekly")), r
wd = Path(__file__).with_name("watchdog.py").read_text(encoding="utf-8")
assert "health_act" in wd[wd.index("def health_tick("):wd.index("_imod = ")], "health_tick calls the ladder after the health pass"
assert "HEALTH" in re.search(r"NOTICE_RULES = \(([^)]*)\)", Path(__file__).with_name("alerts.py").read_text(encoding="utf-8"))[1], "a health red is ONE console notice (#872 path)"

# --- #3657: a failed title search while a metric waits on a closed issue keeps it waiting, no 'could not be filed' notice; the old act.json shape (no stage/error keys) still reads
def _boom(id, t, b): raise RuntimeError("search failed: HTTP 502")
stq = {"ladder": {"Q5": {"stage": "waiting", "issue": 2028}}}
A.ladder(stq, ms_(Q5=("r", 3)), T0, {}, _boom, env={"now": T0}, log=lambda *a: None, sleep=lambda s: None)
assert stq["ladder"]["Q5"]["stage"] == "waiting" and stq["ladder"]["Q5"]["issue"] == 2028 and "error" not in stq["ladder"]["Q5"], stq
al = []; A.alarm_reds(stq, ms_(Q5=("r", 3)), T0, lambda *a, **k: al.append(a)); assert al == [], "still waiting: no notice"
stn = {"ladder": {"Q6": {"stage": "none"}}}                       # a metric that was never waiting still goes to 'unfiled' on a failed search
A.ladder(stn, ms_(Q6=("r", 3)), T0, {}, _boom, env={"now": T0}, log=lambda *a: None, sleep=lambda s: None)
assert stn["ladder"]["Q6"]["stage"] == "unfiled" and "502" in stn["ladder"]["Q6"]["error"], stn
sto = {"ladder": {"C6": {"stage": "filed", "issue": 7}}}          # old shape: only stage + issue
A.ladder(sto, ms_(C6=("r", 3)), T0, {}, lambda *a: ("wait", 7), env={"now": T0, "issue_closed": lambda n: True}, log=lambda *a: None, sleep=lambda s: None)
assert sto["ladder"]["C6"]["stage"] == "waiting", sto
print("ok #3657 failed search keeps waiting")

# --- #6750: a red check that never files its own issue names the open task that handles it; no task = said so and the orchestrator is told ONCE
def iso_(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
pr_ = lambda n, issue, days, **k: {"number": n, "state": "OPEN", "isDraft": False, "labels": [], "headRefName": f"lane/{issue}", "body": "", "createdAt": iso_(T0 - days * 86400), **k}
issue_ = lambda n, title, *labels: {"number": n, "title": title, "labels": list(labels)}
def runs6750():
    d = Path(tempfile.mkdtemp(prefix="h6750-")); (d / "health").mkdir(); return d
def pass6750(d, now, cache, *, alarm_result="told", **reds):
    (d / "health" / "state.json").write_text(json.dumps({"last": now, "metrics": ms_(**reds)}), encoding="utf-8")
    told, filed = [], []
    def alarm(rule, subject, text, **kw):
        told.append((rule, subject, text))
        return alarm_result

    out = A.run(now, runs=d, gh=lambda *a, **k: {}, alarm=alarm, http=lambda *a, **k: (200, {}), conf={}, cache=cache,
                start_pass=lambda: "", filer=lambda *a: (filed.append(a), ("created", 1))[1], daily=lambda t: None)
    assert not str(out.get("handlers", "")).startswith("error"), out
    card = json.loads((d / "health" / "card.json").read_text(encoding="utf-8"))
    return {r["id"]: r for r in card["reds"]}, [t for t in told if t[0] == "HEALTH-NO-TASK"], filed, told
cache6750 = {"ts": T0, "open_complete": True, "prs": [pr_(21, 700, 2), pr_(22, 800, 5), pr_(23, 900, 9, isDraft=True)],
             "open": [issue_(700, "newer"), issue_(800, "Red main: fix lock"), issue_(901, "Every red check names its task: usage alarms (C5) and the oldest PR (S2)")]}
d = runs6750()
for i in range(3):
    reds, nt, filed, told = pass6750(d, T0 + i * 5 * M, cache6750, S2=("r", 7182), C5=("r", 2))
    assert reds["S2"]["task"] == 800, "S2 = the task of the oldest PR it counts (a draft is not counted)"
    assert reds["C5"]["task"] == 901, "C5 = the open task that names the check"
    assert nt == [] and filed == [] and told == [], (told, filed)          # no second alarm, no new issue per reading
# no open task: the row says so (task None) and the orchestrator is told once, also over later readings
nobody = {**cache6750, "open": [issue_(700, "newer"), issue_(902, "usage alarms (C5)", "later"), issue_(903, "C50 and Health: C5x")]}
d, seen, filed_all = runs6750(), [], []
for i in range(4):
    reds, nt, filed, told = pass6750(d, T0 + i * 5 * M, {**nobody, "ts": T0 + i * 5 * M}, S2=("r", 7182), C5=("r", 2))
    seen += nt; filed_all += filed
    assert reds["S2"]["task"] is None and reds["C5"]["task"] is None and "task" in reds["C5"], reds
assert sorted(s[1] for s in seen) == ["C5", "S2"] and filed_all == [], (seen, filed_all)
# a grey or unreadable reading keeps the episode; green ends it, and red again tells once more
pass6750(d, T0 + 30 * M, {}, S2=("r", 1), C5=("n", 0))
reds, nt, _, _ = pass6750(d, T0 + 35 * M, {**nobody, "ts": T0 + 35 * M}, S2=("r", 1), C5=("r", 2)); assert nt == [], nt
pass6750(d, T0 + 40 * M, {**nobody, "ts": T0 + 40 * M}, S2="g", C5="g")
reds, nt, _, _ = pass6750(d, T0 + 45 * M, {**nobody, "ts": T0 + 45 * M}, C5=("r", 2)); assert [s[1] for s in nt] == ["C5"], nt
# an unknown list is not 'no task': no tell, and the card claims nothing
for c in ({}, {**nobody, "ts": T0 - 3600}, {**nobody, "ts": T0, "open_complete": False}):
    reds, nt, _, _ = pass6750(runs6750(), T0, c, C5=("r", 2)); assert nt == [] and "task" not in reds["C5"], (c, nt, reds)
# a check that files its own issue gets no `task` field
reds, nt, _, _ = pass6750(runs6750(), T0, nobody, F2=("r", 120)); assert "task" not in reds["F2"] and nt == [], reds
# #6784: a named S2 task can handle the oldest PR even without a linked issue.
named_s2 = {**nobody, "open": [issue_(905, "Investigate the PR queue (S2)")]}
reds, nt, _, _ = pass6750(runs6750(), T0, named_s2, S2="r")
assert reds["S2"]["task"] == 905 and nt == [], (reds, nt)

# A current PR list can already reflect the merge while the health reading is still red.
merged_s2 = {**nobody, "prs": [pr_(22, 800, 5, state="MERGED")]}
reds, nt, _, _ = pass6750(runs6750(), T0, merged_s2, S2="r")
assert nt == [] and "task" not in reds["S2"], (reds, nt)

# A parked issue linked to the oldest PR leaves the check unhandled.
parked_s2 = {**nobody, "open": [issue_(800, "Investigate the PR queue (S2)", "later")]}
reds, nt, _, _ = pass6750(runs6750(), T0, parked_s2, S2="r")
assert reds["S2"]["task"] is None and [entry[1] for entry in nt] == ["S2"], (reds, nt)

# A second red episode can hit the alerts hold. Retry until delivered or queued in the digest.
for unsent in ("suppressed", "deferred", "dropped", "board", None):
    for delivered in ("told", "digested"):
        d = runs6750()
        _, nt, _, _ = pass6750(d, T0, nobody, C5="r")
        assert [entry[1] for entry in nt] == ["C5"], nt
        pass6750(d, T0 + M, nobody, C5="g")
        _, nt, _, _ = pass6750(d, T0 + 2 * M, nobody, C5="r", alarm_result=unsent)
        assert [entry[1] for entry in nt] == ["C5"], nt
        _, nt, _, _ = pass6750(d, T0 + 3 * M, nobody, C5="r", alarm_result=delivered)
        assert [entry[1] for entry in nt] == ["C5"], (unsent, delivered, nt)
        _, nt, _, _ = pass6750(d, T0 + 4 * M, nobody, C5="r")
        assert nt == [], (delivered, nt)

# the limits are what they were
assert [H.SPECS[k].get("th") for k in ("S2", "S1", "S3")] == [(240, 720), H.SPECS["S1"].get("th"), (0.001, 30)]
al_src = Path(__file__).with_name("alerts.py").read_text(encoding="utf-8")
assert "HEALTH-NO-TASK" in re.search(r"NO_PUSH = \(([^)]*)\)", al_src)[1], "an agents' gap: never a phone push to the owner"
import alarm_names
assert "HEALTH-NO-TASK" in Path(alarm_names.__file__).read_text(encoding="utf-8")
print("ok #6750 red checks name their task")
print("test_health_act ok")
