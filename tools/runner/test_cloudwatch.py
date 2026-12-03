"""#860 cloud-watch: the GitHub-only watchdog checks in GitHub Actions. Run: python3 tools/runner/test_cloudwatch.py
Fake gh only (never the real one). Covers: a dirty PR with a review PASS is listed ONCE; a due 'Due:' line gets ONE comment; a stuck issue
gets ONE alarm per stuck episode (again after an update); the PC relays each run's notes once and skips a check a real run did in the
last 15 min; config cloud_watch off; the job is gated on the repo variable; the workflow parses (text only: CI has no PyYAML)."""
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
    """A fake GitHub: issues, PRs, comments per number. Records every write; a write moves the issue's updatedAt (as GitHub does)."""
    def __init__(self, issues=(), prs=(), comments=None, t=None):
        self.issues, self.prs, self.writes, self.t = list(issues), list(prs), [], t or now
        self.comments = {k: [c if isinstance(c, dict) else self.c(c) for c in v] for k, v in (comments or {}).items()}
    def c(self, body, who="github-actions"): return {"body": body, "author": {"login": who}, "createdAt": iso(self.t)}
    def touch(self, n):
        for i in self.issues:
            if str(i["number"]) == str(n): i["updatedAt"] = iso(self.t)
    def gh(self, *a, input=None):
        if a[:2] == ("issue", "list"): return 0, json.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in self.issues])
        if a[:2] == ("pr", "list"): return 0, json.dumps(self.prs)
        if a[:2] == ("issue", "view"):
            i = next((i for i in self.issues if str(i["number"]) == a[2]), {})
            return 0, json.dumps({"comments": self.comments.get(a[2], []), "updatedAt": i.get("updatedAt")})
        if a[:2] in (("issue", "comment"), ("pr", "comment")):
            self.writes.append(a); self.comments.setdefault(a[2], []).append(self.c(a[a.index("--body") + 1])); self.touch(a[2]); return 0, ""
        if a[:2] == ("issue", "edit"): self.writes.append(a); self.touch(a[2]); return 0, ""
        return 0, "[]"
    def api(self, path, *rest):
        m = re.search(r"issues/(\d+)/comments", path)
        return 0, json.dumps([{"body": c["body"], "user": {"login": "igalgerman"}, "created_at": "2026-11-28T10:00:00Z"} for c in self.comments.get(m[1], [])] if m else [])
    def only(self, kind): return [w for w in self.writes if w[:2] == kind]

def issue(n, body="", labels=("ready-for-agent",), title=None, updated=now - 3600):
    return {"number": n, "title": title or f"t{n}", "state": "OPEN", "labels": list(labels), "body": body,
            "createdAt": iso(updated), "updatedAt": iso(updated)}

def pr(num, branch, verdict=None, head="a1", dirty=True):
    return {"number": num, "headRefName": branch, "headRefOid": head, "mergeable": "CONFLICTING" if dirty else "MERGEABLE",
            "mergeStateStatus": "DIRTY" if dirty else "CLEAN", "autoMergeRequest": None, "isDraft": False, "body": "",
            "title": f"pr{num}", "comments": [{"body": f"review\n\nVERDICT: {verdict}"}] if verdict else []}

def run(w, t=None, **k):
    w.t = t or now
    return CW.run(gh=w.gh, api=w.api, now=w.t, log=lambda s: None, **k)

# 1) a dirty PR with a review PASS -> listed once (one comment on the PR); a second run adds nothing; no session is started
w = World(prs=[pr(7, "lane/50", "PASS"), pr(8, "lane/51", "FIX x"), pr(9, "lane/52", "PASS", dirty=False)], issues=[issue(50), issue(51), issue(52)])
out = run(w)
cs = w.only(("pr", "comment"))
assert len(cs) == 1 and cs[0][2] == "7" and "cloud-watch:conflict a1" in cs[0][cs[0].index("--body") + 1], cs
assert out["conflicts"] == [7], out
w.prs[0]["comments"].append(w.c(cs[0][cs[0].index("--body") + 1]))              # GitHub now holds the marker
w.writes.clear()
w.prs[0]["comments"][-1]["author"]["login"] = "someone"                        # #800: a marker by an untrusted author does not count
assert run(w)["conflicts"] == [7]
w.prs[0]["comments"][-1]["author"]["login"] = "github-actions"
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

# 3) a leftover issue (no live state, 6 h+) -> ONE alarm comment + needs-orchestrator + ONE TELL line; not again; a ready issue is not stuck
w = World(issues=[issue(300, labels=(), updated=now - 7 * 3600), issue(301, updated=now - 9 * 3600), issue(302, labels=(), updated=now - 3600)])
lines = []
assert CW.run(gh=w.gh, api=w.api, now=now, log=lines.append)["stuck"] == [300]
assert [x[2] for x in w.only(("issue", "comment"))] == ["300"] and any("needs-orchestrator" in x for x in w.only(("issue", "edit"))[0])
tl = [l for l in lines if l.startswith(CW.TELL)]
assert len(tl) == 1 and "STUCK ISSUES" in tl[0] and "#300 (7 h" in tl[0] and lines[-1] == CW.RAN, lines
w.writes.clear()
assert run(w)["stuck"] == [] and not w.writes
# same episode: 6 h later nobody touched it (updatedAt = our own alarm) -> still silent
w.issues = w.issues[:1]                                                         # only #300 from here on
assert run(w, t=now + 7 * 3600)["stuck"] == [] and not w.writes, "one alarm per episode"
# #280: it was touched after the alarm (live in between), then stuck again 6 h+ -> alarmed again
w.issues[0]["updatedAt"] = iso(now + 8 * 3600)
assert run(w, t=now + 15 * 3600)["stuck"] == [300], "a re-stuck issue is alarmed again"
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

# 6) the PC: sync() relays each run's TELL lines ONCE and is fresh only for a run that did the checks (RAN) in the last 15 min
class Runs:
    def __init__(self, runs): self.runs, self.views = runs, []         # runs: [(id, finished at, log text)]
    def gh(self, *a, input=None):
        if a[:2] == ("run", "list"): return 0, json.dumps([{"databaseId": i, "updatedAt": iso(t)} for i, t, _ in self.runs])
        if a[:2] == ("run", "view"): self.views.append(a[2]); return 0, next(l for i, t, l in self.runs if str(i) == a[2])
        return 1, "?"
did = lambda *tells: "\n".join([f"watch\tRun the checks\t2026-11-28T15:59:00Z {CW.TELL}{t}" for t in tells] + [f"watch\tRun the checks\tx {CW.RAN}"])
r, told, st = Runs([(11, now - 14 * 60, did("DUE REACHED (#241): #240 t (Due: x). Do what it says now.")), (10, now - 25 * 60, did("PARKED (watchdog, #282): #401 back"))]), [], {}
assert CW.sync(r.gh, told.append, now, st, on=True)
assert len(told) == 2 and told[0].startswith("PARKED") and told[1].startswith("DUE REACHED (#241): #240"), told
assert CW.sync(r.gh, told.append, now + 60, st, on=True) and len(told) == 2 and r.views == ["10", "11"], "each run's notes once, each log read once"
assert not CW.sync(Runs([(12, now - 16 * 60, did())]).gh, told.append, now, {}, on=True), "older than 15 min: the PC runs the checks"
assert not CW.sync(Runs([(13, now - 60, "watch\tcloud_watch = false: nothing to do")]).gh, told.append, now, {}, on=True), \
    "a run that did nothing (config off on main) is not fresh"
assert not CW.sync(Runs([]).gh, told.append, now, {}, on=True)
assert not CW.sync(r.gh, told.append, now, {}, on=False), "cloud_watch = false: the PC runs everything"
assert not CW.sync(lambda *a, **k: (1, "boom"), told.append, now, {}, on=True), "gh error: the PC runs the check"
old_runs = Runs([(14, now - 2 * 3600, did("x"))]); told = []
assert not CW.sync(old_runs.gh, told.append, now, {}, on=True) and told == [] and old_runs.views == [], "older than an hour: not relayed"
assert re.search(r"(?m)^cloud_watch = true\b", (ROOT / "tools/runner/config.toml").read_text(encoding="utf-8")), "on since the owner chose option 1 (#1741)"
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
w = World(issues=[issue(300, labels=(), updated=now - 7 * 3600)]); told, st = [], {}
assert ST.tick(w.gh, told.append, lambda s: None, now=now, questions=lambda: [], st=st, alarm=False) == [] and told == []
assert st["alarmed"] == [300], "alarm=False still keeps the memory: a later cloud gap does not alarm the same issue again"
assert ST.tick(w.gh, told.append, lambda s: None, now=now + 700, questions=lambda: [], st=st) == [] and told == []
w = World(issues=[issue(303, labels=(), updated=now - 7 * 3600)])               # st={"at": 0}: an empty st would load .runs/stuck.json
assert ST.tick(w.gh, told.append, lambda s: None, now=now + 1400, questions=lambda: [], st={"at": 0}) != [] and told, "default: STUCK alarm as before"
# the PC with cloud_watch on claims the same GitHub marker: an episode cloud-watch alarmed is not alarmed again by the PC
w = World(issues=[issue(300, labels=(), updated=now - 7 * 3600)])
run(w); w.writes.clear(); told = []
claim = lambda n, h, m: CW.claim_stuck(w.gh, n, h, m)
assert ST.tick(w.gh, told.append, lambda s: None, now=now + 7 * 3600, questions=lambda: [], st={"at": 0}, claim=claim) == [] and told == [] and not w.writes
w = World(issues=[issue(301, labels=(), updated=now - 7 * 3600)]); told = []
assert ST.tick(w.gh, told.append, lambda s: None, now=now, questions=lambda: [], st={"at": 0}, claim=lambda n, h, m: CW.claim_stuck(w.gh, n, h, m)) and told
assert CW.STUCK_MARK in w.comments["301"][0]["body"], "the PC leaves the marker, so cloud-watch stays silent"

# 7b) #1741 guard: a private repo bills Actions minutes -> cloud-watch does nothing and alarms (TELL, relayed by the PC); public/unknown runs
vis = lambda private: (lambda *a: (0, json.dumps({"private": private})))
assert CW.repo_private(vis(True)) is True and CW.repo_private(vis(False)) is False
assert CW.repo_private(lambda *a: (1, "boom")) is None and CW.repo_private(lambda *a: (0, "not json")) is None
lines = []
assert CW.main(api=vis(True), log=lines.append, runner=lambda: 1 / 0) == 0, "private: the checks never run"
assert len(lines) == 1 and lines[0].startswith(CW.TELL) and "private" in lines[0] and CW.RAN not in lines[0], lines
lines = []
assert CW.main(api=vis(False), log=lines.append, runner=lambda: {"ok": 1}) == 0 and not any(CW.TELL in l for l in lines), "public: runs"
assert CW.main(api=lambda *a: (1, "x"), log=lambda l: None, runner=lambda: {"ok": 1}) == 0, "visibility unreadable: runs (never blocks on a read error)"

# 8) the workflow (read as text: the CI job has no PyYAML): schedule every 10 min + dispatch, least permissions, runs cloudwatch.py,
#    a short timeout, and the job is gated on the repo variable CLOUD_WATCH (money, KEEP: unset = skipped, nothing billed)
wf = (ROOT / ".github/workflows/cloud-watch.yml").read_text(encoding="utf-8")
assert re.search(r"(?m)^on:\n  schedule:\n    - cron: '\*/10 \* \* \* \*'\n  workflow_dispatch:", wf), "schedule + dispatch"
assert re.search(r"(?m)^  cancel-in-progress: false$", wf)
assert re.search(r"(?m)^permissions:\n  contents: read\n  issues: write\n  pull-requests: write\n  actions: read\n(?!  )", wf), "least permissions"
job = wf[wf.index("\n  watch:\n"):]
assert re.search(r"(?m)^    if: vars\.CLOUD_WATCH == 'true'$", job), "the job runs only when the owner set CLOUD_WATCH"
assert int(re.search(r"(?m)^    timeout-minutes: (\d+)$", job)[1]) <= 5
assert "python3 tools/runner/cloudwatch.py" in job and "actions/checkout" in job
assert not re.search(r"herdr|hc\.exe|\.runs|pip install|yaml", job)
print("cloudwatch tests OK")
