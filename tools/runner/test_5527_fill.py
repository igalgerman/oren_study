"""#5527: filling the free lanes is separate from housekeeping. One pick is checked and started before the next is checked, no issue fact is read twice, slow gh/git
still fills every lane, hung or slow housekeeping holds nothing up, and the safety checks stay. Seam: runner.run_pass with the real start checks; gh, git, the
governor and the start itself are fakes. Run: python3 tools/runner/test_5527_fill.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import collections, itertools, json
import runner as R, starts, runner_spent as SP, passlog as PL
starts.ON_LIMIT = None

def it(n, *labels, body="", login="igalgerman"):
    return {"number": n, "labels": list(labels) or ["ready-for-agent", "pack", "P1"], "title": f"t{n}", "body": body or "## Acceptance\n- [ ] `x` ends with y\n",
            "createdAt": f"2026-12-01T00:{n % 60:02d}:00Z", "updatedAt": "2099-12-21T00:00:00Z", "author": {"login": login}}

CLOCK, COST = [1000.0], [0.0]
SP._clock = PL._clock = lambda: CLOCK[0]
ISSUES, CLOSED, EVENTS, CALLS, GV = [], set(), [], [], {}

def fake_run(cmd, *a, **k):      # the real runner.run answers a repeated gh read from the pass memo (ghcache.memoed): the fake sits below it
    c = [str(x) for x in cmd]
    if c[0] != "gh" or R.ghcache.is_write(c): return net(c)
    return R.ghcache.memoed((tuple(c), "fake"), lambda: net(c))

def net(c):
    CALLS.append(tuple(c)); CLOCK[0] += COST[0]
    with PL.call(c):
        if c[:3] == ["gh", "issue", "list"]: return 0, json.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in ISSUES])
        if c[:3] == ["gh", "issue", "view"]:
            n = int(c[3])
            EVENTS.append(("check", n))
            return 0, json.dumps({"state": "CLOSED" if n in CLOSED else "OPEN", "comments": [], "body": "", "labels": [], "title": ""})
        return 0, "" if c[0] == "git" else "[]"

R.DRY, R.USE_HERDR, R.TERM, R.CANARY_SLOT, R.FACTORY_MAX = False, True, "t", 0, 100
R.run = fake_run
real_events, R.stats.read_events = R.stats.read_events, lambda *a, **k: []
R.governor_pass = lambda *a, **k: dict(GV)
R.governor_now = lambda *a, **k: dict(GV)
for name in ("ensure_labels", "tell_orchestrator", "set_labels"): setattr(R, name, lambda *a, **k: None)
R.spawn_lanes = lambda: (0, "")
R.note_stack = lambda i: None
R.pcload.busy = lambda *a, **k: False
DISK = [False]; R.diskwatch.stop_lanes_now = lambda *a, **k: DISK[0]
R.start_chosen = lambda chosen, wmap, **k: [(EVENTS.append(("start", c["number"])) or c["number"], "started") for c in chosen]
HOUSE = ("write_queue", "ask_acceptance", "migrate_human", "auto_resume", "core_limit_pass", "dedupe_open_prs")
def house(name): return lambda *a, **k: (EVENTS.append(("house", name)), [])[1]
for name in HOUSE: setattr(R, name, house(name))

def one(issues, lanes=3, closed=(), cost=0.0, **gv):
    ISSUES[:], CLOSED_, EVENTS[:], CALLS[:] = issues, CLOSED.clear(), [], []
    CLOSED.update(closed); COST[0] = cost
    GV.clear(); GV.update({"lanes": lanes, "stop": False, "why": "ok", "pct": 10, **gv})
    R.ghcache.FRESH = None
    assert R.one_pass(R.run_pass) == 0
    return [n for k, n in EVENTS if k == "start"]

TASKS = [it(n) for n in (701, 702, 703, 704, 705)]

# 1. one pick is checked and started before the next one is checked; housekeeping runs only after the last start
assert one(TASKS) == [701, 702, 703], EVENTS
order = [k for k, _ in itertools.groupby(e for e in EVENTS if e[0] in ("check", "start"))]      # several reads of one pick count once
assert order == [(k, n) for n in (701, 702, 703) for k in ("check", "start")], order
assert min(i for i, e in enumerate(EVENTS) if e[0] == "house") > max(i for i, e in enumerate(EVENTS) if e[0] == "start"), EVENTS
print("ok one check, one start; housekeeping after the lanes")

# 1b. an unread list (#2294) only orders the offered picks: nothing else is checked before a start, also with refused heads and few lanes
def unread_one(unread, *a, **k):
    (R.RUNS / "unread_picks.json").write_text(json.dumps(unread), encoding="utf-8")
    started = one(*a, **k)
    return started, [e for e, _ in itertools.groupby(e for e in EVENTS if e[0] in ("check", "start"))]
got = unread_one([703, 704, 705], TASKS, lanes=2, closed={701})
assert got == ([703, 702], [("check", 701), ("check", 703), ("start", 703), ("check", 702), ("start", 702)]), got
got = unread_one([704, 705], TASKS, lanes=1)
assert got == ([701], [("check", 701), ("start", 701)]), got
# 30 ready, issue age follows the number (721 oldest): an offered unread pick goes before the next refused head and starts at once
got = unread_one(list(range(724, 751)), [it(n) for n in range(721, 751)], closed={721, 722, 723}, cost=8.0)
assert got == ([724, 725, 726], [e for h, n in ((721, 724), (722, 725), (723, 726)) for e in (("check", h), ("check", n), ("start", n))]), got
(R.RUNS / "unread_picks.json").unlink()
print("ok unread picks: check, start, check, start")

# 2. no issue fact is read twice in one filler run
def filler_reads():
    twice = {c: k for c, k in collections.Counter(c for c in CALLS if any(x in ("701", "702", "703") or "lane/70" in x or "-70" in x for x in c)).items() if k > 1}
    return twice
assert not filler_reads(), filler_reads()
views = collections.Counter((c[3], c[c.index("--json") + 1]) for c in CALLS if c[:3] == ("gh", "issue", "view"))
assert views and max(views.values()) == 1, views
print("ok no issue fact read twice")

# 3. slow gh and git (8 s a call): every free lane is filled
many = [it(n) for n in range(701, 713)]
t0, last = CLOCK[0], []
R.start_chosen = lambda chosen, wmap, **k: [(last.append(CLOCK[0]) or EVENTS.append(("start", c["number"])) or c["number"], "started") for c in chosen]
assert one(many, lanes=12, cost=8.0) == list(range(701, 713)), (EVENTS, R.REFUSED)
assert last[-1] - t0 < R.CFG.get("pass_lock_max_min", 10) * 60, last[-1] - t0
print("ok 12 lanes filled with 8 s reads")

# 4. every housekeeping step hung: the lanes are filled and the pass lock is already free; a hung one of an earlier pass does not stop the filler
seen = []
def hung(*a, **k):
    seen.append((R.FileLock("pass").info(), sorted(n for k_, n in EVENTS if k_ == "start")))
    raise KeyboardInterrupt
for name in HOUSE:
    setattr(R, name, hung)
    try: one(TASKS)
    except KeyboardInterrupt: pass
    assert seen and seen[-1] == (None, [701, 702, 703]), (name, seen)
    setattr(R, name, house(name))
with R.FileLock("house"):
    assert one(TASKS) == [701, 702, 703] and not any(k == "house" for k, _ in EVENTS), EVENTS
print("ok hung housekeeping holds nothing up")

# 4b. the watchdog's own start path: a live run-pass window that only does housekeeping (pass.lock free, house.lock held) does not stop the next pass
import time, watchdog as W
W.log = W.tell = lambda *a, **k: None
W.refresh_governor = lambda issues: None
W._gh_read = lambda *a, **k: (0, json.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in TASKS[:2]]))
old = R.pass_now, R.run, R.hc_json
R.pass_now = lambda issues, *a, **k: [(i, "pack") for i in issues]
R.hc_json = lambda *a, **k: {"address": "orch"}
passes = []
R.run = lambda cmd, **k: (passes.append(cmd), (0, ""))[1]
def ticked(age):
    passes.clear()
    for f in ("pass_start.json", "backoff.json"): (R.RUNS / f).unlink(missing_ok=True)
    W.note_pass_start((), time.time() - age)
    W.check_lanes([{"name": "run-pass-1", "state": "live"}])
    return len(passes)
with R.FileLock("house"):
    assert ticked(W.PASS_LOCK_GRACE_S + 1) == 1, "housekeeping window: a free lane gets a pass"
    with R.FileLock("pass"):
        assert ticked(W.PASS_LOCK_GRACE_S + 1) == 0, "a filling pass: one at a time"
    assert ticked(0) == 0, "a window just started has not taken pass.lock yet"
R.pass_now, R.run, R.hc_json = old
print("ok a housekeeping window holds no start")

# 5. safety checks
assert one([it(701, login="stranger"), it(702, body="no list"), it(703)]) == [703], "trusted author, Acceptance"
with R.FileLock("issue-701"):
    assert one(TASKS[:2]) == [702], "one worker per issue"
assert one(TASKS, closed={701}) == [702, 703, 704], "closed"
(R.RUNS / "701").mkdir(exist_ok=True); R._resume_file(701, "merge_ok_hold").write_text(json.dumps({"pr": 9, "sha": "a"}), encoding="utf-8")
real = R.held_merge_ok; R.held_merge_ok = lambda n, info, gate=None: n == 701
assert one(TASKS) == [702, 703, 704], "owner merge-OK hold"
R.held_merge_ok = real; R._resume_file(701, "merge_ok_hold").unlink()
real = R.run_cap.refused; R.run_cap.refused = lambda n, labels=(): "cap" if n == 701 else ""
assert one(TASKS) == [702, 703, 704], "run cap"
R.run_cap.refused = real
assert one(TASKS, stop=True) == [], "usage stop"
where = []
R.start_chosen = lambda chosen, wmap, **k: [(where.append(wmap[c["number"]]) or EVENTS.append(("start", c["number"])) or c["number"], "started") for c in chosen]
ll, R.LOCAL_LANES, DISK[0] = R.LOCAL_LANES, 3, True
assert one(TASKS) == [701, 702, 703] and set(where) == {"remote"}, ("disk stop: no new local work, cloud goes on", where)
R.LOCAL_LANES, DISK[0] = ll, False
blocked = it(702, body="Blocked by: #701\n## Acceptance\n- [ ] `x` ends with y\n")
assert one([TASKS[0], blocked, TASKS[2]]) == [701, 703], "open blocker"
same = [it(n, body="## Acceptance\n- [ ] `x` ends with y\nEdit `tools/a.py`.\n") for n in (701, 702)]
assert one(same) == [701], "same file"
print("ok safety checks")

# 6. the log: a start line with free and filled lanes, a line per step, the reason of a held pick
(R.RUNS / PL.FILE).unlink()
one(TASKS, closed={701})
log = (R.RUNS / PL.FILE).read_text(encoding="utf-8")
for part in (" start |", "done list:", "done governor:", "lanes: 3 allowed, 0 busy, 3 free", "held #701: closed", "done pick #702:", "lanes: filled 3, free 0", "done write queue:", " end"):
    assert part in log, (part, log)

# 7. #5527 reopened: the selection runs once per batch of picks, not once per pick (it took about 20 s on the loaded PC), and it is logged
R.start_chosen = lambda chosen, wmap, **k: [(EVENTS.append(("start", c["number"])) or c["number"], "started") for c in chosen]
real_now, selects = R.pass_now, []
R.pass_now = lambda *a, **k: (selects.append(1), real_now(*a, **k))[1]
(R.RUNS / PL.FILE).unlink()
assert one(TASKS) == [701, 702, 703] and len(selects) == 2, ("one selection for the batch, one that finds nothing more", len(selects), EVENTS)
assert "done select:" in (R.RUNS / PL.FILE).read_text(encoding="utf-8")
R.pass_now = real_now
print("ok one selection per batch")

# 8. #5527 reopened: a pass stops picking before the pass.lock limit, frees the lock, records its result; the picks it did not check go first next time
def slow_start(chosen, wmap, **k):
    CLOCK[0] += 100
    return [(EVENTS.append(("start", c["number"])) or c["number"], "started") for c in chosen]
R.start_chosen = slow_start
(R.RUNS / "unread_picks.json").unlink(missing_ok=True); (R.RUNS / PL.FILE).unlink()
t0 = CLOCK[0]
got = one(many, lanes=12)
assert got == [701, 702, 703, 704, 705], ("100 s a start: no new pick after 420 s", got)
assert CLOCK[0] - t0 < R.CFG.get("pass_lock_max_min", 10) * 60, CLOCK[0] - t0
log = (R.RUNS / PL.FILE).read_text(encoding="utf-8")
for part in ("fill stopped", "held #706: time-limit", "lanes: filled 5, free 7", " end"):
    assert part in log, (part, log)
assert "pass: started=5" in (R.RUNS / "runner.log").read_text(encoding="utf-8").splitlines()[-1] or any("pass: started=5" in l for l in (R.RUNS / "runner.log").read_text(encoding="utf-8").splitlines())
assert json.loads((R.RUNS / "unread_picks.json").read_text())[:2] == [706, 707], (R.RUNS / "unread_picks.json").read_text()
# the steps before the fill already used the time: the pass still starts one pick, so lanes never starve for good
real_gov = R.governor_pass
R.governor_pass = lambda *a, **k: (CLOCK.__setitem__(0, CLOCK[0] + 500), dict(GV))[1]
R.start_chosen = lambda chosen, wmap, **k: [(EVENTS.append(("start", c["number"])) or c["number"], "started") for c in chosen]
assert len(one(many, lanes=12)) == 1, EVENTS
R.governor_pass = real_gov
print("ok the fill ends before the pass lock limit")
R.start_chosen = lambda chosen, wmap, **k: [(EVENTS.append(("start", c["number"])) or c["number"], "started") for c in chosen]
(R.RUNS / "unread_picks.json").unlink(missing_ok=True)
# 9. #5687: one pass parses each stats.jsonl line once (the selection and the run cap, also after a start appended to it)
stats_file, R.stats.read_events = R.RUNS / "stats.jsonl", real_events
stats_file.write_text("".join(json.dumps({"ts": 1, "issue": 1, "event": "old", "mark": "seen-once"}) + "\n" for _ in range(3)), encoding="utf-8")
parsed, real_loads = [], json.loads
json.loads = lambda s, *a, **k: (parsed.append(1) if "seen-once" in str(s) else None, real_loads(s, *a, **k))[1]
def writing_start(chosen, wmap, **k):      # a real start appends to the stats file
    for c in chosen: R.stat(c["number"], "pack", "start")
    return [(EVENTS.append(("start", c["number"])) or c["number"], "started") for c in chosen]
quick, R.start_chosen = R.start_chosen, writing_start
assert one(TASKS, closed={701}) == [702, 703, 704], EVENTS
R.start_chosen = quick
json.loads = real_loads
assert len(parsed) == 3, ("3 lines, each parsed once", len(parsed))
# the reader: appended lines only, a half-written line waits, a rewritten file is read again
f = R.RUNS / "s.jsonl"; f.write_bytes(b'{"a": 1}\n{"a": 2}')
assert [e["a"] for e in R.stats.read_events(f)] == [1, 2]
with open(f, "ab") as h: h.write(b'\n{"a": 3')
assert [e["a"] for e in R.stats.read_events(f)] == [1, 2]
with open(f, "ab") as h: h.write(b'}\n')
assert [e["a"] for e in R.stats.read_events(f)] == [1, 2, 3]
f.write_bytes(b'{"a": 7}\n' * 9); assert [e["a"] for e in R.stats.read_events(f)] == [7] * 9
assert R.stats.read_events(R.RUNS / "none.jsonl") == []
print("ok stats parsed once per pass")

# 10. #5687: a pick refused earlier in the fill is not selected again and is logged once per pass
pools, real_select = [], R.select
R.select = lambda pool, *a, **k: (pools.append([i["number"] for i in pool]), real_select(pool, *a, **k))[1]
def refused_lines(issues, **k):
    (R.RUNS / "runner.log").write_text("", encoding="utf-8"); pools.clear()
    started = one(issues, **k)
    return started, collections.Counter(l.split("pick #")[1].split()[0] for l in (R.RUNS / "runner.log").read_text(encoding="utf-8").splitlines() if " refused: " in l and "pick #" in l)
with R.FileLock("issue-701"):
    started, lines = refused_lines(TASKS, closed={702})
assert started == [703, 704, 705] and lines["701"] == 1, (started, lines)
assert sum(701 in p for p in pools) == 1, ("701 is offered to select once", pools)
a = "## Acceptance\n- [ ] `x` ends with y\nEdit `tools/a.py`.\n"
# same file as a pick that then starts: refused, logged once, dropped from the later rounds
started, lines = refused_lines([it(701, body=a), it(702, body=a), it(703), it(704)], closed={703})
assert started == [701, 704] and lines["702"] == 1, (started, lines)
assert sum(702 in p for p in pools) <= 2, pools
# same file as a pick whose start check refused it: still picked (which task is picked does not change)
started, lines = refused_lines([it(701, body=a), it(702, body=a)], closed={701})
assert started == [702] and lines["702"] <= 1, (started, lines)
# the next pass starts with nothing remembered
with R.FileLock("issue-701"): assert refused_lines(TASKS)[1]["701"] == 1
assert refused_lines(TASKS)[0] == [701, 702, 703]
R.select = real_select
print("ok a refused pick is logged once per pass")
print("ok #5527 fill")
