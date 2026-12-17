"""#3710 tests: the private project registry (projects.local.toml merged over projects.toml) and the private project-name list
(scrub + pre-push guard). Dummy names only. Run: python3 tools/test_projects_private.py"""
import os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT / "tools" / "runner"))
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
for k in ("PROJECTS_TOML", "PROJECTS_LOCAL_TOML", "PRIVATE_PROJECT_NAMES", "PRIVATE_PROJECT_NAMES_FILE", "PRIVATE_NAMES", "PRIVATE_NAMES_FILE"): os.environ.pop(k, None)
import projects as P, file as F, scrub as S, name_guard as G

d = Path(tempfile.mkdtemp())
main_t, local_t = d / "projects.toml", d / "projects.local.toml"
main_t.write_text('default = "infra"\n[project.infra]\nrepo = "x/infra"\nkind = "infra"\npaths = ["tools/"]\n', encoding="utf-8")
local_t.write_text('[project.zzdummy]\nrepo = "x/zz-dummy-repo"\nkind = "app"\nprivate = true\npaths = ["zzdummy/"]\n'
                   'checkout = "/work/zzdummy"\nowner_only = ["AGENTS.md", "docs/agent/"]\n', encoding="utf-8")

# 1. merge: the private project is listed; the public ones are unchanged
reg = P.load(main_t, local=local_t)
assert set(reg["project"]) == {"infra", "zzdummy"} and reg["default"] == "infra"
assert P.repo_for("zzdummy", reg) == "x/zz-dummy-repo"
assert P.project_for_path("zzdummy/a.txt", reg) == ("zzdummy", "")
# 2. no private file = behaviour unchanged (also a missing path)
assert P.load(main_t) == P.load(main_t, local=d / "nope.toml") and set(P.load(main_t)["project"]) == {"infra"}
# 3. the private file may override a field of a public project and cannot drop a public project
local2 = d / "l2.toml"; local2.write_text('[project.infra]\ncheckout = "/work/infra"\n', encoding="utf-8")
r2 = P.load(main_t, local=local2)
assert r2["project"]["infra"]["repo"] == "x/infra" and r2["project"]["infra"]["checkout"] == "/work/infra"
# 4. checkout / owner_only: returned; a missing field means none
assert P.checkout("zzdummy", reg) == "/work/zzdummy" and P.owner_only("zzdummy", reg) == ["AGENTS.md", "docs/agent/"]
assert P.checkout("infra", reg) == "" and P.owner_only("infra", reg) == []
# 5. env/home wiring: with the explicit env the default load() merges it; PROJECTS_TOML alone isolates tests from the home file
os.environ["PROJECTS_TOML"] = str(main_t)
assert set(P.load()["project"]) == {"infra"}
os.environ["PROJECTS_LOCAL_TOML"] = str(local_t)
assert "zzdummy" in P.load()["project"]
del os.environ["PROJECTS_TOML"], os.environ["PROJECTS_LOCAL_TOML"]
# 6. file.py and the dashboard list the private project
f = F.plan("issue", "zzdummy", "t", "b", reg=reg)
assert f["repo"] == "x/zz-dummy-repo" and F.resolve(None, ["zzdummy/x.txt"], reg)[0] == "zzdummy"
sys.argv.append("--dry-run")
import dashboard as D
assert "zzdummy" in D.projects_card(reg) and "x/zz-dummy-repo" in D.projects_card(reg)
import topics as T
assert "zzdummy" in T.P.projects(reg)   # the board reads the registry through the same call

# 7. the private project-name list is separate from the kid-name list
pn = d / "private_projects.txt"; pn.write_text("# comment\nZzSecretApp\n\n", encoding="utf-8")
os.environ["PRIVATE_PROJECT_NAMES_FILE"] = str(pn); os.environ["PRIVATE_PROJECT_NAMES"] = "other-zz"
assert S.project_names() == ["ZzSecretApp", "other-zz"] and S.names() == []
del os.environ["PRIVATE_PROJECT_NAMES_FILE"], os.environ["PRIVATE_PROJECT_NAMES"]
os.environ["PRIVATE_NAMES"] = "ZzKid"; assert S.project_names() == []; del os.environ["PRIVATE_NAMES"]
# 8. scrub removes the project name from a bot write, also inside a path/word, not the kid-name replacement
assert S.scrub_projects("work on ZzSecretApp and zzsecretapp-core", ["ZzSecretApp"]) == "work on the private project and the private project-core"
cmd, _ = S.scrub_cmd(["gh", "issue", "comment", "5", "--body", "ZzSecretApp is ready; ZzKid too"], ns=["ZzKid"], pns=["ZzSecretApp"])
assert cmd[-1] == "the private project is ready; the kid too", cmd
cmd, _ = S.scrub_cmd(["gh", "issue", "comment", "5", "--body", "ZzSecretApp"], ns=[], pns=["ZzSecretApp"])   # no kid names: the project list still works
assert cmd[-1] == "the private project", cmd
assert S.scrub_cmd(["gh", "issue", "view", "5"], pns=["ZzSecretApp"])[0] == ["gh", "issue", "view", "5"]   # reads pass
# a kid-name-only call is unchanged
assert S.scrub("ZzKid", ["ZzKid"]) == "the kid"
assert S.scrub("ZzSecretApp", ["ZzKid"]) == "ZzSecretApp"
# the dashboard line counts, never names
assert "ZzSecretApp" not in S.status_line([], ["ZzSecretApp"]) and "1 private project" in S.status_line([], ["ZzSecretApp"])

# 9. the pre-push guard refuses a private project name in an added line, a message or a path-less diff; prints no name
import subprocess
def git(*a, cwd): return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout
g = tempfile.mkdtemp()
git("init", "-q", "-b", "main", cwd=g); git("config", "user.email", "a@b.c", cwd=g); git("config", "user.name", "t", cwd=g)
(Path(g) / "a.txt").write_text("hello\n"); git("add", ".", cwd=g); git("commit", "-qm", "base", cwd=g)
git("checkout", "-qb", "lane", cwd=g)
(Path(g) / "a.txt").write_text("hello\nclean line\n"); git("commit", "-qam", "clean", cwd=g)
import io, contextlib
def run(*a, **kw):
    out = io.StringIO()
    with contextlib.redirect_stdout(out): rc = G.main(list(a), cwd=g, env={}, names=[], **kw)
    return rc, out.getvalue()
rc, out = run("main..lane", project_names=["ZzSecretApp"], count=lambda *a: 0)
assert rc == 0 and "ok" in out, out
(Path(g) / "a.txt").write_text("hello\nuses zzsecretapp here\n"); git("commit", "-qam", "dirty", cwd=g)
rc, out = run("main..lane", project_names=["ZzSecretApp"], count=lambda *a: 0)
assert rc == 1 and "ZzSecretApp".lower() not in out.lower() and "private project name" in out, out
git("checkout", "-q", "main", cwd=g); git("checkout", "-qb", "lane2", cwd=g)
(Path(g) / "b.txt").write_text("fine\n"); git("add", ".", cwd=g); git("commit", "-qm", "about ZzSecretApp", cwd=g)
rc, out = run("main..lane2", project_names=["ZzSecretApp"], count=lambda *a: 0)
assert rc == 1 and "<message>" in out, out
# the project list works without any kid name; no names at all = the old warning
rc, out = run("main..lane", project_names=["QqOther"], count=lambda *a: 0)
assert rc == 0 and "ok" in out
rc, out = run("main..lane", project_names=[])
assert rc == 0 and "WARNING" in out
# the kid-name check still uses only the kid list
rc, out = G.main(["main..lane"], cwd=g, env={}, names=["ZzKid"], count=lambda *a: 0, project_names=[]), None
assert rc == 0
print("ok")
