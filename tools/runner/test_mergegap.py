# Tests for mergegap (#1472: a reviewed, green PR is merged within 30 min or its blocker is named): python3 tools/runner/test_mergegap.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: tests never write to the live .runs
os.environ["OREN_TEST"] = "1"
import re, trust
_login = trust.login
trust.login = lambda c: _login(c) or ("igalgerman" if isinstance(c, dict) else "")   # fixtures have no author: the owner
import json
from pathlib import Path
import mergegap as MG
MG.R.APPROVER_FIRST = lambda pr, labels, log=None: ""      # #3049: no real gh in these tests; the moved kinds have their own section below
MG.R.APPROVER_STUCK = lambda pr, sha, issues: ""
APPROVED = [False]; MG.R._approved_for = lambda pr, sha, issues: APPROVED[0]      # #3049: no real gh; the approved case has its own lines below

NOW = 1_800_000_000.0
def iso(min_ago): return time_iso(NOW - min_ago * 60)
def time_iso(t):
    import time; return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))

def pr(num, n=None, ago=45, verdict="VERDICT: PASS", test=None, level="T0", green=True, labels=(), mergeable="MERGEABLE", draft=False,
       auto=False, files=("tools/x.py",), head="a" * 40):
    """A `gh pr list` row: head commit 120 min ago, the review `ago` min ago, the tester one minute after the review."""
    cs = []
    if verdict: cs.append({"body": f"ok\nTEST: {level}\n{verdict}", "createdAt": iso(ago), "author": {"login": "igalgerman"}})
    if test: cs.append({"body": f"shots\n{test}", "createdAt": iso(ago - 1 if ago > 1 else 0), "author": {"login": "igalgerman"}})
    return {"number": num, "headRefName": f"lane/{n or num}", "headRefOid": head, "isDraft": draft, "mergeable": mergeable,
            "autoMergeRequest": {"mergeMethod": "SQUASH"} if auto else None, "labels": [{"name": l} for l in labels],
            "statusCheckRollup": [{"conclusion": "SUCCESS" if green else "FAILURE", "status": "COMPLETED"}],
            "commits": [{"committedDate": iso(120)}], "comments": cs, "files": [{"path": f} for f in files], "body": f"Fixes #{n or num}", "updatedAt": iso(ago), "title": f"Fix thing {num}"}

def ids(rows): return [(r["pr"], r["held"]) for r in rows]

# #5691: the pass reads `gh pr diff` before it merges. The fakes below answer it from the PR's own file list, unless a test gives its own diff in DIFFS {pr: (rc, text)}.
DIFFS, DIFF_READS = {}, []
def diff_text(files, line="+x"): return "".join(f"diff --git a/{f} b/{f}\n--- a/{f}\n+++ b/{f}\n@@ -1 +1 @@\n{line}\n" for f in files)
_real_tick = MG.tick
def _tick_with_diffs(gh, *a, **k):
    def g(*c, **kw):
        if c[:2] != ("pr", "diff"): return gh(*c, **kw)
        n = int(c[2]); DIFF_READS.append(n)
        if n in DIFFS: return DIFFS[n]
        return 0, diff_text([f["path"] for p in json.loads(gh("pr", "list")[1]) if p["number"] == n for f in p["files"]])
    return _real_tick(g, *a, **k)
MG.tick = _tick_with_diffs

# mergeable: PASS + green + clean + not Tier R, 30+ min -> due, no hold
assert ids(MG.stalled([pr(1)], NOW)) == [(1, "")], MG.stalled([pr(1)], NOW)
assert ids(MG.stalled([pr(1, verdict="VERDICT: PASS-NOTES polish")], NOW)) == [(1, "")]      # blue merges too
# younger than 30 min: the runner is still on it
assert MG.stalled([pr(1, ago=10)], NOW) == []
# not eligible at all: draft, red, pending, no review, FIX, conflict (conflicts.py owns that)
assert MG.stalled([pr(1, draft=True), pr(2, green=False), pr(3, verdict=""), pr(4, verdict="VERDICT: FIX x"), pr(5, mergeable="CONFLICTING")], NOW) == []
p6 = pr(6); p6["statusCheckRollup"] = [{"conclusion": "", "status": "IN_PROGRESS"}]
assert MG.stalled([p6], NOW) == []
# a review of an older head does not count (a newer commit)
p7 = pr(7, ago=45); p7["commits"] = [{"committedDate": iso(10)}]
assert MG.stalled([p7], NOW) == []
# held: Tier R / owner-merge / no-automerge, blocked (usage hold or a parked issue), tester not done -> named, never merged by the sweep
assert ids(MG.stalled([pr(1, labels=["owner-merge"])], NOW)) == [(1, "tier-r")]
assert ids(MG.stalled([pr(1, labels=["no-automerge"])], NOW)) == [(1, "tier-r")]
assert ids(MG.stalled([pr(1)], NOW, issue_labels={1: {"owner-merge"}})) == [(1, "tier-r")]
assert ids(MG.stalled([pr(1)], NOW, issue_labels={1: {"blocked", "manual"}})) == [(1, "blocked")]       # usage / start-limit hold (limit_park)
assert ids(MG.stalled([pr(1, labels=["blocked"])], NOW)) == [(1, "blocked")]
assert ids(MG.stalled([pr(1, level="T2", files=("oren2/talents.js",))], NOW)) == [(1, "tester")]
assert ids(MG.stalled([pr(1, level="T2", files=("oren2/talents.js",), test="TEST: PASS")], NOW)) == [(1, "")]
assert ids(MG.stalled([pr(1, level="T2", files=("oren2/talents.js",), test="TEST: FAIL x")], NOW)) == [(1, "tester")]
assert ids(MG.stalled([pr(1, level="T3", files=("docs/a.md",))], NOW)) == [(1, "")]      # #1478: no oren2/ file = T0, the runner skips the tester too
assert ids(MG.stalled([pr(1, level="T2", files=())], NOW)) == [(1, "tester")]            # files unknown: keep the reviewer's level
# #5691: the owner console has a UI: a console-only PR keeps its tester, the same path list as the runner (tester.GAME_PATHS)
CON = ("tools/console/console_sw.js",)
_r = MG.stalled([pr(1, level="T2", files=("tools/console/console_part.js",))], NOW)[0]; assert (_r["held"], _r["untested"]) == ("tier-r", True), _r   # a Tier R console file: untested, so its step leaves it
assert ids(MG.stalled([pr(1, level="T2", files=CON)], NOW)) == [(1, "tester")]
assert ids(MG.stalled([pr(1, level="T2", files=CON, test="TEST: PASS")], NOW)) == [(1, "")]
assert ids(MG.stalled([pr(1, level="T1", files=CON)], NOW)) == [(1, "")]                 # T1 = CI only, as in the runner
# P0 first (PR label or issue label), then the oldest wait
rows = MG.stalled([pr(1, ago=90), pr(2, ago=40, labels=["P0"]), pr(3, ago=50), pr(4, ago=35)], NOW, issue_labels={4: {"P0"}})
assert [r["pr"] for r in rows] == [2, 4, 1, 3] and [r["p0"] for r in rows] == [True, True, False, False], rows
assert [r["pr"] for r in MG.stalled([pr(1, ago=90), pr(2, ago=40, labels=["P0"])], NOW)] == [2, 1]

# tick with fake gh / merge / alarm: merges in P0-first order, names the blocker once per head, no gate loosened
def run_tick(prs, merge_rc=None, issues=(), state=None):
    calls, alarms = [], []
    def gh(*a, **k):
        if a[:2] == ("pr", "list"): return 0, json.dumps(prs)
        if a[:2] == ("issue", "list"): return 0, json.dumps([{"number": n, "labels": [{"name": l} for l in ls]} for n, ls in issues])
        return 1, ""
    def merge(pr_, **k):
        calls.append(pr_)
        return (merge_rc or {}).get(int(pr_), (0, f"PR #{pr_}: merged"))
    path = Path(os.environ["RUNNER_RUNS"]) / "mergegap.json"
    if state is None and path.exists(): path.unlink()
    acts = MG.tick(gh, merge, lambda *a, **k: alarms.append(a), path, now=NOW, card=lambda r: "", gate=lambda r: "closed")
    return acts, calls, alarms, path

acts, calls, alarms, path = run_tick([pr(1, ago=90), pr(2, ago=40, labels=["P0"])])
assert calls == ["2", "1"] and alarms == [], (calls, alarms)                            # P0 first, nothing to say
# the merge guard refuses (Tier R path, closed owner gate): the refusal is the blocker, named ONCE for the head
acts, calls, alarms, path = run_tick([pr(1)], merge_rc={1: (1, "REFUSED: PR #1: touches a merge-gate path")})
assert calls == ["1"] and len(alarms) == 1 and "#1" in alarms[0][2] and "merge-gate path" in alarms[0][2], alarms
acts, calls, alarms, _ = run_tick([pr(1)], merge_rc={1: (1, "REFUSED: PR #1: touches a merge-gate path")}, state=True)
assert alarms == [] and calls == [], (calls, alarms)                                      # same head: not asked again, no repeat
acts, calls, alarms, _ = run_tick([pr(1, head="b" * 40)], merge_rc={1: (1, "REFUSED: again")}, state=True)
assert len(alarms) == 1                                                                   # a new head is a new alarm
# #3632: the step's soft time budget cut the merge (a skipped gh call): no refusal, no MERGE-GAP alarm, no told -> the next pass merges the same head
for cut in ("skipped: quick budget spent", "skipped: no time left for GitHub (quick budget spent)", "REFUSED: PR #1: cannot read the head commit"):
    if not cut.startswith("skipped"):
        q = MG.R.ghcache.quick(0); q.__enter__()                                      # the budget is gone: an unreadable head is a cut, not a refusal
    try: acts, calls, alarms, path = run_tick([pr(1)], merge_rc={1: (124 if cut.startswith("skipped") else 1, cut)})
    finally:
        if not cut.startswith("skipped"): q.__exit__()
    assert calls == ["1"] and alarms == [], (cut, calls, alarms)
    assert json.loads(path.read_text(encoding="utf-8")).get("1", {}).get("told") is not True, path.read_text()
    acts, calls, alarms, _ = run_tick([pr(1)], state=True)
    assert calls == ["1"] and alarms == [], (cut, calls, alarms)                          # retried on the next pass and merged
print("ok #3632 a budget-cut merge is retried, no alarm")
# held PRs: named, never merged by the sweep (tier-r, tester, usage/blocked)
acts, calls, alarms, _ = run_tick([pr(1, labels=["owner-merge"]), pr(2, level="T2", files=("oren2/a.js",))], issues=[(3, ["blocked"])])
assert calls == [] and len(alarms) == 1 and "tester" in alarms[0][2], (calls, alarms)     # #2132: Tier R is not named at 30 min any more (own step below)
# auto-merge armed 30+ min ago and still open: no second arming, the blocker is named
acts, calls, alarms, _ = run_tick([pr(1, auto=True)])
assert calls == [] and len(alarms) == 1 and "auto-merge" in alarms[0][2], (calls, alarms)
# a gh error does nothing
assert MG.tick(lambda *a, **k: (1, ""), lambda *a, **k: (0, ""), lambda *a, **k: None, Path(os.environ["RUNNER_RUNS"]) / "x.json", now=NOW) == []
# the watchdog runs it every tick and never a gate in its place: runner.merge_block still decides inside merge.merge_pr
import merge as M, inspect
assert "_R().merge_block" in inspect.getsource(M.merge_pr)
src = Path(__file__).with_name("watchdog.py").read_text(encoding="utf-8")
assert "mergegap_tick" in src and src.count("mergegap_tick") >= 3
# ---- #5691: the diff decides the tester level before a merge (tester.effective_level, the runner's rule) ----
GAME = ("oren2/talents.js",)
SYNC = (0, diff_text(GAME, "+  O.emit('synced', d);"))
def reasons(path): return {r["pr"]: r["reason"] for r in json.loads((path.parent / MG.SNAP).read_text(encoding="utf-8"))["rows"]}
for lv in ("T0", "T1"):                                                                  # the reviewer marked sync code T0 / T1: T3, held as 'tester', never merged
    DIFFS[1] = SYNC; acts, calls, alarms, path = run_tick([pr(1, level=lv, files=GAME)])
    assert calls == [] and ids(acts) == [(1, "tester")] and len(alarms) == 1 and "tester" in alarms[0][2], (lv, calls, acts, alarms)
    assert reasons(path) == {1: "waits for tester"}, reasons(path)
    DIFF_READS.clear(); acts, calls, alarms, path = run_tick([pr(1, level=lv, files=GAME)], state=True)      # next pass, same head: still held and listed so, not read or named again
    assert calls == [] and ids(acts) == [(1, "tester")] and alarms == [] and DIFF_READS == [] and reasons(path) == {1: "waits for tester"}, (calls, acts, alarms, DIFF_READS)
acts, calls, alarms, _ = run_tick([pr(1, level="T1", files=GAME, test="TEST: FAIL no sound")]); assert calls == [] and ids(acts) == [(1, "tester")], calls
acts, calls, alarms, _ = run_tick([pr(1, level="T1", files=GAME, test="TEST: PASS")]); assert calls == ["1"] and alarms == [], (calls, alarms)
DIFFS.clear()
acts, calls, alarms, _ = run_tick([pr(1, level="T1", files=GAME)]); assert calls == ["1"] and alarms == [], (calls, alarms)      # an ordinary T1 game change still merges
# an unreadable diff is never a merge: named once, tried again on every pass (not 'told'), merged when it can be read
DIFFS[1] = (1, "HTTP 406: diff too large")
acts, calls, alarms, _ = run_tick([pr(1, level="T1", files=GAME)]); assert calls == [] and len(alarms) == 1 and "diff" in alarms[0][2], (calls, alarms)
acts, calls, alarms, _ = run_tick([pr(1, level="T1", files=GAME)], state=True); assert calls == [] and alarms == [], (calls, alarms)
DIFFS.clear(); acts, calls, alarms, _ = run_tick([pr(1, level="T1", files=GAME)], state=True); assert calls == ["1"] and alarms == [], (calls, alarms)
DIFFS[1] = (124, "skipped: quick budget spent")                                          # the step's time ran out: no alarm at all
acts, calls, alarms, _ = run_tick([pr(1, level="T1", files=GAME)]); assert calls == [] and alarms == [], (calls, alarms)
DIFFS.clear()
print("ok #5691 the diff decides the tester level before a merge")
# ---- #5736: named as held by 'tester', then TEST: PASS on the SAME head: a later pass merges it (told only blocks a repeat of the alarm) ----
REFUSED = {1: (1, "REFUSED: PR #1: touches a merge-gate path")}
for lv, diff in (("T2", None), ("T1", SYNC)):                                            # held by the reviewer's level, and held by the diff (#5691 'thead')
    def one(test=None, state=True, labels=(), **k): return run_tick([pr(1, level=lv, files=GAME, test=test, labels=labels)], state=state, **k)
    def named():                                                                         # pass 1 names it, a pass without a TEST: PASS stays silent
        DIFFS.clear(); DIFFS.update({1: diff} if diff else {})
        acts, calls, alarms, _ = one(state=None); assert calls == [] and len(alarms) == 1 and "tester" in alarms[0][2], (lv, calls, alarms)
        for t in (None, "TEST: FAIL no sound"):
            acts, calls, alarms, _ = one(t); assert calls == [] and alarms == [], (lv, t, calls, alarms)
    named(); acts, calls, alarms, _ = one("TEST: PASS"); assert calls == ["1"] and alarms == [], (lv, calls, alarms)
    # the guard refuses it after the TEST: PASS: the refusal (not the tester) is named once for the head, then not asked or named again
    named(); acts, calls, alarms, path = one("TEST: PASS", merge_rc=REFUSED)
    assert calls == ["1"] and len(alarms) == 1 and "merge-gate path" in alarms[0][2], (lv, calls, alarms)
    assert reasons(path)[1].startswith("merge refused: "), reasons(path)
    acts, calls, alarms, _ = one("TEST: PASS", merge_rc=REFUSED); assert calls == [] and alarms == [], (lv, calls, alarms)
    # a failed GitHub read on that merge is no refusal: nothing named, the next pass merges (#5852 finding 1, the tester case)
    named(); acts, calls, alarms, _ = one("TEST: PASS", merge_rc={1: (1, "REFUSED: PR #1: cannot read PR body/labels")}); assert calls == ["1"] and alarms == [], (lv, calls, alarms)
    acts, calls, alarms, _ = one("TEST: PASS"); assert calls == ["1"] and alarms == [], (lv, calls, alarms)
    # a `blocked` label in between adds no second alarm and does not lose the merge
    named(); acts, calls, alarms, _ = one("TEST: PASS", labels=["blocked"]); assert calls == [] and alarms == [], (lv, calls, alarms)
    acts, calls, alarms, _ = one("TEST: PASS"); assert calls == ["1"] and alarms == [], (lv, calls, alarms)
DIFFS.clear()
print("ok #5736 a PR named as waiting for its tester merges after TEST: PASS on the same head")
# ---- #2132: Tier R step: card, gate, merge, 2 h alarm ----
MERGE_RES = [(0, "merged")]
MG._default_rejected = lambda r: False; MG._default_card_open = lambda r: True   # #3060: test PRs now name an issue, so the default would read the real gh
def tr_tick(prs, gate, state_keep=False):
    cards, calls, alarms = [], [], []
    path = Path(os.environ["RUNNER_RUNS"]) / "mergegap.json"
    if not state_keep and path.exists(): path.unlink()
    gh = lambda *a, **k: (0, json.dumps(prs)) if a[:2] == ("pr", "list") else (0, "[]")
    MG.tick(gh, lambda p_, **k: calls.append(p_) or MERGE_RES[0], lambda *a, **k: alarms.append(a), path, now=NOW,
            card=lambda r: cards.append(r["pr"]), gate=lambda r: gate[0])
    return cards, calls, alarms
g = ["closed"]
def tp(ago=45, **k):
    x = pr(9, ago=ago, labels=["owner-merge"], **k); x["commits"] = [{"committedDate": iso(ago + 60)}]; return x
cards, calls, alarms = tr_tick([tp(5)], g)                                      # PASS 5 min ago: card at once (no 30 min wait), no merge, no alarm
assert cards == [9] and calls == [] and alarms == [], (cards, calls, alarms)
cards, calls, alarms = tr_tick([tp(5, level="T2", files=("oren2/a.js",))], g)   # a tester still missing: no card yet
assert cards == [] and calls == [], cards
g[0] = "open"                                                                   # owner OK recorded -> merge called once, within the tick
cards, calls, alarms = tr_tick([tp(5)], g)
assert calls == ["9"] and cards == [], (calls, cards)
DIFFS[9] = (0, diff_text(("oren2/talents.js",), "+  O.emit('synced', d);"))             # #5691: also with the owner's OK a sync PR marked T1 waits for its tester; named once
for keep in (False, True):
    cards, calls, alarms = tr_tick([tp(5, level="T1", files=("oren2/talents.js",))], g, keep); assert calls == [] and len(alarms) == (0 if keep else 1), (keep, calls, alarms)
cards, calls, alarms = tr_tick([tp(5, level="T1", files=("oren2/talents.js",), test="TEST: PASS")], g, True); assert calls == ["9"], calls
DIFFS.clear()
g[0] = "error"; cards, calls, alarms = tr_tick([tp(5)], g); assert calls == []   # unreadable: no merge
g[0] = "closed"                                                                  # waiting 3 h: ONE alarm, a second tick adds none, a new head adds one
cards, calls, alarms = tr_tick([tp(180)], g)
assert calls == [] and len(alarms) == 1 and "#9" in alarms[0][2] and "2+ h" in alarms[0][2], alarms
cards, calls, alarms = tr_tick([tp(180)], g, True)
assert alarms == [] and calls == [], alarms
cards, calls, alarms = tr_tick([tp(180, head="b" * 40)], g, True)
assert len(alarms) == 1, alarms
cards, calls, alarms = tr_tick([tp(100)], g)                                     # 100 min: no alarm yet
assert alarms == [], alarms
print("ok #1472 merge gap")
# ---- #3049: a Tier R PR of a moved kind waits for the Opus approver: no owner card, no 2 h alarm; stuck approver -> the card and the alarm again ----
KIND, STUCK = ["slack-notify"], [""]
MG.R.APPROVER_FIRST = lambda pr, labels, log=None: KIND[0]
MG.R.APPROVER_STUCK = lambda pr, sha, issues: STUCK[0]
ASKED, ASK_WRITES = [], [False]          # fix round 4: the step starts the approver for a head it never saw; no approver code for the head = stuck (card + alarm)
def fake_ask(pr_, sha, issues, d, log=None):
    ASKED.append(pr_)
    if ASK_WRITES[0]: m = MG.R._approver_mark(pr_, sha, issues); m.parent.mkdir(parents=True, exist_ok=True); m.write_text("0123456789abcdef", encoding="utf-8")
MG.R.APPROVER_ASK = fake_ask
g[0] = "closed"
cards, calls, alarms = tr_tick([tp(180)], g); assert ASKED == [9] and cards == [] and len(alarms) == 1 and "could not be started" in alarms[0][-1], (ASKED, cards, alarms)   # #3615: no code for the head -> the approver is asked again, never a card
ASKED.clear(); ASK_WRITES[0] = True
cards, calls, alarms = tr_tick([tp(5)], g); assert ASKED == [9] and cards == [], (ASKED, cards)                                    # a head the lane never asked: the approver is started here, no card
cards, calls, alarms = tr_tick([tp(5)], g); assert cards == [] and calls == [] and alarms == [], (cards, calls, alarms)           # waits for the approver: no card
cards, calls, alarms = tr_tick([tp(180)], g); assert cards == [] and calls == [] and alarms == [], (cards, calls, alarms)         # 3 h: still no card and NO 2 h alarm
g[0] = "open"; cards, calls, alarms = tr_tick([tp(5)], g); assert calls == ["9"] and cards == [], (calls, cards)                  # an owner OK on the card still merges
g[0] = "closed"; STUCK[0] = "rejected"
cards, calls, alarms = tr_tick([tp(180)], g); assert cards == [9] and len(alarms) == 1 and "2+ h" in alarms[0][2], (cards, alarms)  # the approver rejected: card + alarm as before
STUCK[0] = ""; APPROVED[0] = True          # fix round 5: approved, no lane hold (cloud / manual PR, ended lane): the step merges it, never a silent wait
cards, calls, alarms = tr_tick([tp(5)], g); assert calls == ["9"] and cards == [] and alarms == [], (calls, cards, alarms)        # approved -> merged here (merge_block lets it through via APPROVER_OK)
MERGE_RES[0] = (1, "REFUSED: PR #9: conflict")
cards, calls, alarms = tr_tick([tp(5)], g); assert calls == ["9"] and cards == [] and len(alarms) == 1 and "Opus approver's approval" in alarms[0][2], (calls, cards, alarms)   # approved, not merged: ONE alarm per head
cards, calls, alarms = tr_tick([tp(5)], g, state_keep=True); assert calls == ["9"] and alarms == [], alarms                         # same head: no second alarm
cards, calls, alarms = tr_tick([tp(180)], g, state_keep=True); assert cards == [] and len(alarms) == 1 and "2+ h" in alarms[0][2] and "approved" in alarms[0][2], alarms   # the 2 h alarm still holds once approved
cards, calls, alarms = tr_tick([tp(180)], g); assert len(alarms) == 2, alarms                                                       # fresh state: refusal alarm + 2 h alarm, never silent
MERGE_RES[0] = (0, "merged"); APPROVED[0] = False
KIND[0] = ""
cards, calls, alarms = tr_tick([tp(180)], g); assert cards == [9] and len(alarms) == 1, (cards, alarms)                            # an ordinary Tier R PR: unchanged
APPROVED[0] = True; cards, calls, alarms = tr_tick([tp(5)], g); assert calls == [] and cards == [9], (calls, cards)                 # not a moved kind: the approval alone never merges a Tier R PR here
APPROVED[0] = False
assert MG.stalled([pr(9, labels=["owner-merge"])], NOW)[0]["labels"] == ["owner-merge"]                                           # the row carries the labels (keep-owner reaches approver_first)
print("ok #3049 merge gap: moved kinds wait for the approver")
# ---- #2855: a PR that only waits for the owner's merge-OK takes the Tier R path, never the orchestrator alarm ----
GATE_REF = "REFUSED: PR #1: the owner gate of #1 is CLOSED (`owner_q.py gate #1`: no owner_q answer yet)"
assert ids(MG.stalled([pr(1, files=("tools/runner/merge.py",))], NOW)) == [(1, "tier-r")]       # path-derived hold (merge gate path)
assert ids(MG.stalled([pr(1, files=("tools/x.py",))], NOW)) == [(1, "")]
assert ids(MG.stalled([pr(1, files=(".github/workflows/a.yml",))], NOW)) == [(1, "")]            # workflow-only: the guard judges the patch
acts, calls, alarms, _ = run_tick([pr(1, files=("tools/runner/merge.py",))])
assert calls == [] and alarms == [], alarms
# closed owner gate of the issue: refused by the guard -> Tier R path (card), no alarm; the card exists for the head
cards, alarms2 = [], []
path = Path(tempfile.mkdtemp(prefix="mg-")) / "mergegap.json"
gh = lambda *a, **k: (0, json.dumps([pr(1)])) if a[:2] == ("pr", "list") else (0, "[]")
MG.tick(gh, lambda p_, **k: (1, GATE_REF), lambda *a, **k: alarms2.append(a), path, now=NOW, card=lambda r: cards.append(r["pr"]), gate=lambda r: "closed")
assert cards == [1] and alarms2 == [], (cards, alarms2)
assert json.loads(path.read_text())["1"]["owner"] == "a" * 40                                      # marked for the idle alarm
# the PR's own / the issue's label refusal (path or issue label only the guard saw) is the same
assert MG.owner_refusal("REFUSED: PR #1: PR has label owner-merge (Tier R)") and MG.owner_refusal(GATE_REF)
# other refusals alarm as before, nothing is loosened
for bad in ("REFUSED: PR #1: PR is a draft", "REFUSED: PR #1: PR has label blocked", "REFUSED: PR #1: cannot read the owner gate of #1", "REFUSED: PR #1: touches a merge-gate path"):
    assert not MG.owner_refusal(bad), bad
    acts, calls, alarms, _ = run_tick([pr(1)], merge_rc={1: (1, bad)}); assert len(alarms) == 1, bad
# no card for the head and it cannot be made: ONE alarm
def boom(r): raise RuntimeError("gh down")
al = []; path2 = Path(tempfile.mkdtemp(prefix="mg-")) / "mergegap.json"
for _ in range(2): MG.tick(gh, lambda p_, **k: (1, GATE_REF), lambda *a, **k: al.append(a), path2, now=NOW, card=boom, gate=lambda r: "closed")
assert len(al) == 1 and "card could not be made" in al[0][2], al
# the idle alarm ('has not moved') skips the PR that waits only for the owner on its current head
import watchdog as W
_p = [{"number": 7, "title": "t", "updatedAt": "2020-01-01T00:00:00Z", "headRefOid": "h1"}]
assert W.owner_wait_prs(_p, {"7": {"owner": "h1"}}) == {7} and W.owner_wait_prs(_p, {"7": {"owner": "old"}}) == set()
assert W.idle_alarms([], _p, NOW, None, 3, owner_wait={7}) == [] and any(k == "pr7" for k, _t in W.idle_alarms([], _p, NOW, None, 3))
print("ok #2855 owner-wait")


# ---- #2272: a clean green PR that waits 30+ min and is refused raises exactly ONE alert (plain words + who acts) ----
def refused_tick(prs):
    calls, alarms = [], []
    path = Path(tempfile.mkdtemp(prefix="mg-")) / "mergegap.json"
    gh = lambda *a: (0, json.dumps(prs)) if a[:2] == ("pr", "list") else (0, "[]")
    MG.tick(gh, lambda p_, **k: calls.append(p_) or (1, "PR is a draft"), lambda *a, **k: alarms.append(a), path, now=NOW)
    MG.tick(gh, lambda p_, **k: calls.append(p_) or (1, "PR is a draft"), lambda *a, **k: alarms.append(a), path, now=NOW + 300)   # next tick: no repeat
    return calls, alarms
calls, alarms = refused_tick([pr(1, ago=45)])
assert calls == ["1"] and len(alarms) == 1, (calls, alarms)
assert "PR #1" in alarms[0][2] and "orchestrator" in alarms[0][2] and "not merged" in alarms[0][2] and "Fix thing 1" in alarms[0][2], alarms
calls, alarms = refused_tick([pr(2, ago=5)])
assert calls == [] and alarms == [], alarms                                                   # under 15 min: quiet
assert "title" in MG.FIELDS.split(","), MG.FIELDS      # #2272: without it every live alarm says "no title"
# #3022: a PR whose issue has an open owner question raises no IDLE alarm; without a question it still does
_qs = [{"window": "owner-task-7", "source": "owner-task-7", "gates": []}, {"window": "#9", "gates": ["#12"]}]
assert W.asked_issues(_qs) == {7, 9, 12}, W.asked_issues(_qs)
_pq = [{"number": 7, "title": "x", "body": "Fixes #7", "headRefName": "lane/7", "updatedAt": "2020-01-01T00:00:00Z"}]
# #3022 reopened: the real OQ row shape (gates are ints via gates_of) must not raise
import owner_q as _OQ
_rows = [{"window": "owner-task-5", "gates": _OQ.gates_of("<!-- gates: #64 #70 -->")}, {"gates": [3, "#4"]}]
assert _OQ.gates_of("<!-- gates: #64 #70 -->") == [64, 70]
assert W.asked_issues(_rows) == {5, 64, 70, 3, 4}, W.asked_issues(_rows)    # ints and strings both work, no TypeError
assert W.asked_prs(_pq, {7}) == {7} and W.asked_prs(_pq, {8}) == set()
assert W.idle_alarms([], _pq, NOW, None, 3, owner_wait=W.asked_prs(_pq, {7})) == []
assert any(k == "pr7" for k, _t in W.idle_alarms([], _pq, NOW, None, 3, owner_wait=W.asked_prs(_pq, set())))


# ---- #3448: `journal_events.py prs` lists approved, unmerged PRs from the saved snapshot only ----
import journal_events as JE, time as _t
def snap_tick(prs, **kw):
    d = Path(tempfile.mkdtemp(prefix="mg3448-")); calls = []
    gh = lambda *a: (0, json.dumps(prs)) if a[:2] == ("pr", "list") else (0, "[]")
    MG.tick(gh, lambda p_, **k2: calls.append(p_) or kw.get("res", (0, "merged")), lambda *a, **k2: None, d / "mergegap.json", now=NOW, **{k: v for k, v in kw.items() if k != "res"})
    return d
d = snap_tick([pr(1, ago=45, labels=["owner-merge"]), pr(2, green=False), pr(3, mergeable="CONFLICTING"), pr(4, labels=["blocked"]), pr(5, auto=True),
               pr(6, level="T2", files=("oren2/talents.js",)), pr(7, verdict=""), pr(8, verdict="VERDICT: FIX x")], card=lambda r: None, gate=lambda r: "closed")
out = JE.prs_lines(d, NOW + 60)
reason = {int(re.match(r"PR #(\d+)", l).group(1)): l for l in out}
assert sorted(reason) == [1, 2, 3, 4, 5, 6], out                       # review PASS only; red and conflicting ones are listed (stalled() skips them)
for k, w in {1: "owner merge OK | acts: owner", 2: "red", 3: "conflict", 4: "blocked label", 5: "auto-merge armed", 6: "waits for tester | acts: tester"}.items():
    assert w in reason[k], (k, reason[k])
assert "issue #1" in reason[1] and "waits 46min" in reason[1], reason[1]
# the merge guard's refusal is the reason, and it survives the next tick on the same head
d = snap_tick([pr(9, ago=45)], res=(1, "REFUSED: head moved"))
assert "merge refused: REFUSED: head moved" in JE.prs_lines(d, NOW + 60)[0]
MG.tick(lambda *a: (0, json.dumps([pr(9, ago=45)])) if a[:2] == ("pr", "list") else (0, "[]"), lambda *a, **k: (0, "merged"), lambda *a, **k: None, d / "mergegap.json", now=NOW + 300)
assert "merge refused" in JE.prs_lines(d, NOW + 360)[0]
# no GitHub call: reading works with the snapshot only; old data is "unknown since", never an empty list
assert JE.prs_lines(d, NOW + 360 + 20 * 60)[0].startswith("unknown since "), JE.prs_lines(d, NOW + 3000)
assert JE.prs_lines(Path(tempfile.mkdtemp()), NOW)[0].startswith("unknown")
d2 = snap_tick([]); assert JE.prs_lines(d2, NOW + 1)[0].startswith("no approved PR is open")
assert "gh(" not in open(JE.__file__).read().split("def prs_lines")[1].split("def main")[0]
print("ok #3448 prs")
# ---- #4004 fix: tick called WITHOUT card= (as watchdog.mergegap_tick does): one card, no exception ----
_cards = []; _orig_dc = MG._default_card; MG._default_card = lambda r: _cards.append(r["pr"])
def nocard_tick(prs, merge_res, stuck=None):
    path = Path(os.environ["RUNNER_RUNS"]) / "mergegap.json"
    if path.exists(): path.unlink()
    alarms = []
    gh = lambda *a, **k: (0, json.dumps(prs)) if a[:2] == ("pr", "list") else (0, "[]")
    _o = MG.R.approver_first_stuck
    if stuck is not None: MG.R.approver_first_stuck = lambda *a, **k: stuck
    try: MG.tick(gh, lambda p_, **k: merge_res, lambda *a, **k: alarms.append(a), path, now=NOW, gate=lambda r: "closed")
    finally: MG.R.approver_first_stuck = _o
    return alarms
_cards.clear(); nocard_tick([tp(5)], (0, "merged")); assert _cards == [9], _cards                      # PASS row: one card
_cards.clear(); nocard_tick([pr(1, ago=90)], (1, MG.R.MODEL_GATE_REFUSAL), stuck=sorted(MG.R.CARD_STUCK)[0])   # model-gate refusal, stuck approver
assert _cards == [1], _cards
MG._default_card = _orig_dc

# ---- #4004 reopened: tier_r_step with the REAL card/post path against a fake GitHub: a retired card is re-posted as a NEW card; an owner decline is never reopened ----
import merge_ok as M4, owner_q as OQ4
M4.CARD_ALLOWED = lambda *a: True      # #5299: an owner-only change; which changes are the owner's: test_5299_no_merge_card.py
class FakeGH:
    """The questions issue as a list of comments; `gh issue comment` appends one."""
    def __init__(self): self.cs = []
    def __call__(self, *a, **kw):
        if a[:2] == ("issue", "comment"): self.cs.append({"body": a[a.index("--body") + 1], "author": {"login": "igalgerman"}, "reactionGroups": []}); return 0, f"https://github.com/o/r/issues/205#issuecomment-{len(self.cs)}"
        return 0, ""
def run4004(fake, head, ans=None):
    saved = (OQ4.find_issue, OQ4.comments, OQ4.question_comments, OQ4.GH, OQ4.hebrew_of, OQ4.touch, M4.pr_live, M4.pr_conflicting, M4.approver_rejected, M4.card_info, M4.card_plain, OQ4.answered_elsewhere, OQ4.local_chat, OQ4._issue_title, M4.FINAL)
    OQ4.find_issue = lambda gh=None: 205; OQ4.comments = lambda n, gh=None, why=None: list(fake.cs); OQ4.question_comments = lambda gh=None: list(fake.cs)
    OQ4.GH = fake; OQ4.hebrew_of = lambda q: None; OQ4.touch = lambda n: None; OQ4._issue_title = lambda n: "t"
    M4.pr_live = lambda pr, repo=None: ("OPEN", head); M4.pr_conflicting = lambda pr, repo=None: False; M4.approver_rejected = lambda *a, **k: False; M4.card_info = lambda pr: ("ok", "", ""); M4.card_plain = lambda pr: ""; M4.FINAL = lambda pr, head: ""
    OQ4.answered_elsewhere = (lambda k: k in (ans or ())); OQ4.local_chat = lambda: {k: {"answer": "no"} for k in (ans or ())}
    al = []
    try:
        row = {**MG.stalled([pr(77, labels=["owner-merge"], head=head)], NOW, None, 0)[0], "title": "t", "verdict": "VERDICT: PASS", "body": "Fixes #5"}
        MG.tier_r_step([row], {}, lambda k: (1, "x"), lambda *a: al.append(a), NOW, gate=lambda r: "closed", first=lambda r: "", rejected=lambda r: False, card_open=lambda r: True)
    finally: (OQ4.find_issue, OQ4.comments, OQ4.question_comments, OQ4.GH, OQ4.hebrew_of, OQ4.touch, M4.pr_live, M4.pr_conflicting, M4.approver_rejected, M4.card_info, M4.card_plain, OQ4.answered_elsewhere, OQ4.local_chat, OQ4._issue_title, M4.FINAL) = saved
    return al
H77 = "7" * 40
_s = OQ4._state(); _snap = json.dumps(_s)
try:
    fk = FakeGH(); run4004(fk, H77)
    assert len(fk.cs) == 1 and M4.recorded(77, H77, fk.cs), fk.cs                                       # first pass: one card, recorded
    run4004(fk, H77); assert len(fk.cs) == 1                                                       # same head again: no second card
    key1 = OQ4.KEY_RE.search(fk.cs[0]["body"])[1]
    fk.cs.append({"body": f"ANSWERED owner-q:{key1} retired: rerouted to the Opus approver (#3295)\n" + OQ4.MARK, "author": {"login": "oren-study-bot"}})   # the runner retired it
    assert not M4.recorded(77, H77, fk.cs)                                                                # the record of a retired card no longer counts
    run4004(fk, H77)
    cards = [c for c in fk.cs if "merge-ok PR #77" in c["body"]]
    assert len(cards) == 2 and OQ4.KEY_RE.search(cards[1]["body"])[1] != key1, [c["body"][:80] for c in fk.cs]   # a NEW card with a NEW key really appears on GitHub
    run4004(fk, H77); assert len([c for c in fk.cs if "merge-ok PR #77" in c["body"]]) == 2        # the new card stands: no third
    # owner decline: never reopened. (a) thumbs-down reaction, (b) console/chat answer not yet pulled, (c) ANSWERED retired line is only the runner's
    for how in ("reaction", "console"):
        fk = FakeGH(); H = ("8" if how == "reaction" else "9") * 40; run4004(fk, H)
        k = OQ4.KEY_RE.search(fk.cs[0]["body"])[1]; n0 = len(fk.cs)
        fk.cs.append({"body": f"ANSWERED owner-q:{k} retired: PR #77 has a new head\n" + OQ4.MARK, "author": {"login": "oren-study-bot"}})   # a retired line exists too (worst case)
        if how == "reaction": fk.cs[0]["reactionGroups"] = [{"content": "THUMBS_DOWN", "users": {"nodes": [{"login": M4.trust.OWNER}]}}]
        run4004(fk, H, ans=(k,) if how == "console" else None)
        assert how != "reaction" or M4.recorded(77, H, fk.cs)
        assert len(fk.cs) == n0 + 1, (how, [c["body"][:60] for c in fk.cs])                       # nothing new posted (only the retired line we added)
finally:
    OQ4._save(json.loads(_snap))
print("ok #4004 tier_r_step: retired card re-posted with a new key through the real post; a decline (thumbs-down / console answer) never reopened")

# ---- #3451: a recorded 'not now' for the CURRENT head: no card, no 'reissue it' alarm, listed as held by the owner (not waiting); a new head is a new question ----
def declined_run(declined, sha, st=None, now=NOW):
    cards, al = [], []
    st = {} if st is None else st
    row = {"pr": 7, "n": 5, "sha": sha, "held": "tier-r", "untested": False, "since": now - 3 * 3600, "body": "Fixes #5", "title": "t", "verdict": "VERDICT: PASS", "p0": False, "auto": False}
    MG.tier_r_step([row], st, lambda k: (0, ""), lambda *a: al.append(a), now, card=lambda r: cards.append(r) or "", gate=lambda r: "closed", first=lambda r: "",
                   rejected=lambda r: False, card_open=lambda r: False, escalate=lambda r: "", declined=declined)
    return cards, al, st
HA, HB = "a" * 40, "b" * 40
cards, al, st = declined_run(lambda r: r["sha"] == HA, HA)
assert cards == [] and al == [], (cards, al)                                    # 'not now' on this head: nothing posted, nothing said
assert st["7"].get("declined") == HA and "owner" not in st["7"], st            # marked: not waiting for the owner, held by his answer
cards, al, st = declined_run(lambda r: r["sha"] == HA, HB)
assert len(cards) == 1 and len(al) == 1 and "reissues" in al[0][2], (cards, al)  # a new head after the answer: a new question, the old alarm as today
assert "declined" not in st["7"] and st["7"]["owner"] == HB
st2 = {"7": {"declined": HA}}                                                   # the decline is gone (new answer / new head): the mark is dropped
cards, al, st2 = declined_run(lambda r: False, HA, st2); assert "declined" not in st2["7"] and len(cards) == 1
def dboom(r): raise RuntimeError("gh down")
cards, al, st = declined_run(dboom, HA); assert len(cards) == 0 and "card could not be made" in al[0][2], (cards, al)   # unreadable: the old error path, never silent
# #3514: the entry for the PR is gone when the pop runs: no error, no alarm (fails with state[k].pop)
for _g, _d in ((lambda r: (_s.clear(), "open")[1], lambda r: False), (lambda r: "closed", lambda r: (_s.clear(), False)[1])):
    _s, _al = {}, []
    MG.tier_r_step([{"pr": 7, "n": 5, "sha": HA, "held": "tier-r", "untested": False, "since": NOW, "body": "Fixes #5", "title": "t", "verdict": "VERDICT: PASS", "p0": False, "auto": False}], _s, lambda k: (0, ""), lambda *a: _al.append(a), NOW, card=lambda r: "", gate=_g, first=lambda r: "", rejected=lambda r: False, card_open=lambda r: False, escalate=lambda r: "", declined=_d)
    assert not any("could not be made" in a[2] for a in _al), _al

# snapshot: the row says 'held by owner: not now' for the declined head only
p_dec = pr(7, ago=45, labels=("owner-merge",), head=HA)
row = [r for r in MG.snapshot([p_dec], declined={"7": HA}) if r["pr"] == 7][0]
assert row["reason"] == "held by owner: not now" and row["who"].startswith("owner"), row
row = [r for r in MG.snapshot([p_dec], declined={"7": HB}) if r["pr"] == 7][0]
assert row["reason"] == "owner merge OK", row                                   # an old head's decline does not hold the new head
row = [r for r in MG.snapshot([p_dec]) if r["pr"] == 7][0]; assert row["reason"] == "owner merge OK"
# the whole tick: the mark is kept in the state file and reaches mergegap_prs.json (what `journal_events.py prs` prints)
pth = Path(tempfile.mkdtemp(prefix="mg-")) / "mergegap.json"
MG.tick(lambda *a: (0, json.dumps([p_dec])) if a[:2] == ("pr", "list") else (0, "[]"), lambda k, **kw: (1, "REFUSED: PR has label owner-merge"), lambda *a, **k: None, pth, now=NOW,
        card=lambda r: "", gate=lambda r: "closed", declined=lambda r: True)
assert json.loads(pth.read_text())["7"]["declined"] == HA
assert [r["reason"] for r in json.loads((pth.parent / MG.SNAP).read_text())["rows"] if r["pr"] == 7] == ["held by owner: not now"]
print("ok #3451 mergegap: 'not now' for this head is no alarm and no card")
# ---- #3897: over the per-pass cap, EVERY Tier R head waiting for the owner gets its #2855 'owner' mark this pass (not only the ones looked at live) ----
_cap = MG.TIER_R_PER_TICK; MG.TIER_R_PER_TICK = 1
_prs = [dict(pr(n, labels=["owner-merge"], head=f"{n:040d}"), body=f"Fixes #{n}") for n in (21, 22, 23)]
_pth = Path(tempfile.mkdtemp(prefix="mg3897-")) / "mergegap.json"; _cards = []
try:
    MG.tick(lambda *a, **k: (0, json.dumps(_prs)) if a[:2] == ("pr", "list") else (0, "[]"), lambda p_, **k: (1, ""), lambda *a, **k: None, _pth, now=NOW,
            card=lambda r: _cards.append(r["pr"]), gate=lambda r: "closed")
finally: MG.TIER_R_PER_TICK = _cap
_st = json.loads(_pth.read_text())
assert len(_cards) == 1, ("the live work stays capped", _cards)
assert all(_st.get(str(n), {}).get("owner") == f"{n:040d}" for n in (21, 22, 23)), ("every head over the cap is marked at once", _st)
print("ok #3897 mergegap: every Tier R head gets the owner mark in the same pass")
R = MG.R
# ---- #4983: an approver-approved Tier R head is tried EVERY pass on top of the per-pass limit; an unreadable approver check is no refusal (no alarm) ----
_rows = [{"pr": n, "n": n, "sha": f"{n:040d}", "held": "tier-r", "untested": False, "since": NOW, "body": f"Fixes #{n}", "title": "t", "verdict": "VERDICT: PASS", "p0": False, "auto": False} for n in (21, 22, 23, 24, 25)]
_st, _al, _seen = {}, [], []
_line = {"v": "REFUSED: PR #21: " + R.APPROVER_UNREADABLE % 21}
def _merge(k): _seen.append(int(k)); return 1, _line["v"]
def _pass(now):
    MG.tier_r_step(_rows, _st, _merge, lambda *a: _al.append(a), now, card=lambda r: "", gate=lambda r: "closed", first=lambda r: "merge-system", stuck=lambda r: "running",
                   approved=lambda r: r["pr"] == 21, rejected=lambda r: False, card_open=lambda r: True, escalate=lambda r: "", declined=lambda r: False, limit=2)
for i in range(4): _pass(NOW + i * 300)
assert _seen == [21, 21, 21, 21], ("the approved head is merged on every pass", _seen)
assert not _al, ("an unreadable approver check is no refusal: no alarm", _al)
assert _st["21"]["appr"] == "0" * 38 + "21"
assert {k for k, v in _st.items() if v.get("chk")} == {"21", "22", "23", "24", "25"}, ("the others still rotate within the limit", _st)
_line["v"] = "REFUSED: PR #21: PR has label owner-merge"; _pass(NOW + 1500); _pass(NOW + 1800)
assert len(_al) == 1 and "refused" in _al[0][2], ("a real refusal still alarms once per head", _al)
_rows[0]["sha"] = "f" * 40; _seen.clear(); _pass(NOW + 2100); _pass(NOW + 2400)
assert _seen == [21], ("a moved head is no longer pinned: visited by rotation once its turn comes", _seen)
# the tick: a non-Tier-R merge refused only because the approver check could not read GitHub is not named as a blocker
_al2 = []
_pth = Path(tempfile.mkdtemp(prefix="mg4983-")) / "mergegap.json"
MG.tick(lambda *a, **k: (0, json.dumps([pr(31, ago=45)])) if a[:2] == ("pr", "list") else (0, "[]"), lambda k, **kw: (1, "REFUSED: PR #31: " + R.APPROVER_UNREADABLE % 31), lambda *a, **k: _al2.append(a), _pth, now=NOW,
        card=lambda r: "", gate=lambda r: "closed")
assert not _al2, _al2
assert MG.retry_later("REFUSED: PR #3: cannot read the owner gate of PR #3 (merge-OK)") and not MG.retry_later("REFUSED: PR #3: PR has label owner-merge")
print("ok #4983 mergegap: approved head every pass, unreadable approver check is no refusal")
# ---- #4988: a pinned head whose approval is gone (approved(r) turns false, or the approver rejected it) is unpinned: back to the per-pass limit ----
for _rej in (False, True):
    _st, _seen, _ok = {}, [], {"v": True}
    def _merge2(k): _seen.append(int(k)); return 1, "REFUSED: PR #%s: " % k + R.APPROVER_UNREADABLE % k
    def _pass2(now):
        _seen.clear()
        MG.tier_r_step(_rows, _st, _merge2, lambda *a: None, now, card=lambda r: "", gate=lambda r: "closed", first=lambda r: "merge-system", stuck=lambda r: "running",
                       approved=lambda r: r["pr"] == 21 and _ok["v"], rejected=lambda r: _rej and r["pr"] == 21 and not _ok["v"], card_open=lambda r: True, escalate=lambda r: "", declined=lambda r: False, limit=2)
    _rows[0]["sha"] = f"{21:040d}"
    _pass2(NOW); assert _st["21"].get("appr") == _rows[0]["sha"], _st
    _ok["v"] = False; _pass2(NOW + 300)
    assert "appr" not in _st["21"], ("the approval is gone: the head is unpinned", _rej, _st["21"])
    _visits = 0
    for i in range(2, 7):
        _pass2(NOW + i * 300)
        _vis = {r["pr"] for r in _rows if _st[str(r["pr"])].get("chk") == NOW + i * 300}
        assert len(_vis) == 2, ("only the limit is visited once unpinned", _rej, i, _vis); _visits += 21 in _vis
    assert _visits <= 3, ("21 is visited by rotation only, not every pass", _rej, _visits)
print("ok #4988 mergegap: a pinned head whose approval is gone is unpinned")


# ---- #3952: the owner's 'not now' survives a head move that only merges main (real git, the runner's own head_moved); new work alarms again ----
import subprocess, stats as ST, merge_ok as MO, watchdog as W
_repo = Path(tempfile.mkdtemp(prefix="mg3952-"))
def _g(*a): return subprocess.run(["git", "-C", str(_repo), "-c", "user.name=t", "-c", "user.email=t@t", *a], capture_output=True, text=True, check=True).stdout.strip()
def _commit(path, text):
    f = _repo / path; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(text); _g("add", "-A"); _g("commit", "-qm", path); return _g("rev-parse", "HEAD")
_g("init", "-q", "-b", "main"); _commit("oren2/index.html", "base\n")
_g("checkout", "-qb", "lane"); H_OLD = _commit("tools/x.py", "pr\n")
_g("checkout", "-q", "main"); _commit("other.txt", "main\n")
_g("checkout", "-q", "lane"); _g("merge", "-q", "--no-edit", "main"); H_MAIN = _commit("oren2/index.html", "rebuilt\n")      # the runner's merge of main + rebuild (#840)
H_WORK = _commit("tools/x.py", "pr\nnew work\n")
_pr_git_was, _remote_was = MG.R._pr_git, MG.R.REMOTE
_ref = f"{MG.R.REMOTE}/{MG.R.BRANCH}"; _g("update-ref", f"refs/remotes/{_ref}", "main")
def _git(a): p = subprocess.run(["git", "-C", str(_repo), *a], capture_output=True, text=True); return p.returncode, p.stdout
MG.R._pr_git = lambda pr_, log=None: _git

def _tick(num, head, seed=None, gate=None, labels=()):
    p = pr(num, ago=90, head=head, labels=labels)
    path = Path(tempfile.mkdtemp(prefix="mg3952s-")) / "mergegap.json"
    if seed: path.write_text(json.dumps(seed))
    MG.tick(lambda *a: (0, json.dumps([p])) if a[:2] == ("pr", "list") else (0, "[]"), lambda *a, **k: (1, "no"), lambda *a, **k: None, path,
            now=NOW, gate=gate)
    held = ST.declined_prs([p], json.loads(path.read_text()))
    return held, [k for k, _t in W.idle_alarms([], [p], NOW, None, 3, owner_wait=held)]

MO.note_answer(80, H_OLD, "not now")
assert _tick(80, H_MAIN) == ({80}, []), "only main merged: the 'not now' holds, no idle alarm"
assert _tick(80, H_WORK) == (set(), ["pr80"]), "new work: alarms again"
assert _tick(81, H_MAIN, seed={"81": {"declined": H_OLD}}) == ({81}, []), "a 'not now' recorded in the sweep's state carries too"
assert _tick(82, H_MAIN) == (set(), ["pr82"]), "no owner answer: a blocked PR still alarms"
MO.note_answer(83, H_OLD, "not now"); MO.note_answer(83, H_MAIN, "yes")
assert _tick(83, H_MAIN) == (set(), ["pr83"]), "a later yes: not held"
assert _tick(80, H_MAIN, gate=lambda r: "open", labels=["owner-merge"]) == (set(), ["pr80"]), "the gate opened: alarms again"

# the other paths to the same symptom (reopened): a failed gate read never erases the recorded 'not now', and one with no local record is found on an older head's card
def _row(num, sha): return {"pr": num, "n": num, "sha": sha, "held": "tier-r", "untested": False, "since": NOW, "body": f"Fixes #{num}", "title": "t", "labels": ["owner-merge"]}
def _sweep(num, sha, state, declined, older=lambda r: ""):
    MG.tier_r_step([_row(num, sha)], state, lambda k: (1, "no"), lambda *a, **k: None, NOW, card=lambda r: None, gate=lambda r: "closed", rejected=lambda r: False,
                   first=lambda r: "", card_open=lambda r: True, declined=declined, older=older)
    return state[str(num)]
assert _sweep(84, H_WORK, {"84": {"declined": H_OLD}}, lambda r: None)["declined"] == H_OLD, "one failed read (None) keeps the recorded 'not now'"
assert "notnow" not in _sweep(85, H_WORK, {"85": {"notnow": H_OLD}}, lambda r: True), "a newer 'not now' replaces the carried one"
_st = {"86": _sweep(86, H_MAIN, {}, lambda r: False, older=lambda r: H_OLD)}
MG.carry_not_now([pr(86, head=H_MAIN)], _st)
assert ST.declined_prs([pr(86, head=H_MAIN)], _st) == {86}, ("no local record: the older head's 'not now' carries over the merge of main", _st)
_st = {"87": {"declined": H_OLD}}; MO.note_answer(87, H_OLD, "not now"); MO.note_answer(87, H_OLD, "yes")
MG.carry_not_now([pr(87, head=H_MAIN)], _st)
assert ST.declined_prs([pr(87, head=H_OLD)], _st) == set(), "a later yes clears the recorded 'not now'"
MG.R._pr_git = _pr_git_was
print("ok #3952 'not now' survives a merge of main")

# ---- #5927: a PR named for a TEMPORARY reason is tried again on the same head once the reason clears ----
MG.R._approved_for = lambda pr, sha, issues: False
def again(first, second, merge_first=(0, "merged"), issues2=()):
    """Two passes on one head -> the merges of each pass."""
    a1, c1, al1, path = run_tick([first], merge_rc={first["number"]: merge_first})
    a2, c2, al2, path = run_tick([second], issues=issues2, state=True)
    return c1, al1, c2, al2
c1, al1, c2, al2 = again(pr(300, labels=["blocked"]), pr(300))
assert c1 == [] and len(al1) == 1 and c2 == ["300"] and al2 == [], ("blocked label removed", c1, al1, c2, al2)
c1, al1, c2, al2 = again(pr(301, auto=True), pr(301))
assert c1 == [] and len(al1) == 1 and c2 == ["301"], ("auto-merge taken off", c1, al1, c2)
c1, al1, c2, al2 = again(pr(302), pr(302), merge_first=(1, "REFUSED: cannot read PR body/labels of #302 (gh exit 1)"))
assert c1 == ["302"] and len(al1) == 1 and c2 == ["302"] and al2 == [], ("failed read then good read", c1, al1, c2, al2)
c1, al1, c2, al2 = again(pr(303, labels=["blocked"]), pr(303, labels=["blocked"]))
assert c2 == [] and al2 == [], "the same reason still holds: named once"
c1, al1, c2, al2 = again(pr(304), pr(304), merge_first=(1, "REFUSED: PR #304: touches a merge-gate path"))
assert c1 == ["304"] and len(al1) == 1 and c2 == [] and al2 == [], "a real refusal stays named once, no retry"
# main's own tests still run (or main is red, which has its own alarm): not named, tried again on the same head, and merged once main is green
for w in ("main CI is pending; waiting for green main (the last green commit was not found)", "main CI is red; waiting for green main"):
    c1, al1, c2, al2 = again(pr(305), pr(305), merge_first=(1, "REFUSED: PR #305: " + w))
    assert c1 == ["305"] and al1 == [] and c2 == ["305"] and al2 == [], ("main not green yet", w, c1, al1, c2, al2)
assert MG.retry_later("REFUSED: PR #1: main CI is pending; waiting for green main") and not MG.retry_later("REFUSED: PR #1: touches a merge-gate path")
print("ok #5927 merge gap retries after a temporary reason")
# ---- #5314: the wait mark (`blocked` + `auto-wait`, #5830) of a task that waits for its own open PR is no hold on that PR's merge ----
MARK = ["blocked", "auto-wait"]
acts, calls, alarms, path = run_tick([pr(310)], issues=[(310, MARK)])
assert ids(acts) == [(310, "")] and calls == ["310"] and alarms == [], (acts, calls, alarms)
assert reasons(path) == {310: "ready, merge not done yet"}, reasons(path)
for held, on_pr in ((["blocked"], []), ([*MARK, "needs-orchestrator"], []), (MARK, ["blocked"])):      # a real hold still holds: a bare `blocked`, a second hold next to the mark, a `blocked` PR
    acts, calls, alarms, path = run_tick([pr(311, labels=on_pr)], issues=[(311, held)])
    assert ids(acts) == [(311, "blocked")] and calls == [] and len(alarms) == 1, (held, on_pr, acts, calls, alarms)
    assert reasons(path) == {311: "blocked label"}, reasons(path)
acts, calls, alarms, _ = run_tick([pr(312)], merge_rc={312: (1, "REFUSED: PR #312: touches a merge-gate path")}, issues=[(312, MARK)])
assert calls == ["312"] and len(alarms) == 1 and "merge-gate path" in alarms[0][2], "the merge guard still decides"
c1, al1, c2, al2 = again(pr(313, labels=["blocked"]), pr(313), issues2=[(313, MARK)])
assert c1 == [] and c2 == ["313"], ("named as blocked before, only the wait mark is left", c1, c2)
print("ok #5314 merge gap: a wait mark holds no merge")
# ---- #6902: the watchdog log gets one line for a pending-main refusal and one for the sweep's own merge (PR number and head) ----
def logged(p, res, gate="closed"):
    """One pass -> the lines the pass logged."""
    lines, path = [], Path(os.environ["RUNNER_RUNS"]) / "mergegap.json"
    if path.exists(): path.unlink()
    gh = lambda *a, **k: (0, json.dumps([p])) if a[:2] == ("pr", "list") else (0, "[]")
    MG.tick(gh, lambda k, **kw: res, lambda *a, **k: None, path, now=NOW, card=lambda r: "", gate=lambda r: gate, log=lines.append)
    return lines
HEAD = "c" * 40
for w in ("pending", "red"):
    ls = logged(pr(320, head=HEAD), (1, f"REFUSED: PR #320: main CI is {w}; waiting for green main"))
    assert len(ls) == 1 and "#320" in ls[0] and HEAD in ls[0] and "waiting for green main" in ls[0], ls
ls = logged(pr(321, head=HEAD), (0, "PR #321: merged (squash)"))
assert len(ls) == 1 and "#321" in ls[0] and HEAD in ls[0] and "merged" in ls[0], ls
ls = logged(pr(322, head=HEAD, labels=["owner-merge"]), (0, "PR #322: merged (squash)"), gate="open")      # the Tier R step merges too
assert len(ls) == 1 and "#322" in ls[0] and HEAD in ls[0], ls
assert logged(pr(323), (1, "REFUSED: PR #323: touches a merge-gate path")) == [], "another refusal: no new line"
print("ok #6902 merge gap logs a pending-main refusal and its own merge")
