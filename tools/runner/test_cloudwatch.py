"""#860 cloud-watch: the GitHub-only watchdog checks in GitHub Actions. Run: python3 tools/runner/test_cloudwatch.py
Fake gh only (never the real one). Covers: a dirty PR with a review PASS is listed ONCE; a due 'Due:' line gets ONE comment; a stuck issue
gets ONE alarm; the PC skips a check cloud-watch ran in the last 15 min; config cloud_watch off; the workflow parses."""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import json, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import trust
_login = trust.login            # fixtures have no author: default to the owner (test_trust.py covers the real rules)
trust.login = lambda c: _login(c) or ("igalgerman" if isinstance(c, dict) else "")
import cloudwatch as CW
import due as D
import stuck as ST

ROOT = Path(__file__).resolve().parents[2]
local = lambda s: time.mktime(time.strptime(s, "%Y-%m-%d %H:%M"))
now = local("2026-11-28 18:00")
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))

class World:
    """A fake GitHub: issues, PRs, comments per number. Records every write."""
    def __init__(self, issues=(), prs=(), comments=None):
        self.issues, self.prs, self.comments, self.writes = list(issues), list(prs), comments or {}, []
    def gh(self, *a, input=None):
        if a[:2] == ("issue", "list"): return 0, json.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in self.issues])
        if a[:2] == ("pr", "list"): return 0, json.dumps(self.prs)
        if a[:2] == ("issue", "view"): return 0, json.dumps({"comments": [{"body": b} for b in self.comments.get(a[2], [])]})
        if a[:2] in (("issue", "comment"), ("pr", "comment")):
            self.writes.append(a); self.comments.setdefault(a[2], []).append(a[a.index("--body") + 1]); return 0, ""
        if a[:2] == ("issue", "edit"): self.writes.append(a); return 0, ""
        return 0, "[]"
    def api(self, path, *rest):
        m = re.search(r"issues/(\d+)/comments", path)
        return 0, json.dumps([{"body": b, "user": {"login": "igalgerman"}, "created_at": "2026-11-28T10:00:00Z"} for b in self.comments.get(m[1], [])] if m else [])
    def only(self, kind): return [w for w in self.writes if w[:2] == kind]

def issue(n, body="", labels=("ready-for-agent",), title=None, updated=now - 3600):
    return {"number": n, "title": title or f"t{n}", "state": "OPEN", "labels": list(labels), "body": body,
            "createdAt": iso(updated), "updatedAt": iso(updated)}

def pr(num, branch, verdict=None, head="a1", dirty=True):
    return {"number": num, "headRefName": branch, "headRefOid": head, "mergeable": "CONFLICTING" if dirty else "MERGEABLE",
            "mergeStateStatus": "DIRTY" if dirty else "CLEAN", "autoMergeRequest": None, "isDraft": False, "body": "",
            "title": f"pr{num}", "comments": [{"body": f"review\n\nVERDICT: {verdict}"}] if verdict else []}

def run(w, **k): return CW.run(gh=w.gh, api=w.api, now=now, log=lambda s: None, **k)

# 1) a dirty PR with a review PASS -> listed once (one comment on the PR); a second run adds nothing; no session is started
w = World(prs=[pr(7, "lane/50", "PASS"), pr(8, "lane/51", "FIX x"), pr(9, "lane/52", "PASS", dirty=False)], issues=[issue(50), issue(51), issue(52)])
out = run(w)
cs = w.only(("pr", "comment"))
assert len(cs) == 1 and cs[0][2] == "7" and "cloud-watch:conflict a1" in cs[0][cs[0].index("--body") + 1], cs
assert out["conflicts"] == [7], out
w.prs[0]["comments"].append({"body": cs[0][cs[0].index("--body") + 1]})        # GitHub now holds the marker
w.writes.clear()
assert run(w)["conflicts"] == [] and not w.only(("pr", "comment")), "a PR already listed for this head must not be listed again"
w.prs[0]["headRefOid"] = "b2"                                                    # main moved again: a new head is listed again
assert run(w)["conflicts"] == [7]

# 2) a due 'Due:' line -> ONE comment; a second run (the comment is on GitHub) -> none; an `owner` issue is left to the PC (its popup)
w = World(issues=[issue(240, "Due: 2026-11-28 17:30"), issue(241, "Due: 2026-11-28 19:00"), issue(242, "Due: 2026-11-28 17:00", labels=("owner",))])
assert run(w)["due"] == [240], "only the plain due issue"
dc = [x for x in w.only(("issue", "comment")) if x[2] == "240"]
assert len(dc) == 1 and "Due reached (2026-11-28 17:30)" in dc[0][dc[0].index("--body") + 1]
assert not [x for x in w.writes if x[2] in ("241", "242")]
w.writes.clear()
assert run(w)["due"] == [] and not w.only(("issue", "comment")), "fires once"

# 3) a leftover issue (no live state, 6 h+) -> ONE alarm comment + needs-orchestrator; not again; a ready issue is not stuck
w = World(issues=[issue(300, labels=(), updated=now - 7 * 3600), issue(301, updated=now - 9 * 3600), issue(302, labels=(), updated=now - 3600)])
assert run(w)["stuck"] == [300]
assert [x[2] for x in w.only(("issue", "comment"))] == ["300"] and any("needs-orchestrator" in x for x in w.only(("issue", "edit"))[0])
w.writes.clear()
assert run(w)["stuck"] == [] and not w.writes
# an issue waiting for an open owner question is not stuck (read from the pinned 'Questions for the owner' issue)
q = issue(900, title="Questions for the owner", labels=("manual",))
w = World(issues=[q, issue(310, labels=("later",), updated=now - 9 * 3600)],
          comments={"900": ["**שאלה:** x?\n\n**#310**\n<!-- owner-q:0123456789ab -->"]})
assert run(w)["stuck"] == [], "an open owner question is a live state"

# 4) a closed batch with an open member -> the member is ready-for-agent again (parked.py run through cloud-watch, once)
b = {**issue(400, title="Batch: x (#401)", labels=()), "state": "CLOSED"}
w = World(issues=[b, issue(401, labels=())])
run(w)
assert [x for x in w.only(("issue", "edit")) if x[2] == "401" and "ready-for-agent" in x], w.writes

# 5) gh unreadable -> nothing is done and the run says so
bad = World(); bad.gh = lambda *a, input=None: (1, "boom")
assert CW.run(gh=bad.gh, api=bad.api, now=now, log=lambda s: None) is None

# 6) the PC watchdog skips a check cloud-watch ran in the last 15 min (latest successful workflow run), config cloud_watch = false never skips
def runs(t): return lambda *a, **k: (0, json.dumps([{"updatedAt": iso(t)}] if t else []))
assert CW.fresh(runs(now - 14 * 60), now, enabled=True)
assert not CW.fresh(runs(now - 16 * 60), now, enabled=True)
assert not CW.fresh(runs(None), now, enabled=True)
assert not CW.fresh(runs(now - 60), now, enabled=False), "cloud_watch = false: the PC runs everything"
assert not CW.fresh(lambda *a, **k: (1, "boom"), now, enabled=True), "gh error: the PC runs the check"
assert "cloud_watch" in (ROOT / "tools/runner/config.toml").read_text(encoding="utf-8")
assert CW.enabled({"cloud_watch": True}) and not CW.enabled({"cloud_watch": False}) and not CW.enabled({})

# 7) the PC-side checks honour the skip: due runs only `owner` issues, stuck stays quiet (no alarm), parked keeps only its alarms
w = World(issues=[issue(240, "Due: 2026-11-28 17:30"), issue(242, "Due: 2026-11-28 17:00", labels=("owner",))])
told, asked = [], []
assert D.tick(w.gh, told.append, lambda s: None, now=now, ask=lambda a, b_: asked.append(a), st={}, scope="owner") == [242] and asked == ["#242"]
w = World(issues=[issue(240, "Due: 2026-11-28 17:30"), issue(242, "Due: 2026-11-28 17:00", labels=("owner",))])
assert D.tick(w.gh, told.append, lambda s: None, now=now, ask=lambda *a: None, st={}, scope="plain") == [240]
assert D.tick(w.gh, told.append, lambda s: None, now=now, ask=lambda *a: None, st={}) is not None   # default: both, as before

b = {**issue(400, title="Batch: x (#401)", labels=()), "state": "CLOSED"}
w = World(issues=[b, issue(401, labels=())])
import parked as PK
assert PK.tick(w.gh, lambda s: None, lambda s: None, now=now, questions=lambda: set(), st={}, api=w.api, act=False) == [] and not w.writes, "parked act=False: no action"
assert PK.tick(w.gh, lambda s: None, lambda s: None, now=now, questions=lambda: set(), st={}, api=w.api) and w.writes, "default: acts as before"
w = World(issues=[issue(300, labels=(), updated=now - 7 * 3600)]); told = []
assert ST.tick(w.gh, told.append, lambda s: None, now=now, questions=lambda: [], st={}, alarm=False) == [] and told == []
assert ST.tick(w.gh, told.append, lambda s: None, now=now + 700, questions=lambda: [], st={}) != [] and told, "default: STUCK alarm as before"

# 8) the workflow parses: schedule every 10 min + dispatch, least permissions, runs cloudwatch.py, a short timeout
import yaml
wf = yaml.safe_load((ROOT / ".github/workflows/cloud-watch.yml").read_text(encoding="utf-8"))
on = wf.get("on", wf.get(True))
assert on["schedule"] == [{"cron": "*/10 * * * *"}] and "workflow_dispatch" in on, on
assert wf["concurrency"]["cancel-in-progress"] is False
job = wf["jobs"]["watch"]
assert job["timeout-minutes"] <= 5
steps = " ".join(str(s.get("run", "")) + str(s.get("uses", "")) for s in job["steps"])
assert "tools/runner/cloudwatch.py" in steps and "checkout" in steps
assert not re.search(r"herdr|hc\.exe|\.runs", steps)
assert wf["permissions"] == {"contents": "read", "issues": "write", "pull-requests": "write", "actions": "read"}, wf["permissions"]
print("cloudwatch tests OK")
