"""#5597: an owner order is first also in same-file order, and one past the ETA given to the owner raises an alarm to the orchestrator and a note to the owner.
Run: python3 tools/runner/test_5597.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import json, sys, time; sys.argv.append("--dry-run")
import repos; repos.GAME = ""
import runner as R; R.FACTORY_MAX = 100; R.CANARY_SLOT = 0
import watchdog as W, ghcache, owner_push, eta

OO = "owner-order"
GV = {"lanes": 5, "stop": False, "pace_far": False}
def mk(n, files, *extra, lane="pack"):
    return {"number": n, "labels": ["ready-for-agent", lane, *extra], "createdAt": f"2026-01-{n:02d}", "body": "edit " + " and ".join(files) + "\n\n## Acceptance\n- [ ] `x` ends with y\n"}
def running(n, files, lane="pack"): return {**mk(n, files, lane=lane), "labels": ["in-progress", lane]}
def pick(issues, lanes=5):
    return sorted(c["number"] for c, _ in R.pass_choice(issues, 0, lanes, {**GV, "lanes": lanes}, 0, lambda n: False, off=lambda n: False))

A, B, C = "tools/runner/alerts.py", "tools/runner/board_check.py", "tools/runner/eta.py"
# --- 1. same-file order: the owner order takes the file before an older / more urgent task of the same pass ---
assert pick([mk(1, [A], "P0"), mk(2, [A], OO)]) == [2], "the order gets the file"
assert pick([mk(1, [A], "fast-path"), mk(2, [A], OO)]) == [2], "also past a fast-path pick, which select() lists first"
# ... an order that waits for a running task's file keeps its OTHER files: nobody else takes them meanwhile
q = [running(1, [A]), mk(2, [A, B], OO), mk(3, [B], "P0"), mk(4, [C])]
assert pick(q) == [4], (pick(q), "3 would take a file the waiting order needs")
assert "owner order" in R.PICK_REFUSED[3] and B in R.PICK_REFUSED[3] and "names the same file" in R.PICK_REFUSED[3], R.PICK_REFUSED
assert pick(q[1:]) == [2, 4], "the running task is done: the order starts, 3 waits behind it"
# ... also an order that waits for a core slot
R.CFG["max_core"] = 1
assert pick([running(1, [C], lane="core"), mk(2, [B], OO, lane="core"), mk(3, [B])]) == [], "the order waits for the core slot and its file stays free for it"
# ... a task with no shared file, and another owner order, are not held by this rule
assert pick([running(1, [A]), mk(2, [A, B], OO), mk(3, [B], OO)]) == [3]
# ... an order that cannot start anyway (refused by a start check) holds no file
got = R.pass_choice([mk(2, [B], OO), mk(3, [B])], 0, 5, GV, 0, lambda n: n == 2, off=lambda n: False)
assert [c["number"] for c, _ in got] == [3], got
# ... the other readers of the same-file rule name the same reason
import ready_hold
assert ready_hold._same_file_fn([running(1, [A]), mk(2, [A, B], OO), mk(3, [B])])(mk(3, [B]))

# --- 2. past the ETA given to the owner: the orchestrator AND the owner hear it, once ---
NOW = time.time(); H = 3600
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def order(n, labels=(OO, "pack"), title="t"):
    return {"number": n, "title": title, "createdAt": iso(NOW - 20 * H), "updatedAt": iso(NOW), "body": "", "labels": [{"name": l} for l in labels]}
# 1 late and running; 2 ETA still ahead; 3 no ETA; 4 late and waiting for the owner; 5 late but closed; 6 not an owner order
cache = {"open": [order(1, (OO, "pack", "in-progress")), order(2), order(3), order(4, (OO, "pack", "ready-for-human")), order(6, ("pack",))], "closed": [order(5)], "prs": [], "game": {}}
def given(n, at_h, eta_h): eta.log_eta({"issue": n, "ts": NOW + eta_h * H, "ahead": 0, "chain": 0}, NOW + at_h * H, R.RUNS / "eta.jsonl")
given(1, -10, -5); given(1, -1, +3)      # a later re-estimate does not hide the missed promise
given(2, -10, +2); given(4, -10, -1); given(5, -10, -1); given(6, -10, -1)
orch, owner, down = [], [], [True]
ghcache.load = ghcache.view = lambda: cache
W.log = lambda *a: None
W._send_to = lambda who, text: orch.append((who, text))
def send(text, **k):
    if down[0]: return 0
    owner.append(text); return 1
owner_push.send = send
def late(): return [t for _, t in orch if "ETA" in t]

W.owner_order_tick()
assert len(late()) == 1 and "#1 " in late()[0] and "#4 " in late()[0], orch
assert not any(f"#{n} " in late()[0] for n in (2, 3, 5, 6)), late()
assert all(who == "orchestrator" for who, _ in orch) and owner == []
down[0] = False; W.owner_order_tick()
assert len(owner) == 1 and "#1" in owner[0] and "#4" in owner[0] and "#2" not in owner[0], owner
assert len(late()) == 1, "the orchestrator is not told twice because the owner note failed"
W.owner_order_tick()
assert len(owner) == 1 and len(late()) == 1, "once per order"
print("ok #5597 owner orders first, late ETA alarmed")
