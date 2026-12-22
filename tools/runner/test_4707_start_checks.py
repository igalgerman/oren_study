"""#4707: (1) a spent quick read budget no longer refuses a fresh issue the gh cache shows has no PR and no branch; (2) ready_hold.split and pr_waits
give the same answer for an open PR with no resume step (it is not 'startable'). Run: python3 tools/runner/test_4707_start_checks.py"""
import os, sys, json, time, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R, ghcache, ready_hold as RH, health as H; R.FACTORY_MAX = 100
R.log_line = lambda m: None
BRANCHES = {}                                                       # no network: the git-only branch read is faked
R.remote.branch_dates = lambda n, run=None, git=None: BRANCHES.get(n, [])
BOT = {"login": "oren-study-bot[bot]"}
def mk(n): return {"number": n, "labels": ["ready-for-agent", "pack"], "title": f"t{n}", "body": "## Acceptance\n1. x", "createdAt": "2026-12-12T00:00:00Z", "updatedAt": "2026-12-12T00:00:00Z"}
def pr(n, verdict=""):
    cs = [{"author": BOT, "body": verdict, "createdAt": "2026-12-20T10:00:00Z"}] if verdict else []
    return {"number": 900 + n, "state": "OPEN", "isDraft": False, "mergeable": "MERGEABLE", "headRefName": f"lane/{n}", "headRefOid": f"abc{n}def0",
            "body": f"Fixes #{n}", "labels": [], "comments": cs, "commits": [{"committedDate": "2026-12-20T09:00:00Z"}]}
def cache(prs=(), lanes=None):
    c = {"ts": time.time(), "open": [{**mk(n), "labels": [{"name": l} for l in mk(n)["labels"]]} for n in (2, 3, 4, 5, 6)], "closed": [],
         "prs": list(prs), "prs_complete": True, "open_prs": len(prs), "lanes": lanes or {}, "lanes_complete": True}
    ghcache.RUNS.mkdir(parents=True, exist_ok=True); ghcache.CACHE.write_text(json.dumps(c), encoding="utf-8"); return c
def spent(n): raise R.remote.ReadRefused("GitHub read refused: skipped: no time left for GitHub (quick budget spent)")
GV1 = {"lanes": 1, "stop": False, "pace_far": False}

# --- 1. budget spent, 1 free lane: the fresh issue (no PR, no branch in the cache) still starts
cache(prs=[pr(3)], lanes={"4": "2026-12-20T09:00:00Z"})
assert R.cache_fresh(2) and not R.cache_fresh(3) and not R.cache_fresh(4), "cache_fresh: #2 fresh, #3 has a PR, #4 has a lane branch"
R.REFUSED.clear()
picks = R.pass_choice([mk(2)], 0, 3, GV1, 0, lambda n: False, refuse=R.refuse_safe("start-checks", spent, fresh=R.cache_fresh), off=lambda n: False)
assert [c["number"] for c, _ in picks] == [2] and 2 not in R.REFUSED, (picks, R.REFUSED)
chosen = [c for c, _ in picks]
for step in ("open-pr", "fresh-work"):                   # the later start steps read GitHub too: a spent budget keeps the cache-fresh pick
    dropped = {}
    chosen = R.read_ok_each(step, chosen, lambda cs: spent(cs[0]["number"]), dropped, fresh=R.cache_fresh)
    assert [c["number"] for c in chosen] == [2] and not dropped, (step, chosen, dropped)
# an issue with a PR or a branch in the cache is still refused on a spent budget (unknown is not free)
R.REFUSED.clear()
picks = R.pass_choice([mk(3), mk(4)], 0, 3, GV1, 0, lambda n: False, refuse=R.refuse_safe("start-checks", spent, fresh=R.cache_fresh), off=lambda n: False)
assert picks == [] and R.REFUSED == {3: "budget-spent", 4: "budget-spent"}, (picks, R.REFUSED)
assert R.read_ok_each("open-pr", [mk(3)], lambda cs: spent(3), {}, fresh=R.cache_fresh) == []
# a stale cache proves nothing: refused as before
c = cache(); c["ts"] = time.time() - 3600; ghcache.CACHE.write_text(json.dumps(c), encoding="utf-8")
assert not R.cache_fresh(2)
# a local resume step or hold file: not a fresh issue
cache(); R._resume_file(5, "resume").parent.mkdir(parents=True, exist_ok=True); R._resume_file(5, "resume").write_text("review")
assert R.cache_fresh(2) and not R.cache_fresh(5)

# --- 2. an open PR with no resume step (PURPLE hold): pr_waits refuses it, so split does not call it startable
c = cache(prs=[pr(3, "VERDICT: PURPLE needs the owner"), pr(4)])       # #3: no step (PURPLE); #4: no verdict yet -> resumes at review
issues = [i for i in (mk(2), mk(3), mk(4))]
look = RH.cached_lookup(c["prs"], R)
assert R.pr_waits(3, lookup=look) is True and R.pr_waits(4, lookup=look) is False and R.pr_waits(2, lookup=look) is False
sp = RH.split(issues, c["prs"], max_core=1, runner=R)
assert sp["startable"] == [2, 4] and sp.get("pr_wait") == [3], sp
assert all((n in sp["startable"]) == (not R.pr_waits(n, lookup=look)) for n in (2, 3, 4))      # one answer for both
assert "#3 pr_wait" in RH.text(sp) and RH.reasons(issues, c["prs"], 1, runner=R)[3].startswith("its open PR waits")
# the startable count startup.py shows (health.ready_split of the cache) drops by that issue
sp2 = H.ready_split(c, R)
assert sp2 is not None and 3 not in sp2["startable"] and 3 in sp2.get("pr_wait", []), sp2

# #5047: a waiting PR in the GAME repo (cache["game"]) holds its issue too, on every cached path
c = cache(); c["game"] = {"prs": [pr(3, "VERDICT: PURPLE needs the owner")]}
sp3 = H.ready_split(c, R)
assert sp3["pr_wait"] == [3] and 3 not in sp3["startable"], sp3
assert RH.reasons([mk(3)], [], 1, runner=R, game_prs=RH.game_prs(c))[3].startswith("its open PR waits")
assert "0 issues can run now" in RH.owner_line_cached({**c, "open": [{**mk(3), "labels": [{"name": "ready-for-agent"}]}]}, runner=R)

# --- 3. (approver REJECT) a spent budget skips only the GitHub reads: the read-free start checks still refuse a cache-fresh issue,
# at all three call sites (start-checks, open-pr, fresh-work)
cache(lanes={"6-2": "2026-12-20T09:00:00Z"})
assert R.cache_fresh(2) and not R.cache_fresh(6), "lane/<n>-<k> counts as a branch of n"
def body(f): return f"## Acceptance\n1. `{f}` works"
two = {**mk(2), "body": body("tools/a.py")}; three = {**mk(3), "body": body("tools/b.py")}
other = {**mk(9), "labels": ["in-progress", "pack"], "body": body("tools/b.py")}      # in progress, names the same file as #3
ISS = [two, three, other]
def run3(hh=lambda n: False, lg=lambda n: False):
    R.REFUSED.clear()
    loc = lambda n: R.local_refuse(n, ISS, hh, lg)
    picks = R.pass_choice([two, three], 0, 3, {**GV1, "lanes": 2}, 0, lambda n: False, refuse=R.refuse_safe("start-checks", spent, fresh=R.cache_fresh, local=loc), off=lambda n: False)
    later = {}
    for step in ("open-pr", "fresh-work"):
        d = {}; later[step] = ([c["number"] for c in R.read_ok_each(step, [two, three], lambda cs: spent(cs[0]["number"]), d, fresh=R.cache_fresh, local=loc)], d)
    return [c["number"] for c, _ in picks], dict(R.REFUSED), later
# same-file overlap (#2881): #3 is refused, #2 starts
p, ref, later = run3()
assert p == [2] and ref == {3: "same-file"}, (p, ref)
assert all(k == [2] and set(d) == {3} for k, d in later.values()), later
# a start-gate hold (#4344, HH.refuse) on #2: refused, never started
p, ref, later = run3(hh=lambda n: n == 2)
assert p == [] and ref == {2: "start-gate", 3: "same-file"}, (p, ref)
assert all(k == [] and d[2].endswith("start-gate") for k, d in later.values()), later
# the issue lock held by another runner process (a live session, #843): refused
_FL = R.FileLock
class Held:
    def __init__(self, name): self.name = name
    def held_by_other(self): return self.name == "issue-2"
R.FileLock = Held
try:
    p, ref, later = run3()
    assert p == [] and ref.get(2) == "stale-session", (p, ref)
    assert all(k == [] for k, d in later.values()), later
finally: R.FileLock = _FL
# the Acceptance quality gate (#4324) still holds on a spent budget
p, ref, _ = run3(lg=lambda n: n == 2)
assert p == [] and ref.get(2) == "acceptance-quality", (p, ref)
# #5047: a fresh claude/github-issue-<n>-* branch or a live cloud session (both invisible to cache_fresh) still refuses on a spent budget
def iso(ago_h): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago_h * 3600))
def loc(n): return R.local_refuse(n, ISS)
cache(); assert loc(2) == ""
BRANCHES[2] = [("claude/github-issue-2-abc", iso(0.5))]; assert loc(2) == "stale-session"
assert R.read_ok_each("fresh-work", [two], lambda cs: spent(2), {}, fresh=R.cache_fresh, local=loc) == []
BRANCHES[2] = [("claude/github-issue-2-abc", iso(30))]; assert loc(2) == "", "an old branch is no live work"
def gone(n, run=None, git=None): raise OSError("git ls-remote failed")
_bd = R.remote.branch_dates; R.remote.branch_dates = gone; assert loc(2) == "stale-session", "git unreadable: unknown is not free"; R.remote.branch_dates = _bd
def with_comments(cs, **kw):
    c = cache(); c["open"][0].update(comments=cs, **kw); ghcache.CACHE.write_text(json.dumps(c), encoding="utf-8")
started = {"author": BOT, "body": "Runner: started (pack lane, remote)", "createdAt": iso(0.1)}
with_comments([started]); assert loc(2) == "stale-session", "live cloud session"
with_comments([started, {"author": BOT, "body": "RESULT: STUCK x", "createdAt": iso(0.05)}]); assert loc(2) == ""
with_comments([{"author": BOT, "body": "note", "createdAt": iso(0.1)}], comments_cut=True); assert loc(2) == "stale-session", "start line cut away: unknown"
# #5047: a same-file refusal has its own code, on the live path too (refuse_logged) and in the pass reason
import reason, journal_events as JE
_fp, _sn, _ld = R.fresh_probe, R.stale_session_note, R.doublework.log_double; R.stale_session_note = lambda n, w: False; R.doublework.log_double = lambda *a: None
R.fresh_probe = lambda n: R.doublework.overlap_why(n, body("tools/b.py"), [(9, body("tools/b.py"))]); assert R.refuse_logged(3) == "same-file"
R.fresh_probe = lambda n: "a cloud session works on it"; assert R.refuse_logged(3) == "stale-session"
R.fresh_probe = lambda n: ""; assert not R.refuse_logged(3)
R.fresh_probe, R.stale_session_note, R.doublework.log_double = _fp, _sn, _ld
kw = dict(gv={"lanes": 3}, ready=1, skipped=[], disk="", dead="", pause="", pc_busy=False, core_full=False)
assert reason.classify(refused={3: "same-file"}, **kw)["code"] == "SAME-FILE"
assert reason.classify(refused={3: "same-file", 4: "stale-session"}, **{**kw, "ready": 2})["code"] == "STALE-SESSION"
assert JE.PASS_WHY["SAME-FILE"] == "start refused"
print("ok")
