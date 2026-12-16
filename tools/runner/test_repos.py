# #792: three-repo support: python tools/runner/test_repos.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, re, subprocess, sys, textwrap
from pathlib import Path
import trust
trust.login = lambda c: (c.get("author") or {}).get("login") or "igalgerman"
import repos, remote as r, restfake

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
I, G = repos.INFRA, repos.GAME
assert I and G and repos.DATA and len({I, G, repos.DATA}) == 3, (I, G, repos.DATA)
assert repos.both() == [I, G] and repos.both(game="") == [I]

class Fake:
    """(needle, out) pairs: the first needle in the joined command answers; every call is recorded."""
    def __init__(self, *answers): self.answers, self.calls = answers, []
    def __call__(self, cmd, env=None): return restfake.wrap(self._raw)(cmd)      # #2438: REST reads mapped back to the gh answers
    def _raw(self, cmd, env=None):
        self.calls.append(" ".join(map(str, cmd)))
        for needle, out in self.answers:
            if needle in self.calls[-1]: return 0, json.dumps(out)
        return 0, "[]"

CONSOLE_SITE_FILES = {"tools/runner/console_copy.py", "tools/owner_scripts/3730_console_project.py", "tools/owner_scripts/3732_console_login.py", "tools/owner_scripts/3445_factory_read_key.py", "tools/console/worker_part.js", "tools/console/deploy.py", ".github/workflows/console-deploy.yml",
                      "tools/console/make_console_worker.py", "tools/owner_scripts/registry.json"}   # by PATH, not by bare name (a same-named file elsewhere is still checked)
# ---- the config names, repo = INFRA, no hardcoded name anywhere else (rename readiness)
def test_no_hardcoded_repo():
    names = {I, G, repos.DATA, I.split("/")[1], G.split("/")[1], repos.DATA.split("/")[1], "sw-factory", "learn-quest", "family-vault"}
    bad = []
    roots = [ROOT / "tools", ROOT / ".github"]
    def scanned(root):     # #3666 only the files git tracks: a file another test writes into the tree meanwhile (tests run 4 at a time) or a local, ignored file (config.local.toml) made this check fail once
        try:
            out = subprocess.run(["git", "ls-files", "-z", "--", str(root)], cwd=ROOT, capture_output=True, check=True).stdout.decode("utf-8").split("\0")
            return [ROOT / x for x in out if x] or sorted(root.rglob("*"))
        except Exception: return sorted(root.rglob("*"))
    for root in roots:
        for f in scanned(root):
            if not f.is_file() or ".runs" in f.parts or "node_modules" in f.parts or f.suffix in (".png", ".pyc", ".ico", ".jpg"): continue
            if "split" in f.relative_to(ROOT).parts or f.name in ("move_to_data.py", "owner_todo_seed.json"): continue     # the repo-split and data-move tools (and the owner to-do steps that run them) name the repos on purpose
            if f.relative_to(ROOT).as_posix() in CONSOLE_SITE_FILES: continue     # #3730: "sw-factory" is also the NAME of the console's own Cloudflare Pages project and D1 database (not a repo): these files name it on purpose
            if f.name == "config.toml" or (f.name.startswith("test_") and f.name != "test_garden.py") or f.name == "gh_cache.json": continue     # config = the one place; tests hold fake data
            try: text = f.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError): continue
            for i, l in enumerate(text.splitlines(), 1):
                if f.name == "setup.ps1" and l.startswith("$DefaultRepo ="): continue   # fresh-PC fallback before any config.toml exists (#865)
                if any(nm in l for nm in names) or re.search(r"\boren_study\b", l): bad.append(f"{f.relative_to(ROOT)}:{i}")
    assert not bad, "hardcoded repo name outside config.toml:\n" + "\n".join(bad)
test_no_hardcoded_repo()
print("ok #792 no hardcoded repo")

# ---- rename: another `repo` in a temp config -> every name the runner uses follows
tmp = Path(tempfile.mkdtemp()) / "config.toml"
tmp.write_text('repo = "acme/factory"\ngame_repo = "game-x"\ndata_repo = "acme/vault"\n')
c = repos.load(tmp)
assert c == {"infra": "acme/factory", "game": "acme/game-x", "data": "acme/vault", "route_game": False}, c
assert repos.load(tempfile.mkdtemp() + "/none.toml") == {"infra": "", "game": "", "data": "", "route_game": False}
out = subprocess.run([sys.executable, "-c", textwrap.dedent(f"""
    import os; os.environ['RUNNER_RUNS'] = {tempfile.mkdtemp()!r}
    import remote, ghcache, repos
    repos.INFRA, repos.GAME = 'acme/factory', 'acme/game-x'
    remote.REPO = 'acme/factory'; remote.repos.INFRA = 'acme/factory'; remote.repos.GAME = 'acme/game-x'
    calls = []
    def run(cmd, env=None): calls.append(' '.join(cmd)); return 0, '[]'
    remote.find_pr_repo(5, run, 'open', line='')
    assert all('repos/acme/' in c for c in calls if '/pulls' in c), calls      # #2438: REST paths name the repo
    assert any('repos/acme/factory/' in c for c in calls) and any('repos/acme/game-x/' in c for c in calls), calls
    assert not any('igalgerman' in c for c in calls), calls
    print('renamed ok')"""), ], cwd=HERE, capture_output=True, text=True)
assert "renamed ok" in out.stdout, out.stdout + out.stderr
print("ok #792 rename follows config")

# ---- pr_for: found in INFRA / in GAME / in neither / in both = error
f = Fake((f"--repo {I} --head lane/7", [{"number": 31, "headRefName": "lane/7"}]))
assert r.find_pr_repo(7, f) == ({"number": 31, "headRefName": "lane/7"}, I)
assert r.pr_where(7, f) == (31, "lane/7", I)
f = Fake((f"--repo {G} --head lane/7", [{"number": 5, "headRefName": "lane/7"}]))
assert r.pr_where(7, f) == (5, "lane/7", G) and r.pr_for(7, f) == (5, "lane/7")
f = Fake(("issue view", {"comments": []}))
assert r.pr_where(7, f) == (None, None, None) and r.find_pr_repo(7, f) == (None, None)
f = Fake((f"--repo {I} --head lane/7", [{"number": 31, "headRefName": "lane/7"}]), (f"--repo {G} --head lane/7", [{"number": 5, "headRefName": "lane/7"}]))
try: r.find_pr_repo(7, f); raise SystemExit("both repos must be an error")
except ValueError as e: assert "both repos" in str(e)
assert r.pr_for(7, f) == (None, None)                                   # the runner never guesses: no PR, logged
# the issue's route picks ONE repo: one lookup, one gh call
f = Fake((f"--repo {G} --head lane/7", [{"number": 5, "headRefName": "lane/7"}]))
assert r.find_pr_repo(7, f, repo=G)[1] == G and len(f.calls) == 1 and f"--repo {I}" not in f.calls[0], f.calls
# a RESULT line with a GAME PR URL, and a GAME PR body with the full ref (a bare #n in GAME is a GAME number)
url = f"https://github.com/{G}/pull/9"
f = Fake(("--head", []), ("pr view 9", {"number": 9, "headRefName": "claude/x", "state": "OPEN"}))
assert r.find_pr_repo(7, f, line=f"RESULT: DONE {url}") == ({"number": 9, "headRefName": "claude/x"}, G)
assert f"pr view 9 --repo {G}" in " ".join(f.calls)
full = repos.closes_ref(7)
assert full == f"Closes {I}#7"
assert r.fixes(full, 7, G) and r.fixes(full, 7) and not r.fixes("Closes #7", 7, G) and r.fixes("Fixes #7", 7, I) and not r.fixes(full + "0", 7, G)
f = Fake((f"--repo {G} --state open --limit 100", [{"number": 4, "headRefName": "claude/y", "body": "x\n" + full}]))
assert r.find_pr_repo(7, f, line="") == ({"number": 4, "headRefName": "claude/y"}, G)
f = Fake((f"--repo {G} --state open --limit 100", [{"number": 4, "headRefName": "claude/y", "body": "Closes #7"}]))
assert r.find_pr_repo(7, f, line="") == (None, None)                    # bare #7 in GAME is GAME #7, not our issue
assert repos.pr_ref(G, 5) == f"https://github.com/{G}/pull/5"           # runner text on an INFRA issue: always the full URL
print("ok #792 pr lookup in both repos")

# ---- one-repo mode: game_repo unset = as today (INFRA only, bare #n counts)
g0, repos.GAME = repos.GAME, ""
f = Fake((f"--head lane/7", [{"number": 31, "headRefName": "lane/7"}]))
assert r.pr_where(7, f) == (31, "lane/7", I) and all(f"--repo {I}" in c for c in f.calls) and len(f.calls) == 1, f.calls
f = Fake(("issue view", {"comments": []}), ("--limit 100", [{"number": 4, "headRefName": "claude/y", "body": "Fixes #7"}]))
assert r.find_pr_repo(7, f) == ({"number": 4, "headRefName": "claude/y"}, I) and not any(G in c for c in f.calls)
repos.GAME = g0
print("ok #792 one-repo mode")

# ---- ghcache: GAME rides in the SAME graphql call; keys per (repo, number); calls per repo in `top`
import ghcache as GC, time
assert GC.REPO == I and GC.GAME == G
def pr(n, head, body="", state="OPEN"):
    return {"number": n, "url": f"https://github.com/x/pull/{n}", "title": "t", "headRefName": head, "body": body, "state": state, "isDraft": False, "mergedAt": None,
            "createdAt": "2026-11-28T10:00:00Z", "updatedAt": "2026-11-28T10:00:00Z", "closedAt": None, "labels": {"nodes": []},
            "commits": {"nodes": [{"commit": {"committedDate": "2026-11-28T10:05:00Z"}}]}, "comments": {"nodes": []}}
def conn(nodes): return {"totalCount": len(nodes), "pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": nodes}
INFRA_DATA = {"open": conn([{"number": 5, "title": "infra five", "body": "", "state": "OPEN", "createdAt": "2026-11-28T09:00:00Z", "updatedAt": "2026-11-28T09:00:00Z",
                             "closedAt": None, "labels": {"nodes": []}, "comments": {"nodes": []}}]), "closed": conn([]),
              "prs": {"nodes": [pr(31, "lane/5")]}, "openPrs": {"totalCount": 1}, "refs": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": "5", "target": {"committedDate": "2026-11-28T10:00:00Z"}}]}}
GAME_DATA = {"prs": {"nodes": [pr(5, "lane/6", f"Closes {I}#6"), pr(2, "claude/z", "x")]}, "openPrs": {"totalCount": 2},
             "refs": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": "6", "target": {"committedDate": "2026-11-28T10:01:00Z"}}]}}
gh_calls = []
def fake_gh(cmd):
    gh_calls.append(cmd)
    if cmd[:3] == ["gh", "api", "rate_limit"]: return 0, json.dumps({"resources": {"graphql": {"remaining": 4000, "limit": 5000}, "core": {"remaining": 4000, "limit": 5000}}})
    return 0, json.dumps({"data": {"repository": INFRA_DATA, "game": GAME_DATA}})   # #3834: the same answer serves both calls (infra reads repository, game reads game)
NOW = time.time()
c = GC.refresh(fake_gh, now=NOW)
assert sum(1 for x in gh_calls if "graphql" in x) == 2, "#3834: the game repo has its own second query (one read of each part per minute)"
q = " ".join(x for c_ in gh_calls if "graphql" in c_ for x in c_); assert f"go={G.split('/')[0]}" in q and f"gr={G.split('/')[1]}" in q
assert [p["number"] for p in c["game"]["prs"]] == [5, 2] and [p["number"] for p in c["prs"]] == [31] and "6" in c["game"]["lanes"]
raw_calls = []
def raw(): raw_calls.append(1); return 1, "raw"
ls = lambda repo, head: ["gh", "pr", "list", "--repo", repo, "--head", head, "--state", "open", "--json", "number,headRefName"]
assert GC.call(ls(G, "lane/6"), raw, now=NOW + 1) == (0, json.dumps([{"number": 5, "headRefName": "lane/6"}])) and not raw_calls, "GAME list from the cache"
assert GC.call(ls(I, "lane/5"), raw, now=NOW + 1)[1] == json.dumps([{"number": 31, "headRefName": "lane/5"}]) and not raw_calls
# INFRA issue 5 and GAME PR 5 alive at once: each view answers its own repo
view = lambda kind, repo, n: ["gh", kind, "view", str(n), "--repo", repo, "--json", "number,title" if kind == "issue" else "number,headRefName"]
assert json.loads(GC.call(view("pr", G, 5), raw, now=NOW + 1)[1]) == {"number": 5, "headRefName": "lane/6"} and not raw_calls
assert json.loads(GC.call(view("issue", I, 5), raw, now=NOW + 1)[1])["title"] == "infra five" and not raw_calls
assert GC.call(view("pr", I, 5), raw, now=NOW + 1)[0] == 1 and raw_calls, "INFRA has no PR 5: the cache does not answer with GAME's"
raw_calls.clear()
assert GC.call(view("issue", G, 5), raw, now=NOW + 1)[0] == 1 and raw_calls, "GAME issues are not cached: real gh"
raw_calls.clear()
# a write on GAME PR 5 dirties only GAME #5; INFRA issue 5 stays cached
assert GC.write_target(["gh", "pr", "comment", "5", "--repo", G, "--body", "x"]) == "g:5" and GC.write_target(["gh", "issue", "comment", "5", "--repo", I]) == "5"
GC.mark_dirty("g:5", NOW + 2)
assert GC.call(view("pr", G, 5), raw, now=NOW + 3)[0] == 1 and raw_calls, "dirty GAME PR 5 goes to gh"
raw_calls.clear()
assert GC.call(view("issue", I, 5), raw, now=NOW + 3)[0] == 0 and not raw_calls, "INFRA issue 5 not dirtied by GAME PR 5"
br = lambda repo, n: ["gh", "api", f"repos/{repo}/branches/lane/{n}", "--jq", ".commit.commit.committer.date"]
assert GC.call(br(G, 6), raw, now=NOW + 3)[1].strip() == "2026-11-28T10:01:00Z" and GC.call(br(I, 5), raw, now=NOW + 3)[1].strip() == "2026-11-28T10:00:00Z"
assert GC.call(br(G, 5), raw, now=NOW + 3)[0] == 1 and GC.call(br(I, 6), raw, now=NOW + 3)[0] == 1
assert GC.endpoint_of(["gh", "api", f"repos/{G}/pulls/5"]).endswith("@game") and not GC.endpoint_of(["gh", "api", f"repos/{I}/pulls/5"]).endswith("@game")
assert GC.endpoint_of(["gh", "pr", "list", "--repo", G]).endswith("@game") and not GC.endpoint_of(["gh", "pr", "list", "--repo", I]).endswith("@game")
# one-repo mode: no game section asked for, none cached
GC.GAME = ""
gh_calls.clear()
c1 = GC.refresh(lambda cmd: (gh_calls.append(cmd), (0, json.dumps({"data": {"repository": INFRA_DATA}})) if "graphql" in cmd else (0, "{}"))[1], now=NOW + 100)
assert "game" not in c1 and sum("graphql" in x for x in gh_calls) == 1 and not any("game:repository" in " ".join(x) for x in gh_calls)   # #3834: no game query in one-repo mode
GC.GAME = G
print("ok #792 ghcache: one query, keys per repo, calls per repo")

# ---- runner: full Closes ref in the worker prompts, merge in the PR's repo gated by GAME `tests`
import runner as RU
RU.REVIEW_OK = lambda *a, **k: True      # #2644: the Opus-review log is tested in test_automerge_gate.py
assert RU.fixes_ref(7) == f"{I}#7" and f"Fixes {I}#7" in RU.remote_worker_prompt(7, "pack") and f"Fixes {I}#m" in RU.remote_worker_prompt(7, "pack")
assert f"Closes {I}#7" in RU.worker_prompt(7, "pack") and "Closes #7" not in RU.worker_prompt(7, "pack")
g0 = repos.GAME; repos.GAME = ""
assert RU.fixes_ref(7) == "#7"                                              # one-repo mode: as today
repos.GAME = g0
chk = [{"name": "tests", "bucket": "pass"}, {"name": "tools", "bucket": "fail"}]
assert RU.gate_checks(chk, G) == [{"name": "tests", "bucket": "pass"}] and RU.ci_verdict(RU.gate_checks(chk, G)) == "green"
only_tools = [{"name": "tools", "bucket": "pass"}]
assert RU.gate_checks(only_tools, G) == [] and RU.ci_verdict(RU.gate_checks(only_tools, G)) == "none"   # no `tests` yet: never green
assert RU.gate_checks(chk, I) == chk                                         # INFRA: its own (tiny) check, all checks as today

def ci_run(prrepo):
    sent = []
    def fake(cmd, **k):
        sent.append(cmd); line = " ".join(cmd)
        if "isDraft,labels" in line: return 0, '{"isDraft":false,"labels":[]}'
        if "labels,body,title,files" in line: return 0, '{"labels":[]}'      # #1610: the merge-OK read (an empty answer now waits)
        if "mergeable" in cmd and "-q" in cmd: return 0, "MERGEABLE"
        if "state,mergeable" in line: return 0, '{"state":"OPEN","mergeable":"MERGEABLE"}'
        if cmd[:3] == ["gh", "pr", "checks"]: return 0, json.dumps([{"name": "tests", "bucket": "pass"}, {"name": "other", "bucket": "fail"}] if prrepo == G else only_tools)
        return 0, ""
    saved = RU.run, RU.remote.pr_where, RU.time.sleep
    RU.run, RU.remote.pr_where, RU.time.sleep = fake, (lambda n, run=None, state="open", repo=None: (251, "claude/x", prrepo)), (lambda s: None)
    try: res = RU.ci_integrate(185, "wt", None, None, "abc123")
    finally: RU.run, RU.remote.pr_where, RU.time.sleep = saved
    return res, sent
res, sent = ci_run(G)
prc = [c for c in sent if c[:2] == ["gh", "pr"]]
assert res[0] == 0 and prc and all(c[c.index("--repo") + 1] == G for c in prc), (res, prc)       # every PR call goes to the GAME repo
assert any(c[2] == "merge" and "--squash" in c for c in prc), prc
res, sent = ci_run(I)
assert res[0] == 0 and all(c[c.index("--repo") + 1] == I for c in sent if c[:2] == ["gh", "pr"]), "an INFRA PR merges in INFRA"
seen = []
saved_run = RU.run; RU.run = lambda cmd, **k: (seen.append(cmd), (0, ""))[1]
with RU.in_repo(G):                                                          # issue calls stay in INFRA while a GAME PR is the lane's PR
    RU.gh("pr", "view", "5"); RU.gh("issue", "comment", "7", "--body", "x"); RU.gh("run", "list")
assert [c[c.index("--repo") + 1] for c in seen] == [G, I, G], seen
# find_pr remembers the repo; a new run forgets it
RU.run = saved_run
saved_pw = RU.remote.pr_where; RU.remote.pr_where = lambda n, run=None, state="open", repo=None: (5, "lane/7", G)
assert RU.find_pr(7) == 5 and repos.pr_repo() == G
RU.remote.pr_where = saved_pw; repos.set_pr_repo(None); assert repos.pr_repo() == I
# the runner closes the INFRA issue with the GAME PR URL as the proof line (a bare #5 on an INFRA issue would point at INFRA #5)
RU.remote.pr_where = lambda n, run=None, state="open", repo=None: (5, "lane/7", G)
assert RU.merged_proof(7) == f" PR: https://github.com/{G}/pull/5"
RU.remote.pr_where = lambda n, run=None, state="open", repo=None: (5, "lane/7", I)
assert RU.merged_proof(7) == ""                                              # INFRA PR: text as today
RU.remote.pr_where = saved_pw
closed = []
RU.gh = lambda *a, **k: (closed.append(a), (0, json.dumps({"labels": [{"name": "pack"}], "comments": [{"body": "LIVE: ok", "author": {"login": "igalgerman"}}]})) if a[:2] == ("issue", "view") else (0, ""))[1]
assert RU.finish_issue(7, f"Merged to main. PR: https://github.com/{G}/pull/5") and any(a[:2] == ("issue", "close") and "pull/5" in a[-1] for a in closed), closed
print("ok #792 prompts, gate check, merge in the PR's repo, runner closes the INFRA issue")

# ---- INFRA issue 5 and GAME PR 5 alive at once: state keyed by (repo, number); runner text is a full URL
assert repos.pr_ref(G, 5) != repos.pr_ref(I, 5) and "#5" not in repos.pr_ref(G, 5)
f = Fake((f"--repo {I} --head lane/5", [{"number": 5, "headRefName": "lane/5"}]))   # INFRA issue 5 has its PR 5 in INFRA; no GAME PR 5 by head
assert r.pr_where(5, f) == (5, "lane/5", I)
f = Fake((f"--repo {G} --head lane/5", [{"number": 5, "headRefName": "lane/5"}]))
assert r.pr_where(5, f) == (5, "lane/5", G)

# ---- trusted authors (#800) cover GAME comments through the same helper
cm = lambda body, who: {"body": body, "createdAt": "2026-11-28T12:00:00Z", "author": {"login": who}}
f = Fake((f"pr view 5 --repo {G}", {"comments": [cm("VERDICT: PASS", "mallory"), cm("VERDICT: FIX x", "igalgerman")]}))
st = r.review_status(5, f, repo=G)
assert st["line"] == "VERDICT: FIX x" and f"--repo {G}" in f.calls[0], st                 # the stranger's PASS is ignored; the GAME repo was read
f = Fake((f"pr view 5 --repo {G}", {"comments": [cm("VERDICT: PASS", "mallory")]}))
assert r.review_status(5, f, repo=G)["state"] == "working"
repos.set_pr_repo(G)
f = Fake(("pr view 5", {"comments": []}))
r.review_status(5, f); assert f"--repo {G}" in f.calls[0]; repos.set_pr_repo(None)    # default = the lane's PR repo

# ---- deploy readers read GAME (INFRA in one-repo mode)
repos.ROUTE_GAME = False
assert repos.deploy_repo() == I, "#1375: before the switch the repo that deploys is INFRA, not the empty GAME"
repos.ROUTE_GAME = True
assert repos.deploy_repo() == G
import dashboard as DB
seen = []
saved_dr = DB.R.run; DB.R.run = lambda cmd, **k: (seen.append(" ".join(cmd)), (0, '["abc"]' if "deployments" in " ".join(cmd) else "[]"))[1]
DB.ci_voice(); DB.R.run = saved_dr
assert seen and all(f"repos/{G}/" in x for x in seen) and not any(f"repos/{I}/" in x for x in seen), seen
g0 = repos.GAME; repos.GAME = ""; assert repos.deploy_repo() == I; repos.GAME = g0
# #1375: the dashboard panel itself, switch off -> INFRA
repos.ROUTE_GAME = False; seen = []
DB.R.run = lambda cmd, **k: (seen.append(" ".join(cmd)), (0, '["abc"]' if "deployments" in " ".join(cmd) else "[]"))[1]
DB.ci_voice(); DB.ci_deploys(); DB.R.run = saved_dr
assert seen and all(f"repos/{I}/" in x for x in seen if "deployments" in x or "commits" in x) and not any(f"repos/{G}/" in x for x in seen), seen
repos.ROUTE_GAME = True
src = (ROOT / "tools" / "test_garden.py").read_text(encoding="utf-8")
# suite times: GAME first, INFRA only as the fallback while the game repo has no runs (#2484)
assert "actions/workflows/tests.yml" in src and "repos/{repo}/actions" in src and "return [RUNS_REPO] + ([REPO] if REPO != RUNS_REPO else [])" in src
print("ok #792 same-number refs, trusted authors on GAME, deploy readers")

# ---- #793: ONE route rule (table), wrong-repo flip, checkout per route, sibling line, full command strings
repos.ROUTE_GAME = True   # #1122: the switch is ON for the two-repo table below (default off: see the #1122 block)
TABLE = [([], I), (["pack"], I), (["infra"], I), (["game"], G), (["core"], G), (["core", "infra"], G), (["pack", "game"], G), (["infra", "game"], G)]
for labels, want in TABLE: assert repos.route(labels) == want, (labels, want, repos.route(labels))
assert repos.route(["core"], game="") == I and repos.route(["game"], game="") == I        # one-repo mode: always INFRA
assert repos.flip_route(["pack", "infra"]) == ([repos.FLIPPED, "game"], ["infra"])
assert repos.flip_route(["pack", "game"]) == ([repos.FLIPPED, "infra"], ["game"])
assert repos.flip_route(["pack"]) == ([repos.FLIPPED, "game"], ["infra"])                   # no label = INFRA -> game
assert repos.flip_route(["pack", "game", repos.FLIPPED]) is None, "flipped once: second time goes to the orchestrator"
assert repos.flip_route(["core"]) is None and repos.flip_route(["game"], game="") is None
assert r.wrong_repo("RESULT: STUCK wrong repo") and r.wrong_repo("RESULT: STUCK wrong repo (no files)") and not r.wrong_repo("RESULT: STUCK other")
cfg = {"main_checkout": "/m/infra", "game_checkout": "/m/game"}
assert r.checkout_for(G, cfg, exists=lambda p: True) == ("/m/game", "/m/infra", "")
assert r.checkout_for(I, cfg, exists=lambda p: True) == ("/m/infra", "/m/game", "")
assert "no checkout" in r.checkout_for(G, {"main_checkout": "/m/infra"})[2] and "game_checkout" in r.checkout_for(G, {"main_checkout": "/m/infra"})[2]
c_, s_, e_ = r.checkout_for(G, cfg, exists=lambda p: False); assert not c_ and "missing" in e_ and "\n" not in e_, e_   # one line, no start
line = r.sibling_line(G, "/m/infra", "/m/game")
assert "/m/game" in line and "/m/infra" in line and "read-only" in line and I in line and r.sibling_line(G, None, "/m/game") == ""
got = []
r.CFG, cfg0 = {**r.CFG, **cfg}, r.CFG
_ex = r.os.path.isdir; r.os.path.isdir = lambda p: True
res = r.routed_start(7, "TASK", ["game"], start=lambda n, t, cwd, **k: got.append((n, t, cwd)) or {"ok": True}, both=True)
assert res["ok"] and got[0][2] == "/m/game" and got[0][1].endswith("TASK") and "/m/infra" in got[0][1], got
r.routed_start(7, "TASK", ["pack"], start=lambda n, t, cwd, **k: got.append((n, t, cwd)) or {"ok": True})
assert got[1] == (7, "TASK", "/m/infra"), got
r.CFG = {k: v for k, v in r.CFG.items() if k != "game_checkout"}
res = r.routed_start(7, "TASK", ["core"], start=lambda *a, **k: got.append("started") or {"ok": True})
assert not res["ok"] and res["alarm"] and "game_checkout" in res["error"] and "started" not in got, res
r.CFG = cfg0; r.os.path.isdir = _ex
# the permission / model / effort flags are unchanged for every role (full strings)
T = 'unset CLAUDE_CODE_OAUTH_TOKEN; "$0" '; P = "--permission-mode bypassPermissions "
for model, eff, want in [(None, None, T + P + '--cloud "$1"'), ("sonnet", None, T + "--model sonnet " + P + '--cloud "$1"'),
                         ("opus", "high", T + "--model opus --effort high " + P + '--cloud "$1"'), (None, "medium", T + "--effort medium " + P + '--cloud "$1"')]:
    assert r.start_command(model, eff) == want, (model, eff, r.start_command(model, eff))
import backfill_route as BF
# ---- #1375: the backfill decides a route for every open issue (core -> game; pack/other by the files the text names) and lists the rest
iss = lambda n, labels, body="", title="": {"number": n, "labels": labels, "title": title, "body": body}
assert BF.plan([iss(1, ["core"]), iss(2, ["pack"], "edit `oren2/talents.js`"), iss(3, ["game"]), iss(4, ["infra", "core"]),
                iss(5, ["pack"], "fix tools/runner/stats.py and docs/FLOW.md"), iss(6, ["pack"], "change oren2/arcade.js", "also tools/runner/x.py")]) == [(1, "game"), (2, "game"), (5, "infra")]
assert BF.undecided([iss(2, ["pack"], "edit oren2/talents.js"), iss(7, ["pack"], "no files named"), iss(6, ["pack"], "oren2/a.js and tools/b.py"), iss(3, ["game"])]) == [7, 6], "mixed or no paths = cannot decide"
# A pack issue about game files routes to GAME after the switch (the label the backfill gives is the one route() reads)
_lab = dict(BF.plan([iss(2, ["pack"], "edit oren2/talents.js")]))[2]
repos.ROUTE_GAME = True
assert repos.route(["pack", _lab]) == G and repos.route(["pack", dict(BF.plan([iss(5, ["pack"], "tools/runner/stats.py")]))[5]]) == I
# applying creates the two labels first, then labels the decided issues; the dry run changes nothing
_sh = []
_fake = lambda cmd, **k: (_sh.append(" ".join(map(str, cmd))), (0, json.dumps([{"number": 2, "title": "", "body": "oren2/x.js", "labels": [{"name": "pack"}]}, {"number": 9, "title": "", "body": "", "labels": [{"name": "pack"}]}])))[1]
_s0 = BF.r.sh; BF.r.sh = _fake
import io, contextlib
_o = io.StringIO()
with contextlib.redirect_stdout(_o): BF.main([])
assert not any("label create" in c or "--add-label" in c for c in _sh), _sh
assert "#2 -> game" in _o.getvalue() and "#9" in _o.getvalue() and "cannot decide" in _o.getvalue(), _o.getvalue()
_sh.clear()
with contextlib.redirect_stdout(io.StringIO()): BF.main(["--apply"])
assert any("label create game" in c for c in _sh) and any("label create infra" in c for c in _sh), _sh
assert any("issue edit 2" in c and "--add-label game" in c for c in _sh) and not any("issue edit 9" in c for c in _sh), _sh
BF.r.sh = _s0
# the script imports on its own in a fresh process (no other module put tools/ on sys.path first)
_imp = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, 'tools/runner'); import backfill_route"], cwd=ROOT, capture_output=True, text=True)
assert _imp.returncode == 0, _imp.stderr
# a dotted folder (.github/) is kept: only a leading ./ is removed
assert BF.decide(iss(8, ["pack"], "edit .github/workflows/x.yml"), (["oren2/"], [".github/"])) == "infra"
assert BF.decide(iss(8, ["pack"], "edit ./oren2/x.js"), (["oren2/"], [".github/"])) == "game"
print("ok #1375 backfill routes every issue or lists it; pack+game files -> GAME")
# ---- #1122: until the cutover switch (route_to_game, default off) every issue, core too, starts in INFRA
repos.ROUTE_GAME = False
for labels in ([], ["pack"], ["core"], ["game"], ["core", "infra"], ["pack", "game"]): assert repos.route(labels) == I, labels
assert repos.flip_route(["pack"]) is None and repos.flip_route(["game"]) is None, "one effective repo: nothing to flip"
repos.ROUTE_GAME = True
assert repos.route(["core"]) == G and repos.route(["game"]) == G and repos.route(["pack"]) == I
import tempfile as _t, pathlib as _p
_c = _p.Path(_t.mkdtemp()) / "c.toml"
_c.write_text('repo = "a/b"\ngame_repo = "g"\n'); assert repos.load(_c)["route_game"] is False, "default off"
_c.write_text('repo = "a/b"\ngame_repo = "g"\nroute_to_game = true\n'); assert repos.load(_c)["route_game"] is True
assert repos.INFRA and repos.GAME and repos.both() == [I, G], "access checks / mirror still see both repos with the switch off"
repos.ROUTE_GAME = False
res = r.routed_start(7, "TASK", ["core"], start=lambda n, t, cwd, **k: {"ok": True, "cwd": cwd})
assert res["ok"] and res["cwd"] == r.CFG.get("main_checkout", "."), res   # core starts in INFRA, no game_checkout needed
repos.ROUTE_GAME = True
print("ok #1122 route switch off -> INFRA, on -> GAME")
print("ok #793 route table, flip, checkout per route, full command strings")
# ---- #1376: conflict fixing and the rebuild work in the repo of the PR (a GAME PR is no longer stuck behind the INFRA checkout)
import runner as RN, inspect, tempfile
_p = RN.remote_resolve_prompt(7, ["a.js"], "lane/7", repo=G)
assert f"repo {G}" in _p and f"issue #7 of {I}" in _p and f"gh issue comment 7 --repo {I}" in _p and "build_talents.py" in _p and "oren2/index.html" in _p, _p
assert "git push origin lane/7" in _p or f"git push {RN.REMOTE} lane/7" in _p
_pc = RN.remote_resolve_prompt(7, ["tests"], "lane/7", ci=True, repo=G)
assert f"gh run list --repo {G} --branch lane/7" in _pc and f"gh run view --repo {G} <id>" in _pc, _pc
_pi = RN.remote_resolve_prompt(7, ["a.js"], "lane/7")
assert f"in repo {I}" in _pi and G not in _pi and RN.remote_resolve_prompt(7, ["a.js"], "lane/7", repo=I) == _pi, "INFRA prompt unchanged"
# the checkout a resolve session starts in
_cfg0, _isdir0 = RN.CFG, r.os.path.isdir
RN.CFG = r.CFG = {**RN.CFG, "main_checkout": "/m/infra", "game_checkout": "/m/game"}; r.os.path.isdir = lambda p: True
assert RN.resolve_cwd(G) == ("/m/game", "") and RN.resolve_cwd("") == ("/m/infra", "") and RN.resolve_cwd(I) == ("/m/infra", "")
got = []
RN.remote_task(7, "x", lambda n, t, cwd: got.append(cwd) or {"ok": False}, lambda: {}, lambda s: None, lambda: 0, cwd="/m/game")
RN.remote_task(7, "x", lambda n, t, cwd: got.append(cwd) or {"ok": False}, lambda: {}, lambda s: None, lambda: 0)
assert got == ["/m/game", "/m/infra"], got
r.os.path.isdir = lambda p: False
assert not RN.resolve_cwd(G)[0] and "game_checkout" in RN.resolve_cwd(G)[1] and RN.resolve_cwd("")[0] == "/m/infra"
r.os.path.isdir = lambda p: True
# the flow's own resolve round and `--resolve-pr` ask for the PR's repo and start in its checkout
_rs = inspect.getsource(RN.process_locked)
assert "remote.pr_where(n, run=run)" in _rs and "cwd=rcwd" in _rs and "repo=prrepo" in _rs
_rp = inspect.getsource(RN.resolve_pr)
assert "pr_where" in _rp and "repo=prrepo" in _rp and "rcwd" in _rp
# mech_update (merge main + rebuild): a GAME PR uses the GAME checkout and its worktree; an INFRA PR the INFRA checkout (unchanged)
calls, synced = [], []
_run0, _sync0 = RN.run, RN.mechsync.sync
RN.run = lambda cmd, cwd=None, log=None, **k: calls.append((cmd[:3], str(cwd))) or (0, "")
RN.mechsync.sync = lambda run, wt, remote_, main, br, python, log: synced.append((str(wt), remote_, main, br)) or (0, "", "")
try:
    with RN.in_repo(G): assert RN.mech_update(5, "lane/7") == (0, "", "")
    assert calls[0] == (["git", "fetch", "-q"], "/m/game") and calls[1][0] == ["git", "worktree", "add"] and calls[1][1] == "/m/game", calls
    assert calls[-1] == (["git", "worktree", "remove"], "/m/game") and synced and synced[0][2:] == ("main", "lane/7"), (calls, synced)
    calls.clear(); synced.clear()
    RN.mech_update(5, "lane/7")
    assert calls[0][1] == str(RN.ROOT) and calls[1][1] == str(RN.ROOT), "INFRA PR: the INFRA checkout as before"
    calls.clear(); synced.clear()
    r.os.path.isdir = lambda p: False                          # a GAME PR but no GAME checkout: no update, never the INFRA checkout, no crash
    with RN.in_repo(G): rc_, out_, new_ = RN.mech_update(5, "lane/7")
    assert rc_ == 0 and new_ == "" and "game_checkout" in out_ and not calls and not synced, (calls, synced)
finally:
    RN.run, RN.mechsync.sync, RN.CFG, r.CFG, r.os.path.isdir = _run0, _sync0, _cfg0, _cfg0, _isdir0
print("ok #1376 GAME PR: resolve prompt, checkout and rebuild in its own repo; INFRA unchanged")
print("ALL repos tests passed")
