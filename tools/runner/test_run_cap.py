"""#3674: review severity part 1: every agent run is counted per task (cap 6 + token ceiling), blocked / at-cap tasks are refused,
the watchdog parks tasks over cap or with no state change in 6 h, the governor tightens the cap when over pace, and the at-cap flow
(blocked label, ONE diagnosis issue, ONE planner re-spec, second failure parks for good with only a daily-summary line).
Run: python3 tools/runner/test_run_cap.py"""
import os, re, sys, json, time, tempfile
from pathlib import Path
RUNS = Path(tempfile.mkdtemp(prefix="runs-runcap-")); os.environ["RUNNER_RUNS"] = str(RUNS); os.environ["OREN_TEST"] = "1"; os.environ["HYGIENE_DIAGNOSIS"] = "off"   # #4343: these cases pin today's diagnosis issue; the comment mode is in test_creator_fixes.py
sys.path.insert(0, str(Path(__file__).resolve().parent))
time.sleep = lambda s_: None   # #4758: no real waits (this file took 186 s in CI, F7); nothing here needs a real pause
import starts, run_cap, remote
starts.day_limit = lambda: 0      # #4957: this suite starts one issue many times; the day rule has its own test (test_4957_day_rule.py)

HERE = Path(__file__).resolve().parent
NOW = 1_800_000_000
H = 3600
fails = []
def check(ok, msg):
    if not ok: fails.append(msg)

# ---------- 4. config: cap 6 and the token ceiling are config settings (defaults 6 and 3x median)
cfg = (HERE / "config.toml").read_text(encoding="utf-8")
check(re.search(r"^model_start_limit\s*=\s*6\b", cfg, re.M), "config.toml: model_start_limit must be 6 (#3674)")
check(re.search(r"^token_ceiling_mult\s*=\s*3", cfg, re.M), "config.toml: token_ceiling_mult = 3 missing")
check(re.search(r"^stall_park_hours\s*=\s*6\b", cfg, re.M), "config.toml: stall_park_hours = 6 missing")
check(starts.DEFAULT_LIMIT == 6, "starts.DEFAULT_LIMIT must be 6")

# ---------- 1. every launch path counts BEFORE it runs: behavioural walk over the real remote.* entry points
def fake_run(cmd, env=None):
    return 0, json.dumps({"ok": True, "session": "s", "url": "u"}) if "--cloud" in cmd else ""
remote.HC = "hc"
paths = {   # path name -> a callable that starts one agent run for issue n (the production entry point of that path)
    "worker":   lambda n: remote.launch(n, "t", "/tmp", run=fake_run, name=f"remote-{n}"),
    "review":   lambda n: remote.launch(n, "t", "/tmp", run=fake_run, name=f"review-{n}"),
    "resolve":  lambda n: remote.launch(n, "t", "/tmp", run=fake_run, name=f"resolve-{n}"),
    "approver": lambda n: remote.launch(n, "t", "/tmp", run=fake_run, name=f"approver-{n+1000}"),
    "tester":   lambda n: remote.launch(n, "t", "/tmp", run=fake_run, name=f"test-{n}"),
    "fix/message to a cloud session": lambda n: remote.send("sess", "t", run=fake_run, n=n),
    "start (cloud start with wait)": lambda n: remote.start(n, "t", "/tmp", run=fake_run, sleep=lambda s: None),
}
bad = []
for i, (name, go) in enumerate(paths.items()):
    n = 100 + i
    before, logged = starts.count(n, RUNS), len(starts._read(n, RUNS).get("log", []))
    try: go(n)
    except Exception: pass
    gate = name in ("approver", "tester", "review", "resolve")      # #4032: a gate start goes through take() (logged) but is not counted; #4311: so are a review and a merge-main resolve
    if starts.count(n, RUNS) != before + (0 if gate else 1) or len(starts._read(n, RUNS).get("log", [])) != logged + 1: bad.append(name)
check(not bad, f"launch paths that do not count: {bad}")

# the REAL production paths: the approver (runner._approver_ask) and the tester (runner.remote_tester) start through remote.start(name=...),
# which used to take the desk branch and skip the counter (#3674 review)
ran = []
def real_run(cmd, env=None): ran.append(cmd); return 0, ""
_ostart = remote.start
remote.start = lambda *a, **k: _ostart(*a, run=real_run, sleep=lambda s_: None, **{**k, "wait_s": None} if False else k)
import fakegh; fakegh.install()
sys.argv.append("--dry-run")
import repos; repos.GAME = ""
import runner as R, tester; R.FACTORY_MAX = 100   # #3766
R._approver_files = lambda pr, log=None: ([{"path": "tools/runner/starts.py", "status": "modified"}], {})
R._approver_mark = lambda pr, sha, issues: RUNS / "appr-mark" / f"{pr}-{sha}"
logged = len(starts._read(310, RUNS).get("log", []))
try: R._approver_ask(777, "a" * 40, [310], {"labels": []})
except Exception: pass
check(len(starts._read(310, RUNS).get("log", [])) == logged + 1 and starts.count(310, RUNS) == 0, "the approver start (remote.start name=approver-<pr>) goes through take() and takes no start (#4032)")
logged = len(starts._read(311, RUNS).get("log", []))
try: R.remote_tester(311, 778, "T2", remote.start, lambda: {}, lambda s_: None, time.time)
except Exception: pass
check(len(starts._read(311, RUNS).get("log", [])) == logged + 1 and starts.count(311, RUNS) == 0, f"the tester start (remote.start name={tester.session_name(311)}) goes through take() and takes no start (#4032)")
remote.start = _ostart
# a desk is no issue: it never counts
before = starts.count(0, RUNS); remote.start("desk-orchestrator", "t", "/tmp", run=real_run, name="desk-orchestrator", sleep=lambda s_: None)
check(starts.count(0, RUNS) == before and not (RUNS / "desk-orchestrator").exists(), "a desk start must not count")

# static: every call of remote.send() in the runner code passes the issue (n=) unless it is a desk ping; no launch/start passes a PR number
SRC = {p.name: p.read_text(encoding="utf-8") for p in HERE.glob("*.py") if not p.name.startswith("test_")}
EXEMPT_SEND = {"desks.py"}   # desk pings: a desk is no issue (n = 0)
nocount = []
for fn, text in SRC.items():
    if fn in EXEMPT_SEND or fn == "remote.py": continue
    for m in re.finditer(r"(?:remote|RM)\.send\(([^\n]*)", text):
        if "n=" not in m.group(1): nocount.append(f"{fn}: remote.send({m.group(1)[:50]}")
    for m in re.finditer(r"def _send_remote\(session, text[^)]*\):\s*\n\s*import remote; return remote\.send\(([^\n]*)", text):
        if "n=" not in m.group(1): nocount.append(f"{fn}: _send_remote")
check(not nocount, f"remote.send call sites that do not count: {nocount}")

# the local (herdr / hidden) agent paths count too
rsrc = SRC["runner.py"]
check(len(re.findall(r"starts\.take\(n, take_as or name\)", rsrc)) >= 2, "runner.agent() local paths must call starts.take before the run")

# ---------- 2. a blocked or at-cap task is refused by the dispatcher
check(run_cap.refused(201, ["ready-for-agent", "blocked"], runs=RUNS), "blocked task not refused")
check(not run_cap.refused(202, ["ready-for-agent"], runs=RUNS), "plain ready task refused")
for _ in range(6): starts.take(203, "worker", runs=RUNS, lim=6)
check("cap" in (run_cap.refused(203, ["ready-for-agent"], runs=RUNS, lim=6) or ""), "task at cap 6 not refused")
check(not run_cap.refused(203, ["ready-for-agent"], runs=RUNS, lim=7), "task below a raised cap refused")
try: starts.take(203, "remote-203", runs=RUNS, lim=6); check(False, "7th run was not refused")
except starts.LimitHit: pass
# the real dispatcher uses it
starts.ON_LIMIT = None      # the at-cap flow is tested directly below (World adapters), not through the real runner hooks
def it(n, *labels): return {"number": n, "labels": ["ready-for-agent", *labels], "title": f"t{n}", "createdAt": f"2026-12-10T0{n}:00:00Z", "body": "## Acceptance\n- [ ] x\n"}
GV = {"lanes": 3, "stop": False}
starts.reset(204); starts.reset(205)
for _ in range(starts.limit()): starts.take(205, "worker")
picked = [c["number"] for c, _ in R.pass_choice([it(204), it(205)], 0, 3, GV, 0, lambda n: False, off=lambda n: False)]
check(picked == [204], f"dispatcher must refuse the at-cap task #205, picked {picked}")

# ---------- 4b. the token ceiling: 3x the median tokens of a merged task in the last 7 days
def tok(n, t, ts): return {"ts": ts, "issue": n, "event": "worker_done", "role": "worker", "input": t, "output": 0, "cache_read": 999}
def merged(n, ts): return {"ts": ts, "issue": n, "event": "merged"}
ev = []
for n, t in ((1, 100), (2, 200), (3, 300)): ev += [tok(n, t, NOW - 2 * 86400), merged(n, NOW - 86400)]
ev += [tok(9, 10_000, NOW - 20 * 86400), merged(9, NOW - 20 * 86400)]      # older than 7 days: not in the median
check(run_cap.ceiling(ev, NOW, 2.0) == 400, f"ceiling must be 2 x median(100,200,300) = 400, got {run_cap.ceiling(ev, NOW, 2.0)}")
check(run_cap.ceiling(ev[:2], NOW, 2.0) == 0, "too little data: no ceiling (0 = off)")
check(run_cap.task_tokens(ev, 2, 0) == 200, "task tokens = input + output (cache reads are not counted)")
# take() refuses at the ceiling (stats.jsonl in RUNS)
(RUNS / "stats.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ev + [tok(300, 650, NOW - 60)]), encoding="utf-8")
run_cap.NOW = lambda: NOW
try: starts.take(300, "worker", runs=RUNS, lim=6); check(False, "task over the token ceiling was not refused")
except starts.LimitHit as e: check("token" in str(e), f"refusal must name the token ceiling: {e}")
starts.take(301, "worker", runs=RUNS, lim=6)      # a task with no tokens yet starts
run_cap.NOW = time.time

# ---------- 4c. the governor tightens cap and ceiling when over pace
base = {"lanes": 3, "stop": False}
check(run_cap.tighten(base, 6, 2.0, 3)["run_cap"] == 6, "on pace: cap stays 6")
t = run_cap.tighten({**base, "pace_far": True}, 6, 2.0, 3)
check(t["run_cap"] < 6 and t["token_mult"] < 2.0, f"over pace (pace_far): cap and ceiling tightened, got {t}")
t2 = run_cap.tighten({**base, "budget_zero": {"until": 1}}, 6, 2.0, 3)
check(t2["run_cap"] < 6, "budget zero counts as over pace")
check(run_cap.tighten({**base, "pace_far": True}, 3, 2.0, 3)["run_cap"] == 3, "never below the minimum")
(RUNS / "governor.json").write_text(json.dumps({"lanes": 1, "run_cap": 4}), encoding="utf-8")
check(starts.limit() == 4, f"starts.limit() follows the governor's tightened cap, got {starts.limit()}")
(RUNS / "governor.json").unlink()
check(starts.limit() == 6, "no governor.json: the configured cap 6")

# ---------- 5. the at-cap flow
class World:
    def __init__(s): s.labels = {}; s.issues = []; s.comments = []; s.planner = []; s.log = []; s.alarms = []
    def set_labels(s, n, add=(), remove=()):
        L = s.labels.setdefault(n, set()); L |= set(add); L -= set(remove)
    def file_issue(s, title, body): s.issues.append((title, body)); return 9000 + len(s.issues)
    def start_planner(s, diag, n, prompt): s.planner.append((diag, n, prompt)); return True
    def comment(s, n, text): s.comments.append((n, text))
    def kw(s): return dict(set_labels=s.set_labels, file_issue=s.file_issue, start_planner=s.start_planner, comment=s.comment, runs=RUNS, now=NOW)
w = World()
# first time at cap: blocked label really set, ONE diagnosis issue, ONE planner
w.labels[400] = {"in-progress"}
stage = run_cap.on_cap(400, "6 runs", **w.kw())
check(stage == "replanned", f"first cap -> replanned, got {stage}")
check("blocked" in w.labels[400] and "in-progress" not in w.labels[400], "blocked label must be set at cap")
check(len(w.issues) == 1 and "#400" in w.issues[0][0] + w.issues[0][1], "exactly one diagnosis issue naming the task")
check(len(w.planner) == 1 and w.planner[0][0] == 9001 and w.planner[0][1] == 400, "exactly one planner re-spec/split run (counted on the diagnosis issue)")
# idempotent: a second call for the same stage does not file or start again
run_cap.on_cap(400, "6 runs", **w.kw())
check(len(w.issues) == 1 and len(w.planner) == 1, "on_cap twice at stage 1 must not file/plan again")
# #5173: the planner is told to remove every label the hold adds, read from no_lane.NO_LANE (a new label there needs no second list here)
_nl0 = run_cap.NL.NO_LANE
for lanes in (_nl0, _nl0 | {"zz-new-hold"}):
    run_cap.NL.NO_LANE = lanes
    said = re.search(r"remove the labels (.*?) from #400\b", run_cap._prompt(400, 9001, "cap"))
    check(said and set(re.findall(r"[\w-]+", said[1])) - {"and"} == {"blocked"} | lanes, f"#5173: the planner prompt names blocked + NO_LANE, got {said and said[1]}")
run_cap.NL.NO_LANE = _nl0
# the park flag holds every restart path until the planner frees the task; then the watchdog releases it with a fresh counter
check(starts.hit(400, RUNS) and run_cap.refused(400, list(w.labels[400]), runs=RUNS), "refused while the planner works (blocked + park flag)")
run_cap.watchdog_tick([{"number": 400, "labels": ["blocked", "manual"], "updatedAt": ""}], **w.kw())
check(starts.hit(400, RUNS), "still parked while the labels are there")
run_cap.watchdog_tick([{"number": 400, "labels": ["ready-for-agent"], "updatedAt": ""}], **w.kw())
check(starts.count(400, RUNS) == 0 and not starts.hit(400, RUNS), "after the re-spec (labels freed by the planner) the run counter starts at 0")
check(not run_cap.refused(400, ["ready-for-agent"], runs=RUNS), "the re-specced task may start again")
# second failure: parks for good, no alarm, no new issue, no planner
w2 = World(); w2.labels[400] = {"in-progress"}
for _ in range(6): starts.take(400, "worker", runs=RUNS, lim=6)
stage = run_cap.on_cap(400, "6 runs again", **{**w2.kw()})
check(stage == "parked-final", f"second failure parks for good, got {stage}")
check(not w2.issues and not w2.planner, "second failure: no diagnosis issue, no planner")
check("blocked" in w2.labels[400] and "parked-final" in w2.labels[400], "parked-final + blocked labels")
check(starts.hit(400, RUNS) and "parked" in (run_cap.refused(400, [], runs=RUNS) or ""), "parked for good stays refused for any restart path")
check(run_cap.on_cap(400, "again", **w2.kw()) == "parked-final" and not w2.issues, "parked for good is final")
# the daily summary: rounds per task + downgrade rate, only a line (no alarm text)
reviews = [{"verdict": "notes"}, {"verdict": "pass"}, {"verdict": "fix"}, {"verdict": "notes"}]
line = run_cap.summary_line(RUNS, NOW, reviews=reviews)
check(line.startswith("RUN-CAP:") and "#400" in line and "rounds" in line and "downgrade" in line and "50%" in line, f"daily summary line: {line}")
check("\n" not in line, "the summary is ONE line")

# ---------- 3a. #3388 through on_cap: the blocked-label add fails silently (gh error); the watchdog must add it again, never release the task
class Flaky(World):
    def __init__(s): super().__init__(); s.fail = True
    def set_labels(s, n, add=(), remove=()):
        if s.fail: return                     # the gh call failed: nothing changed, nothing raised (runner.set_labels ignores the result)
        super().set_labels(n, add, remove)
F = Flaky()
for _ in range(6): starts.take(600, "worker", runs=RUNS, lim=6)
try: starts.take(600, "worker", runs=RUNS, lim=6)
except starts.LimitHit: pass
check(run_cap.on_cap(600, "6 model starts", **F.kw()) == "replanned" and "blocked" not in F.labels.get(600, set()), "setup: on_cap ran, the label add failed")
for tick in range(2):
    got = run_cap.watchdog_tick([{"number": 600, "labels": ["in-progress"], "updatedAt": ""}], **{**F.kw(), "now": NOW + 60 * tick}, lim=6)
    check(starts.hit(600, RUNS) and starts.count(600, RUNS) == 6, f"tick {tick}: a task whose label never landed must stay parked, not be released")
F.fail = False
run_cap.watchdog_tick([{"number": 600, "labels": ["in-progress"], "updatedAt": ""}], **F.kw(), lim=6)
check("blocked" in F.labels.get(600, set()), "the watchdog adds the blocked label again once gh works")
run_cap.watchdog_tick([{"number": 600, "labels": ["blocked", "manual"], "updatedAt": ""}], **F.kw(), lim=6)
run_cap.watchdog_tick([{"number": 600, "labels": ["ready-for-agent"], "updatedAt": ""}], **F.kw(), lim=6)
check(starts.count(600, RUNS) == 0 and not starts.hit(600, RUNS), "label seen, then freed by the planner: released")
# ---------- 3b. #3723: the planner frees the task BEFORE the watchdog's first tick: released, not blocked again (the loop speed does not matter)
class Verified(World):
    def __init__(s, lands=True): super().__init__(); s.lands = lands
    def set_labels(s, n, add=(), remove=()):          # the real adapter reads the labels back and returns True only when blocked really is on the issue
        if s.lands: super().set_labels(n, add, remove)
        return "blocked" in s.labels.get(n, set())
V = Verified()
for _ in range(6): starts.take(610, "worker", runs=RUNS, lim=6)
try: starts.take(610, "worker", runs=RUNS, lim=6)
except starts.LimitHit: pass
run_cap.on_cap(610, "6 model starts", **V.kw())
check("blocked" in V.labels.get(610, set()), "#3723 setup: the label landed")
# the planner runs first: it removes blocked + manual, and only then comes the watchdog's first tick
V.set_labels(610, add=["ready-for-agent"], remove=["blocked", "manual"])
got = run_cap.watchdog_tick([{"number": 610, "labels": ["ready-for-agent"], "updatedAt": ""}], **V.kw(), lim=6)
check(610 not in got and "blocked" not in V.labels.get(610, set()), f"#3723: a task freed before the first watchdog tick must not be blocked again, got {got}")
check(starts.count(610, RUNS) == 0 and not starts.hit(610, RUNS), "#3723: ...it is released (fresh counter)")
# the label add really failed (the adapter says so): still repaired, never released (#3388)
VF = Verified(lands=False)
for _ in range(6): starts.take(611, "worker", runs=RUNS, lim=6)
try: starts.take(611, "worker", runs=RUNS, lim=6)
except starts.LimitHit: pass
run_cap.on_cap(611, "6 model starts", **VF.kw())
VF.lands = True
got = run_cap.watchdog_tick([{"number": 611, "labels": ["in-progress"], "updatedAt": ""}], **VF.kw(), lim=6)
check(611 in got and "blocked" in VF.labels.get(611, set()) and starts.hit(611, RUNS), f"#3723: a label add that failed is repaired, got {got}")

# the REAL cap adapter `labels` (runner.cap_adapters) with a fake R.gh: True only when `blocked` is really on the issue, so on_cap records seen_blocked
_gh0, _sl0 = R.gh, R.set_labels
class FakeGh:
    def __init__(s, lands): s.lands = lands; s.calls = []
    def __call__(s, *a, **k):
        s.calls.append(a)
        return (0, json.dumps({"labels": [{"name": x} for x in (["ready-for-agent", "blocked", "manual"] if s.lands else ["ready-for-agent"])]})) if a[:2] == ("issue", "view") else (0, "")
R.set_labels = lambda *a, **k: None
R.gh = FakeGh(True); lab = R.cap_adapters()["set_labels"]
check(lab(620, add=["blocked"], remove=["in-progress"]) is True and R.gh.calls and R.gh.calls[-1][:3] == ("issue", "view", "620"), "#3723: real adapter returns True when the labels read back show blocked")
# #4236: the root cause of the failed read-back: a --jq read is not served by the cache or REST (issue_rest) but by GraphQL behind the budget guard
import issue_rest
check("--jq" not in R.gh.calls[-1] and issue_rest.read(["gh", "issue", "view", "620", *R.gh.calls[-1][3:]], lambda c: (0, json.dumps({"number": 620, "labels": [{"name": "blocked"}]})), "o/r") is not None,
      "#4236: the read-back is a plain --json read that REST (issue_rest) answers, no --jq")
check(issue_rest.read(["gh", "issue", "view", "620", "--json", "labels", "--jq", "[.labels[].name] | join(\",\")"], lambda c: (0, "{}"), "o/r") is None, "#4236: (the old read-back with --jq was not REST-able)")
R.gh = FakeGh(False)
check(R.cap_adapters()["set_labels"](620, add=["blocked"]) is False, "#3723: real adapter returns False when blocked did not land")
R.gh = lambda *a, **k: (1, "")
check(R.cap_adapters()["set_labels"](620, add=["blocked"]) is False, "#3723: real adapter returns False when the read fails")
# #4236: the read fails (budget guard) but GitHub took the write (set_labels True): the label landed, so it is True; a write that failed too stays False
R.set_labels = lambda *a, **k: True
check(R.cap_adapters()["set_labels"](620, add=["blocked"]) is True, "#4236: read-back failed but the write succeeded: True")
R.gh = lambda *a, **k: (0, "not json")
check(R.cap_adapters()["set_labels"](620, add=["blocked"]) is True, "#4236: unreadable read-back + successful write: True")
R.set_labels = lambda *a, **k: False
check(R.cap_adapters()["set_labels"](620, add=["blocked"]) is False, "#4236: read-back failed and the write failed: False (the watchdog repairs it)")
R.set_labels = lambda *a, **k: None
# #4236 end to end: the read-back fails, the label landed, the planner frees the task before the first tick -> released, not blocked again
class BadRead(Verified):
    def set_labels(s, n, add=(), remove=()):
        super().set_labels(n, add, remove)
        return True if "blocked" in add else None            # what the adapter now says when only the read failed
BR = BadRead()
for _ in range(6): starts.take(612, "worker", runs=RUNS, lim=6)
try: starts.take(612, "worker", runs=RUNS, lim=6)
except starts.LimitHit: pass
run_cap.on_cap(612, "6 model starts", **BR.kw())
check(bool(starts._read(612, RUNS).get("seen_blocked")), "#4236: the label landed (the write said so): seen_blocked is recorded although the read-back failed")
BR.set_labels(612, add=["ready-for-agent"], remove=["blocked", "manual"])
got = run_cap.watchdog_tick([{"number": 612, "labels": ["ready-for-agent"], "updatedAt": ""}], **BR.kw(), lim=6)
check(612 not in got and "blocked" not in BR.labels.get(612, set()) and starts.count(612, RUNS) == 0, f"#4236: freed before the first tick, read-back failed: released, not blocked again, got {got}")
R.gh = FakeGh(True)
check(R.cap_adapters()["set_labels"](620, remove=["blocked"]) is None and not R.gh.calls, "#3723: a label change without blocked is not read back")
# end to end through the real adapters: landed -> seen_blocked is recorded; not landed -> it is not (the watchdog repairs it)
for n, lands in ((621, True), (622, False)):
    starts.reset(n)
    for _ in range(6): starts.take(n, "worker", runs=RUNS, lim=6)
    R.gh = FakeGh(lands); R.tell_orchestrator = lambda t: None
    ad = R.cap_adapters(); ad["comment"] = lambda k, t: None; ad["file_issue"] = lambda t, b: 9100; ad["start_planner"] = lambda *a: True
    run_cap.on_cap(n, "6 model starts", **ad, runs=RUNS, now=NOW)
    check(bool(starts._read(n, RUNS).get("seen_blocked")) == lands, f"#3723: real adapter, landed={lands}: seen_blocked recorded only when the label landed")
R.gh, R.set_labels = _gh0, _sl0
# the same through the runner's own limit_park (real adapters, a set_labels that fails)
R.set_labels = lambda *a, **k: None
R.gh = lambda *a, **k: (0, "")
R.tell_orchestrator = lambda t: None
starts.reset(601)
for _ in range(6): starts.take(601, "worker", runs=RUNS, lim=6)
R.limit_park(601, 6, "worker")
check(starts._read(601, RUNS).get("stage") == "replanned" and starts.hit(601, RUNS), "limit_park: parked and replanned even though set_labels did nothing")
run_cap.watchdog_tick([{"number": 601, "labels": []}], now=NOW, set_labels=lambda n, add=(), remove=(): None, file_issue=None, start_planner=None, comment=None, runs=RUNS)
check(starts.hit(601, RUNS), "limit_park + label never added: the next watchdog tick does not release it")
# a token ceiling hit is named as such
(RUNS / "stats.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ev + [tok(602, 650, NOW - 60)]), encoding="utf-8")
run_cap.NOW = lambda: NOW
try: starts.take(602, "worker", runs=RUNS, lim=6)
except starts.LimitHit: pass
check("token ceiling" in starts._read(602, RUNS).get("limit_why", ""), "the park reason of a token ceiling hit names the ceiling")
run_cap.NOW = time.time
# a governor-tightened cap holds new runs only: it never parks running tasks in one tick
for _ in range(4): starts.take(603, "worker", runs=RUNS, lim=6)
(RUNS / "governor.json").write_text(json.dumps({"at": time.time(), "run_cap": 4}), encoding="utf-8")
T = World()
got = run_cap.watchdog_tick([{"number": 603, "labels": ["in-progress"], "updatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time()))}], **{**T.kw(), "now": time.time()})
check(got == [] and starts.limit() == 4, f"tightened cap 4: a task with 4 runs is not parked by the watchdog, got {got}")
check(run_cap.refused(603, [], runs=RUNS), "...but it starts no new run (refused at the tightened cap)")
(RUNS / "governor.json").unlink()

# ---------- 3. watchdog: parks over cap, no state change in 6 h, and a park flag whose label was never added (#3388)
W = World()
def issue(n, labels, age_h): return {"number": n, "labels": labels, "updatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - age_h * H))}
# a) over cap, not blocked
for _ in range(6): starts.take(500, "worker", runs=RUNS, lim=6)
# b) no state change for 7 h while in-progress; c) fresh in-progress (5 h): untouched; d) waiting for the owner: untouched
# e) #3388: the park flag is set but the label was never added
for _ in range(6): starts.take(503, "worker", runs=RUNS, lim=6)
try: starts.take(503, "worker", runs=RUNS, lim=6)
except starts.LimitHit: pass
f = starts._read(503, RUNS); f.pop("stage", None); starts._write(503, f, RUNS)
issues = [issue(500, ["in-progress"], 1), issue(501, ["in-progress"], 7), issue(502, ["in-progress"], 5), issue(503, ["ready-for-agent"], 1),
          issue(504, ["in-progress", "ready-for-human"], 30), issue(505, ["blocked", "manual"], 30)]
parked = run_cap.watchdog_tick(issues, **W.kw(), stall_h=6, lim=6)
check(500 in parked, "watchdog must park the task over the cap")
check(501 in parked, "watchdog must park a task with no state change in 6 h")
check(502 not in parked, "a task active 5 h ago is not parked")
check(503 in parked and "blocked" in W.labels.get(503, set()), "#3388: park flag set but label missing -> the label is added")
check(504 not in parked and 505 not in parked, "owner-waiting / already blocked tasks are left alone")
for n in (500, 501, 503): check("blocked" in W.labels.get(n, set()), f"#{n}: blocked label must really be set")
check(len(W.issues) == 3, f"one diagnosis issue per parked task, got {len(W.issues)}")
# no state change = no new action next tick
before = (len(W.issues), len(W.planner))
run_cap.watchdog_tick([{**i, "labels": sorted(W.labels.get(i["number"], set()) | set(i["labels"]))} for i in issues], **{**W.kw(), 'now': NOW + 60}, stall_h=6, lim=6)
check((len(W.issues), len(W.planner)) == before, "a second watchdog tick on the same state does nothing")

# ---------- 5. #3699: a PR that had a PASS gets ONE free re-review per new head at the cap; a PR that cannot is noted once
import review_log, runner as RN
review_log.record(900, "h1", "opus", "medium", "review", "pass", RUNS)
starts._write(900, {"count": 9, "stage": "replanned", "parked": NOW}, RUNS)      # the cap hold on_cap leaves (not released)
try: starts.take(901, "review-901", runs=RUNS, lim=6); check(True, "")
except starts.LimitHit: check(False, "fresh task must start")
check(starts.grant_rereview(900, "h2", True, RUNS) == "granted", "#3699: first grant for a new head")
check(run_cap.refused(900, [], RUNS, 6) == "", "#3699: a granted re-review of a cap hold is not refused at the cap")
try: starts.take(900, "review-900", runs=RUNS, lim=6); check(starts.count(900, RUNS) == 10, "#3699: free review counted")
except starts.LimitHit: check(False, "#3699: the granted re-review must start at the cap")
try: starts.take(900, "review-900", runs=RUNS, lim=6); check(False, "#3699: only ONE free review per head")
except starts.LimitHit: pass
check(starts.grant_rereview(900, "h2", True, RUNS) == "used", "#3699: same head, no second grant")
check(starts.grant_rereview(900, "h3", True, RUNS) == "granted", "#3699: a new head gets its own")
check(starts.grant_rereview(902, "h2", False, RUNS) == "none", "#3699: no earlier PASS, no grant")
try: starts.take(900, "worker", runs=RUNS, lim=6); check(False, "#3699: a worker start is never free")
except starts.LimitHit: pass
notes = []
info = {"pr": 77, "sha": "h2"}
review_log.record(77, "h0", "opus", "medium", "review", "pass", RUNS)
starts.grant_rereview(903, "h2", True, RUNS)
check(RN.rereview_free(903, info, "review", note=lambda k, t: notes.append(t), runs=RUNS) == "have", "#3699: already granted")
check(RN.rereview_free(903, info, "merge", note=lambda k, t: notes.append(t), runs=RUNS) == "none", "#3699: only the review step")
d = starts._read(903, RUNS); d["rereview_grant"] = ""; starts._write(903, d, RUNS)   # the free one was used
RN.rereview_free(903, info, "review", note=lambda k, t: notes.append(t), runs=RUNS); RN.rereview_free(903, info, "review", note=lambda k, t: notes.append(t), runs=RUNS)
check(len(notes) == 1, f"#3699: a waiting PR that cannot be re-reviewed is shown ONCE, got {len(notes)}")

# ---------- 6. #3699 the real path: the cap hold limit_park leaves (blocked + manual, stage replanned, no released), an earlier PASS, next step review
#      -> auto_resume (grant, blocked + manual removed) -> run_cap.refused -> starts.take(review-N) ONCE; the watchdog never takes it for the planner's release
review_log.record(88, "hA", "opus", "medium", "review", "pass", RUNS)
starts._write(910, {"count": 9, "stage": "replanned", "parked": NOW}, RUNS)
w6 = World()
run_cap.watchdog_tick([{"number": 910, "labels": ["blocked", "manual"], "updatedAt": ""}], **w6.kw(), lim=6)     # the hold was seen (seen_blocked)
lab, said = {}, []
iss = [{"number": 910, "labels": ["blocked", "manual"]}]
info = {"pr": 88, "sha": "hB", "mergeable": "MERGEABLE", "verdict": "", "lane": 910}
setl = lambda n, add=(), remove=(): lab.update({n: (set(add), set(remove))})
out = RN.auto_resume(iss, lambda n: info, setl, lambda n, t: said.append(t), lambda t: None)
check(out == [(910, "review")], f"#3699: the cap hold with an earlier PASS resumes at review, got {out}")
check({"blocked", "manual"} <= lab.get(910, (set(), set()))[1] and not {"blocked", "manual"} & set(iss[0]["labels"]), f"#3699: blocked + manual removed for the free re-review, got {lab}, {iss}")
run_cap.watchdog_tick([{"number": 910, "labels": ["ready-for-agent"], "updatedAt": ""}], **w6.kw(), lim=6)
check(starts.count(910, RUNS) == 9 and starts.hit(910, RUNS), "#3699: out of the hold for the free re-review is not the planner's release (count kept)")
check(run_cap.refused(910, iss[0]["labels"], RUNS, 6) == "", "#3699: refused() lets the granted re-review of the cap hold through")
check(run_cap.refused(910, ["manual"], RUNS, 6) != "", "#3699: a manual label still holds it, grant or not")
try: starts.take(910, "review-910", head="hB", runs=RUNS, lim=6); check(starts.count(910, RUNS) == 10, "#3699: the review is counted")
except starts.LimitHit: check(False, "#3699: the granted review must start")
starts.ON_LIMIT = lambda k, c, what: run_cap.on_cap(k, f"{c} model starts; the {what} was not started", **w6.kw())
try: starts.take(910, "review-910", head="hB", runs=RUNS, lim=6); check(False, "#3699: second review of the same head must not start")
except starts.LimitHit: pass
starts.ON_LIMIT = None
check("blocked" in w6.labels.get(910, set()) and not w6.issues and not w6.planner, f"#3699: a refused start after the free review puts the cap hold back (no new diagnosis/planner), got {w6.labels}")
check(run_cap.refused(910, [], RUNS, 6) != "", "#3699: back in the hold: refused again")
run_cap.watchdog_tick([{"number": 910, "labels": ["blocked", "manual"], "updatedAt": ""}], **w6.kw(), lim=6)
run_cap.watchdog_tick([{"number": 910, "labels": ["ready-for-agent"], "updatedAt": ""}], **w6.kw(), lim=6)
check(starts.count(910, RUNS) == 0, "#3699: after the hold is back, the planner's release works as before")
# a hand hold: manual WITHOUT the cap-hold stage stays refused and is never resumed, grant or not
review_log.record(89, "hC", "opus", "medium", "review", "pass", RUNS)
starts._write(911, {"count": 9, "parked": NOW}, RUNS)
said = []
iss = [{"number": 911, "labels": ["blocked", "manual"]}]
out = RN.auto_resume(iss, lambda n: {"pr": 89, "sha": "hD", "mergeable": "MERGEABLE", "verdict": "", "lane": 911}, setl, lambda n, t: said.append(t), lambda t: None)
check(out == [] and not starts.has_grant(911, RUNS) and iss[0]["labels"] == ["blocked", "manual"], f"#3699: a hand manual hold is not resumed, got {out}")
starts.grant_rereview(911, "hD", True, RUNS)
check(run_cap.refused(911, ["manual"], RUNS, 6) != "" and run_cap.refused(911, [], RUNS, 6) != "", "#3699: a grant never lets a hand hold skip the cap")
starts._write(912, {"count": 9, "stage": "replanned", "released": NOW, "rereview_grant": "hZ"}, RUNS)
check(run_cap.refused(912, [], RUNS, 6) != "", "#3699: a released task (no cap hold) gets no cap skip from a grant")

# ---------- 6b. #3699 the "cannot be re-reviewed" note: ONCE for a blocked + manual cap hold whose grant is used up, and once at the token ceiling
review_log.record(90, "hE0", "opus", "medium", "review", "pass", RUNS)
starts._write(913, {"count": 9, "stage": "replanned", "parked": NOW, "rereview_heads": ["hE"]}, RUNS)
said = []
for _ in range(2):
    out = RN.auto_resume([{"number": 913, "labels": ["blocked", "manual"]}], lambda n: {"pr": 90, "sha": "hE", "mergeable": "MERGEABLE", "verdict": "", "lane": 913}, setl, lambda n, t: said.append(t), lambda t: None)
    check(out == [], f"#3699: a used grant does not resume the hold, got {out}")
check(len([t for t in said if "#3699" in t]) == 1, f"#3699: the used-up note is posted once, got {said}")
(RUNS / "stats.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ev + [tok(914, 650, NOW - 60)]), encoding="utf-8")
run_cap.NOW = lambda: NOW
review_log.record(91, "hF0", "opus", "medium", "review", "pass", RUNS)
starts._write(914, {"count": 9, "stage": "replanned", "parked": NOW}, RUNS)
said = []
for _ in range(2):
    out = RN.auto_resume([{"number": 914, "labels": ["blocked", "manual"]}], lambda n: {"pr": 91, "sha": "hF", "mergeable": "MERGEABLE", "verdict": "", "lane": 914}, setl, lambda n, t: said.append(t), lambda t: None)
    check(out == [], f"#3699: over the token ceiling, no free re-review, got {out}")
check(len([t for t in said if "#3699" in t]) == 1, f"#3699: the token-ceiling note is posted once, got {said}")
(RUNS / "stats.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ev + [tok(914, 650, NOW - 60), tok(915, 650, NOW - 60)]), encoding="utf-8")
starts._write(915, {"count": 9, "stage": "replanned", "parked": NOW, "rereview_grant": "hG", "rereview_heads": ["hG"]}, RUNS)   # granted, then over the ceiling
out = RN.auto_resume([{"number": 915, "labels": ["blocked", "manual"]}], lambda n: {"pr": 91, "sha": "hG", "mergeable": "MERGEABLE", "verdict": "", "lane": 915}, setl, lambda n, t: None, lambda t: None)
check(out == [], f"#3699: a grant made before the token ceiling was hit does not take the hold off (no unhold/re-hold loop), got {out}")
run_cap.NOW = time.time
(RUNS / "stats.jsonl").unlink()

# ---------- 7. #3699 fix round: no leftover grant; a fix step never rides on a grant
d = {"count": 3}; starts._write(920, d, RUNS)
check(starts.grant_rereview(920, "g1", True, RUNS) == "granted", "#3699: grant below the cap")
starts.take(920, "review-920", head="g1", runs=RUNS, lim=6)
check(not starts.has_grant(920, RUNS), "#3699: a normal (under-cap) review start uses the grant")
d = starts._read(920, RUNS); d["count"] = 9; starts._write(920, d, RUNS)
check(run_cap.refused(920, ["blocked"], RUNS, 6) != "", "#3699: at the cap, no leftover grant lets a blocked fix step through")
d = {"count": 9, "parked": 1}; starts._write(921, d, RUNS)
starts.grant_rereview(921, "g2", True, RUNS)
try: starts.take(921, "fix-921", runs=RUNS, lim=6); check(False, "#3699: a fix start is never free")
except starts.LimitHit: pass
check(not starts.has_grant(921, RUNS) and run_cap.refused(921, ["blocked"], RUNS, 6) != "", "#3699: a task take() parked on a fix step is refused again")
check(starts.has_grant(922, RUNS, head="x") is False, "#3699: no grant, no head match")
starts._write(922, {"count": 9}, RUNS); starts.grant_rereview(922, "g3", True, RUNS)
check(starts.has_grant(922, RUNS, head="g3") and not starts.has_grant(922, RUNS, head="g4"), "#3699: the grant counts only for its own head")
RN._resume_file(923, "resumes").parent.mkdir(parents=True, exist_ok=True); RN._resume_file(923, "resumes").write_text("2")
starts._write(923, {"count": 9, "parked": 1}, RUNS); review_log.record(99, "hX", "opus", "medium", "review", "pass", RUNS)
starts.grant_rereview(923, "hY", True, RUNS)
said = []
info = {"pr": 99, "sha": "hY", "mergeable": "MERGEABLE", "verdict": "VERDICT: FIX do the thing", "lane": 923}
out = RN.auto_resume([{"number": 923, "labels": ["blocked"]}], lambda n: info, lambda n, add=(), remove=(): None, lambda n, t: said.append(t), lambda t: None)
check(out == [], f"#3699: a fix step does not skip the auto-resume cap with a grant, got {out}")

# ---------- 8. #3753: a task blocked only by the old (lower) token ceiling is released by the watchdog once it is under the new one
(RUNS / "stats.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ev + [tok(950, 450, NOW - 60), tok(951, 650, NOW - 60), tok(952, 450, NOW - 60), tok(953, 450, NOW - 60)]), encoding="utf-8")
run_cap.NOW = lambda: NOW
tokwhy = "token ceiling reached (450 of 400); the worker was not started"
starts._write(950, {"count": 3, "stage": "replanned", "parked": NOW, "seen_blocked": NOW, "why": tokwhy, "limit_why": tokwhy}, RUNS)
starts._write(951, {"count": 3, "stage": "replanned", "parked": NOW, "seen_blocked": NOW, "why": "token ceiling reached (650 of 400); x"}, RUNS)
starts._write(952, {"count": 3, "stage": "parked-final", "parked": NOW, "why": tokwhy}, RUNS)
starts._write(953, {"count": 6, "stage": "replanned", "parked": NOW, "seen_blocked": NOW, "why": "6 model starts (cap 6)"}, RUNS)
W3 = World()
got = run_cap.watchdog_tick([{"number": n, "labels": ["blocked", "manual"] + (["parked-final"] if n == 952 else []), "updatedAt": ""} for n in (950, 951, 952, 953)], **W3.kw(), lim=6)
check(not starts.hit(950, RUNS) and not starts._read(950, RUNS).get("stage") and not run_cap.refused(950, [], RUNS, 6), "#3753: task parked by the old ceiling and now under the new one is released")
check(not starts._read(952, RUNS).get("stage") and 952 in got, "#3753: a parked-for-good task held only by the token ceiling is released too")
check(starts._read(951, RUNS).get("stage") == "replanned" and run_cap.refused(951, ["blocked"], RUNS, 6), "#3753: still over the new ceiling: stays held")
check(starts._read(953, RUNS).get("stage") == "replanned", "#3753: a task held by the run cap (not the tokens) is not released")
check("ready-for-agent" in W3.labels.get(950, set()) and "blocked" not in W3.labels.get(950, set()) and "manual" not in W3.labels.get(950, set()), "#3753: release puts the task back on ready-for-agent without blocked / manual")
run_cap.NOW = time.time
(RUNS / "stats.jsonl").unlink()

# ---------- 9. #3754: the ceiling follows similar tasks: max(mult x p50, p95, mult x p50(all)) of the (effort, model, area) group
def mk(n, tokens, effort="medium", model="sonnet", area="game", ts=NOW - 2 * 86400, later=None):
    """events of one merged task: its first start (effort, model, area), one run line, the merge; `later` = a later escalated start"""
    out = [{"ts": ts - 10, "issue": n, "event": "start", "effort": effort, "model": model, "area": area}]
    if later: out.append({"ts": ts - 5, "issue": n, "event": "start", **later})
    return out + [{"ts": ts, "issue": n, "event": "worker_done", "role": "worker", "input": tokens, "output": 0}, {"ts": ts + 1, "issue": n, "event": "merged", "area": area}]
def many(first, k, step, **kw):
    out = []
    for i in range(k): out += mk(first + i, step * (i + 1), **kw)
    return out
HIGH_G = many(1000, 20, 1000, effort="high", model="opus")      # 1000..20000: p50 10500, p95 19000
MED_G = many(2000, 20, 100)                                      # 100..2000:  p50 1050,  p95 1900
EV9 = HIGH_G + MED_G
KH, KM = ("high", "opus", "game"), ("medium", "sonnet", "game")
# Acceptance 1: 20+ samples in the group -> max(mult x p50, p95) of that group; a high-effort task gets the higher ceiling
lim_h, lab_h, k_h = run_cap.ceiling_info(EV9, NOW, 1.0, key=KH)
check((lim_h, k_h) == (19000, 20) and lab_h == "high/opus/game", f"#3754: group with 20 tasks: max(1 x 10500, p95 19000) = 19000, got {(lim_h, lab_h, k_h)}")
lim_m = run_cap.ceiling(EV9, NOW, 1.0, key=KM)
check(lim_m == 1950, f"#3754: medium group: floor mult x p50(all) = 1950 beats its p95 1900, got {lim_m}")
check(run_cap.ceiling(EV9, NOW, 2.0, key=KH) == 21000, "#3754: mult x p50 wins when it is above p95 (2 x 10500 = 21000)")
check(lim_h > lim_m, "#3754: a high-effort task gets a higher ceiling than a medium one")
# Acceptance 2: fewer than 20 -> (effort, model) -> (effort) -> all; fewer than 3 in all -> none
G19 = many(3000, 19, 1000, effort="high", model="opus", area="runner")
check(run_cap.ceiling_info(HIGH_G + G19, NOW, 1.0, key=("high", "opus", "runner"))[1:] == ("high/opus", 39), "#3754: 19 in the area group falls back to (effort, model)")
EV_E2 = many(3100, 10, 1000, effort="high", model="opus") + many(3200, 25, 1000, effort="high", model="sonnet")
check(run_cap.ceiling_info(EV_E2, NOW, 1.0, key=("high", "opus", "game"))[1:] == ("high", 35), f"#3754: (effort, model) too small falls back to (effort), got {run_cap.ceiling_info(EV_E2, NOW, 1.0, key=('high', 'opus', 'game'))}")
EV_F = many(3300, 10, 1000, effort="high", model="opus") + many(3400, 12, 100)
check(run_cap.ceiling_info(EV_F, NOW, 1.0, key=("high", "opus", "game"))[1:] == ("all", 22), "#3754: nothing big enough falls back to all tasks")
check(run_cap.ceiling_info(EV_F, NOW, 1.0, key=("high", "opus", ""))[1:] == ("all", 22), "#3754: an unknown area skips the area level")
check(run_cap.ceiling(many(3500, 2, 100), NOW, 3.0, key=KM) == 0, "#3754: fewer than 3 tasks in all: no ceiling")
check(run_cap.ceiling(EV9, NOW, 0, key=KH) == 0, "#3754: mult 0 = off")
# Acceptance 3: never below mult x p50(all); over pace x0.75 on the result
EV_S = many(3600, 20, 10, effort="low", model="haiku") + many(3700, 10, 1000)
lim_s = run_cap.ceiling(EV_S, NOW, 3.0, key=("low", "haiku", "game"))
p50_all = run_cap.median([10 * (i + 1) for i in range(20)] + [1000 * (i + 1) for i in range(10)])
check(lim_s == int(3 * p50_all) and lim_s > 3 * 105, f"#3754: a small group never gets less than mult x p50(all) = {int(3 * p50_all)}, got {lim_s}")
check(run_cap.ceiling(EV9, NOW, 2.0, key=KH, scale=0.75) == int(21000 * 0.75), "#3754: over pace is x0.75 on the result")
# the key of a task = its FIRST start (not a later escalated rung); effort without a label = medium
EV_E = mk(3800, 500, effort="medium", model="sonnet", later={"effort": "high", "model": "opus"}) + [{"ts": 1, "issue": 3801, "event": "start"}]
check(run_cap.task_key(EV_E, 3800) == ("medium", "sonnet", "game"), f"#3754: key = the first run, got {run_cap.task_key(EV_E, 3800)}")
check(run_cap.task_key(EV_E, 3801) == ("medium", "sonnet", ""), "#3754: no effort label = medium, no area = unknown")
# area: most files of the PR, the built index.html copies do not count; issue text: the files it names
check(run_cap.area_of_paths(["oren2/talents.js", "oren2/arcade.js", "tools/x.py", "oren2/index.html"]) == "game", "#3754: area game")
check(run_cap.area_of_paths(["tools/runner/a.py", "tools/runner/b.py", "oren2/x.js"]) == "runner", "#3754: area runner")
check(run_cap.area_of_paths(["tools/file.py", "tools/runner/a.py", "tools/y.py"]) == "tools", "#3754: area tools (outside tools/runner/)")
check(run_cap.area_of_paths(["docs/a.md", "CLAUDE.md"]) == "other" and run_cap.area_of_paths([]) == "", "#3754: area other / unknown")
check(run_cap.area_of_text("Change `tools/runner/run_cap.py` and tools/runner/test_run_cap.py") == "runner" and run_cap.area_of_text("no files named") == "", "#3754: area from the files the issue names")
check(R.pr_area(json.dumps({"files": [{"path": "oren2/a.js"}, {"path": "oren2/index.html"}]})) == {"area": "game"} and R.pr_area("garbage") == {}, "#3754: the merged event gets the area of the PR files")
# Acceptance 4 + 5: through the real dispatcher check
(RUNS / "stats.jsonl").write_text("".join(json.dumps(e) + "\n" for e in EV9 + [{"ts": NOW - 60, "issue": 3900, "event": "start", "effort": "high", "model": "opus", "area": "game"},
    {"ts": NOW - 50, "issue": 3900, "event": "worker_done", "role": "worker", "input": 40000, "output": 0}, {"ts": NOW - 60, "issue": 3901, "event": "start", "effort": "high", "model": "opus", "area": "game"}]), encoding="utf-8")
run_cap.NOW = lambda: NOW
starts._write(3900, {}, RUNS); starts._write(3901, {"count": 6}, RUNS)
why = run_cap.refused(3900, [], RUNS, 6)
check("high/opus/game" in why and "20 tasks" in why and "40000" in why and "31500" in why, f"#3754: refusal names the group, its sample count and the limit (3 x p50 10500 = 31500), got {why!r}")
check(why.startswith("token ceiling reached"), "#3754: the refusal keeps the 'token ceiling reached' head (the release rule reads it)")
check(run_cap.refused(3901, [], RUNS, 6).startswith("at the cap"), "#3754: a task at the run cap is refused though far under its token ceiling")
run_cap.NOW = time.time
(RUNS / "stats.jsonl").unlink()

# ---------- #3831: a rolling issue (the canary) must not add up its old runs: end_run and reset set tok_since = now
T0 = time.time()
ev3 = []
for n, t in ((1, 100), (2, 200), (3, 300)): ev3 += [tok(n, t, T0 - 2 * 86400), merged(n, T0 - 86400)]
ev3 += [tok(653, 500, T0 - 3600), tok(653, 500, T0 - 1800)]                     # two old runs: 1000 together, over the ceiling 600
(RUNS / "stats.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ev3), encoding="utf-8")
check("token ceiling" in run_cap.token_block(653, {}, RUNS), "#3831: old runs over the ceiling block the issue before end_run")
starts.end_run(653, RUNS)
check(run_cap.token_block(653, starts._read(653, RUNS), RUNS) == "", "#3831: after end_run the old runs are not counted")
starts.reset(653, RUNS)
starts._write(653, {"count": 2, "log": []}, RUNS)
(RUNS / "stats.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ev3), encoding="utf-8")
starts.reset(653, RUNS)
check(run_cap.token_block(653, starts._read(653, RUNS), RUNS) == "" and starts.count(653, RUNS) == 0, "#3831: after reset the old runs are not counted and the count is 0")
check(starts.count(653, RUNS) == 0 and not starts.hit(653, RUNS), "#3831: reset still clears the count and the park")
# one run over the ceiling inside the run still blocks
(RUNS / "stats.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ev3 + [tok(653, 700, time.time() + 1)]), encoding="utf-8")
time_now = time.time()
run_cap.NOW = lambda: time_now + 5
check("token ceiling" in run_cap.token_block(653, starts._read(653, RUNS), RUNS), "#3831: a single run over the ceiling is still blocked")
run_cap.NOW = time.time
(RUNS / "stats.jsonl").unlink()

# ---------- #4032: finished work waiting on a merge, a no-push fix round and a live proof must not keep taking model starts
# 1. a gate run (approver / tester) of a green, reviewed PR is not the task's work: it takes no start, also at the cap (#4006: "the approver-4003 was not started")
starts._write(4100, {"count": 6, "log": []}, RUNS)
try: starts.take(4100, "approver-4003", runs=RUNS, lim=6); gate_ok = True
except starts.LimitHit: gate_ok = False
check(gate_ok, "#4032: the approver of a reviewed PR starts at the cap")
check(starts.count(4100, RUNS) == 6, "#4032: the approver start is not counted")
try: starts.take(4100, "test-4100", runs=RUNS, lim=6); gate_ok = True
except starts.LimitHit: gate_ok = False
check(gate_ok and starts.count(4100, RUNS) == 6, "#4032: the tester start is not counted either")
try: starts.take(4100, "review-4100", runs=RUNS, lim=6); rv_ok = True
except starts.LimitHit: rv_ok = False
check(rv_ok and starts.count(4100, RUNS) == 6, "#4311: a review start is no worker/fix run: it starts at the cap and is not counted")
try: starts.take(4100, "remote-4100", runs=RUNS, lim=6); w_ok = True
except starts.LimitHit: w_ok = False
check(not w_ok, "#4032: a worker start at the cap is still refused")
starts._write(4101, {"count": 2, "parked": 1, "stage": "parked-final", "log": []}, RUNS)
try: starts.take(4101, "approver-1", runs=RUNS, lim=6); pf_ok = True
except starts.LimitHit: pf_ok = False
check(not pf_ok, "#4032: a task parked for good gets no gate start")
(RUNS / "stats.jsonl").write_text("".join(json.dumps(e) + "\n" for e in [tok(n_, t_, time.time() - 2 * 86400) for n_, t_ in ((1, 100), (2, 200), (3, 300))] + [merged(n_, time.time() - 86400) for n_ in (1, 2, 3)] + [tok(4102, 5000, time.time() - 60)]), encoding="utf-8")
starts._write(4102, {"count": 1, "tok_since": 1, "log": []}, RUNS)
try: starts.take(4102, "approver-2", runs=RUNS, lim=6); tk_ok = True
except starts.LimitHit: tk_ok = False
check(not tk_ok, "#4032: the token ceiling still holds for a gate start")
(RUNS / "stats.jsonl").unlink()

# 2. a fix round that pushes no new commit does not repeat
check(run_cap.fix_pushed(4110, "aaa", "bbb", RUNS) is True and not run_cap.fix_repeats(4110, "bbb", RUNS), "#4032: a fix round with a new commit is normal")
check(run_cap.fix_pushed(4110, "bbb", "bbb", RUNS) is False, "#4032: a fix round with the same head pushed nothing")
check(run_cap.fix_repeats(4110, "bbb", RUNS) and not run_cap.fix_repeats(4110, "ccc", RUNS), "#4032: no second fix round on that head; a new head is free again")
import runner as R4032
R4032.FACTORY_MAX = 100
log_ = []
res_ = R4032.auto_resume([{"number": 4110, "labels": ["blocked", "needs-orchestrator"]}],
                         lambda n: {"pr": 9, "mergeable": "MERGEABLE", "verdict": "VERDICT: FIX a; b", "sha": "bbb"},
                         lambda n, add=(), remove=(): log_.append(("labels", n)), lambda n, b: log_.append(("comment", n)), lambda t: log_.append(("tell", t)))
check(res_ == [] and not log_, f"#4032: auto-resume never restarts a fix round on a head where a fix pushed nothing ({res_}, {log_})")
res_ = R4032.auto_resume([{"number": 4110, "labels": ["blocked", "needs-orchestrator"]}],
                         lambda n: {"pr": 9, "mergeable": "MERGEABLE", "verdict": "VERDICT: FIX a; b", "sha": "ccc"},
                         lambda n, add=(), remove=(): None, lambda n, b: None, lambda t: None)
check(res_ == [(4110, "fix")], f"#4032: a moved head resumes at fix as before ({res_})")

# 3. a point that needs a live or phone proof is marked in every prompt, so no run waits for it
for name_, text_ in (("worker", R4032.worker_prompt(5, "pack")), ("review", R4032.review_prompt(5, 9)), ("cloud review", R4032.remote_review_prompt(5, 9))):
    check("LIVE-PROOF" in text_ and "phone" in text_, f"#4032: the {name_} prompt names the live/phone proof rule")
check("LIVE-PROOF" in R4032.worker_prompt(5, "pack", review_text="VERDICT: FIX x"), "#4032: so does a fix round's prompt")

# ---------- #4411: on_cap killed between the label write and the diagnosis: the next tick finishes it, never a silent hand-like hold
class Killed(BaseException): pass                     # a process kill (the watchdog restarting itself), not an Exception on_cap catches
class Dies(World):
    def __init__(s): super().__init__(); s.die = True
    def set_labels(s, n, add=(), remove=()):
        super().set_labels(n, add, remove)
        if s.die and "blocked" in add: s.die = False; raise Killed()
K = Dies(); K.labels[4411] = {"in-progress", "manual"}
for _ in range(6): starts.take(4411, "worker", runs=RUNS, lim=6)
try: run_cap.on_cap(4411, "6 model starts", **K.kw()); check(False, "#4411 setup: the kill must stop on_cap")
except Killed: pass
check("blocked" in K.labels[4411] and not K.issues and not K.comments, "#4411 setup: the label landed, no diagnosis, no comment")
check(run_cap.cap_hold(4411, RUNS), "#4411: a hold left by an interrupted cap is the cap's own hold, never a hand hold")
got = run_cap.watchdog_tick([{"number": 4411, "labels": ["blocked", "manual"], "updatedAt": ""}], **K.kw(), lim=6)
check(4411 in got, f"#4411: the next tick finishes the interrupted cap flow ({got})")
check(len(K.issues) == 1 and "#4411" in K.issues[0][0], f"#4411: one diagnosis issue filed on the next tick ({K.issues})")
check(len([c for c in K.comments if c[0] == 4411]) == 1, f"#4411: one runner comment on the task ({K.comments})")
check(len(K.planner) == 1, "#4411: one planner run")
d4411 = starts._read(4411, RUNS)
check(d4411.get("stage") == "replanned" and not d4411.get("cap_pending") and d4411.get("diag") == 9001, f"#4411: the stage is saved ({d4411})")
for t in range(2):                                    # finishing twice: nothing new
    run_cap.watchdog_tick([{"number": 4411, "labels": ["blocked", "manual"], "updatedAt": ""}], **{**K.kw(), "now": NOW + 60 * (t + 1)}, lim=6)
    run_cap.on_cap(4411, "6 model starts", **K.kw())
check(len(K.issues) == 1 and len([c for c in K.comments if c[0] == 4411]) == 1 and len(K.planner) == 1, "#4411: finishing twice makes no second comment, diagnosis issue or planner run")
# killed after the diagnosis issue was filed (before the stage was saved): the resume files no second one
class DiesAfterFile(World):
    def __init__(s): super().__init__(); s.die = True
    def start_planner(s, diag, n, prompt):
        if s.die: s.die = False; raise Killed()
        return super().start_planner(diag, n, prompt)
K2 = DiesAfterFile(); K2.labels[4412] = {"in-progress"}
for _ in range(6): starts.take(4412, "worker", runs=RUNS, lim=6)
try: run_cap.on_cap(4412, "6 model starts", **K2.kw())
except Killed: pass
check(len(K2.issues) == 1 and run_cap.cap_hold(4412, RUNS), "#4412 setup: diagnosis filed, then killed; still the cap's hold")
run_cap.watchdog_tick([{"number": 4412, "labels": ["blocked", "manual"], "updatedAt": ""}], **K2.kw(), lim=6)
run_cap.watchdog_tick([{"number": 4412, "labels": ["blocked", "manual"], "updatedAt": ""}], **K2.kw(), lim=6)
check(len(K2.issues) == 1 and len(K2.planner) == 1 and len([c for c in K2.comments if c[0] == 4412]) == 1 and starts._read(4412, RUNS).get("stage") == "replanned",
      f"#4411: a resume after the diagnosis was filed files no second issue ({K2.issues}, {K2.comments})")
# an old state file without the pending key loads as before (no cap hold, nothing to finish)
starts._write(4413, {"count": 1}, RUNS)
check(not run_cap.cap_hold(4413, RUNS) and run_cap.watchdog_tick([{"number": 4413, "labels": ["manual", "blocked"], "updatedAt": ""}], **K.kw(), lim=6) == [],
      "#4411: an old state without cap_pending: a plain hand hold, untouched")
# #4870: a state reset by hand to stage '' that keeps old diag/planner/cap_noted keys: a new cap hit files a new diagnosis, starts a planner, comments
K3 = World(); K3.labels[4414] = {"in-progress"}
starts._write(4414, {"count": 0, "stage": "", "diag": 9999, "planner": True, "cap_noted": 1}, RUNS)
for _ in range(6): starts.take(4414, "worker", runs=RUNS, lim=6)
run_cap.on_cap(4414, "6 model starts", **K3.kw())
check(len(K3.issues) == 1 and len(K3.planner) == 1 and len([c for c in K3.comments if c[0] == 4414]) == 1 and starts._read(4414, RUNS).get("diag") == 9001,
      f"#4870: leftover diag/planner/cap_noted keys are cleared on a new cap hit ({K3.issues}, {K3.planner}, {K3.comments})")
# #4870: killed after the planner started (while the comment was written); the planner freed the task before the next tick:
# the resume never puts blocked back, it only finishes the comment and the stage; it reads pr_status again (not pr=None)
class DiesInComment(World):
    def __init__(s): super().__init__(); s.die = True; s.adds = []
    def set_labels(s, n, add=(), remove=()): s.adds.append(tuple(add)); super().set_labels(n, add, remove)
    def comment(s, n, text):
        if s.die: s.die = False; raise Killed()
        super().comment(n, text)
K4 = DiesInComment(); K4.labels[4415] = {"in-progress"}
for _ in range(6): starts.take(4415, "worker", runs=RUNS, lim=6)
try: run_cap.on_cap(4415, "6 model starts", **K4.kw())
except Killed: pass
check(len(K4.planner) == 1 and starts._read(4415, RUNS).get("cap_pending"), "#4870 setup: planner started, killed in the comment")
K4.labels[4415] = {"ready-for-agent"}; K4.adds.clear(); asked = []
run_cap.watchdog_tick([{"number": 4415, "labels": ["ready-for-agent"], "updatedAt": ""}], **K4.kw(), lim=6, pr_status=lambda k: asked.append(k))
d4415 = starts._read(4415, RUNS)
check(not any("blocked" in a for a in K4.adds) and "blocked" not in K4.labels[4415], f"#4870: the resume does not re-add blocked after the planner freed it ({K4.adds})")
check(len([c for c in K4.comments if c[0] == 4415]) == 1 and d4415.get("stage") == "replanned" and not d4415.get("cap_pending"), f"#4870: the comment and stage are finished ({d4415})")
check(asked == [4415], f"#4870: the resume reads pr_status again ({asked})")
run_cap.watchdog_tick([{"number": 4415, "labels": ["ready-for-agent"], "updatedAt": ""}], **{**K4.kw(), "now": NOW + 60}, lim=6)
check(starts._read(4415, RUNS).get("released") and not any("blocked" in a for a in K4.adds), "#4870: the next tick sees the planner's release, no blocked re-add")

# 1b. a PR stacked on another unmerged PR waits for it without a start (#4032 Acceptance 1, "or for another PR")
starts._write(4120, {"count": 2, "log": []}, RUNS)
R4032._resume_file(4120, "stacked_on").write_text(json.dumps({"4121": {"pr": 9, "sha": "a" * 40}}), encoding="utf-8")
before_ = starts.count(4120, RUNS)
check("stacked on #4121" in R4032.stack_refusal([4120], state=lambda b: "OPEN", labels=lambda b: []), "#4032: a PR stacked on an open blocker waits")
check(starts.count(4120, RUNS) == before_ and len(starts._read(4120, RUNS).get("log", [])) == 0, "#4032: the stacked wait takes no start and logs none")
check(R4032.stack_refusal([4120], state=lambda b: "CLOSED", labels=lambda b: []) == "", "#4032: it is free once the blocker is merged")

if fails:
    print("FAIL test_run_cap:"); [print(" -", f) for f in fails]; sys.exit(1)
print("ok: test_run_cap")
