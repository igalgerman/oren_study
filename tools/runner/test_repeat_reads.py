"""#5777: GitHub is not asked again for unchanged data: PR file / commit / comment lists, the open PR list, one auto-resume pass.
Run: python3 tools/runner/test_repeat_reads.py"""
import os, sys, json, re, tempfile, time
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testreg   # #5832: before any runner module
import ghcache as G

R = G.REPO

class Hub:
    """A fake GitHub behind `gh api`: one dict per PR / issue; `seen` = the kinds of the requests made."""
    def __init__(self, n=1):
        self.seen, self.fail = [], set()
        self.prs = {100 + i: {"issue": i, "head": f"{i:040x}", "base": "b" * 40, "updated": "u1", "comments": ["RESULT: DONE"], "commits": 1,
                              "check": "success", "mergeable": True} for i in range(1, n + 1)}
    def pr(self, num):
        p = self.prs[num]
        return {"number": num, "state": "open", "draft": False, "mergeable": p["mergeable"], "body": p.get("body", f"Fixes {R}#{p['issue']}"), "updated_at": p["updated"],
                "created_at": "2026-01-01T00:00:00Z", "comments": len(p["comments"]), "commits": p["commits"], "changed_files": 1, "labels": [],
                "head": {"sha": p["head"], "ref": f"lane/{p['issue']}", "repo": {"full_name": p.get("fork", R)}}, "base": {"ref": "main", "sha": p["base"], "repo": {"full_name": R}}}
    def __call__(self, cmd):
        path = next(x for x in cmd[2:] if x.startswith("repos/"))
        base = path.split("?")[0].split("/", 3)[3]
        kind, got = "?", None
        if base == "pulls":
            kind = "open list, one head" if "head=" in path else "open list"
            got = [self.pr(n) for n in sorted(self.prs, reverse=True) if path.startswith(f"repos/{R}/") and ("head=" not in path or "fork" not in self.prs[n]) and ("head=" not in path or path.split("head=")[1].split("&")[0].endswith(f"/{self.prs[n]['issue']}"))]
        elif m := re.fullmatch(r"pulls/(\d+)", base): kind, got = "PR", self.pr(int(m[1]))
        elif m := re.fullmatch(r"pulls/(\d+)/commits", base):
            p = self.prs[int(m[1])]; kind, got = "commit list", [{"sha": p["head"], "commit": {"committer": {"date": "2026-01-02T00:00:00Z"}, "message": "m"}}] * p["commits"]
        elif re.fullmatch(r"pulls/(\d+)/files", base): kind, got = "file list", [{"filename": "a.py", "additions": 1, "deletions": 0}]
        elif m := re.fullmatch(r"issues/(\d+)", base):
            kind, got = "issue", {"number": int(m[1]), "state": "open", "labels": [], "comments": 1, "updated_at": "i1"}
        elif m := re.fullmatch(r"issues/(\d+)/comments", base):
            num = int(m[1]); kind = "PR comments" if num > 100 else "issue comments"
            got = [{"body": b, "created_at": "2026-01-03T00:00:00Z", "user": {"login": "igalgerman"}} for b in (self.prs[num]["comments"] if num > 100 else ["hi"])]
        elif base == "actions/runs": kind, got = "workflow runs", {"workflow_runs": [{"check_suite_id": 9, "name": "tests"}]}
        elif re.fullmatch(r"commits/[0-9a-f]+/check-runs", base):
            sha = base.split("/")[1]; state = next(p["check"] for p in self.prs.values() if p["head"] == sha)
            kind, got = "check runs", {"check_runs": [{"name": "t", "status": "completed", "conclusion": state, "check_suite": {"id": 9}}]}
        assert got is not None, path
        self.seen.append(kind)
        if kind in self.fail: return 1, "gh: HTTP 500"
        return 0, json.dumps(got)

def fresh():
    """An empty .runs: each block starts with nothing kept."""
    import shutil
    shutil.rmtree(G.RUNS, ignore_errors=True); G.RUNS.mkdir(parents=True)

def gh(hub, *args, now=None):
    cmd = ["gh", *args]
    return G.call(cmd, lambda: hub(cmd), now=now, sleep=lambda s: None)

def view(hub, fields="number,commits,files"):
    rc, out = gh(hub, "pr", "view", "101", "--repo", R, "--json", fields)
    return rc, (json.loads(out) if rc == 0 else out)

def count(hub, kind): return hub.seen.count(kind)

# ---------- file and commit lists: same head and base = no request ----------
fresh(); h = Hub()
first = view(h); again = view(h)
assert first == again and first[0] == 0 and first[1]["files"][0]["path"] == "a.py" and len(first[1]["commits"]) == 1, (first, again)
assert count(h, "commit list") == 1 and count(h, "file list") == 1, h.seen
h.prs[101]["head"] = "c" * 40; view(h)
assert count(h, "commit list") == 2 and count(h, "file list") == 2, ("a new head reads again", h.seen)
h.prs[101]["base"] = "d" * 40; view(h)
assert count(h, "commit list") == 3 and count(h, "file list") == 3, ("a new base reads again", h.seen)
print("ok #5777 file and commit lists are kept while head and base are the same")

# ---------- a failed or incomplete read is never stored ----------
fresh(); h = Hub(); h.fail = {"commit list"}
assert view(h)[0] != 0
h.fail = set(); rc, d = view(h)
assert rc == 0 and len(d["commits"]) == 1 and count(h, "commit list") >= 2, (d, h.seen)
fresh(); h = Hub(); h.prs[101]["commits"] = 0          # GitHub answers an empty list
view(h); h.prs[101]["commits"] = 1; assert len(view(h)[1]["commits"]) == 1, "an empty list is never stored"
fresh(); h = Hub(); h.prs[101]["commits"] = 2
real = h.pr
h.pr = lambda n: {**real(n), "commits": 3}             # the list is shorter than the PR says
view(h); view(h); assert count(h, "commit list") == 2, ("an incomplete list is read again", h.seen)
print("ok #5777 a failed or incomplete read is not stored")

# ---------- merge gates ask GitHub ----------
for gate in (G.merge_reads, G.gate_read):
    fresh(); h = Hub(); view(h, "number,commits,files,comments")
    with gate(): view(h, "number,commits,files,comments")
    assert count(h, "commit list") == 2 and count(h, "file list") == 2 and count(h, "PR comments") == 2, (gate.__name__, h.seen)
fresh(); h = Hub(); view(h); G._TICK.nomemo = True
try: view(h)
finally: G._TICK.nomemo = False
assert count(h, "commit list") == 2, ("a step that reads live", h.seen)
print("ok #5777 merge gates and live steps ask GitHub")

# ---------- comments: kept while the count and updatedAt are the same, never longer than COMMENTS_KEEP ----------
fresh(); h = Hub(); view(h, "comments"); view(h, "comments"); assert count(h, "PR comments") == 1, h.seen
h.prs[101]["comments"].append("VERDICT: PASS"); h.prs[101]["updated"] = "u2"
assert len(view(h, "comments")[1]["comments"]) == 2 and count(h, "PR comments") == 2, h.seen
for f in (G.RUNS / "gh_lists").glob("*.json"):
    d = json.loads(f.read_text()); d["ts"] -= G.COMMENTS_KEEP + 1; f.write_text(json.dumps(d))
view(h, "comments"); assert count(h, "PR comments") == 3, ("an edited comment is seen after COMMENTS_KEEP", h.seen)
for _ in range(2): gh(h, "issue", "view", "1", "--repo", R, "--json", "comments")
assert count(h, "issue comments") == 1, h.seen
print("ok #5777 comment lists are kept while unchanged")

# ---------- the open PR list: one copy for all readers ----------
LIST = ("api", f"repos/{R}/pulls?state=open&per_page=100&page=1&sort=created&direction=desc")
NOW = time.time()
fresh(); h = Hub()
a = gh(h, *LIST, now=NOW); b = gh(h, *LIST, now=NOW + 10)
assert a == b and count(h, "open list") == 1, ("two readers, one request", h.seen)
G.memo_clear(); gh(h, *LIST, now=NOW + G.OPEN_LIST_S + 1); assert count(h, "open list") == 2, ("the copy ends", h.seen)
fresh(); h = Hub(); gh(h, *LIST); gh(h, "api", f"repos/{R}/pulls?state=open&head=o:lane/1&per_page=100&page=1")
assert count(h, "open list") == 1 and count(h, "open list, one head") == 1, ("a different request makes its own", h.seen)
for gate in (G.merge_reads, G.gate_read):
    fresh(); h = Hub(); gh(h, *LIST)
    with gate(): gh(h, *LIST)
    assert count(h, "open list") == 2, (gate.__name__, h.seen)
for write in (["gh", "pr", "create", "--repo", R], ["gh", "pr", "edit", "101", "--repo", R], ["gh", "issue", "edit", "101", "--repo", R],
              ["gh", "api", "-X", "POST", f"repos/{R}/issues/101/labels", "-f", "labels[]=x"]):
    fresh(); h = Hub(); gh(h, *LIST); G._mark_write(write); gh(h, *LIST)
    assert count(h, "open list") == 2, ("a read right after our own write", write, h.seen)
fresh(); h = Hub(); gh(h, *LIST); G._mark_write(["gh", "issue", "edit", "7", "--repo", R]); gh(h, *LIST)
assert count(h, "open list") == 1, ("a write on a plain issue changes no PR list", h.seen)
fresh(); h = Hub(); h.fail = {"open list"}; assert gh(h, *LIST)[0] != 0
h.fail = set(); assert json.loads(gh(h, *LIST)[1]), "a failed read is not stored"
fresh(); h = Hub(101); gh(h, *LIST); gh(h, *LIST)
assert count(h, "open list") == 2, ("a page of a longer list is not shared", h.seen)
print("ok #5777 the open PR list is shared")

# ---------- the log names the variant ----------
fresh(); h = Hub(); gh(h, *LIST); gh(h, *LIST)
log = (G.RUNS / "gh_prlist.log").read_text().splitlines()
assert [l.split()[1] for l in log] == ["github", "shared"] and all(LIST[1] in l for l in log), log
print("ok #5777 the log names the open PR list variant")

# ---------- one auto-resume pass, through the runner's real look-up ----------
import runner as RN
TASKS = 12
def one_pass(hub):
    """auto_resume over TASKS blocked tasks -> {issue: step}."""
    issues = [{"number": i, "labels": ["blocked"], "title": "t", "body": ""} for i in range(1, TASKS + 1)]
    for i in issues:
        for f in ("resume", "resumes", "resume_sha", "resume_verdict"): RN._resume_file(i["number"], f).unlink(missing_ok=True)
    hub.seen.clear()
    with G.pass_memo(): return dict(RN.auto_resume(issues, RN.resume_lookup, lambda *a, **k: None, lambda *a: None, lambda *a: None))

def age_shared_list():
    """The next pass is minutes later: the 25 s copy of the open list is over."""
    for f in (G.RUNS / "gh_lists").glob("open-*.json"): f.unlink()

fresh(); hub = Hub(TASKS)
RN.run = lambda cmd, *a, **k: G.call(c := list(map(str, cmd)), lambda: hub(c), sleep=lambda s: None) if cmd[0] == "gh" else (1, "")
steps = one_pass(hub); before = sorted(hub.seen)
assert steps == {i: "review" for i in range(1, TASKS + 1)}, steps
age_shared_list()
assert one_pass(hub) == steps, "unchanged tasks are resumed as before"
after = {k: hub.seen.count(k) for k in sorted(set(hub.seen))}
assert after == {"open list": 2, "PR": TASKS, "check runs": TASKS, "issue": TASKS}, after
print(f"ok #5777 auto-resume, {TASKS} unchanged tasks: {len(hub.seen)} requests {after}")

# ---------- a new head, comment or check result: resumed as before ----------
p = hub.prs[101]
p["head"] = "e" * 40; p["updated"] = "u2"; age_shared_list()
assert one_pass(hub)[1] == "review" and count(hub, "commit list") == 1 and RN.take_resume_sha(1) == "e" * 40, hub.seen
p["comments"].append(f"VERDICT: PASS (head {'e' * 40})"); p["updated"] = "u3"; age_shared_list()
assert one_pass(hub)[1] == "merge" and count(hub, "PR comments") == 1, hub.seen
def nothing_kept_pass():
    """The same pass with nothing kept: what the old code, which read everything, decides."""
    fresh()
    return one_pass(hub), RN.resume_lookup(1)

p["check"] = "failure"; age_shared_list()
got = one_pass(hub)
assert count(hub, "check runs") == TASKS and count(hub, "commit list") == 0, hub.seen
info = RN.resume_lookup(1)
assert info["ci_red"], info
assert nothing_kept_pass() == (got, info), ("a new check result: as before", got, info)
p["check"] = "success"; p["mergeable"] = False; age_shared_list()
assert one_pass(hub)[1] == "resolve", "a new conflict is seen"
print("ok #5777 a new head, comment, check result or conflict is seen")

# ---------- a fork's PR with the branch name lane/<n> is never the task's PR ----------
for fork in ("stranger/oren_study", None):      # None: the fork was deleted, so the list cannot say whose head it is
    fresh(); hub = Hub(1)
    hub.prs[200] = {**hub.prs[101], "head": "f" * 40, "fork": fork, "body": ""}
    with G.pass_memo(): got = RN.remote.find_pr_repo(1, RN.run, repo=R)[0]
    assert got and got["number"] == 101, ("the genuine PR, not the newer fork PR", fork, got)
    del hub.prs[101]; fresh()
    with G.pass_memo(): got = RN.remote.find_pr_repo(1, RN.run, repo=R)[0]
    assert got is None, ("a fork PR alone is no PR of the task", fork, got)
print("ok #5777 a fork PR with the same branch name is not taken")
