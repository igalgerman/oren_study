# #5832: one command adds a project; the factory files, starts and merges its tasks: python3 tools/runner/test_add_project.py
import os, shutil, tempfile
from pathlib import Path
import sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import testreg
ROOT = Path(__file__).resolve().parents[2]
TMP = Path(tempfile.mkdtemp(prefix="addproj-"))
REG = TMP / "projects.toml"; shutil.copy(testreg.REG, REG)                     # the real registry without added projects, a throw-away copy
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
os.environ["PROJECTS_TOML"] = str(REG)
os.environ.pop("PROJECTS_LOCAL_TOML", None)
import contextlib, io, json, re, subprocess, sys
sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / "tools" / "runner"))
import add_project as A, file as F, projects as P, repos, remote as r

INFRA, NEW = repos.INFRA, "acme/tally"
BEFORE = REG.read_bytes()

class GH:
    """A fake GitHub behind `file.gh`: repos with a push right, labels per repo, issues with labels. Refuses what GitHub refuses."""
    def __init__(self):
        self.repos = {INFRA: True, NEW: True, "acme/readonly": False}
        self.labels = {INFRA: {"pack"}, NEW: {"bug"}}
        self.issues, self.writes, self.fail_label = [], [], ""
        self.branch, self.apps = "main", None          # apps = the answer of user/installations (None = refused, as for an App token)
    def __call__(self, args, **kw):
        assert args[0] == "api", args
        method = args[args.index("-X") + 1] if "-X" in args else "GET"
        path = next(a for a in args[1:] if a.startswith(("repos/", "user/")))
        fields = [args[i + 1] for i, a in enumerate(args) if a == "-f"]
        rc, out = self.answer(method, path, fields)
        if method != "GET": self.writes.append((method, path, fields))
        return subprocess.CompletedProcess(args, rc, json.dumps(out), "" if not rc else "HTTP 404")
    def answer(self, method, path, fields):
        if path.startswith("user/installations?"): return (1, {}) if self.apps is None else (0, {"installations": self.apps})
        if path.startswith("user/installations/"): return 0, {"total_count": 1, "repositories": [{"full_name": "acme/other"}]}
        m = re.match(r"repos/([^/]+/[^/?]+)(.*)", path); repo, rest = m[1], m[2]
        if repo not in self.repos: return 1, {}
        if not rest: return 0, {"private": True, "default_branch": self.branch, "permissions": {"push": self.repos[repo]}}
        if rest == "/labels" and method == "POST":
            name = next(f[5:] for f in fields if f.startswith("name="))
            if name == self.fail_label or name in self.labels.get(repo, set()) or not any(f.startswith("color=") for f in fields): return 1, {}
            self.labels.setdefault(repo, set()).add(name); return 0, {"name": name}
        if rest.startswith("/labels/"):
            name = rest[len("/labels/"):]
            if name not in self.labels.get(repo, set()): return 1, {}
            if method == "DELETE": self.labels[repo].discard(name)
            return 0, {"name": name}
        if rest.startswith("/issues?"):
            q = dict(x.split("=", 1) for x in rest.split("?")[1].split("&"))
            return 0, [i for i in self.issues if i["repo"] == repo and q.get("labels", "") in i["labels"] + [""] and q.get("state") in ("all", i["state"])]
        return 1, {}

gh = F.gh = GH()
def cli(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try: rc = A.main(list(args))
        except SystemExit as e: rc = e.code
    return rc, out.getvalue()
ADD = ("tally", NEW, "--test", "npm test", "--checkout", str(TMP / "tally"))
(TMP / "tally").mkdir()

# ---- --check: says what it would do, writes nothing
rc, out = cli(*ADD, "--check")
assert rc == 0 and "would" in out and "[project.tally]" in out and "project:tally" in out, (rc, out)
assert REG.read_bytes() == BEFORE and not gh.writes, gh.writes
assert cli(*ADD, "--force")[0] == 2 and REG.read_bytes() == BEFORE, "an unknown flag is refused"
print("ok #5832 --check is a dry run")

# ---- refusals change nothing
for bad, why in ((("tally", "acme/nothing"), "access"), (("tally", "acme/readonly"), "access"), (("game", NEW), "exists"), (("Bad Name", NEW), "name"),
                 (("tally", "not-a-repo"), "owner/name"), (("tally", NEW, "--path", "tools/x/"), "path"),
                 *(((("tally", x), "registered") for x in {INFRA, repos.GAME or INFRA, P.repo_for("game"), INFRA.upper()}))):
    rc, out = cli(*bad)
    assert rc != 0 and why in out and REG.read_bytes() == BEFORE and not gh.writes, (bad, rc, out)
rc, out = cli("tally", "acme/nothing")
assert "OWNER (yes/no)" in out and "acme/nothing" in out, "the owner's access step is one yes/no line: " + out
gh.fail_label = "pack"
rc, out = cli(*ADD)
assert rc != 0 and REG.read_bytes() == BEFORE and "project:tally" not in gh.labels[INFRA] | gh.labels[NEW], ("a half-made project is taken back", out)
gh.fail_label = ""; gh.writes.clear(); gh.branch = "master"
rc, out = cli(*ADD)
assert rc == 2 and "master" in out and REG.read_bytes() == BEFORE and not gh.writes, ("the prompts work on main only", out)
gh.branch = "main"
clones, real_run = [], A.utf8run.run
A.utf8run.run = lambda cmd, **k: clones.append(cmd) or subprocess.CompletedProcess(cmd, 128, "", "no")
rc, out = cli("tally", NEW, "--checkout", str(TMP / "nowhere"))
A.utf8run.run = real_run
assert rc == 1 and clones and REG.read_bytes() == BEFORE and "project:tally" not in gh.labels[INFRA] | gh.labels[NEW], ("a failed clone is a failed add", rc, out)
gh.writes.clear()
app = lambda sel, who="acme": [{"id": 1, "app_slug": "claude", "account": {"login": who}, "repository_selection": sel}]
for apps, want in ((None, None), (app("all"), True), (app("selected"), False), (app("all", "someone"), False), ([], False)):
    gh.apps = apps; assert A.app_on(NEW) is want, (apps, want)
print("ok #5832 refusals and a failed label leave nothing behind")

# ---- the one command: registry, labels, access, path, test
rc, out = cli(*ADD)
assert rc == 0, out
p = P.get("tally")
assert p["repo"] == NEW and p["paths"] == ["tally/"] and p["test"] == "npm test" and p["labels"] == ["pack", "project:tally"] and p["private"] is True, p
assert P.checkout("tally") == str(TMP / "tally")
assert "project:tally" in gh.labels[INFRA] and {"project:tally", "pack"} <= gh.labels[NEW], gh.labels
assert "OWNER (yes/no)" in out, "the App is missing on the repo: the owner's step: " + out
assert P.project_for_path("tally/a.py") == ("tally", "") and P.project_for_path("tools/file.py") == ("infra", "")
assert cli(*ADD)[0] != 0, "a second add is refused"
now, labels = REG.read_bytes(), json.dumps({k: sorted(v) for k, v in gh.labels.items()})
for same in (NEW, NEW.upper()):
    rc, out = cli("tally2", same)
    assert rc == 2 and "registered" in out and REG.read_bytes() == now and json.dumps({k: sorted(v) for k, v in gh.labels.items()}) == labels, ("a second project on one repo", rc, out)
assert repos.route(["project:tally"]) == NEW, "the first project's tasks still go to its repo"
print("ok #5832 one command adds and prepares the project")

# ---- file: the task is filed in the backlog the runner reads, tagged with the project; its PR in the project's repo
def filed(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()): assert F.main(list(args)) == 0
    return json.loads(out.getvalue())
for how in (("--project", "tally"), ("--path", "tally/a.py")):
    d = filed("issue", *how, "--title", "Add a total line", "--body", "## Acceptance\n- [ ] it adds up", "--creator", "owner", "--dry-run")
    assert d["repo"] == INFRA and d["project"] == "tally" and {"project:tally", "pack"} <= set(d["labels"]), d
assert F.plan("pr", "tally", "t", "b", head="lane/7")["repo"] == NEW
assert F.plan("issue", "game", "t", "b")["repo"] == P.repo_for("game"), "game issues as before"
LABELS = d["labels"]
print("ok #5832 the factory files a task for the new project")

# ---- start: the cloud worker starts in the project's checkout, opens the PR there and reports on the backlog issue
assert repos.route(LABELS) == NEW and repos.route(["pack"]) == INFRA
assert repos.both() == [*([INFRA] if not repos.GAME else [INFRA, repos.GAME]), NEW]
assert repos.flip_route(LABELS) is None
cfg = {"main_checkout": str(TMP / "infra"), "game_checkout": str(TMP / "game")}
assert r.checkout_for(NEW, cfg) == (str(TMP / "tally"), str(TMP / "infra"), "")
os.rmdir(TMP / "tally")
assert "no checkout" in r.checkout_for(NEW, cfg)[2]
(TMP / "tally").mkdir()
import runner as RU
RU.HIS_REASON = lambda pr, log=None: ""      # #5299: tested in test_5299_no_merge_card.py
prompt = RU.remote_worker_prompt(7, "pack", labels=LABELS)
for want in (f"--repo {NEW}", f"Fixes {INFRA}#7", "npm test", f"gh issue comment 7 --repo {INFRA}", "lane/7", "RESULT: DONE"):
    assert want in prompt, (want, prompt)
assert "oren2" not in prompt and "build_talents" not in prompt, prompt
assert f"Fixes {INFRA}#7" not in RU.remote_worker_prompt(7, "pack", labels=["pack"]) or repos.GAME, "other tasks as before"
assert "oren2" not in RU.remote_resolve_prompt(7, ["a.py"], "lane/7", repo=NEW) and "game repo" not in RU.remote_resolve_prompt(7, ["a.py"], "lane/7", repo=NEW)
assert RU.project_start_where(LABELS, "local") == "remote" and RU.project_start_where(["pack"], "local") == "local"
assert "LIVE-CHECK:" in prompt and "worker-sheet" not in RU.remote_resolve_prompt(7, ["a.py"], "lane/7", repo=NEW) and "worker-sheet" in RU.remote_resolve_prompt(7, ["a.py"], "lane/7")
print("ok #5832 the factory starts a task of the new project")

# ---- fix round and resume: a new session starts in the project's checkout with the project's repo in its prompt
RU.CFG.update(cfg); r.CFG.update(cfg)
went, DONE, nosleep = [], (lambda: {"state": "done", "line": "RESULT: DONE https://p"}), (lambda s: None)
go = lambda n, t, cwd, **k: went.append((t, cwd)) or {"ok": True}
FIX = "VERDICT: FIX a.py:3 the total is wrong"
fresh = {"full": None, "fresh": lambda: RU.fresh_fix_prompt(7, FIX, "lane/7", "## Acceptance\n- it adds up", [], 9), "narrow": lambda: RU.narrow_brief(7, FIX, "lane/7", 9, "+x")}
with RU.in_repo(NEW):
    for how, f in fresh.items():
        for model in (None, "opus"):
            went.clear()
            assert RU.remote_fix(7, "", FIX, None, go, DONE, nosleep, lambda: 0, br="lane/7", pr=9, model=model, fresh=f) == "RESULT: DONE https://p"
            (text, cwd), = went
            assert cwd == str(TMP / "tally"), (how, cwd)
            for want in (f"in repo {NEW}", "the total is wrong", "lane/7", f"gh issue comment 7 --repo {INFRA}"): assert want in text, (how, want, text)
            assert "build_talents" not in text and "worker-sheet" not in text, (how, text)
    assert "it adds up" in fresh["fresh"]()
    os.rmdir(TMP / "tally"); went.clear()
    res = RU.remote_fix(7, "", FIX, None, go, DONE, nosleep, lambda: 0, br="lane/7", pr=9)
    assert res.startswith("RESULT: STUCK") and "no checkout" in res and not went, res
    (TMP / "tally").mkdir()
went.clear(); RU.remote_fix(7, "", FIX, None, go, DONE, nosleep, lambda: 0, br="lane/7", pr=9)
assert went[0][1] == cfg["main_checkout"] and "build_talents" in went[0][0] and NEW not in went[0][0], "a factory PR as before"
real_where, real_head, RU.head_oid = r.pr_where, RU.head_oid, (lambda pr: "d" * 40)
r.pr_where = lambda n, run=None, state="open", repo=None, merged_since=None: (9, "lane/7", NEW)
went.clear(); said = RU.cloud_job(7, "fix", FIX, start=go, prs_of=lambda n: []); repos.set_pr_repo(None); RU.head_oid = real_head
assert went and went[0][1] == str(TMP / "tally") and NEW in went[0][0], ("a fix round by hand", said, went)
def resume(labels):
    went.clear(); assert RU.remote_resume(7, "pack", False, "", "use cents", None, go, DONE, nosleep, lambda: 0, labels=labels) == "RESULT: DONE https://p"
    return went[0]
text, cwd = resume(LABELS)
assert cwd == str(TMP / "tally") and "task of project tally" in text and f"--repo {NEW}" in text and "use cents" in text, (cwd, text)
text, cwd = resume(["pack"])
assert cwd == cfg["main_checkout"] and "project tally" not in text, "a factory task as before"
src = (ROOT / "tools/runner/runner.py").read_text(encoding="utf-8")
assert 'on_start=save_session, ended=over, labels=issue["labels"])\n            remote_question(res)' in src, "the lane passes the labels to the resume"
print("ok #5832 a fix round and a resume start in the project's repo")

# ---- approver: the PR is judged in its own repo, the issue is read in the backlog
import approver
p = approver.prompt(7, 9, "a" * 40, INFRA, "c0de", pr_repo=NEW)
assert f"gh pr diff 9 --repo {NEW}" in p and f"gh pr comment 9 --repo {NEW}" in p and f"repos/{INFRA}/issues/7" in p, p
assert f"gh pr diff 9 --repo {INFRA}" in approver.prompt(7, 9, "a" * 40, INFRA, "c0de")
seen, real_run = [], RU.run
RU.run = lambda cmd, **k: seen.append(cmd[2]) or (0, '{"changed_files": 0}' if "/files" not in cmd[2] else "[]")
with RU.in_repo(NEW): RU._approver_files_read(9)
RU.run = real_run
assert seen and all(s.startswith(f"repos/{NEW}/pulls/9") for s in seen), seen
assert "pr_repo=_R().cur_repo()" in (Path(RU.__file__).with_name("merge.py")).read_text(encoding="utf-8")      # #5713

# ---- LIVE-CHECK: runs on the project's own fresh main (a real git repo), not in the factory checkout
def git(*a, cwd): subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=cwd, check=True, capture_output=True)
up = TMP / "up"; up.mkdir(); git("init", "-q", "-b", "main", cwd=up); git("commit", "-q", "--allow-empty", "-m", "a", cwd=up)
os.rmdir(TMP / "tally"); git("clone", "-q", str(up), str(TMP / "tally"), cwd=TMP)
(up / "total.txt").write_text("sum line"); git("add", ".", cwd=up); git("commit", "-q", "-m", "b", cwd=up)      # merged after the clone
real_find, real_trust = r.find_pr, RU.trust.ok
merged = subprocess.run(["git", "rev-parse", "HEAD"], cwd=up, check=True, capture_output=True, text=True).stdout.strip()
r.find_pr = lambda *a, **k: {"number": 9, "body": "LIVE-CHECK: grep -n sum total.txt", "mergeCommit": {"oid": merged}}; RU.trust.ok = lambda p: True
real_gh, RU.gh = RU.gh, lambda *a, **k: (0, '{"body": ""}')      # #6628: a passing grep also reads the task text
ok_live, line = RU.pr_live_check(7)
assert ok_live is True and "total.txt" in line, (ok_live, line)
assert len(list((TMP / "tally" / ".git" / "worktrees").glob("*"))) == 0, "the throw-away worktree is gone"
r.find_pr = lambda *a, **k: {"number": 9, "body": "LIVE-CHECK: grep -n sum total.txt", "mergeCommit": {"oid": "b" * 40}}
def no_sleep(s): raise AssertionError("slept")
ok_live, line = RU.pr_live_check(7, sleep=no_sleep)      # #5376: nothing advances the throw-away worktree: one try
assert ok_live is None and "after 1 tries" in line, (ok_live, line)
r.find_pr, RU.trust.ok, r.pr_where, RU.gh = real_find, real_trust, real_where, real_gh
print("ok #5832 approver and LIVE-CHECK look at the project's repo")

# ---- merge: the PR is found, gated and merged in the project's repo
def pre(*paths):
    view = {"state": "OPEN", "body": f"Fixes {INFRA}#7", "labels": [], "statusCheckRollup": [{"name": "test", "status": "COMPLETED", "conclusion": "SUCCESS"}],
            "files": [{"path": p, "additions": 1, "deletions": 0} for p in paths]}
    keep, keep_gh = RU.pr_rest.view, RU.gh
    RU.pr_rest.view, RU.gh = (lambda *a, **k: (0, json.dumps(view))), (lambda *a, **k: (0, "[]"))
    try: return RU.precheck_text(7, 9) or ""
    finally: RU.pr_rest.view, RU.gh = keep, keep_gh
JS = ("package.json", "package-lock.json", "src/total.js")
with RU.in_repo(NEW):
    for t in ("src/__tests__/total.js", "src/total.spec.js", "src/total.spec.ts", "src/total.test.tsx", "tests/total.js", "test_total.py"):
        assert pre(*JS, t) == "", (t, pre(*JS, t))
    assert "no test in the PR" in pre(*JS) and "must not be committed" in pre("node_modules/x/y.js", "tests/a.js")
assert "package.json" in pre("package.json", "tests/a.js") and "no test in the PR" in pre("src/total.js", "src/total.spec.js"), "a factory PR as before"
print("ok #5832 the pre-check passes a normal PR of an added project")
url = f"https://github.com/{NEW}/pull/9"
with RU.in_repo(NEW):
    assert RU.fixes_ref(7) == f"{INFRA}#7" and RU.mech_root()[0] is None, "never rebuilt from the factory checkout"
assert r.fixes(f"Fixes {INFRA}#7", 7, NEW) and not r.fixes("Fixes #7", 7, NEW)
calls = []
def fake_find(cmd, env=None):
    calls.append(" ".join(map(str, cmd)))
    return 0, "[]"
r.find_pr_repo(7, fake_find, line="")
assert any(f"repos/{NEW}/pulls" in c or f"--repo {NEW}" in c for c in calls), calls
# an added repo that cannot be read stops only its own project's tasks
def refused(labels):
    def run(cmd, env=None):
        line = " ".join(map(str, cmd))
        if NEW in line: return 1, "HTTP 404: Not Found"
        if "/issues/7" in line and "comments" not in line: return 0, json.dumps({"number": 7, "title": "t", "state": "open", "labels": [{"name": l} for l in labels]})
        return 0, "[]"
    return run
assert r.find_pr_repo(7, refused(["pack"]), line="") == (None, None) and r.open_prs(7, refused(["pack"])) == []
for look in (lambda: r.find_pr_repo(7, refused(LABELS), line=""), lambda: r.open_prs(7, refused(LABELS))):
    try: look(); raise SystemExit("the project's own task must see the refused read")
    except r.ReadRefused: pass
RU.REVIEW_OK = lambda *a, **k: True
sent = []
def fake_run(cmd, **k):
    sent.append(cmd); line = " ".join(cmd)
    if "isDraft,labels" in line: return 0, '{"isDraft":false,"labels":[]}'
    if "labels,body,title,files" in line: return 0, '{"labels":[]}'
    if "mergeable" in cmd and "-q" in cmd: return 0, "MERGEABLE"
    if "state,mergeable" in line: return 0, '{"state":"OPEN","mergeable":"MERGEABLE"}'
    if cmd[:3] == ["gh", "pr", "checks"]: return 0, '[{"name":"test","bucket":"pass"}]'
    return 0, ""
RU.run, RU.remote.pr_where, RU.time.sleep = fake_run, (lambda n, run=None, state="open", repo=None: (9, "lane/7", NEW)), (lambda s: None)
res = RU.ci_integrate(7, "wt", None, None, "abc123")
prc = [c for c in sent if c[:2] == ["gh", "pr"]]
assert res[0] == 0 and any(c[2] == "merge" and "--squash" in c for c in prc) and all(c[c.index("--repo") + 1] == NEW for c in prc), (res, prc)
print("ok #5832 the factory merges a task of the new project")

# ---- undo: refused while a task is open; --check writes nothing; then the registry is byte for byte as before and our unused labels go
gh.issues = [{"repo": INFRA, "state": "open", "labels": ["project:tally"], "number": 7}]; gh.writes.clear()
rc, out = cli("--undo", "tally")
assert rc != 0 and "open" in out and P.get("tally") and not gh.writes, (rc, out)
gh.issues = [{"repo": NEW, "state": "closed", "labels": ["pack"], "number": 9}]
added = REG.read_bytes()
rc, out = cli("--undo", "tally", "--check")
assert rc == 0 and "would" in out and REG.read_bytes() == added and not gh.writes, out
rc, out = cli("--undo", "tally")
assert rc == 0 and REG.read_bytes() == BEFORE, (rc, out)
assert gh.labels[INFRA] == {"pack"} and gh.labels[NEW] == {"bug", "pack"}, ("an older label and a used one stay", gh.labels)
assert repos.both() == ([INFRA, repos.GAME] if repos.GAME else [INFRA])
assert cli("--undo", "tally")[0] != 0 and cli("--undo", "game")[0] != 0 and REG.read_bytes() == BEFORE, "only what the command added is undone"
print("ok #5832 --check and --undo")
print("ALL add_project tests passed")
