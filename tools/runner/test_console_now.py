"""#880 console 'עכשיו' / 'משימות' / 'שליטה': the watchdog pushes ONE small json (<= 10 KB) built from dashboard.model, and pulls the owner's commands
(queued in D1 by the answer key): mode fast|normal|save, stop, continue, undo. A pulled command runs ONCE (freeze is started once, even when the
acknowledgement fails). Fake console API, fake freeze/hc. Run: python3 tools/runner/test_console_now.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import json, time
import console_now as CN, runner as R

NOW = 1_800_000_000
CONF = {"url": "https://x.test", "push_key": "pk", "read_key": "rk"}

import tempfile as _tf
from pathlib import Path
import sys as _sys
_sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "herdr" / "factory-board"))
import board as BD, lane_count as LC

def mkruns(n_each=1, long_titles=False, finished=True):
    """A runs folder as the watchdog leaves it (#3397): the GitHub cache, the governor, and the lane line's own working.json written by lane_count.tick (the 10 Dec case:
    two in-progress issues whose worker is over -> the lane line says 0 working)."""
    d = Path(_tf.mkdtemp(prefix="cn-runs-"))
    lab = lambda *ls: [{"name": l} for l in ls]
    ti = lambda n: f"משימה {n} " + ("x" * 90 if long_titles else "")
    op, k = [], 1
    for labels in (["in-progress", "P1"], ["blocked", "P2"], ["ready-for-agent", "P2"], ["ready-for-human"], ["ready-for-agent", "P3"], ["later"]):
        for _ in range(n_each):
            body = "Blocked by: #1" if labels[0] == "blocked" else ""
            op.append({"number": k, "title": ti(k), "body": body, "labels": lab(*labels)}); k += 1
    (d / "gh_cache.json").write_text(json.dumps({"ts": NOW, "open_complete": True, "open": op, "prs": [], "closed": [],
        "deploys": {"o/r": [{"oid": "a" * 40, "title": "t", "ctx": {"deploy": {"state": "SUCCESS", "description": "deployed", "url": "https://x/actions/runs/1", "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 100))}}}]}}), encoding="utf-8")   # #3725: the deploy fact is read from the GitHub cache
    (d / "governor.json").write_text(json.dumps({"at": NOW, "lanes": 2, "stop": False, "line": "2 lanes | rule: ok"}), encoding="utf-8")
    if finished:
        for i in op:
            if "in-progress" in [l["name"] for l in i["labels"]]:
                (d / str(i["number"])).mkdir(); (d / str(i["number"]) / "worker1.out").write_text("RESULT: DONE x\n", encoding="utf-8")
    logs = []
    LC.tick(NOW, [{"number": i["number"], "labels": [l["name"] for l in i["labels"]]} for i in op], d, logs.append, lambda *a: None)
    (d / "inspector_mod.json").write_text(json.dumps({"at": NOW, "owner_q": 0, "console_qs": [], "todos": []}), encoding="utf-8")
    (d / "usage.json").write_text(json.dumps({"at": NOW, "buckets": [{"kind": "seven_day", "pct": 30}]}), encoding="utf-8")
    (d / "usage_alarms.json").write_text(json.dumps({"at": NOW, "active": [], "sent": {}}), encoding="utf-8")
    (d / "main_ci.json").write_text(json.dumps({"state": "SUCCESS", "oid": "a", "committedDate": "2026-12-10T10:00:00Z", "at": NOW}), encoding="utf-8")
    return d, logs[0]

def snap(n_each=1, **kw):
    d, line = mkruns(n_each, **kw)
    return BD.build(d, NOW), line

# ---- the payload: the shape, and ALWAYS inside 10 KB (even with hundreds of issues and long titles)
m, lane_line = snap(60)
body = CN.payload("o/x", m, "local 1/3 · cloud 0/2 · rule: ok", frozen=False, mode="fast until 21:00")
s = body["state"]
size = len(json.dumps(s, ensure_ascii=False).encode("utf-8"))
assert size <= CN.MAX_BYTES, size
assert body["project"] == "now" and body["repo"] == "o/x"
assert s["governor"].startswith("local 1/3") and s["mode"].startswith("fast") and s["frozen"] is False
assert s["deploy"] == {"at": NOW - 100, "ok": True}
assert s["blocked"] and s["tasks"] and len(s["tasks"]) <= CN.MAX_TASKS and all(x["w"].startswith(("מחכה ל-#1", "הריצה שלה נגמרה")) for x in s["blocked"]), s["blocked"][:1]   # a blocked item names its blocker in words
assert {t["s"] for t in s["tasks"]} <= {"needs_you", "stuck", "verifying", "merging", "ready", "unsorted", "waiting"}      # running + blocked have their own lists
assert (s["work"]["parts"]["merging"]["n"], s["work"]["parts"]["unsorted"]["n"]) == (60, 60), s["work"]["parts"]      # #6596: the finished runs are merging, the no-card ones not sorted
assert s["counts"] == {"running": 0, "allowed": 2, "needs_you": 0, "blocked": 60, "waiting": 60, "ready": 120}, s["counts"]   # #3727: the 60 ready-for-human issues have NO open card here (console_qs is empty): they are parked with their real reason, not "needs you". The 10 Dec fixture: the lane line says 0 working (their workers are over); the finished runs wait for their merge (blocked), later stays parked (#5344)
assert [x["key"] for x in s["tiles"]] == list(BD.TILE_KEYS) and all(x["why"] for x in s["tiles"]), s["tiles"]
assert s["work"]["total"] == 360 and sum(v["n"] for v in s["work"]["parts"].values()) == 360, s["work"]
# #3410 the work screen gives every task row its own reason (w), the health screen gets the fixed rows of the snapshot and the folded agent-alarm count
assert all(x["w"] for x in s["tasks"]), s["tasks"][:1]
assert [x["key"] for x in s["health"]] == list(BD.HEALTH_SHOWN) and all(x["state"] in ("ok", "failing", "unknown") and x["text"] and x["since_local"] for x in s["health"]), s["health"]
assert CN.BD_HEALTH_SHOWN == BD.HEALTH_SHOWN
assert s["agent_alarms"] is None or isinstance(s["agent_alarms"], int)
assert CN.payload("o/x", {}, "", False, "")["state"]["health"] is None and CN.payload("o/x", {}, "", False, "")["state"]["agent_alarms"] is None, "no snapshot: unknown, never an empty list"
big, _ = snap(150, long_titles=True)
bigp = CN.payload("o/x", big, "g" * 1000, frozen=True, mode="m" * 500)
assert len(json.dumps(bigp["state"], ensure_ascii=False).encode("utf-8")) <= CN.MAX_BYTES, "cut to fit"
assert bigp["state"]["frozen"] is True and len(bigp["state"]["governor"]) <= 300 and len(bigp["state"]["mode"]) <= 60
assert [x["key"] for x in bigp["state"]["tiles"]] == list(BD.TILE_KEYS), "the six tiles are never cut away"
assert len(bigp["state"]["health"]) == 5, "the health rows are never cut away"
# #6749 every red metric the health number counts is a row of the console's health list
_reds = lambda n: {"health": [{"key": "main_tests", "label": "בדיקות", "state": "ok", "text": "עברו", "since_local": "13:00"}],
                   "health_check": {"reds": [{"id": f"F{i}", "name": f"בדיקה {i}", "state": st} for i, st in zip(range(n), ["מתקן", "נפתחה משימה", ""] * n)]}}
_hl = CN.payload("o/x", _reds(3), "", False, "")["state"]["health"]
assert [(x["key"], x["label"], x["state"], x["text"]) for x in _hl[1:]] == [("red_a", "בדיקה 0", "failing", "הסוכנים מתקנים"),
    ("red_b", "בדיקה 1", "failing", "נפתחה משימה לתיקון"), ("red_c", "בדיקה 2", "failing", "אין מטפל רשום")], _hl
_many = CN.payload("o/x", _reds(30), "", False, "")["state"]["health"]
assert len(_many) == 1 + CN.MAX_RED_ROWS and _many[-1]["label"] == "ועוד %d בדיקות אדומות" % (30 - CN.MAX_RED_ROWS + 1), _many[-1]      # over the cap: the last row says how many it covers
assert CN.payload("o/x", _reds(0), "", False, "")["state"]["health"] == _hl[:1]
# #1982 the factory-dot sync is ONE neutral line in the pushed state (cut to 160, '' when there is none)
assert "dot_sync" not in CN.payload("o/x", m, "g", False, "")["state"], "#3370 the Dot sync line is gone from the console state"
empty = CN.payload("o/x", BD.build(Path(_tf.mkdtemp()), NOW), "", False, "")
assert empty["state"]["running"] == [] and empty["state"]["deploy"] is None and all(x["unknown"] for x in empty["state"]["tiles"] if x["key"] != "workers"), empty["state"]["tiles"]

# ---- #3397: ONE number: the lane line, board.json and the console payload say the same working / allowed / can start (the 10 Dec case: lane line 0, board 2)
import re as _re
m1, ln = snap(1)
lw, la, lr = (int(x) for x in _re.search(r"working (\d+) .*?allowed (\d+).*ready (\d+)", ln).groups())
bd = json.loads(json.dumps(m1))
assert (lw, la, lr) == (0, 2, 2), ln
assert (bd["counts"]["working"], bd["counts"]["allowed"], bd["counts"]["can_start"]) == (lw, la, lr), (ln, bd["counts"])
assert bd["lanes"]["issues"] == [] and bd["plan"]["busy"] == lw, "board.json lanes and plan.busy follow the lane line"
cs = CN.payload("o/x", m1, "", False, "")["state"]
assert (cs["counts"]["running"], cs["counts"]["ready"]) == (lw, lr) and cs["lanes"] == f"עובדים {lw} מתוך {la} מותרים, {lr} משימות יכולות להתחיל", cs["lanes"]
wt = {x["key"]: x for x in cs["tiles"]}
assert wt["workers"]["value"] == f"{lw} מתוך {la}" and wt["can_start"]["value"] == lr, wt
assert cs["work"]["parts"]["working"]["n"] == lw and cs["work"]["parts"]["can_start"]["n"] == lr
# #3726: the panel and the console show the same "needs you" number from the same snapshot (one fixture: 1 merge card, 1 question, 3 steps, two of them over 7 days)
d5, _ = mkruns(1)
(d5 / "inspector_mod.json").write_text(json.dumps({"at": NOW, "owner_q": 2, "prs_waiting": 1, "console_qs": [{"text": "אישור מיזוג #4", "en": "", "window": "#4", "url": "", "at": "2027-01-15T07:20:00Z"}, {"text": "שאלה", "en": "", "window": "#6", "url": ""}],
                                                  "todos": [{"key": f"t{i}", "kind": "step", "title": f"צעד {i}", "at": NOW - d * 86400} for i, d in enumerate((1, 8, 12))]}), encoding="utf-8")
b5 = BD.build(d5, NOW); c5 = CN.payload("o/x", b5, "", False, "")["state"]
tile5 = {x["key"]: x for x in c5["tiles"]}["needs_you"]
assert (tile5["value"], b5["owner_q"], len(b5["owner_qs"])) == (5, 5, 5), (tile5, b5["owner_q"])      # console tile = panel count = panel rows
assert all(w in tile5["why"] for w in ("1 אישורי מיזוג", "1 שאלות", "3 צעדים", "2 ישנים")), tile5["why"]
# a stale lane line (working.json older than 5 min) sends None for running / ready, never 0 (#3397 review)
d3, _ = mkruns(1); w3 = json.loads((d3 / "working.json").read_text(encoding="utf-8")); w3["at"] = NOW - 9000; (d3 / "working.json").write_text(json.dumps(w3), encoding="utf-8")
c3 = CN.payload("o/x", BD.build(d3, NOW), "", False, "")["state"]
# #3591 (owner: no needless "no data"): the stale lane line, but one in-progress issue is plainly running -> that count is sent (an estimate); ready stays unknown
assert c3["counts"]["running"] == 1 and c3["counts"]["ready"] is None, c3["counts"]
assert c3["lanes"].startswith("עובדים ≈1 מתוך") and "? משימות יכולות להתחיל" in c3["lanes"], c3["lanes"]
# a stale lane line and NO running work: 0 and "not read" cannot be told apart, so running stays unknown, never 0
d4, _ = mkruns(0); w4 = json.loads((d4 / "working.json").read_text(encoding="utf-8")); w4["at"] = NOW - 9000; (d4 / "working.json").write_text(json.dumps(w4), encoding="utf-8")
c4 = CN.payload("o/x", BD.build(d4, NOW), "", False, "")["state"]
assert c4["counts"]["running"] is None and c4["counts"]["ready"] is None, c4["counts"]
assert c4["lanes"].startswith("עובדים ? מתוך") and "? משימות יכולות להתחיל" in c4["lanes"], c4["lanes"]
assert CN.payload("o/x", {}, "", False, "")["state"]["counts"] == {"running": None, "allowed": None, "needs_you": None, "blocked": None, "waiting": None, "ready": None}, "no snapshot: every count unknown"
# ---- #3445 Roy's read-only API: each running row carries its lane (the issue's core / pack / review label) and its PR; the counts carry the allowed number
rb = {"counts": {"working": 2, "allowed": 3, "can_start": 1},
      "running": [{"n": 7, "title": "seven", "state": "running", "pr": {"n": 70, "url": "u"}, "lane": "pack"}, {"n": 8, "title": "eight", "state": "review", "pr": None, "lane": None}]}
rp = CN.payload("o/x", rb, "", False, "")["state"]
assert [(x["n"], x["lane"], x["pr"]) for x in rp["running"]] == [(7, "pack", 70), (8, None, None)], rp["running"]
assert rp["counts"]["allowed"] == 3 and rp["counts"]["running"] == 2, rp["counts"]
# ---- #5278 a row that only waits (board #5272 'waits') is passed on, and the workers numbers are the number of rows that do not wait
wr = {"projects": [{"name": "alpha"}, {"name": "beta"}], "counts": {"working": 1, "extra": 1, "allowed": 3, "can_start": 0},
      "running": [{"n": 20 + i, "title": "waits", "state": "ci", "waits": True, "project": "alpha"} for i in range(CN.MAX_RUNNING)]
      + [{"n": 7, "title": "lane", "state": "running", "waits": False, "project": "alpha"}, {"n": 8, "title": "mine", "state": "running", "waits": False, "own": True, "project": "beta"}]}
ws = CN.payload("o/x", wr, "", False, "")["state"]
busy = [x for x in ws["running"] if not x["waits"]]
assert [x["n"] for x in busy] == [7, 8], "the cut of the list never drops a working row for a waiting one"
assert len(busy) == ws["counts"]["running"] + wr["counts"]["extra"], (ws["counts"], busy)
assert {p: x["working"] for p, x in ws["by_project"].items()} == {p: sum(x["project"] == p for x in busy) for p in ("alpha", "beta")}, ws["by_project"]
assert {p: x["idle"] for p, x in ws["by_project"].items()} == {"alpha": CN.MAX_RUNNING, "beta": 0} and sum(x["waits"] for x in ws["running"]) < CN.MAX_RUNNING, "#5260 the waiting rows are counted before the list is cut"
assert len(ws["running"]) == CN.MAX_RUNNING and all(x["waits"] for x in ws["running"][2:]), ws["running"]

# a source that is old is 'unknown since <time>' in the payload too, never a number
d2, _ = mkruns(1); (d2 / "usage.json").write_text(json.dumps({"at": NOW - 9000}), encoding="utf-8")
wk = {x["key"]: x for x in CN.payload("o/x", BD.build(d2, NOW), "", False, "")["state"]["tiles"]}["week"]
assert wk["value"] is None and wk["unknown"] and wk["why"].startswith("לא ידוע מאז"), wk

# ---- push (#3397): on a change at most once a minute, and at least every 5 min
class API:
    def __init__(s): s.calls, s.cmds, s.fail, s.legacy = [], [], set(), False
    def http(s, method, url, key, body=None):
        p = url.split("/api/console/")[1]; s.calls.append((method, p, key, body))
        if p in s.fail: return 0, {}
        if p == "state": return 200, {"ok": True}
        if p.startswith("cmds"):                                 # like the real worker: plain = the last 20 of ANY status; ?queued=1 = queued only
            rows = [dict(c) for c in s.cmds if c["status"] == "queued"][:20] if p.startswith("cmds?queued=1") else [dict(c) for c in s.cmds][-20:]
            return 200, {"cmds": rows, "msgs": []} if p.endswith("&msgs=1") and not s.legacy else {"cmds": rows}
        if p == "cmd-done":
            for c in s.cmds:
                if c["id"] == body["id"] and c["status"] == "queued": c["status"] = "failed" if body.get("ok") is False else "done"; c["result"] = body.get("result")
            return 200, {"ok": True}
        raise AssertionError(p)
    def n(s, p): return len([c for c in s.calls if c[1] == p])

class Ctl:
    """fake local side: freeze flag, override file, hc; every action counted."""
    def __init__(s): s.frozen, s.freeze_started, s.unfrozen, s.sent, s.override, s.down = False, 0, 0, [], None, False
    def spawn_freeze(s): s.freeze_started += 1; s.frozen = True
    def unfreeze(s): s.unfrozen += 1; s.frozen = False
    def hc(s, *a, **k):
        if s.down: return 1, "unreachable"
        s.sent.append(a); return 0, "ok"

api, ctl = API(), Ctl()
cur = {"b": m1}
def tick(now, board_fn=lambda t: cur["b"], **kw):
    return CN.tick(now=now, c=CONF, http=api.http, model_fn=lambda: {"plan": {}}, board_fn=board_fn, gov_fn=lambda: "gov", repo="o/x", ctl=ctl, **kw)
assert tick(NOW) is False
assert [(method, key) for method, path, key, _ in api.calls if path == "state"] == [("POST", "pk")]
assert tick(NOW + 60) is False and api.n("state") == 1, "unchanged and < 5 min: no second push"
ctl.frozen = True
assert tick(NOW + 120) is False and api.n("state") == 2, "frozen flag changed: pushed at once"
ctl.frozen = False
assert tick(NOW + 150) is False and api.n("state") == 2, "changed again 30 s later: not faster than once a minute"
assert tick(NOW + 190) is False and api.n("state") == 3, "...and pushed as soon as a minute has passed"
assert tick(NOW + 190 + 299) is False and api.n("state") == 3, "unchanged: nothing before 5 min"
assert tick(NOW + 190 + 301) is False and api.n("state") == 4, "5 min passed: pushed again even though nothing changed"
only_time = json.loads(json.dumps(cur["b"]))
for x in only_time["tiles"]: x["at"] = (x["at"] or NOW) + 55
cur["b"] = only_time
assert tick(NOW + 190 + 301 + 60) is False and api.n("state") == 4, "only a source time moved: that is no change"
cur["b"] = m1
# a state that changes every minute, for an hour: at most 60 pushes; an unchanged one: 12 (every 5 min)
def hour(change):
    global api
    api = API()
    CN.STATE = Path(TMP) / f"console_now_hour_{change}.json"
    for i in range(60):
        b2 = json.loads(json.dumps(m1)); b2["tiles"][0]["why"] = f"w{i if change else 0}"
        cur["b"] = b2
        assert CN.tick(now=NOW + 90000 + i * 60, c=CONF, http=api.http, model_fn=lambda: {"plan": {}}, board_fn=lambda t: cur["b"], gov_fn=lambda: "gov", repo="o/x", ctl=ctl) is False
    return api.n("state")
assert hour(True) == 60 and hour(False) == 12, "worst case 60 pushes an hour, quiet 12"
api, cur["b"] = API(), m1
CN.STATE = Path(TMP) / "console_now_failed_push.json"
assert tick(NOW + 200000) is False and api.n("state") == 1
api.fail.add("state")
assert tick(NOW + 200000 + 400) is True, "a failed push is reported to the caller (backoff) and retried"
api.fail.discard("state")

# ---- #5696 the console takes board.json while it is under 2 minutes old; it builds only when that file is missing or old, and "OK since" keeps its time
def with_board(age, health=None):
    """The real path (CN.board_build) on a runs folder whose board.json was written `age` s before NOW (None = no file). -> (runs, [builds])."""
    d, _ = mkruns(1)
    if age is not None:
        b = json.loads(json.dumps(BD.build(d, NOW - age))); b["marker"] = "from the file"
        if health: b["health"] = health(b["health"])
        (d / "board.json").write_text(json.dumps(b), encoding="utf-8")
    return d, []
def board_at(d, n, now):
    real, runs, get = BD.build, R.RUNS, CN.CM.board
    def counted(*a, **k): n.append(now); return real(*a, **k)
    BD.build, R.RUNS, CN.CM.board = counted, d, lambda: BD
    try: return CN.board_build(now)
    finally: BD.build, R.RUNS, CN.CM.board = real, runs, get
since = lambda b: {x["key"]: (x["since"], x["since_local"]) for x in b["health"]}
old_since = lambda rows: [{**x, "since": NOW - 5000} if x["state"] == "ok" else x for x in rows]
d, n = with_board(60); b = board_at(d, n, NOW)
assert n == [] and b["marker"] == "from the file", "a fresh file: no build"
assert CN.payload("o/x", b, "", False, "")["state"] == CN.payload("o/x", BD.build(d, NOW - 60), "", False, "")["state"], "the file gives the same payload as the build that wrote it"
d, n = with_board(119); board_at(d, n, NOW); assert n == [], "119 s: still fresh"
d, n = with_board(120); b = board_at(d, n, NOW); assert n == [NOW] and "marker" not in b, "2 minutes old: one build"
d, n = with_board(None); board_at(d, n, NOW); assert n == [NOW], "no file: one build"
d, n = with_board(None); (d / "board.json").write_text("{broken", encoding="utf-8"); board_at(d, n, NOW); assert n == [NOW], "an unreadable file: one build"
d, n = with_board(600, old_since)
b1, b2 = board_at(d, n, NOW), board_at(d, n, NOW + 60)
assert len(n) == 2 and since(b1) == since(b2), ("OK since does not move between two fallback builds", since(b1), since(b2))
assert {x["since"] for x in b1["health"] if x["key"] == "main_tests"} == {NOW - 5000}, b1["health"]
sent = lambda b: CN.payload("o/x", b, "", False, "")["state"]["health"]
assert sent(b1) == sent(b2) and sent(b1), "the health rows the console gets are the same: they cause no push every minute"
d, n = with_board(600); (d / "usage.json").write_text(json.dumps({"at": NOW - 90000}), encoding="utf-8")
assert {x["key"]: x for x in board_at(d, n, NOW)["tiles"]}["week"]["last"]["value"], "the fallback gets the old file's tiles: an unknown tile keeps its last value"
# ---- #5696 the old dashboard model (only the journal's forecast) is built at most once an hour
built = {"model": {}, "built": NOW, "tried": NOW}
assert not CN.build_due(built, NOW + 59 * 60) and CN.build_due(built, NOW + 60 * 60)

# ---- commands: a click just after a poll is picked up on the next minute
CN.STATE = Path(TMP) / "console_now_minute.json"
api = API()
def queue(i, cmd, arg=None, at=None, **kw): api.cmds.append({"id": i, "cmd": cmd, "arg": arg, "status": "queued", "created_at": (at or NOW + 6000) * 1000, **kw})
ctl.frozen = False
assert tick(NOW) is False
queue(0, "unfreeze", at=NOW + 1)
for seconds in (20, 39, 54):
    assert tick(NOW + seconds) is False
assert ctl.unfrozen == 0 and api.n("cmds?queued=1") == 1
assert tick(NOW + 59) is False  # a fast pass just before 60 s still picks up the click
assert ctl.unfrozen == 1 and api.cmds[0]["status"] == "done"
assert api.n("cmds?queued=1") == 2

# ---- a failed read is retried at the next minute, and recovery requires a successful read
api.fail.add("cmds?queued=1")
assert tick(NOW + 120) is True
assert tick(NOW + 140) is True and api.n("cmds?queued=1") == 3
api.fail.clear()
assert tick(NOW + 180) is False and api.n("cmds?queued=1") == 4

# ---- one GET carries both queues, including an empty message queue
CN.STATE = Path(TMP) / "console_now_joined.json"
api = API()
received = []
on_messages = lambda config, msgs: received.append((config, msgs))
queue(1, "unfreeze", at=NOW)
assert tick(NOW, on_messages=on_messages) is False
assert [p for method, p, _, _ in api.calls if method == "GET"] == ["cmds?queued=1&msgs=1"]
assert api.cmds[0]["status"] == "done" and received == [(CONF, [])]
api.legacy = True
assert tick(NOW + 60, on_messages=on_messages) is False
assert received[-1] == (CONF, None), "an older worker can still serve messages separately"

# ---- a board error is reported while both queues still get read
def broken_board(now):
    raise RuntimeError("board unavailable")

api.legacy = False
queue(2, "unfreeze", at=NOW + 61)
assert tick(NOW + 120, board_fn=broken_board, on_messages=on_messages) is True
assert received[-1] == (CONF, []) and api.cmds[-1]["status"] == "done"
assert api.n("cmds?queued=1&msgs=1") == 3

# ---- commands run once, even if an acknowledgement fails
CN.STATE = Path(TMP) / "console_now_commands.json"
api, ctl = API(), Ctl()
ctl.frozen = False
queue(1, "freeze")
assert tick(NOW + 6000) is False
assert ctl.freeze_started == 1 and api.n("cmd-done") == 1 and api.cmds[0]["status"] == "done"
queue(2, "freeze"); api.cmds[1]["id"] = 1                      # the same id again (an ack that was lost)
api.cmds[0]["status"] = "queued"
api.fail.add("cmd-done")
assert tick(NOW + 6100) is True
assert ctl.freeze_started == 1, "a command that was already run is never run twice, even when its ack failed"
api.fail.discard("cmd-done")
queue(3, "unfreeze"); tick(NOW + 6200); assert ctl.unfrozen == 1
queue(4, "mode", "fast"); tick(NOW + 6300)
ov = json.load(open(os.path.join(TMP, "override.json")))
assert ov["mode"] == "fast" and ov["until"] > NOW, ov
queue(5, "mode", "banana"); tick(NOW + 6400)
assert json.load(open(os.path.join(TMP, "override.json")))["mode"] == "fast", "a bad mode changes nothing"
assert api.cmds[-1]["status"] == "failed", "and is still acknowledged (never retried forever), as not done"
queue(6, "undo", confirm=False); tick(NOW + 6500)
assert ctl.sent == [], "undo without the double confirm never reaches a session"
queue(7, "undo", confirm=True); tick(NOW + 6600)
assert len(ctl.sent) == 1 and ctl.sent[0][0] == "send" and ctl.sent[0][1] == "orchestrator" and "/undo" in ctl.sent[0][2]
for s in ("newest game change", "through an issue and a PR", "reopen the issue of that change", "no further yes is needed"):   # #5842: same as .claude/commands/undo.md
    assert s in ctl.sent[0][2], s
assert "push" not in ctl.sent[0][2], "the undo never pushes to main by hand (#5842)"
queue(8, "release"); tick(NOW + 6700)
assert len(ctl.sent) == 1 and ctl.freeze_started == 1, "there is no release command: an unknown command does nothing"
assert all(c["status"] in ("done", "failed") for c in api.cmds) and api.cmds[-1]["status"] == "failed"

# ---- the 7th command (and later) runs too: the read list also holds done rows (review RED 1)
unf = ctl.unfrozen
for i in range(9, 16): queue(i, "unfreeze", at=NOW + 7000)
tick(NOW + 7000); tick(NOW + 7060)
assert ctl.unfrozen == unf + 7 and all(c["status"] == "done" for c in api.cmds[-7:]), (ctl.unfrozen, [c["status"] for c in api.cmds[-7:]])
queue(16, "freeze", at=NOW + 7120); tick(NOW + 7120)
assert ctl.freeze_started == 2 and api.cmds[-1]["status"] == "done", "a new tap after many done ones is still pulled"

# ---- a failed undo (orchestrator unreachable) is NOT shown as done: it stays queued, sent on a later tick (review RED 2)
ctl.down = True; queue(17, "undo", at=NOW + 7200, confirm=True)
assert tick(NOW + 7200) is True, "reported as failed to the caller"
assert api.cmds[-1]["status"] == "queued" and ctl.sent[1:] == [], "not acknowledged, not marked as run"
ctl.down = False; tick(NOW + 7260)
assert len(ctl.sent) == 2 and "/undo" in ctl.sent[1][2] and api.cmds[-1]["status"] == "done", "sent on the next tick"
ctl.down = True; queue(18, "undo", at=NOW + 7320, confirm=True); tick(NOW + 7320)
ctl.down = False; tick(NOW + 7320 + CN.MAX_AGE_S + 60)
assert len(ctl.sent) == 2 and api.cmds[-1]["status"] == "failed" and api.cmds[-1]["result"].startswith("too old"), "an old undo never runs: 'לא בוצעה'"
queue(19, "freeze", at=NOW); tick(NOW + 8040)
assert ctl.freeze_started == 2 and api.cmds[-1]["status"] == "failed", "a command queued while the PC was off long ago does nothing"

# ---- #4081 "ask the AI" is offered only while the watchdog delivers the console messages (config console_msgs): the snapshot says so, off by default
assert CN.payload("o/x", {}, "", False, "")["state"]["ask_ai"] is False, "default: off"
assert CN.payload("o/x", {}, "", False, "", ask_ai=True)["state"]["ask_ai"] is True
assert CN.payload("o/x", {}, "", False, "", ask_ai="yes")["state"]["ask_ai"] is False, "only a real true counts"
_cfg = dict(R.CFG)
try:
    _t = CN._load()["pushed"] + 1000
    R.CFG.pop("console_msgs", None); tick(_t)
    assert [c for c in api.calls if c[1] == "state"][-1][3]["state"]["ask_ai"] is False, "the config key missing: off"
    R.CFG["console_msgs"] = True; tick(_t + 100)
    assert [c for c in api.calls if c[1] == "state"][-1][3]["state"]["ask_ai"] is True, "console_msgs = true: the snapshot says on"
    R.CFG["console_msgs"] = False; tick(_t + 200)
    assert [c for c in api.calls if c[1] == "state"][-1][3]["state"]["ask_ai"] is False, "console_msgs = false (the shipped value): off"
finally: R.CFG.clear(); R.CFG.update(_cfg)
import tomllib
assert tomllib.loads((Path(CN.__file__).parent / "config.toml").read_text(encoding="utf-8")).get("console_msgs") is False, "shipped off: switching it on adds paid session spend, the owner decides (CLAUDE.md Owner load: money)"

# ---- #5333 the status table per sub-project: the panel's `areas` rows, only the seven fields; unknown = None (the page draws no table), never zeros
_row = lambda k, name, **n: {"key": k, "name": name, "open": 0, "working": 0, "waits": 0, "blocked": 0, "done_24h": 0, "done_7d": 0, "items": [{"n": 1, "title": "x", "part": "working"}], "subs": [{"key": "s"}], "goal": [1, 2], **n}
_ar = {"areas": {"rows": [_row("game", "המשחק", open=5, working=1, waits=2, blocked=1, done_24h=3, done_7d=9), _row("panel", "Panel")], "since": 5, "partial": True}}
_got = CN.payload("o/x", _ar, "", False, "")["state"]["areas"]
assert _got == {"rows": [{"name": "המשחק", "open": 5, "working": 1, "waits": 2, "blocked": 1, "done_24h": 3, "done_7d": 9},
                         {"name": "הלוח הזה (herdr)", "open": 0, "working": 0, "waits": 0, "blocked": 0, "done_24h": 0, "done_7d": 0}], "partial": True}, _got
assert CN.payload("o/x", {}, "", False, "")["state"]["areas"] is None and CN.payload("o/x", {"areas": None}, "", False, "")["state"]["areas"] is None
_js = (Path(CN.__file__).resolve().parent.parent / "herdr" / "factory-board" / "board.js").read_text(encoding="utf-8")
assert all(f"{k}: '{v}'" in _js for k, v in CN.AREA_WORDS.items()), "the panel's row names"
_full = {"areas": {"rows": [_row(f"k{i}", "ת" * 60, open=1000, done_7d=1000) for i in range(12)], "partial": False}}
_body = CN.payload("o/x", {**big, **_full}, "g" * 1000, frozen=True, mode="m" * 500)
assert len(json.dumps(_body["state"], ensure_ascii=False).encode("utf-8")) <= CN.MAX_BYTES, "still within the limit"

# ---- no console.json: nothing happens, never raises
assert CN.tick(now=NOW, c=None, http=api.http, ctl=ctl) is False
print("ok: console_now")
