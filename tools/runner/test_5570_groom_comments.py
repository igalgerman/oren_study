# #5570: the groom close check must see a comment posted a minute earlier. The watchdog's status file (up to 180 s old; a cloud worker's
# comment is no write of ours, so nothing marks the issue dirty) answered `gh issue view --json comments` with the old list.
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import json, subprocess, time
import findwork, ghcache, runner as R

ghcache.RUNS.mkdir(parents=True, exist_ok=True)
ghcache._save({"ts": time.time() - 60, "open": [{"number": 5565, "title": "Find work: groom the backlog", "labels": [], "comments": []}],
               "closed": [], "prs": [], "open_complete": True})
FRESH = [{"body": "Runner: started", "user": {"login": "bot"}}] * 100 + [{"body": "Groomed:\n- Made ready-for-agent: #2540 #5356", "user": {"login": "o"}}]   # 2 pages
broken = False

def fake_gh(argv, *a, **k):
    args = [str(x) for x in argv]
    path = next((x for x in args if x.startswith(f"repos/{R.REPO}/issues/5565/comments")), None)
    if broken or not path: return subprocess.CompletedProcess(args, 1, "", "HTTP 502")
    page = 2 if "&page=2" in path else 1
    return subprocess.CompletedProcess(args, 0, json.dumps(FRESH[(page - 1) * 100:page * 100]), "")

subprocess.run = fake_gh
assert findwork.groom_close_ok(R.groom_comments(5565)), "FAIL: the groom close check read an old comment list"
broken = True
R.poll_sleep = lambda s: None
assert R.groom_comments(5565) is None and "could not be read" in R.groom_close_why(5565)   # unreadable: the close is refused
print("ok")
