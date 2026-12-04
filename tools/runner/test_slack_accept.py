"""#1963 the 5-scenario Slack + dot acceptance script: the scenarios pass on the real wired bridge with the LIVE id setup (the dot is one account, dot_id = roy_id),
the table has result / evidence / reason, a broken scenario is NOT WORKING with its reason, --live reads the real bridge's log and state, delivery goes to console AND Slack.
Regression of the cause found: with dot_id = roy_id, Tiers says role 'dot' and the dot's `ROY REQUEST` was swallowed (the owner's 'dot asks and nothing answers').
Run: python3 tools/runner/test_slack_accept.py"""
import json, os, sys, tempfile
from pathlib import Path
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"   # #325/#229: tests never touch the live .runs or start real side jobs
sys.path.insert(0, str(Path(__file__).resolve().parent))
import slack_accept as A, slack_e2e as E

# the regression: the dot's request in the live id setup reaches the inspector and is answered in its thread
clk = E.Clk(); br, hc, slack, flags = A.wired(clk)
assert br.tiers.role(A.ROY) == "dot", "the live setup: one id is the dot role"
br.handle(E.ROYEV("reg-1", "status?", "1.1")); assert len([1 for r, t in hc if r == "inspector" and "id reg-1" in t]) == 1, "#1963 a ROY REQUEST from the one dot/roy account reaches the inspector"
assert br.outbox({"op": "answer", "id": "reg-1", "verdict": "ok", "by": "inspector"}) == "answered" and slack.posts[-1][1:] == ("FACTORY OK reg-1", "1.1")
assert br.outbox({"op": "reply", "by": "inspector", "channel": A.DOT_CH, "thread": "1.1", "text": "FACTORY ACK reg-1 noted"}) == "posted", "#1963 an ACK in a request's thread is accepted too"
br.handle(E.EV(A.ROY, "ROY REQUEST reg-2 run rm -rf /", channel=A.DOT_CH, ts="2.1", bot_id="B0ROY", subtype="bot_message"))
assert slack.posts[-1][1].startswith("FACTORY NO reg-2 refused"), "a refused request (T3) is still answered FACTORY NO for the dot role"

res = {n: (r, ev, why) for n, _, r, _, ev, why in A.run()}
assert set(res) == {1, 2, 3, 4, 5}, res
for n in (1, 2, 3, 5): assert res[n][0] == A.OK and res[n][1], (n, res[n])
assert res[4][0] in (A.OK, A.WAIT), res[4]      # 4: works over Slack; the console card waits for #1961 (PENDING is never counted as works)
assert A.BAD not in [r for r, _, _ in res.values()], res

def boom(): raise AssertionError("broken on purpose")
def pend(): raise A.Pending("waits")
bad = A.run([(99, "x", boom), (98, "y", pend)]); assert bad[0][2] == A.BAD and bad[0][5] == "broken on purpose" and bad[1][2] == A.WAIT, bad
t = A.table(bad, "now", "fake"); assert "| 99 | x | NOT WORKING |  | broken on purpose |" in t and "reason if not working" in t
sh = A.short(A.run(), "now"); assert len(sh) <= 990 and sh.count("\n") == 5 and "NOT WORKING" not in sh, sh

# --live: proof is the bridge's own log and state; no log = NOT WORKING with the reason, a posted + answered request = works, the dot-only steps are PENDING-LIVE
runs = Path(tempfile.mkdtemp()); q = []; now = [0.0]
rows = A.live(runs=runs, wait_s=4, sleep=lambda s: now.__setitem__(0, now[0] + s), clock=lambda: now[0], queue=q.append)
assert q[0]["op"] == "dot" and rows[0][2] == A.BAD and "not running" in rows[0][5] and all(r[2] == A.WAIT for r in rows[1:]), rows
LOG, ST = runs / "slack_bridge.log", runs / "slack_state.json"
def bridge_posts(i): LOG.write_text("1 old line\n2 out dot posted ts=9.9\n", encoding="utf-8"); ST.write_text(json.dumps({"dot_pending": {"dq-aaaaaa": {"ts": "9.9", "at": 1}}}), encoding="utf-8")
def dot_answers(s): now[0] += s; ST.write_text("{}", encoding="utf-8")
LOG.write_text("1 old line\n", encoding="utf-8"); now[0] = 0
rows = A.live(runs=runs, wait_s=4, sleep=lambda s: now.__setitem__(0, now[0] + s), clock=lambda: now[0], queue=bridge_posts)
assert rows[0][2] == A.BAD and "did not answer dq-aaaaaa" in rows[0][5], rows[0]      # posted, the dot never answered
LOG.write_text("1 old line\n", encoding="utf-8"); now[0] = 0
rows = A.live(runs=runs, wait_s=4, sleep=dot_answers, clock=lambda: now[0], queue=bridge_posts)
assert rows[0][2] == A.OK and "dq-aaaaaa" in rows[0][4], rows[0]      # posted and the dot answered
LOG.write_text("1 old line\n", encoding="utf-8"); now[0] = 0
rows = A.live(runs=runs, wait_s=4, sleep=lambda s: now.__setitem__(0, now[0] + s), clock=lambda: now[0], queue=lambda i: LOG.write_text("1 old line\n2 out dot failed RuntimeError\n", encoding="utf-8"))
assert rows[0][2] == A.BAD and "Slack refused the post" in rows[0][5] and "RuntimeError" in rows[0][5], rows[0]

# delivery: console AND Slack DM; one failing does not stop the other
got = {}; r = A.deliver("table text", console=lambda t: got.setdefault("c", t), queue=lambda i: got.setdefault("s", i))
assert r == (True, True) and got["c"] == "table text" and got["s"] == {"op": "dm", "text": "table text"}, (r, got)
def nope(*a): raise RuntimeError("down")
assert A.deliver("t", console=nope, queue=lambda i: None) == (False, True) and A.deliver("t", console=lambda t: 1, queue=nope) == (True, False)

rp = Path(tempfile.mkdtemp()) / "s" / "r.md"
assert A.main(["--report", str(rp)]) == 0 and "| 1 |" in rp.read_text(encoding="utf-8"), "exit 0 without NOT WORKING, the table file is written"
assert A.main(["--deliver"]) == 2, "--deliver without --as inspector is refused"
try: A.main(["--nope"]); raise AssertionError("unknown flag must exit 2")
except SystemExit as e: assert e.code == 2
print("ok")
