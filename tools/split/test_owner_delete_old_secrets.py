# #3684: python tools/split/test_owner_delete_old_secrets.py  (fake gh; nothing touches the network). In EVERY failing case no delete call is made.
import json, sys, tempfile, atexit, shutil
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import owner_delete_old_secrets as D

D.BACKUP_DIR = Path(tempfile.mkdtemp(prefix="bk-")); atexit.register(shutil.rmtree, D.BACKUP_DIR, True)
OLD, NEW, NEW2 = "me/oldrepo", "me/sw-factory", "me/oren-game"
BOTH = {"secrets": [{"name": "CLOUDFLARE_API_TOKEN"}, {"name": "KID_NAME"}, {"name": "OTHER"}], "total_count": 3}
def sec(r): return f"repos/{r}/actions/secrets?per_page=100"
def state(**over):
    st = {"user": {"login": "me"}, f"repos/{OLD}": {"archived": True}, sec(OLD): BOTH, sec(NEW): BOTH, sec(NEW2): BOTH}
    st.update(over); return st
def run(argv, st=None):
    st = st or state(); ran = []; buf = []
    D.READ = lambda p: (0, json.dumps(st[p])) if p in st and st[p] != "FAIL" else (1, "HTTP 500")
    D.EXEC = lambda c, b=None: (ran.append(" ".join(c)) or (0, ""))
    D.NOW = lambda: 2_000_000_000
    D.DEPLOY = lambda: DEPLOYING
    return D.main(argv, out=buf.append), ran, "\n".join(buf)
ARGS = ["--old", OLD]
DEPLOYING = [NEW, NEW2]   # stands for projects.toml
deletes = lambda ran: [c for c in ran if "DELETE" in c]

# both present in every deploying repo: unarchive, delete exactly the two names, archive again; backup of the names only (never values)
rc, ran, txt = run(ARGS)
assert rc == 0 and len(deletes(ran)) == 2, (txt, ran)
assert "archived=false" in ran[0] and "archived=true" in ran[-1], ran
assert any(f"secrets/CLOUDFLARE_API_TOKEN" in c for c in deletes(ran)) and any("secrets/KID_NAME" in c for c in deletes(ran)) and not any("OTHER" in c for c in ran), ran
assert len(list(D.BACKUP_DIR.iterdir())) == 1 and "UNDO" in txt
# --check: same verdict, changes nothing
for d in D.BACKUP_DIR.iterdir(): d.unlink()
rc, ran, txt = run(ARGS + ["--check"]); assert rc == 0 and not ran and "nothing was changed" in txt and not list(D.BACKUP_DIR.iterdir()), txt
# one missing (in the second repo, then in the first): says which, exit non-zero, no call at all
for repo, gone in ((NEW2, "KID_NAME"), (NEW, "CLOUDFLARE_API_TOKEN")):
    st = state(**{sec(repo): {"secrets": [{"name": n} for n in ("CLOUDFLARE_API_TOKEN", "KID_NAME") if n != gone], "total_count": 1}})
    for extra in ([], ["--check"]):
        rc, ran, txt = run(ARGS + extra, st); assert rc == 2 and not ran and repo in txt and gone in txt and "REFUSED" in txt, (txt, ran)
# list call fails / answer is not a list / partial answer (more secrets than returned)
for bad in ("FAIL", {"oops": 1}, None, {"secrets": [{"name": "CLOUDFLARE_API_TOKEN"}, {"name": "KID_NAME"}], "total_count": 5}):
    for extra in ([], ["--check"]):
        rc, ran, txt = run(ARGS + extra, state(**{sec(NEW2): bad})); assert rc == 2 and not ran and NEW2 in txt and "REFUSED" in txt and not list(D.BACKUP_DIR.iterdir()), (bad, txt, ran)
# the old repo's own list unreadable, other account: nothing runs
rc, ran, txt = run(ARGS, state(**{sec(OLD): "FAIL"})); assert rc == 2 and not ran, txt
rc, ran, txt = run(ARGS, state(user={"login": "other"})); assert rc == 2 and not ran and "another account" in txt, txt
# a deploy repo equal to the old repo does not count as a new holder
DEPLOYING[:] = [OLD]; rc, ran, txt = run(ARGS); assert rc == 2 and not ran and "still deploys" in txt, txt
DEPLOYING[:] = []; rc, ran, txt = run(ARGS); assert rc == 2 and not ran, txt
DEPLOYING[:] = [NEW, NEW2]
# a missing total_count is a failure, not 0
rc, ran, txt = run(ARGS, state(**{sec(NEW): {"secrets": []}})); assert rc == 2 and not ran and "total_count" in txt, txt
# the real projects.toml names deploying repos itself; the flag --deploy-repo no longer exists
assert D.deploying(), "projects.toml has a deploying project"
try: D.main(ARGS + ["--deploy-repo", NEW], out=print); assert False
except SystemExit as e: assert e.code == 2
# unknown flag = exit 2 before anything
try: D.main(ARGS + ["--force"], out=print); assert False
except SystemExit as e: assert e.code == 2
# already gone from the old repo: nothing to do, no call
rc, ran, txt = run(ARGS, state(**{sec(OLD): {"secrets": [{"name": "OTHER"}], "total_count": 1}})); assert rc == 0 and not ran and "nothing to delete" in txt, txt
# a delete that fails stops, archives the old repo again
buf = []; D.EXEC = lambda c, b=None: (ran.append(" ".join(c)) or ((1, "boom") if "DELETE" in " ".join(c) else (0, ""))); ran = []
st = state(); D.READ = lambda p: (0, json.dumps(st[p]))
assert D.main(ARGS, out=buf.append) == 2 and "archived=true" in ran[-1] and len(deletes(ran)) == 1, ran
print("OK")
