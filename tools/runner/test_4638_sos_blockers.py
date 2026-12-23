"""#4638 (fix round 3): after PR 4785 sos_tick was still abandoned at 240 s with 52-82 gh calls. The live read left: stall_counts -> pending_nums -> owner_waiting ->
_unchained -> blocker_open(g) = one `gh issue view` per stacked blocker of every issue whose PR waits for the owner (its 60 s cache is gone by the next 2-min tick),
and pending_nums runs several times per stall_counts. The stall alarm already holds the full open-issue list, so it answers 'is #g open' from that list.
The live gh calls of one stall_counts do not grow with the number of owner-held, stacked issues.
Run: python3 tools/runner/test_4638_sos_blockers.py"""
import os, tempfile, json; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import fakegh
rec = os.path.join(tempfile.mkdtemp(prefix="rec-"), "gh.jsonl")
fakegh.install(record=rec, reply='{"state": "OPEN", "labels": []}')
import sys
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R

def iss(n, labels, body="## Acceptance\n- [ ] x"):
    return {"number": n, "labels": labels, "createdAt": "2026-12-01T00:00:00Z", "updatedAt": "2026-12-01T00:00:00Z", "title": f"t{n}", "body": body,
            "author": {"login": "igalgerman"}, "comments": []}

def world(k):
    """k issues whose PR waits for the owner's merge-OK, each stacked on its own parent (open: 1000+j for even j, closed: not in the list for odd j),
    and a ready issue blocked by each of them."""
    out = []
    for j in range(k):
        n, parent = 100 + j, 1000 + j
        d = R.RUNS / str(n); d.mkdir(parents=True, exist_ok=True)
        (d / "merge_ok_hold").write_text(json.dumps({"pr": 5000 + j, "sha": "abc"}), encoding="utf-8")
        (d / "stacked_on").write_text(json.dumps({str(parent): {"pr": 6000 + j, "sha": "def"}}), encoding="utf-8")
        out.append(iss(n, ["in-progress", "pack"]))
        if j % 2 == 0: out.append(iss(parent, ["in-progress", "pack"]))
        out.append(iss(200 + j, ["ready-for-agent", "pack"], body=f"## Acceptance\n- [ ] x\n\nBlocked by: #{n}"))
    return out

def calls(k):
    R._BLOCKER_CACHE.clear(); R._DUE_CACHE.clear()
    if os.path.exists(rec): os.remove(rec)
    c = R.stall_counts(world(k), None)
    return (len(open(rec).read().splitlines()) if os.path.exists(rec) else 0), c

a, _ = calls(3)
b, c = calls(30)
assert a == 0 and b == 0, f"the stall alarm reads no blocker state live (it has the open list): {a} for 3, {b} for 30"
# the answer is the same as the live one: an open parent keeps its child chained (its dependents are blocked), a closed parent does not
assert c["held"].get(200) and "#100" in c["held"][200], ("open parent: #200 waits behind #100", c["held"].get(200))
assert 201 not in c["held"], ("closed parent: #201 is not held at all (#4870: exact, not only 'not behind #101')", c["held"].get(201))
assert c["held"][200] == "blocked behind #100 (running)", c["held"][200]
# outside the stall alarm blocker_open still asks GitHub (the runner's own pass is unchanged)
R._BLOCKER_CACHE.clear()
if os.path.exists(rec): os.remove(rec)
v = R.blocker_open(4242); n_live = len(open(rec).read().splitlines()) if os.path.exists(rec) else 0
assert v is True and n_live >= 1, ("a normal call reads live", v, n_live)
print("ok #4638 stall_counts: no live blocker reads", a, b)
