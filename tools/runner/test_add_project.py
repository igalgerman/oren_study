# #5832: one command adds a project; the factory files, starts and merges its tasks: python3 tools/runner/test_add_project.py
import os, shutil, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
TMP = Path(tempfile.mkdtemp(prefix="addproj-"))
REG = TMP / "projects.toml"; shutil.copy(ROOT / "projects.toml", REG)          # the real registry, a throw-away copy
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
    def __call__(self, args, **kw):
        assert args[0] == "api", args
        method = args[args.index("-X") + 1] if "-X" in args else "GET"
        path = next(a for a in args[1:] if a.startswith("repos/"))
        fields = [args[i + 1] for i, a in enumerate(args) if a == "-f"]
        rc, out = self.answer(method, path, fields)
        if method != "GET": self.writes.append((method, path, fields))
        return subprocess.CompletedProcess(args, rc, json.dumps(out), "" if not rc else "HTTP 404")
    def answer(self, method, path, fields):
        m = re.match(r"repos/([^/]+/[^/?]+)(.*)", path); repo, rest = m[1], m[2]
        if repo not in self.repos: return 1, {}
        if not rest: return 0, {"private": True, "permissions": {"push": self.repos[repo]}}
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
                 (("tally", "not-a-repo"), "owner/name"), (("tally", NEW, "--path", "tools/x/"), "path")):
    rc, out = cli(*bad)
    assert rc != 0 and why in out and REG.read_bytes() == BEFORE and not gh.writes, (bad, rc, out)
rc, out = cli("tally", "acme/nothing")
assert "OWNER (yes/no)" in out and "acme/nothing" in out, "the owner's access step is one yes/no line: " + out
gh.fail_label = "pack"
rc, out = cli(*ADD)
assert rc != 0 and REG.read_bytes() == BEFORE and "project:tally" not in gh.labels[INFRA] | gh.labels[NEW], ("a half-made project is taken back", out)
gh.fail_label = ""; gh.writes.clear()
print("ok #5832 refusals and a failed label leave nothing behind")

# ---- the one command: registry, labels, access, path, test
rc, out = cli(*ADD)
assert rc == 0, out
p = P.get("tally")
assert p["repo"] == NEW and p["paths"] == ["tally/"] and p["test"] == "npm test" and p["labels"] == ["pack", "project:tally"] and p["private"] is True, p
assert P.checkout("tally") == str(TMP / "tally")
assert "project:tally" in gh.labels[INFRA] and {"project:tally", "pack"} <= gh.labels[NEW], gh.labels
assert "OWNER (yes/no)" in out, "the GitHub App access stays the owner's step: " + out
assert P.project_for_path("tally/a.py") == ("tally", "") and P.project_for_path("tools/file.py") == ("infra", "")
assert cli(*ADD)[0] != 0, "a second add is refused"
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
prompt = RU.remote_worker_prompt(7, "pack", labels=LABELS)
for want in (f"--repo {NEW}", f"Fixes {INFRA}#7", "npm test", f"gh issue comment 7 --repo {INFRA}", "lane/7", "RESULT: DONE"):
    assert want in prompt, (want, prompt)
assert "oren2" not in prompt and "build_talents" not in prompt, prompt
assert f"Fixes {INFRA}#7" not in RU.remote_worker_prompt(7, "pack", labels=["pack"]) or repos.GAME, "other tasks as before"
assert "oren2" not in RU.remote_resolve_prompt(7, ["a.py"], "lane/7", repo=NEW) and "game repo" not in RU.remote_resolve_prompt(7, ["a.py"], "lane/7", repo=NEW)
assert RU.project_start_where(LABELS, "local") == "remote" and RU.project_start_where(["pack"], "local") == "local"
print("ok #5832 the factory starts a task of the new project")

# ---- merge: the PR is found, gated and merged in the project's repo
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
