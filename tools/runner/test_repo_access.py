"""#795 repo access check: MISSING + exactly one alarm, recovery clears, renamed repo names the new name, only configured names, runner block.
Run: python3 tools/runner/test_repo_access.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, time
import repo_access as A, repos

I, G, D = repos.INFRA, repos.GAME, repos.DATA
OK_PROT = {"required_status_checks": {"contexts": ["tests"]}, "enforce_admins": {"enabled": True}}
far = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 100 * 86400))

def fake(known, secrets=("CLOUDFLARE_API_TOKEN", "KID_NAME"), deploy=None):
    """fake `gh api`: only the repos in `known` exist."""
    deploy = deploy or {G: False, I: True}
    def gh(path):
        for r in known:
            if path == f"repos/{r}": return {"full_name": r, "private": r == D, "permissions": {"push": True}, "allow_auto_merge": True, "default_branch": "main"}
            if path == f"repos/{r}/branches/main/protection": return OK_PROT
            if path == f"repos/{r}/interaction-limits": return {"expires_at": far}
            if path == f"repos/{r}/actions/secrets": return {"secrets": [{"name": n} for n in secrets]}
            if path == f"repos/{r}/actions/variables/DEPLOY_ENABLED": v = deploy.get(r); return {"value": v if isinstance(v, str) else "1" if v else "0"}
        return A.NF if path.count("/") == 2 else None   # a real 404 for an unknown repo (#1236)
    return gh

def run(gh, **kw):
    told, sent = [], []
    A.tick(told.append, lambda *_: None, send=sent.append, gh=gh, installation="all", probe="all", **kw)
    return told, sent

# all three reachable: quiet, report says OK with the mode
res = A.run_check(fake([I, G, D]), installation="all", probe="all")
assert all(not v["missing"] for v in res.values()) and set(res) == {I, G, D}, A.report(res)
assert res[G]["report"]["mode"] == "all" and res[I]["report"]["visibility"] == "public" and res[D]["report"]["visibility"] == "private"
assert not A.blocked(G)
t, s = run(fake([I, G, D])); assert t == [] and s == []

# GAME missing: prints MISSING, ONE alarm naming repo, repeated ticks quiet, only GAME blocked
g2 = fake([I, D])
assert "MISSING" in A.report(A.run_check(g2, installation="all", probe="all"))
t, s = run(g2); assert len(t) == 1 and len(s) == 1 and G in t[0] and "app-read" in t[0], t
t, s = run(g2); assert t == [] and s == [], "no second alarm per tick"
assert A.blocked(G) and not A.blocked(I) and not A.blocked(D)
# recovery clears the block and the alarm memory
t, _ = run(fake([I, G, D])); assert t == [] and not A.blocked(G)
t, _ = run(g2); assert len(t) == 1, "a new loss alarms again"
run(fake([I, G, D]))

# rename: only the configured names count. A gh that knows GAME under another name alone -> MISSING naming the repo
new = G.split("/")[0] + "/renamed-game"
t, _ = run(fake([I, new, D])); assert len(t) == 1 and G in t[0], t
# the configured name changes (#796 rename): config now says `new`; a gh that knows `new` passes, the old name is no longer asked
old_game, repos.GAME = repos.GAME, new
try:
    r = A.run_check(fake([I, new, D]), installation="all", probe="all")
    assert set(r) == {I, new, D} and all(not v["missing"] for v in r.values()), A.report(r)
    assert A.run_check(fake([I, old_game, D]), installation="all", probe="all")[new]["missing"], "the old name must not pass"
finally: repos.GAME = old_game

# other paths fail alone: Claude app selection without GAME; cloud probe without DATA; unverified is not an alarm
r = A.run_check(fake([I, G, D]), installation={I, D}, probe="all"); assert any(m.startswith("claude-app") for m in r[G]["missing"]) and r[G]["report"]["mode"] == "selected"
r = A.run_check(fake([I, G, D]), installation="all", probe=[I, G]); assert any(m.startswith("cloud-env") for m in r[D]["missing"])
r = A.run_check(fake([I, G, D]), installation="all", probe=None); assert not r[G]["missing"] or all(not m.startswith("cloud-env") for m in r[G]["missing"])
# missing secret NAME, read-only App, deploy switch on in two repos
assert any("KID_NAME" in m for m in A.run_check(fake([I, G, D], secrets=("CLOUDFLARE_API_TOKEN",)), installation="all", probe="all")[G]["missing"])
# #815: exactly one of INFRA and GAME has the deploy switch on; both or none = ONE alarm line (on INFRA's list), unreadable = no alarm
for dep, want in (({G: True, I: True}, "both"), ({G: False, I: False}, "neither"), ({G: True, I: False}, ""), ({G: False, I: True}, "")):
    r = A.run_check(fake([I, G, D], deploy=dep), installation="all", probe="all")
    items = [m for v in r.values() for m in v["missing"] if m.startswith("deploy-switch")]
    assert (items == [] if not want else len(items) == 1 and want in items[0] and items[0] in r[I]["missing"]), (dep, items)
assert A.switch_alarm({I: True, G: None}) == "" and A.switch_alarm({I: False}) == ""    # unknown switch / one-repo mode: no alarm
# the same rule as the workflow (deploy_ci.switch): only '1' is on. 'true' in INFRA deploys nothing there, so with GAME off = 'neither' alarm
for dep, want in (({G: "0", I: "true"}, "neither"), ({G: "1", I: "true"}, ""), ({G: "0", I: " 1 "}, ""), ({G: "yes", I: "on"}, "neither")):
    r = A.run_check(fake([I, G, D], deploy=dep), installation="all", probe="all")
    items = [m for m in r[I]["missing"] if m.startswith("deploy-switch")]
    assert (items == [] if not want else len(items) == 1 and want in items[0]), (dep, items)
assert A.run_check(fake([I, G, D], deploy={G: "0", I: "true"}), installation="all", probe="all")[I]["report"]["deploy"] is False
# #1346: a 403 on READING the deploy switch (the App cannot read Actions variables) is reported as 'cannot read', never as fine, never as off/on, and raises no switch alarm
g403 = fake([I, G, D], deploy={G: False, I: True}); gate = lambda p: A.FORBIDDEN if p == f"repos/{I}/actions/variables/DEPLOY_ENABLED" else g403(p)
r = A.run_check(gate, installation="all", probe="all")
assert r[I]["report"]["deploy"] is None and r[I]["report"]["deploy_read"] == "cannot read" and r[G]["report"].get("deploy_read") is None, r[I]["report"]
assert not any(m.startswith("deploy-switch") for v in r.values() for m in v["missing"]), "unreadable = unknown = no switch alarm (the report says so)"
assert "deploy-switch: cannot read" in A.report(r) and A.report(r).count("deploy-switch: cannot read") == 1, A.report(r)
ok404 = lambda p: A.NF if p == f"repos/{I}/actions/variables/DEPLOY_ENABLED" else g403(p)       # not set (404) = off, readable: not 'cannot read'
r = A.run_check(ok404, installation="all", probe="all"); assert r[I]["report"]["deploy"] is False and "cannot read" not in A.report(r)
err502 = lambda p: None if p == f"repos/{I}/actions/variables/DEPLOY_ENABLED" else g403(p)       # a transient error stays unknown, not claimed as a permission problem
assert A.run_check(err502, installation="all", probe="all")[I]["report"].get("deploy_read") is None
# (1) Claude-app path: `user/installations` is read as the OWNER; GitHub answers 403 (None) -> 'unverified', mode unknown, no alarm
asked = []
def owner_gh(path): asked.append(path); return None
r = A.run_check(fake([I, G, D]), probe="all", gh_owner=owner_gh)
assert asked == ["user/installations"], asked
assert r[G]["report"]["claude_app"] == "unverified" and r[G]["report"]["mode"] == "unknown" and not r[G]["missing"], A.report(r)
assert "claude-app: unverified" in A.report(r)
ow = lambda path: {"installations": [{"id": 7, "app_slug": "claude", "repository_selection": "all"}]} if path == "user/installations" else None
assert A.run_check(fake([I, G, D]), probe="all", gh_owner=ow)[G]["report"]["mode"] == "all"
# (2) cloud probe: read works (ls-remote ok) but no WRITE (push dry run fails) for GAME -> GAME is not in the probe line
def cmds(cmd): return 0 if "ls-remote" in cmd or G not in " ".join(cmd) else 1
line = A.probe_cloud(run=cmds); got = json.loads(line.split("CLOUD_PROBE", 1)[1])["repos"]
assert G not in got and I in got and D in got, line
seen = []; A.probe_cloud(run=lambda c: seen.append(c) or 0); assert all(c[:3] == ["git", "push", "--dry-run"] for c in seen) and len(seen) == 3, seen
r = A.run_check(fake([I, G, D]), installation="all", probe=got); assert any(m.startswith("cloud-env") for m in r[G]["missing"])
# (3) the branch rule removed: protection answers 404 -> MISSING (alarm), not silent; another error -> unverified, no alarm
def no_rule(code):
    base = fake([I, G, D])
    return lambda path: code if path.endswith("/protection") else base(path)
r = A.run_check(no_rule(A.NF), installation="all", probe="all")
assert r[G]["report"]["branch_rule"] is False and any(m.startswith("branch-rule: missing") for m in r[G]["missing"]), A.report(r)
t, s_ = run(no_rule(A.NF)); assert len(t) >= 1 and "branch-rule" in " ".join(t), t
run(fake([I, G, D]))
r = A.run_check(no_rule(None), installation="all", probe="all")
assert r[G]["report"]["branch_rule"] == "unverified" and not r[G]["missing"], A.report(r)
# (4) a repo answer WITHOUT `permissions` (App installation token): app-write unverified, no miss, nothing blocked
def no_perm(path):
    d = fake([I, G, D])(path)
    if isinstance(d, dict) and "permissions" in d: d = {k: v for k, v in d.items() if k != "permissions"}
    return d
r = A.run_check(no_perm, installation="all", probe="all")
assert all(not v["missing"] and v["report"]["app_write"] == "unverified" for v in r.values()), A.report(r)
run(no_perm); assert not A.blocked(G) and not A.blocked(I) and not A.blocked(D)
# read-only permissions (present, push False) still block
ro = lambda path: dict(fake([I, G, D])(path), permissions={"push": False}) if path == f"repos/{G}" else fake([I, G, D])(path)
run(ro); assert A.blocked(G) and not A.blocked(I); run(fake([I, G, D]))
# #1089: an App token answers every flag false (even pull) for a repo it just read -> unverified, never a block
allf = lambda path: dict(fake([I, G, D])(path), permissions={"admin": False, "push": False, "pull": False}) if path in (f"repos/{I}", f"repos/{G}", f"repos/{D}") else fake([I, G, D])(path)
res = A.run_check(allf, installation="all", probe="all")
assert all(not v["missing"] and v["report"]["app_write"] == "unverified" for v in res.values()), A.report(res)
# #1089: an unreadable interaction limit is not "expired"; an empty answer (limit gone) still is
unread = lambda path: None if path.endswith("/interaction-limits") else fake([I, G, D])(path)
assert not A.run_check(unread, installation="all", probe="all")[I]["missing"]
gone = lambda path: {} if path == f"repos/{I}/interaction-limits" else fake([I, G, D])(path)
assert A.run_check(gone, installation="all", probe="all")[I]["missing"] == ["interaction-limit: under 14 days left"]
# the interaction-limit item has no day count (same key every day)
soon = lambda path: {"expires_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 5 * 86400))} if path == f"repos/{I}/interaction-limits" else fake([I, G, D])(path)
m1 = A.run_check(soon, installation="all", probe="all")[I]["missing"]; assert m1 == ["interaction-limit: under 14 days left"], m1
# runner hook: the lane start checks blocked(repo) for its own repo only
assert "repo_access.blocked(rrepo)" in open(os.path.join(os.path.dirname(__file__), "runner.py"), encoding="utf-8").read()
assert "repo_access_tick" in open(os.path.join(os.path.dirname(__file__), "watchdog.py"), encoding="utf-8").read()
print("ok")

# #1236: a rate-limited / failed read is 'unverified' (None): no item, no alarm, no block; only a real 404 is MISSING
limited = lambda path: None
r = A.run_check(limited, installation="all", probe="all")
assert all(not v["missing"] for v in r.values()) and all(v["report"]["app_read"] == "unverified" for v in r.values()), A.report(r)
assert "app-read: unverified" in A.report(r)
t, s = run(limited); assert t == [] and s == [] and not A.blocked(G) and not A.blocked(I), (t, s)
assert A.run_check(fake([I, D]), installation="all", probe="all")[G]["missing"], "a real 404 stays MISSING"

# #1236: a repo with no commits yet (HTTP 409 on commits): branch rule and auto-merge are 'not set up yet', no item, no alarm
def empty_fake(path):
    if path == f"repos/{G}/commits?per_page=1": return A.EMPTY
    if path == f"repos/{G}": return {"full_name": G, "private": False, "permissions": {"push": True}, "allow_auto_merge": False, "default_branch": "main"}
    if path == f"repos/{G}/branches/main/protection": return A.NF
    return fake([I, D])(path) if G not in path else None
r = A.run_check(empty_fake, installation="all", probe="all")
assert not r[G]["missing"] and r[G]["report"]["branch_rule"] == "not set up yet" and r[G]["report"]["auto_merge"] == "not set up yet", r[G]
t, s = run(empty_fake); assert t == [] and s == [], t
print("repo_access tests ok")

# #1633: target mode for the fresh INFRA repo: any repo name, the three access paths + settings, owner-ready list, read-only
NEW = "o/sw-factory"
m, rep = A.check_target(NEW, fake([NEW]), installation="all", probe="all"); assert m == [] and rep["repo"] == NEW, (m, rep)
assert "OK" in A.target_report(NEW, m, rep)
m, rep = A.check_target(NEW, fake([I]), installation="all", probe="all"); assert m and "app-read" in m[0], m                       # repo not there yet
m, rep = A.check_target(NEW, fake([NEW]), installation={"o/other"}, probe=["o/other"])
assert any(x.startswith("claude-app") for x in m) and any(x.startswith("cloud-env") for x in m), m                                 # selected-repos App/env without the new repo
txt = A.target_report(NEW, m, rep); assert txt.startswith("MISSING") and txt.count("\n") >= 1 and NEW in txt
m, rep = A.check_target(NEW, fake([NEW]), installation=None, probe=None)
assert m == [] and rep["claude_app"] == "unverified" and rep["cloud_env"] == "unverified", rep                                   # cannot read = unverified, never missing
seen = []; g = fake([NEW]); A.check_target(NEW, lambda p: (seen.append(p), g(p))[1], installation="all", probe="all")
assert seen and not any(x.startswith("-") for x in seen)
print("repo_access target tests ok")

# #3363: a 403 for the App token is retried with the owner reader (gh_owner); when that can read, the switch is known (deploy_read = owner); both refused = 'cannot read'
own_ok = lambda p: ({"value": "1"} if p == f"repos/{I}/actions/variables/DEPLOY_ENABLED" else g403(p))
r = A.run_check(gate, installation="all", probe="all", gh_owner=own_ok)
assert r[I]["report"]["deploy"] is True and r[I]["report"]["deploy_read"] == "owner" and "cannot read" not in A.report(r), r[I]["report"]
own_no = lambda p: A.FORBIDDEN if p == f"repos/{I}/actions/variables/DEPLOY_ENABLED" else g403(p)
r = A.run_check(gate, installation="all", probe="all", gh_owner=own_no)
assert r[I]["report"]["deploy"] is None and r[I]["report"]["deploy_read"] == "cannot read", r[I]["report"]
print("repo_access owner read of the deploy switch ok")

# #2710: `target` with no repo argument prints usage and exits 2 (it used to take the word "target" as the repo)
import subprocess as _sp, sys as _sys
_r = _sp.run([_sys.executable, str(os.path.join(os.path.dirname(os.path.abspath(__file__)), "repo_access.py")), "target"], capture_output=True, text=True, timeout=60)
assert _r.returncode == 2 and "usage" in _r.stdout, (_r.returncode, _r.stdout, _r.stderr)
print("repo_access target guard ok")
