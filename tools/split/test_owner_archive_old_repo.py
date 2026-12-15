# #1637 (move end T5): python tools/split/test_owner_archive_old_repo.py  (fake gh + fake watch clock; nothing touches the network)
import json, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import owner_archive_old_repo as A

import atexit, shutil
A.BACKUP_DIR = Path(tempfile.mkdtemp(prefix="bk-")); atexit.register(shutil.rmtree, A.BACKUP_DIR, True)   # no temp folder left behind
OLD, NEW, NOW, DAY = "me/oldrepo", "me/sw-factory", 2_000_000_000, 86400
WATCH_OK = {"start": NOW - DAY - 60, "done": NOW - 30}
def state(private=False, archived=False, actions=True, login="me"):
    return {"user": {"login": login}, f"repos/{OLD}": {"private": private, "archived": archived},
            f"repos/{OLD}/actions/permissions": {"enabled": actions}, f"repos/{OLD}/actions/runs?status=in_progress": {"total_count": 0},
            f"repos/{OLD}/actions/runs?status=queued": {"total_count": 0},
            f"repos/{OLD}/actions/secrets?per_page=100": {"secrets": [{"name": "CLOUDFLARE_API_TOKEN"}, {"name": "KID_NAME"}, {"name": "MERGE_APP_KEY"}]}}
def run(argv, st=None, watch=WATCH_OK, infra=NEW):
    st = st or state(); ran = []; buf = []
    A.READ = lambda p: (0, json.dumps(st[p])) if p in st else (1, "HTTP 404")
    A.EXEC = lambda c, b=None: (ran.append(" ".join(c)) or (0, ""))
    A.WATCH = lambda: watch; A.INFRA = lambda: infra; A.NOW = lambda: NOW
    return A.main(argv, out=buf.append), ran, "\n".join(buf)

# refuses (changes nothing) while the new repo has not been green for a day
for w in ({}, {"start": NOW - 3600}, {"start": NOW - DAY - 60}, {"start": NOW - 10, "done": NOW - 5}):
    rc, ran, txt = run(["--old", OLD, "--new", NEW], watch=w)
    assert rc == 2 and not ran and "REFUSED" in txt and "green" in txt and not list(A.BACKUP_DIR.iterdir()), (w, txt)
rc, ran, txt = run(["--old", OLD, "--new", NEW], infra=OLD)       # config must already point at the new repo
assert rc == 2 and not ran and "REFUSED" in txt, txt
rc, ran, txt = run(["--old", OLD, "--new", NEW], st=state(login="other"))
assert rc == 2 and not ran and "another account" in txt, txt
# a run in progress in the old repo: refused
st = state(); st[f"repos/{OLD}/actions/runs?status=in_progress"] = {"total_count": 1}
rc, ran, txt = run(["--old", OLD, "--new", NEW], st=st); assert rc == 2 and not ran and "running" in txt, txt
# step 2 (private) refuses while the old repo is not frozen
for st in (state(), state(archived=True), state(actions=False)):
    rc, ran, txt = run(["--old", OLD, "--new", NEW, "--private"], st=st)
    assert rc == 2 and not ran and "not frozen" in txt, (st, txt)
# dry run: prints plan, backup note and undo; changes nothing, no backup file
for flag in ("--check",):
    rc, ran, txt = run(["--old", OLD, "--new", NEW, flag])
    assert rc == 0 and not ran and "UNDO" in txt and "nothing was changed" in txt and not list(A.BACKUP_DIR.iterdir()), txt
    assert "actions/permissions" in txt and "archived=true" in txt and "private" not in txt.split("UNDO")[0].replace("--private", ""), txt
# step 1: backup first, Actions off BEFORE archive, never private
rc, ran, txt = run(["--old", OLD, "--new", NEW])
assert rc == 0 and len(list(A.BACKUP_DIR.iterdir())) == 1 and len(ran) == 4, (txt, ran)
assert "actions/permissions" in ran[0] and "enabled=false" in ran[0] and "archived=true" in ran[3] and not any("private" in c for c in ran), ran
b = json.loads(next(A.BACKUP_DIR.iterdir()).read_text()); assert b["found"]["archived"] is False, b
assert "UNDO" in txt and ("unarchive" in txt.lower() or "archived=false" in txt), txt
# #3366: the freeze deletes the deploy secrets that exist (after Actions off, before archive); backup note = names + date, no values; undo names 796a
assert len(ran) == 4 and "DELETE" in ran[1] and ran[1].endswith("secrets/CLOUDFLARE_API_TOKEN") and ran[2].endswith("secrets/KID_NAME") and "archived=true" in ran[3], ran
assert not any("MERGE_APP_KEY" in c for c in ran)
assert b["secrets_deleted"] == ["CLOUDFLARE_API_TOKEN", "KID_NAME"] and b["date"] and "MERGE_APP_KEY" not in json.dumps(b), b
assert "796a" in txt and "CLOUDFLARE_API_TOKEN" in txt.split("UNDO secrets")[1], txt
rc, ran, txt = run(["--old", OLD, "--new", NEW, "--check"])        # --check lists what it would delete, changes nothing
assert rc == 0 and not ran and "would delete" in txt and "CLOUDFLARE_API_TOKEN, KID_NAME" in txt and "MERGE_APP_KEY" not in txt, txt
st = state(); st[f"repos/{OLD}/actions/secrets?per_page=100"] = {"secrets": []}      # none to delete: the old 2-step freeze
rc, ran, txt = run(["--old", OLD, "--new", NEW], st=st); assert rc == 0 and len(ran) == 2 and "none" in txt, (ran, txt)
st = state(); del st[f"repos/{OLD}/actions/secrets?per_page=100"]                   # unreadable list: refuse, nothing changes
rc, ran, txt = run(["--old", OLD, "--new", NEW], st=st); assert rc == 2 and not ran and "secrets" in txt, txt
# step 2 on a frozen repo: private
frozen = state(archived=True, actions=False)
rc, ran, txt = run(["--old", OLD, "--new", NEW, "--private"], st=frozen)
assert rc == 0 and len(ran) == 3, (ran, txt)
assert "archived=false" in ran[0] and "visibility=private" in ran[1] and "private=true" in ran[1] and "archived=true" in ran[2] and not any("actions/permissions" in c for c in ran), ran
assert "archived=false" in txt.split("UNDO")[0] and "archived=true" in txt.split("UNDO")[0]
# private fails on the archived repo's way: the repo is archived again
fails = []
def ex(c, b=None):
    fails.append(" ".join(c)); return (1, "boom") if "visibility" in c[-3:] or "visibility=private" in " ".join(c) else (0, "")
rc, ran, txt = run(["--old", OLD, "--new", NEW, "--private"], st=frozen)
A.EXEC = ex; buf = []; rc = A.main(["--old", OLD, "--new", NEW, "--private"], out=buf.append)
assert rc == 2 and fails[-1].endswith("archived=true") and "archived again" in "\n".join(buf), (fails, buf)
rc, ran, txt = run(["--old", OLD, "--new", NEW, "--private", "--check"], st=frozen)
assert rc == 0 and not ran and "archived=false" in txt and "nothing was changed" in txt, txt
# verify = the done check: OK only when private + archived + actions off + no runs
rc, ran, txt = run(["--old", OLD, "--verify"], st=frozen); assert rc == 1 and not ran and "NOT" in txt and "private" in txt, txt
rc, ran, txt = run(["--old", OLD, "--verify"], st=state(private=True, archived=True, actions=False))
assert rc == 0 and not ran and txt.strip().endswith("OK"), txt
st = state(private=True, archived=True, actions=False); st[f"repos/{OLD}/actions/runs?status=queued"] = {"total_count": 2}
rc, ran, txt = run(["--old", OLD, "--verify"], st=st); assert rc == 1 and "runs" in txt, txt
# the way back is in the header, unknown flag = exit 2
head = Path(A.__file__).read_text(encoding="utf-8").split('"""')[1]
assert "WAY BACK" in head and "unarchive" in head.lower() and "public" in head, head
for bad in ("--force", "--dry-run"):
    r = subprocess.run([sys.executable, A.__file__, "--old", OLD, "--new", NEW, bad], capture_output=True, text=True); assert r.returncode == 2, (bad, r)
print("ok #1637 archive old repo")
