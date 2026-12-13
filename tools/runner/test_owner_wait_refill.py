"""#3294: a PR waiting for the owner never leaves a lane idle. All top tasks depend on an owner-waiting PR -> they all start (stacked);
0 startable because of owner cards -> the backlog refill (find-work groom issue) runs. Run: python3 tools/runner/test_owner_wait_refill.py"""
import os, json, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import runner as R, findwork as FW; R.FACTORY_MAX = 100   # #3766
def iss(n, body=""): return {"number": n, "labels": ["ready-for-agent", "pack"], "body": body, "createdAt": "2026-12-01T00:00:00Z", "title": f"t{n}"}
(R.RUNS / "10").mkdir(parents=True, exist_ok=True)
R._resume_file(10, "merge_ok_hold").write_text(json.dumps({"pr": 900, "sha": "a" * 40, "issues": [10]}))
b = [{**iss(10), "labels": ["ready-for-agent", "pack", "in-progress", "owner-merge"]}] + [iss(n, "Blocked by: #10") for n in (11, 12, 13)]
picks = [c["number"] for c in R.select(b, 4, open_nums=R.pending_nums(b))]
assert picks == [11, 12, 13], picks      # every top task depends on the owner-waiting PR: all start stacked, no lane idles
# refill: 0 startable, 3 held by owner cards, free lanes -> one groom issue; an owner approval is never touched (only an issue is filed)
filed = []; sent = []
r = FW.tick(1e9, tempfile.mkdtemp(), {}, sent.append, lambda t, body: (filed.append(t) or (0, "")), [], (0, 0, 3), {}, owner_held=3)
assert r and r["groom"] and len(filed) == 1 and "3 held by owner cards" in r["why"][0], (r, filed)
assert FW.decide([], (2, 0, 3), {}, owner_held=3) is None           # startable work exists: no refill
assert FW.decide([], (0, 0, 3), {}, owner_held=0) is None           # nothing held by the owner and no usage alarm: not this rule
assert FW.decide([], (0, 3, 3), {}, owner_held=3) is None           # no free lane
assert FW.decide([], (0, 0, 3), {}, groom_open=True, owner_held=3) is None   # one refill at a time
print("ok #3294 refill")
