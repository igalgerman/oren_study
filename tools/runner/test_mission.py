"""#2019 mission.py: one status line per owner topic, the stall alarm (ready work + 60 min without a step), the daily owner line, the credit target, and the
wiring (startup.py state, console 'now' payload). Run: python3 tools/runner/test_mission.py"""
import os, sys, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import calendar, time
import mission as M

NOW = calendar.timegm((2026, 12, 4, 12, 0, 0))
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def op(n, labels, body="", comments=()): return {"number": n, "labels": [{"name": x} for x in labels], "body": body, "comments": list(comments)}
def cl(n, t): return {"number": n, "closedAt": iso(t)}
T = {"a": {"name": "Alpha", "issues": [1, 2, 3, 4], "owner": "orchestrator"}, "b": {"name": "Beta", "issues": [10, 11], "owner": "orchestrator"}}
cache = {"open": [op(2, ["ready-for-agent"]), op(3, ["ready-for-agent"], "Blocked by: #2"), op(4, ["ready-for-human"]), op(10, ["ready-for-human"]), op(11, ["in-progress"], "Blocked by: #10")],
         "closed": [cl(1, NOW - 30 * 60)], "prs": []}

# status line: percent, next, blocker, owner
s = M.status("a", cache, NOW, T)
assert (s["pct"], s["done"], s["total"], s["next"], s["ready"]) == (25, 1, 4, 2, 1), s
assert s["line"] == "Alpha: 25% (1/4), next #2, blocker none, owner orchestrator", s["line"]
b = M.status("b", cache, NOW, T)
assert b["ready"] == 1 and b["blocker"] == "none", b          # an in-progress issue is work in flight, not a blocker
c2 = {**cache, "open": [op(10, ["ready-for-human"]), op(11, ["ready-for-agent"], "Blocked by: #10")]}
b = M.status("b", c2, NOW, T); assert b["blocker"] == "#10 (owner)" and b["owner"] == "owner" and b["ready"] == 0, b
c3 = {**cache, "open": [op(2, ["ready-for-agent"], "Blocked by: #3"), op(3, [], "Blocked by: #2")]}
assert M.status("a", c3, NOW, T)["blocker"] == "#3"
assert M.status("a", {"open": [], "closed": [cl(n, NOW) for n in (1, 2, 3, 4)]}, NOW, T)["pct"] == 100
# real topics exist and read an empty cache without failing
assert [x["key"] for x in M.all_status({}, NOW)] == ["credit", "repos", "dot-slack"]
# last progress: close, RESULT comment, merged PR
c4 = {**cache, "open": [op(2, ["in-progress"], comments=[{"createdAt": iso(NOW - 5 * 60), "body": "RESULT: DONE x"}])], "prs": [{"mergedAt": iso(NOW - 2 * 60), "body": "Fixes #3"}]}
assert M.status("a", c4, NOW, T)["last"] == NOW - 2 * 60

# #2021 stall: ready work, no lane, 60 min -> 'start' once; a merge or a lane re-arms it; a running lane is no stall; owner-only -> ONE todo
st = {}; old = {**s, "last": NOW - 61 * 60}
assert s["startable"] == [2] and s["running"] == 0
assert M.decide_stall(NOW, {**s, "last": NOW - 59 * 60}, {}) == "no"
assert M.decide_stall(NOW, old, st) == "start" and M.decide_stall(NOW + 600, old, st) == "no", "not again"
assert M.decide_stall(NOW + 7200, {**old, "last": NOW + 100}, st) == "start", "a merge re-arms"
assert M.decide_stall(NOW, {**old, "running": 1}, {}) == "no", "a running lane: no start"
st = {}; assert M.decide_stall(NOW, {**old, "running": 1}, st) == "no" and M.decide_stall(NOW + 3000, old, st) == "no", "the lane counts as activity"
assert M.decide_stall(NOW + 3700, old, st) == "start" and M.decide_stall(NOW + 3800, old, st) == "no"
assert M.decide_stall(NOW, {**old, "ready": 0, "startable": []}, {}) == "no"
st = {}; own = {**b, "last": NOW - 90 * 60}
assert M.decide_stall(NOW, own, st) == "todo" and M.decide_stall(NOW, own, st) == "no"
assert M.decide_stall(NOW, {**old, "done": 4}, {}) == "no", "a finished topic never alarms"
assert M.topics({}) is M.TOPICS and M.topics({"mission": {"topics": {"x": {"name": "X", "issues": [5]}}}}) == {"x": {"name": "X", "issues": [5], "owner": "orchestrator"}}
import tomllib; _cfg = tomllib.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.toml"), "rb"))
assert list(M.topics(_cfg)) == ["credit", "repos", "dot-slack"] and M.topics(_cfg)["credit"]["issues"] == [1988, 2005, 2006], "the topic table is in config.toml"
for _t in (M.TOPICS, M.topics(_cfg)): assert _t["dot-slack"]["issues"] == [1982, 2008, 2010, 2013, 2014], "#5129 the dropped test 1963 is not a mission step"

# tick: a stale step starts exactly one issue (express) + one inspector line; running lane / recent merge: none; a second tick: no repeat
insp, owner, todos, started = [], [], [], []
stale = {"open": [op(2, ["ready-for-agent"]), op(10, ["ready-for-human"])], "closed": [cl(1, NOW - 3 * 3600), cl(11, NOW - 2 * 3600)], "prs": []}
st = {}
M.tick(stale, NOW, st, insp.append, owner.append, lambda k, t: todos.append((k, t)), eta_text=lambda n: "today 21:00 (3 ahead)", topics=T, start=started.append)
assert started == [2] and len(insp) == 1 and "#2" in insp[0] and "express" in insp[0], (started, insp)
assert not any("no step for" in o for o in owner) and any(o.startswith("Alpha: done today 1, next #2, ETA today 21:00") for o in owner), "the owner only gets the daily line"
assert [k for k, _ in todos] == ["b"] and len(st["lines"]) == 2 and st["daily"] == "2026-12-04"
n = len(owner); M.tick(stale, NOW + 600, st, insp.append, owner.append, lambda k, t: None, topics=T, start=started.append)
assert started == [2] and len(insp) == 1 and len(owner) == n, "second tick: no repeat"
run = {**stale, "open": [op(2, ["ready-for-agent"]), op(3, ["in-progress"]), op(10, ["ready-for-human"])]}
i2, s2 = [], []; M.tick(run, NOW, {}, i2.append, owner.append, lambda *a: None, topics={"a": T["a"]}, start=s2.append); assert not s2 and not i2, "a running lane: nothing"
recent = {**stale, "closed": [cl(1, NOW - 10 * 60)]}
M.tick(recent, NOW, {}, i2.append, owner.append, lambda *a: None, topics={"a": T["a"]}, start=s2.append); assert not s2 and not i2, "a recent merge: nothing"
def boom(_): raise OSError("hc down")
st = {}; M.tick(stale, NOW, st, boom, owner.append, lambda *a: None, topics=T, start=started.append)
insp.clear(); M.tick(stale, NOW + 60, st, insp.append, owner.append, lambda *a: None, topics=T, start=started.append); assert len(insp) == 1, "a failed send is retried"
st = {}; ob = {"open": [op(10, ["ready-for-human"]), op(11, ["ready-for-agent"], "Blocked by: #10")], "closed": [cl(1, NOW - 9000)]}
M.tick(ob, NOW, st, insp.append, owner.append, lambda k, t: todos.append((k, t)), topics={"b": T["b"]}, start=started.append)
assert len(todos) == 2 and todos[1][0] == "b" and "#10" in todos[1][1], todos
# progress: ONE line per merged topic issue (the first tick only records)
st = {}; pl = []
M.tick({"open": [op(2, ["in-progress"])], "closed": [cl(1, NOW - 600)], "prs": []}, NOW, st, pl.append, owner.append, lambda *a: None, topics={"a": T["a"]}, start=started.append); assert not pl, "first tick records"
M.tick({"open": [], "closed": [cl(1, NOW - 600), cl(2, NOW - 60)], "prs": []}, NOW + 30, st, pl.append, owner.append, lambda *a: None, topics={"a": T["a"]}, start=started.append)
assert len(pl) == 1 and "#2 merged" in pl[0] and "(2/4)" in pl[0], pl
M.tick({"open": [], "closed": [cl(1, NOW - 600), cl(2, NOW - 60)], "prs": []}, NOW + 60, st, pl.append, owner.append, lambda *a: None, topics={"a": T["a"]}, start=started.append); assert len(pl) == 1, "no repeat"
# daily line: closed today counts
ds = M.day_start(NOW); assert 0 <= NOW - ds < 86400
tl = {**M.status("a", {"open": [], "closed": [cl(1, NOW - 60)]}, NOW, T)}
assert M.daily_line(tl, ds).startswith("Alpha: done today 1, next -, ETA no ETA")

# credit target: 3 days in a row within 15 percent of the need
st = {}
def day(d, spent): return M.credit_target(st, {"need_per_day": 10.0, "spent_24h": spent}, d)
assert day("2026-12-01", 9) == (False, 1) and day("2026-12-02", 11.4) == (False, 2) and day("2026-12-03", 11.6) == (False, 0)
assert day("2026-12-04", 10) == (False, 1) and day("2026-12-05", 8.6) == (False, 2) and day("2026-12-06", 10)[0] is True

# state file + the readers (startup.py state, console 'now' payload)
M.save_state(st2 := {"lines": ["Alpha: 25% (1/4), next #2, blocker none, owner orchestrator"]})
assert M.lines() == st2["lines"] and M.console_text().startswith("Alpha")
import startup as S
assert "mission: Alpha: 25%" in S.live_state(cache={"prs": [], "open": []}, gh=lambda *a: (1, ""), runs=TMP), "startup.py state shows the mission lines"
import console_now as CN
p = CN.payload("o/r", {}, "", False, "", mission=M.console_text())
assert p["state"]["mission"].startswith("Alpha: 25%")
assert CN.payload("o/r", {}, "", False, "")["state"]["mission"] == ""
print("test_mission ok")

# ---------- #3957: sub-project tags ----------
import json, re, scrub
A = M.areas(_cfg)
assert list(A) == ["console", "panel", "3-repos", "factory", "dot", "credit", "game"], A
assert M.areas({}) == {}
for title, paths, project, want in [
        ("Console: ask the AI about a card", (), "infra", "console"), ("herdr panel: tile text overflows", (), "infra", "panel"),
        ("Three repos: cutover step T3", (), "infra", "3-repos"), ("Dot digest misses a line", (), "infra", "dot"), ("Slack flag is lost", (), "infra", "dot"),
        ("API credit line shows zero", (), "infra", "credit"), ("Lane start fails after a merge", (), "infra", "factory"), ("Watchdog step budget too low", (), "infra", "factory"),
        ("Parent panel: bigger font", (), "infra", "game"), ("Make the chess lesson easier", (), "infra", "game"), ("Something else", (), "infra", "factory"),
        ("Something else", (), "game", "game"), ("Something else", ("tools/console/console_page.html",), "infra", "console"),
        ("Something else", ("tools\\herdr\\factory-board\\board.js",), "infra", "panel")]:
    assert M.area_for(title, paths, known=A, project=project) == want, (title, paths, M.area_for(title, paths, known=A, project=project))
assert M.area_for("console thing", labels=["P1", "area:dot"], known=A) == "dot"
assert M.with_tags(["P2"], "Console: x", known=A, subs={}) == ["P2", "area:console"] and M.with_tags(["area:game"], "Console: x", known=A, subs={}) == ["area:game"]
for bad in (["area:nope"], ["area:dot", "area:game"]):
    try: M.with_tags(bad, "x", known=A, subs={})
    except ValueError: pass
    else: raise AssertionError(f"accepted {bad}")

# every automatic filer's create command gets exactly one tag, in each of the three shapes; nothing else changes
R = {"o/r"}
def tag(cmd, input=None): return M.tag_cmd(cmd, input, known=A, repos=R, subs={})
assert tag(["gh", "issue", "create", "--repo", "o/r", "--title", "Canary: step 'x' of the flow is broken", "--label", "P0,needs-orchestrator", "--body", "b"])[0][-2:] == ["--label", "area:factory"]
assert tag(["gh", "issue", "create", "--title=Dot is silent"])[0][-2:] == ["--label", "area:dot"]
assert tag(["gh", "api", "-X", "POST", "repos/o/r/issues", "-f", "title=Health: T3 red", "-f", "labels[]=P1"])[0][-2:] == ["-f", "labels[]=area:factory"]
got = json.loads(tag(["gh", "api", "repos/o/r/issues", "--input", "-"], json.dumps({"title": "Console down"}))[1]); assert got["labels"] == ["area:console"], got
for same in (["gh", "issue", "create", "--title", "x", "--label", "area:game"], ["gh", "issue", "create", "--title", "x", "--label", "a,area:dot"],
             ["gh", "issue", "create", "--repo", "other/repo", "--title", "x"], ["gh", "issue", "comment", "5", "--body", "b"], ["gh", "pr", "create", "--title", "x"],
             ["gh", "api", "-X", "POST", "repos/o/r/issues/5/comments", "-f", "body=b"], ["gh", "api", "repos/o/r/issues?state=open"],
             ["gh", "api", "-X", "PATCH", "repos/o/r/issues/5", "-f", "title=x"]):
    assert tag(same)[0] == same, (same, tag(same)[0])
assert M.tag_cmd(["gh", "issue", "create", "--title", "x"], known={})[0] == ["gh", "issue", "create", "--title", "x"]
# the one door of every gh write applies it (scrub_cmd), with or without a kid name to scrub
import projects as P
out = scrub.scrub_cmd(["gh", "issue", "create", "--repo", P.repo_for("infra"), "--title", "herdr panel is blank"], ns=[])[0]
assert out[-2:] == ["--label", "area:panel"], out

# counts per tag: open / in work / waiting / blocked / done 24 h and 7 d; the untagged row only when an open issue has none
def ti(n, labels, t=None): return {**op(n, labels), "title": f"T{n}", **({"closedAt": iso(t)} if t else {})}
gc = {"ts": NOW, "open": [ti(1, ["area:dot"]), ti(2, ["area:dot"]), ti(3, ["area:dot"]), ti(4, ["area:dot"]), ti(5, ["area:game", "area:dot"]), ti(6, ["P1"]), ti(7, ["area:nope"])],
      "closed": [ti(10, ["area:dot"], NOW - 3600), ti(11, ["area:dot"], NOW - 3 * 86400), ti(12, ["area:dot"], NOW - 9 * 86400), ti(13, [], NOW - 60)], "closed_total": 4}
led = M.done_ledger(None, gc, NOW, A); assert led["since"] == 0 and set(led["closed"]) == {"10", "11", "13"}, led
rows = M.area_rows(gc, {1: "working", 2: "waits_for_you", 3: "blocked", 4: "parked"}, led, NOW, A, {"dot": [1, 6]}, subs={})
assert all(r["subs"] == [] for r in rows["rows"]), "no sub-project list: rows as before"
by = {r["key"]: r for r in rows["rows"]}
assert list(by) == [*A, "none"] and not rows["partial"], by
assert [by["dot"][k] for k in ("open", "working", "waits", "blocked", "done_24h", "done_7d")] == [5, 1, 1, 1, 1, 2], by["dot"]
assert by["game"]["open"] == 0 and by["dot"]["goal"] == [1, 6] and [x["n"] for x in by["dot"]["items"]] == [1, 2, 3, 4, 5], "two tags: counted once, under the first of the list"
assert by["none"]["open"] == 2 and by["none"]["done_24h"] == 1 and by["console"]["open"] == 0
clean = M.area_rows({**gc, "open": gc["open"][:4]}, {}, led, NOW, A, subs={}); assert [r["key"] for r in clean["rows"]] == list(A), "no untagged row when the count is 0"
# the cache reaches only a few days back: the week is partial until the ledger has covered it, and it keeps what the cache drops
short = {"ts": NOW, "open": [], "closed": [ti(20, ["area:dot"], NOW - 2 * 86400)], "closed_total": 900}
l1 = M.done_ledger(None, short, NOW, A); assert l1["since"] == NOW - 2 * 86400 and M.area_rows(short, {}, l1, NOW, A)["partial"]
later = {"ts": NOW + 3600, "open": [], "closed": [ti(21, ["area:dot"], NOW + 1800), ti(20, ["area:dot"], NOW - 2 * 86400)], "closed_total": 901}
later["closed"] = later["closed"][:1] + [ti(22, [], NOW - 3600)]
l2 = M.done_ledger(l1, later, NOW + 3600, A); assert set(l2["closed"]) == {"20", "21", "22"} and l2["since"] == l1["since"], l2
gap = M.done_ledger(l1, {"ts": NOW + 86400, "open": [], "closed": [ti(30, [], NOW + 80000)], "closed_total": 900}, NOW + 86400, A); assert gap["since"] == NOW + 80000, "a gap restarts the window"
assert "30" not in M.done_ledger(gap, {"ts": NOW, "open": [op(30, [])], "closed": [], "closed_total": 9}, NOW + 86400, A)["closed"], "a reopened issue is not done"
assert M.area_goals({}, NOW, _cfg) == {"credit": [0, 3], "3-repos": [0, 6], "dot": [0, 5]}
print("test_mission tags ok")

# ---------- #3957 level 2: sub-projects (a FAKE list here; the real one is checked for shape only) ----------
F = M.sub_list({"mission": {"subs": {
    "dot": {"a": {"name": "A", "words": "alpha"}, "b": {"name": "B", "words": "beta|owner"}, "d": {"name": "D", "default": True}},
    "game": {"voice": "Voice"},                       # the short form: just the name; no words, no default
    "credit": {"x": {"words": "("}},                  # a broken pattern never stops a filing
    "panel": {}}}})
assert set(F) == {"dot", "game", "credit"} and F["game"]["voice"] == {"name": "Voice", "words": "", "default": False} and F["credit"]["x"]["name"] == "x"
assert M.sub_list({}) == {} and M.sub_list({"mission": {"subs": {}}}) == {}
assert M.sub_for("dot", "Beta then alpha", subs=F) == "b", "the earliest match in the title wins, not the list order"
assert M.sub_for("dot", "nothing", subs=F) == "d" and M.sub_for("game", "nothing", subs=F) is None and M.sub_for("credit", "x (", subs=F) is None
assert M.sub_for("dot", "alpha", ["sub:b"], F) == "b" and M.sub_for("panel", "alpha", subs=F) is None
tags = lambda labels, title="Dot: alpha", subs=F: M.with_tags(labels, title, known=A, subs=subs)
assert tags(["P2"]) == ["P2", "area:dot", "sub:a"]
assert tags(["area:dot", "sub:b"]) == ["area:dot", "sub:b"]
assert tags(["sub:b"], "Lane start fails") == ["sub:b", "area:dot"], "a sub-project alone names its project"
assert tags(["P2"], "Dot: alpha", {}) == ["P2", "area:dot"] and tags(["sub:zz"], "Dot: x", {}) == ["sub:zz", "area:dot"], "empty list: as before"
assert tags(["P2"], "herdr panel is blank") == ["P2", "area:panel"], "a project with no sub-projects needs none"
assert tags(["area:game"], "nothing") == ["area:game"], "no match and no default: none (the panel counts it)"
for bad in (["sub:a", "sub:b"], ["area:game", "sub:a"], ["area:panel", "sub:a"], ["sub:nope"]):
    try: tags(bad)
    except ValueError: pass
    else: raise AssertionError(f"accepted {bad}")

# the chokepoint adds what is missing, in each command shape
def tag2(cmd, input=None): return M.tag_cmd(cmd, input, known=A, repos=R, subs=F)
assert tag2(["gh", "issue", "create", "--title", "Dot: alpha"])[0][-4:] == ["--label", "area:dot", "--label", "sub:a"]
assert tag2(["gh", "issue", "create", "--title", "Dot: alpha", "--label", "area:dot"])[0][-2:] == ["--label", "sub:a"]
assert tag2(["gh", "api", "-X", "POST", "repos/o/r/issues", "-f", "title=Dot is silent"])[0][-4:] == ["-f", "labels[]=area:dot", "-f", "labels[]=sub:d"]
assert json.loads(tag2(["gh", "api", "repos/o/r/issues", "--input", "-"], json.dumps({"title": "Dot beta", "labels": ["P1"]}))[1])["labels"] == ["P1", "area:dot", "sub:b"]
same = ["gh", "issue", "create", "--title", "x", "--label", "area:dot,sub:a"]; assert tag2(same)[0] == same

# counts per sub-project: the same counts as the project row, "no sub-project" only when not 0, done kept per sub
gc = {"ts": NOW, "open": [ti(1, ["area:dot", "sub:a"]), ti(2, ["area:dot", "sub:a"]), ti(3, ["area:dot", "sub:b"]), ti(4, ["area:dot", "sub:voice"]), ti(5, ["area:panel"])],
      "closed": [ti(10, ["area:dot", "sub:a"], NOW - 3600), ti(11, ["area:dot"], NOW - 3 * 86400)], "closed_total": 2}
led = M.done_ledger(None, gc, NOW, A); assert led["closed"]["10"] == [NOW - 3600, "dot", "a"] and led["closed"]["11"][2] == ""
by = {r["key"]: r for r in M.area_rows(gc, {1: "working", 2: "waits_for_you", 3: "blocked"}, led, NOW, A, subs=F)["rows"]}
sub = {r["key"]: r for r in by["dot"]["subs"]}
assert list(sub) == ["a", "b", "d", "none"], "list order, empty ones shown, 'no sub-project' last"
FIELDS = ("open", "working", "waits", "blocked", "done_24h", "done_7d")
assert [sub["a"][k] for k in FIELDS] == [2, 1, 1, 0, 1, 1] and [x["n"] for x in sub["a"]["items"]] == [1, 2], sub["a"]
assert [sub["b"][k] for k in FIELDS] == [1, 0, 0, 1, 0, 0] and [sub["d"][k] for k in FIELDS] == [0] * 6
assert [sub["none"][k] for k in FIELDS] == [1, 0, 0, 0, 0, 1] and sub["none"]["name"] == "בלי תת-פרויקט" and [x["n"] for x in sub["none"]["items"]] == [4]
assert [by["dot"][k] for k in FIELDS] == [sum(r[k] for r in sub.values()) for k in FIELDS], "the sub rows add up to the project row"
assert by["panel"]["subs"] == [] and by["panel"]["open"] == 1, "no sub-projects: nothing to flag"
full = M.area_rows({**gc, "open": gc["open"][:3], "closed": []}, {}, M.done_ledger(None, {"ts": NOW, "open": [], "closed": [], "closed_total": 0}, NOW, A), NOW, A, subs=F)
assert "none" not in [r["key"] for r in next(r for r in full["rows"] if r["key"] == "dot")["subs"]]
assert M.area_rows(gc, {}, {"since": 0, "closed": {"1": [NOW - 60, "dot"]}}, NOW, A, subs=F)["rows"], "an older two-field ledger entry is still read"

# the real list (config.toml): every table is a project; slugs are unique; each project with a table has exactly ONE default (so an automatic filer
# always gets a sub-project); the patterns compile; names are Hebrew
S = M.sub_list(_cfg)
assert S and set(S) <= set(A) and "panel" not in S, S.keys()
slugs = [k for t in S.values() for k in t]; assert len(slugs) == len(set(slugs)), slugs
for project, t in S.items():
    assert sum(e["default"] for e in t.values()) == 1, project
    for k, e in t.items():
        re.compile(e["words"]); assert re.search("[\u0590-\u05ff]", e["name"]), (project, k)
# the titles the automatic filers use get the intended sub-project
import canary, severity, deploy_watch, trends, owner_q, desks
for title, want in [(severity.followup_title(9), ["area:factory", "sub:leftovers"]), ("Polish backlog (core)", ["area:factory", "sub:leftovers"]),
                    ("Polish backlog (pack)", ["area:factory", "sub:leftovers"]), ("Diagnosis: #7 hit the agent-run cap", ["area:factory", "sub:backlog"]),
                    ("Daily retro 2026-12-13", ["area:factory", "sub:backlog"]), (canary.TITLE, ["area:factory", "sub:health"]),
                    (canary.p0_title("merge"), ["area:factory", "sub:health"]), ("Health: T3 merge time is red", ["area:factory", "sub:health"]),
                    (deploy_watch.TITLE, ["area:factory", "sub:merge"]), (trends.TITLE + "review", ["area:factory", "sub:alarms"]),
                    (owner_q.TITLE, ["area:factory", "sub:owner-steps"])]:
    got = M.with_tags([], title, known=A, subs=S)
    assert got == want, (title, got)
print("test_mission sub-projects ok")
