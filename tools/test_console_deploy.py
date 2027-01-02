"""#3730 the console's own deploy: tools/console/deploy.py (fake Cloudflare) and the workflow's change filter.
Run: python3 tools/test_console_deploy.py"""
import importlib.util, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("console_deploy", ROOT / "tools" / "console" / "deploy.py"); D = importlib.util.module_from_spec(spec); spec.loader.exec_module(D)

# ---- the workflow: its own file, deploys only when tools/console/** changes, never the game ----
wf = (ROOT / ".github" / "workflows" / "console-deploy.yml").read_text(encoding="utf-8")
push = re.search(r"push:\s*\n\s*branches: \[main\]\s*\n\s*paths:\n((?:\s+- .+\n)+)", wf)
assert push, "the console deploy must be a push-to-main job with a paths filter"
paths = re.findall(r"- '([^']+)'", push[1])
assert "tools/console/**" in paths and "!tools/console/tests/**" in paths and not any(p.startswith("oren2") for p in paths), paths
assert "workflow_run" not in wf and "schedule" not in wf, "no rerun on every green main: only a console change deploys"
assert "oren2/" not in wf.split("name: console-deploy", 1)[1] and "deploy.sh" not in wf, "the console job never builds or deploys the game"
game = (ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
assert "tools/console/deploy.py" not in game and "sw-factory" not in game, "the game deploy does not deploy the console"

# ---- deploy.py with a fake Cloudflare ----
class CF:
    def __init__(self, project=200, dbs=("sw-factory",), bound="DBID", mig=200, up=200):
        self.project, self.dbs, self.bound, self.mig, self.up, self.log = project, dbs, bound, mig, up, []
    def __call__(self, method, path, body=None, raw=None, ctype=None):
        self.log.append((method, path, raw if raw is not None else body))
        if path.startswith("/pages/projects/") and path.endswith("/deployments"): return self.up, {"success": self.up == 200, "result": {"url": "https://abc.sw-factory.pages.dev"}, "errors": [{"message": "boom"}]}
        if path.startswith("/pages/projects/"): return self.project, {"result": {"deployment_configs": {"production": {"d1_databases": {"DB": {"id": self.bound}}}}}}
        if path.startswith("/d1/database?name="): return 200, {"result": [{"name": n, "uuid": "DBID"} for n in self.dbs if n in path]}
        if "/query" in path: return self.mig, {}
        raise AssertionError(path)
ENV = {"DEPLOY_ENABLED": "1", "CLOUDFLARE_API_TOKEN": "tok"}
def run(cf, env=ENV):
    lines = []; rc = D.main(env=env, call=cf, build=lambda: b"export default{}", out=lines.append); return rc, "\n".join(lines)

cf = CF(); rc, o = run(cf)
assert rc == 0 and o.startswith("ok https://"), o
posts = [x for x in cf.log if x[0] == "POST"]
assert len(posts) == len(list((ROOT / "tools/console/migrations").glob("*.sql"))) + 1 and posts[-1][1] == "/pages/projects/sw-factory/deployments" and all("/d1/database/DBID/query" in p[1] for p in posts[:-1])
assert b"_worker.js" in posts[-1][2] and b"export default{}" in posts[-1][2]
rc, o = run(CF(project=404)); assert rc == 0 and "not set up yet" in o, o                    # before the owner script: a green no-op, nothing written
c = CF(project=404); run(c); assert all(x[0] == "GET" for x in c.log)
for switch in ("", "0"):                 # #6803: the game's switch is off in this repo after the flip; the console still goes live
    c = CF(); rc, o = run(c, {**ENV, "DEPLOY_ENABLED": switch}); assert rc == 0 and o.startswith("ok https://") and c.log[-1][0] == "POST", o
assert "DEPLOY_ENABLED" not in "".join(l for l in wf.splitlines(True) if not l.lstrip().startswith("#")), "the console job no longer reads the game's switch"
rc, o = run(CF(dbs=()))        ; assert rc == 1 and "not found" in o
rc, o = run(CF(bound="OTHER")) ; assert rc == 1 and "not bound to its own database" in o, o   # never deploys onto a database that is not its own
rc, o = run(CF(mig=500))       ; assert rc == 1 and "migration" in o
rc, o = run(CF(up=500))        ; assert rc == 1 and "upload failed" in o and "tok" not in o
for bad in ({"CONSOLE_PROJECT": "oren-game"}, {"CONSOLE_DB": "oren-game"}):
    c = CF(); rc, o = run(c, {**ENV, **bad}); assert rc == 1 and "game's" in o and not c.log, o
print("ok: test_console_deploy")
