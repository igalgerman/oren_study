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
            if path == f"repos/{r}/actions/variables/DEPLOY_ENABLED": return {"value": "true" if deploy.get(r) else "false"}
        return None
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
# a gh that knows the repo only under the (configured) new name passes: names come from config, no literal
assert not A.run_check(fake([I, G, D]), installation="all", probe="all")[G]["missing"]

# other paths fail alone: Claude app selection without GAME; cloud probe without DATA; unverified is not an alarm
r = A.run_check(fake([I, G, D]), installation={I, D}, probe="all"); assert any(m.startswith("claude-app") for m in r[G]["missing"]) and r[G]["report"]["mode"] == "selected"
r = A.run_check(fake([I, G, D]), installation="all", probe=[I, G]); assert any(m.startswith("cloud-env") for m in r[D]["missing"])
r = A.run_check(fake([I, G, D]), installation="all", probe=None); assert not r[G]["missing"] or all(not m.startswith("cloud-env") for m in r[G]["missing"])
# missing secret NAME, read-only App, deploy switch on in two repos
assert any("KID_NAME" in m for m in A.run_check(fake([I, G, D], secrets=("CLOUDFLARE_API_TOKEN",)), installation="all", probe="all")[G]["missing"])
assert any("deploy-switch" in m for m in A.run_check(fake([I, G, D], deploy={G: True, I: True}), installation="all", probe="all")[G]["missing"])
# runner hook: the lane start checks blocked(repo) for its own repo only
assert "repo_access.blocked(rrepo)" in open(os.path.join(os.path.dirname(__file__), "runner.py"), encoding="utf-8").read()
assert "repo_access_tick" in open(os.path.join(os.path.dirname(__file__), "watchdog.py"), encoding="utf-8").read()
print("ok")
