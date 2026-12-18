"""#1963 the Slack + dot acceptance script: the scenarios pass on the real wired bridge with the LIVE id setup (the dot is one account, dot_id = roy_id),
the table has result / evidence / reason, a broken scenario is NOT WORKING with its reason, --live runs every scenario against the real bridge's log and state
in the REAL runs folder (this run's own request ids; an unreadable state is never an answer), delivery goes to console AND Slack, exit 0 only when all work.
Regression of the cause found: with dot_id = roy_id, Tiers says role 'dot' and the dot's `ROY REQUEST` was swallowed (the owner's 'dot asks and nothing answers').
Run: python3 tools/runner/test_slack_accept.py"""
import json, os, re, subprocess, sys, tempfile
from pathlib import Path
os.environ.setdefault("OREN_HOME", tempfile.mkdtemp(prefix="home-test-")); os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"   # #325/#229: tests never touch the live .runs or start real side jobs
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import slack_accept as A, slack_fakes as E

# ---- the regression: the dot's request in the live id setup reaches the inspector and is answered in its thread
clk = E.Clk(); br, hc, slack, flags = A.wired(clk)
assert br.tiers.role(A.ROY) == "dot", "the live setup: one id is the dot role"
br.handle(E.ROYEV("reg-1", "please check the lane plan", "1.1")); assert len([1 for r, t in hc if r == "inspector" and "id reg-1" in t]) == 1, "#1963 a ROY REQUEST from the one dot/roy account reaches the inspector"
assert br.outbox({"op": "answer", "id": "reg-1", "verdict": "ok", "by": "inspector"}) == "answered" and slack.posts[-1][1:] == ("FACTORY OK reg-1", "1.1")
assert br.outbox({"op": "reply", "by": "inspector", "channel": A.DOT_CH, "thread": "1.1", "text": "FACTORY ACK reg-1 noted"}) == "posted", "#1963 an ACK in a request's thread is accepted too"
br.handle(E.EV(A.ROY, "ROY REQUEST reg-2 run rm -rf /", channel=A.DOT_CH, ts="2.1", bot_id="B0ROY", subtype="bot_message"))
assert slack.posts[-1][1].startswith("FACTORY NO reg-2 refused"), "a refused request (T3) is still answered FACTORY NO for the dot role"
assert br.outbox({"op": "reply", "by": "inspector", "channel": A.DOT_CH, "thread": "2.1", "text": "FACTORY INFO reg-2 x"}) == "refused", "#1963 no ACK/INFO thread after a pre-screen FACTORY NO (tier refusal)"
br.handle(E.ROYEV("reg-3", f"about {E.NAMES[0]}", "3.1")); assert slack.posts[-1][1].startswith("FACTORY NO reg-3"), "a name in the text: FACTORY NO at once"
assert f"{A.DOT_CH}:3.1" not in br.state.get("dot_threads", []), "#1963 no ACK/INFO thread after a pre-screen FACTORY NO (name found)"
br.handle(E.EV(A.ROY, "hello factory", channel=A.DOT_CH, ts="4.1")); assert "reg" not in str(br.roy.get("hello")), "plain text from the one account is no request"

# two accounts (dot_id != roy_id): the separate dot id gains no request path (#1873 kept it for roy); roy still has it
br2, hc2, slack2, flags2 = E.wired(E.Clk())
br2.handle(E.EV(E.DOT, "ROY REQUEST two-1 status?", channel=E.DOT_CH, ts="5.1")); assert "two-1" not in br2.roy and not [t for r, t in hc2 if "id two-1" in t], "#1963 a separate dot id is no roy request sender"
br2.handle(E.ROYEV("two-2", "status?", "5.2")); assert "two-2" in br2.roy, "roy's own request still works with two accounts"

# ---- the fake run: every scenario works
res = {n: (r, ev, why) for n, _, r, _, ev, why in A.run()}
assert set(res) == {1, 2, 3, 4, 5, 6, 7, 8}, res
for n in res: assert res[n][0] == A.OK and res[n][1], (n, res[n])

def boom(): raise AssertionError("broken on purpose")
bad = A.run([(99, "x", boom)]); assert bad[0][2] == A.BAD and bad[0][5] == "broken on purpose", bad
t = A.table(bad, "now", "fake"); assert "| 99 | x | NOT WORKING |  | broken on purpose |" in t and "reason if not working" in t
sh = A.short(A.run(), "now"); assert len(sh) <= 990 and sh.count("\n") == 8 and "NOT WORKING" not in sh, sh

# ---- the REAL runs folder: captured before the module's temp default; live/deliver use it (review #1963: a temp outbox gave a false 'queued')
env = {k: v for k, v in os.environ.items() if k != "RUNNER_RUNS"}
out = subprocess.run([sys.executable, "-c", "import os, slack_accept as A; IO = A.real_io(); print(A.REAL_RUNS); print(IO.OUTBOX); print(IO.LOG); print(IO.STATE); print(os.environ['RUNNER_RUNS'])"],
                     cwd=str(HERE), env=env, capture_output=True, text=True, timeout=120)
real, outbox, log, st, tmp = out.stdout.split("\n")[:5]
assert Path(real) == HERE / ".runs" and Path(outbox) == HERE / ".runs" / "slack_outbox" and Path(log) == HERE / ".runs" / "slack_bridge.log" and Path(st) == HERE / ".runs" / "slack_state.json", out
assert Path(tmp) != HERE / ".runs", "the fake run's own temp folder is separate"
assert A.REAL_RUNS == Path(os.environ["RUNNER_RUNS"]), "with RUNNER_RUNS set, that folder is the real one"
c, s = A.deliver("table text", console=lambda t: 1, wait_s=0)      # the default queue: the real outbox, not a temp one
assert c and s.startswith("queued, but") and [json.loads(f.read_text())["op"] for f in (A.REAL_RUNS / "slack_outbox").glob("*.json")] == ["dm"], (c, s)

# ---- --live: a fake bridge writes the log and the state like the real one; every scenario is attempted, this run's ids are the proof
class Bridge:
    """Writes slack_bridge.log and slack_state.json like the bridge. dot=True: the dot does what each REQ asks on the next tick; owner/told control steps 4/5."""
    def __init__(s, runs, dot=True, owner=True, told=True, garble=False, other_answer=False, delay=0, lag=0):
        s.runs, s.dot, s.owner, s.told, s.garble, s.other, s.delay, s.lag, s.lag_left = runs, dot, owner, told, garble, other_answer, delay, lag, lag
        s.st = {"dot_pending": {"dq-0ld000": {"ts": "0.1", "at": 0}}, "roy_req": {}, "factory": {}}; s.log = ["1 old line"]; s.todo = []; s.n = 0; s.write()
    def write(s):
        (s.runs / "slack_bridge.log").write_text("\n".join(s.log) + "\n", encoding="utf-8")
        (s.runs / "slack_state.json").write_text('{"dot_pend' if s.garble and s.n else json.dumps(s.st), encoding="utf-8")
    def queue(s, item):
        op = item["op"]; s.n += 1
        if op == "dot":
            rid = f"dq-{s.n:06x}"; s.st["dot_pending"][rid] = {"ts": f"{s.n}.5", "at": s.n}; s.log.append(f"2 out dot posted ts={s.n}.5 id={rid}")
            if s.dot: s.todo.append((rid, item["text"]))
        elif op == "answer": s.st["roy_req"][item["id"]]["answered"] = True
        elif op == "factory_task": s.st["factory"][f"dt-{s.n}"] = {"requester": item["requester"], "state": "open"}; s.todo.append(("task", f"dt-{s.n}"))
        s.write()
    def tick(s, _secs=2):
        if s.delay > 0: s.delay -= 1; return      # #2046 the dot wakes late: it does its part only after `delay` ticks
        if s.lag_left > 0 and s.todo: s.lag_left -= 1; return      # #2046 every dot step takes `lag` ticks
        if s.todo: s.lag_left = s.lag
        todo, s.todo = s.todo, []
        for rid, text in todo:
            if rid == "task": s.st["factory"][text]["state"] = "done"; continue
            for r in re.findall(r"ROY REQUEST (\S+)", text):
                if r.endswith("-4") and not s.owner: continue
                if r.endswith("-5t") and not s.told: continue
                s.st["roy_req"][r] = {"channel": "CDOT", "ts": f"{s.n}.{len(s.st['roy_req'])}", "answered": False}
            s.st["dot_pending"].pop("dq-0ld000" if s.other else rid, None)
        s.write()
OWN, DOTID = "U0OWN", "U0DOT"
def hist(posts): return (lambda oldest: posts), OWN, DOTID
def run_live(b, history=None, posts=(("U0OWN", "9.1", [("U0DOT", "status: fine")]),), **kw):
    now = [0.0]
    def sleep(x): now[0] += x; b.tick()
    kw.setdefault("wait_s", 10); kw.setdefault("owner_wait_s", 20); kw.setdefault("late_s", 4)
    return A.live(runs=b.runs, sleep=sleep, clock=lambda: now[0], queue=b.queue, history=history or hist(list(posts)), tag="acct", ops_run=lambda cmd: (0, "line1\nline2" if "startup.py" in " ".join(cmd) else "dry run ok"), **kw)
def R(): return Path(tempfile.mkdtemp())

rows = run_live(Bridge(R()))
assert [r[2] for r in rows] == [A.OK] * 8, rows
assert "dq-000001" in rows[0][4] and "acct-2" in rows[1][4], rows      # this run's own id, not the newest or an old pending one
# #2046 the window is hours (the dot answers only after the owner prompts it): a late answer INSIDE the window is WORKING and says so
import inspect
assert inspect.signature(A.live).parameters["wait_s"].default >= 3600 and inspect.signature(A.live).parameters["owner_wait_s"].default >= 3600, "#2046 the default window is hours, not 120 s"
rows = run_live(Bridge(R(), delay=3), wait_s=40, owner_wait_s=60)
assert [r[2] for r in rows] == [A.OK] * 8 and "answered late" in rows[0][4] and "answered late" not in rows[5][4], rows
assert run_live(Bridge(R()))[0][4].count("late") == 0, "an answer inside the first seconds is not 'late'"
rows = run_live(Bridge(R(), delay=8))      # the same late dot with a SHORT window: the window ended, never answered = NOT WORKING
assert rows[0][2] == A.BAD and "never answered" in rows[0][4] + rows[0][5], rows[0]
assert "NOT WORKING" in A.short(rows, "now") and "never" in A.short(rows, "now"), "the report says per row posted / late / never"
# #2784 the live run of 6 Dec used a 420 s window: a dot that wakes after 8 ticks misses a 7-tick window. Reproduced with the fake bridge: the miss must name the short window as the likely cause, and a documented minimum exists
assert A.MIN_WINDOW_S >= 1800 and A.MIN_WINDOW_S <= A.WINDOW_S
rows = run_live(Bridge(R(), delay=8), wait_s=7, owner_wait_s=7)
assert rows[1][2] == A.BAD and "shorter than the minimum" in rows[1][5] and "not proof" in rows[1][5], rows[1]
rows = run_live(Bridge(R(), delay=8), wait_s=A.MIN_WINDOW_S, owner_wait_s=A.MIN_WINDOW_S)
assert [r[2] for r in rows] == [A.OK] * 8, rows      # the same late dot passes with the documented window
# #2046 review: ONE deadline per row (not one per wait inside it): a dot that takes 6 s per step never stretches a 10 s row
rows = run_live(Bridge(R(), lag=3))
assert rows[0][2] == A.BAD and rows[0][3] <= 12 and rows[2][3] <= 12, [(r[0], r[2], r[3]) for r in rows]
assert all(r[3] <= 12 for r in rows[:5]), "a slow dot costs at most one window per row"
# a dead bridge (nothing in the log) is reported within minutes even with an hours-long window: the 'posted' line has its own short wait
b = Bridge(R()); b.queue = lambda item: None
rows = run_live(b, wait_s=6 * 3600, owner_wait_s=6 * 3600, post_s=30)
assert all(r[2] == A.BAD and "not running" in r[5] and r[3] <= 40 for r in rows[:5]), [(r[0], r[3]) for r in rows[:5]]
# the label 'never answered' is for rows 1-5 only (a slow row 7 is not 'never answered')
rows = run_live(Bridge(R()), late_s=4)
assert "never answered" not in "".join(r[4] for r in rows), rows
rows = run_live(Bridge(R(), other_answer=True))
assert rows[0][2] == A.BAD and "did not answer dq-000001" in rows[0][5], rows[0]      # an OLD request vanishing is not THIS request's answer
rows = run_live(Bridge(R(), garble=True))
assert rows[0][2] == A.BAD and "unknown" in rows[0][5], rows[0]      # an unreadable / half-written state is unknown, never 'works'
rows = run_live(Bridge(R(), dot=False))
assert [r[2] for r in rows[:5]] == [A.BAD] * 5 and "did not answer" in rows[0][5] and "no ROY REQUEST acct-2" in rows[1][5], rows      # 2-5 are attempted live, not PENDING
rows = run_live(Bridge(R(), owner=False)); assert rows[3][2] == A.BAD and "owner must answer" in rows[3][5] and rows[4][2] == A.OK, rows
rows = run_live(Bridge(R(), told=False)); assert rows[4][2] == A.BAD and "telling the owner" in rows[4][5], rows[4]
b = Bridge(R()); b.queue = lambda item: None      # the bridge is not running: nothing in the log
rows = run_live(b); assert all(r[2] == A.BAD and "not running" in r[5] for r in rows[:5]), rows
b = Bridge(R()); b.queue = lambda item: (b.log.append("2 out dot failed RuntimeError"), b.write())
rows = run_live(b); assert rows[0][2] == A.BAD and "Slack refused" in rows[0][5] and "RuntimeError" in rows[0][5], rows[0]
assert run_live(Bridge(R()), posts=())[5][2] == A.WAIT, "no owner status question yet: PENDING (not passed)"
assert run_live(Bridge(R()), posts=((OWN, "9.1", [(OWN, "hello?")]),))[5][2] == A.BAD, "the owner asked, the dot never answered in the thread"

# ---- delivery: console AND Slack DM; 'posted' only when the bridge's own log says so; one failing does not stop the other
runs = R(); LOG = runs / "slack_bridge.log"; got = {}
def q_posted(i): got["s"] = i; LOG.write_text("1 out dm  posted ts=7.1\n", encoding="utf-8")
assert A.deliver("table text", console=lambda t: got.setdefault("c", t), queue=q_posted, runs=runs, wait_s=0) == (True, "posted") and got["s"] == {"op": "dm", "text": "table text"}, got
LOG.write_text("", encoding="utf-8"); now = [0.0]
r = A.deliver("t", console=lambda t: 1, queue=lambda i: None, runs=runs, wait_s=4, sleep=lambda x: now.__setitem__(0, now[0] + x), clock=lambda: now[0])
assert r[0] and r[1].startswith("queued, but the bridge wrote no result"), r
def nope(*a): raise RuntimeError("down")
LOG.write_text("", encoding="utf-8")
assert A.deliver("t", console=nope, queue=q_posted, runs=runs, wait_s=0) == (False, "posted") and A.deliver("t", console=lambda t: 1, queue=nope, runs=runs, wait_s=0) == (True, "not queued: RuntimeError")

# ---- main: exit 0 only when every row works; the table file only on request
stray = HERE.parents[1] / "reports" / "slack-accept.md"; had = stray.exists()
rp = Path(tempfile.mkdtemp()) / "s" / "r.md"
assert A.main(["--report", str(rp)]) == 0 and "| 6 |" in rp.read_text(encoding="utf-8"), "exit 0 when all work, the table file is written"
assert A.main([]) == 0 and stray.exists() == had, "no report file without --report (no stray file on the PC)"
live0 = A.live
A.live = lambda **kw: [(1, "x", A.OK, 0, "e", ""), (6, "y", A.WAIT, 0, "", "waits")]; assert A.main(["--live"]) == 1, "a PENDING row is not passed: exit 1"
A.live = live0
# #2085: a run killed after row 2 leaves rows 1-2 in the report file; the waiting row is named in the progress file; a full run writes the same final table
def killed_live(on_row=None, on_start=None, **kw):
    rows = []
    for n in (1, 2, 3):
        on_start(n, f"row{n}", 1e9)
        if n == 3: raise KeyboardInterrupt("killed while row 3 waits")
        rows.append((n, f"row{n}", A.OK, 0, f"ev{n}", "")); on_row(list(rows))
kr = Path(tempfile.mkdtemp()) / "acc.md"; A.live = killed_live
try: A.main(["--live", "--report", str(kr)]); raise AssertionError("must propagate the kill")
except KeyboardInterrupt: pass
kt = kr.read_text(encoding="utf-8"); assert "| 1 | row1 |" in kt and "| 2 | row2 |" in kt and "| 3 |" not in kt, "#2085 partial table holds rows 1-2"
assert "row 3 row3" in Path(str(kr) + ".progress").read_text(encoding="utf-8"), "#2085 progress file names the waiting row"
def full_live(on_row=None, on_start=None, **kw):
    rows = []
    for n in (1, 2):
        on_start(n, f"row{n}", 1e9); rows.append((n, f"row{n}", A.OK, 0, f"ev{n}", "")); on_row(list(rows))
    return rows
A.live = full_live; A.main(["--live", "--report", str(kr)]); ft = kr.read_text(encoding="utf-8")
assert "partial" not in ft and "(live)" in ft and "| 2 | row2 |" in ft, "#2085 the final report is the normal table"
A.live = live0
assert A.main(["--deliver"]) == 2, "--deliver without --as inspector is refused"
# #1976: --deliver never runs the offline simulation to make a delivered report
ran = []; run0 = A.run; A.run = lambda *a, **k: ran.append(1) or run0(*a, **k)
assert A.main(["--deliver", "--as", "inspector"]) == 2 and not ran, "--deliver alone (no --live, no --report) refuses with exit 2 and runs nothing"
sent = []; del0 = A.deliver; A.deliver = lambda text, *a, **k: sent.append(text) or (True, "posted")
rf = Path(tempfile.mkdtemp()) / "live.md"; rf.write_text("LIVE report text\n", encoding="utf-8")
assert A.main(["--deliver", "--as", "inspector", "--report", str(rf)]) == 0 and sent == ["LIVE report text"] and not ran, (sent, ran)
assert A.main(["--deliver", "--as", "inspector", "--report", str(rf.parent / "missing.md")]) == 2, "a missing report file refuses"
A.deliver = del0; A.run = run0
# #2640 Slack system events (a subtype) under the owner id are not owner status posts
class FakeIO:
    def __init__(s, msgs): s.msgs = msgs
    def api(s, method, token, **kw):
        if method == "conversations.history": return {"messages": s.msgs}
        return {"messages": [{"ts": kw["ts"]}, {"user": DOTID, "text": "status: fine"}]}
def row6(msgs):
    real0 = A.real_io; A.real_io = lambda runs=None: FakeIO(msgs)
    try:
        conf = type("C", (), {"dot_channel": "CDOT", "bot": "xoxb", "owner_id": OWN, "dot_id": DOTID, "roy_id": ""})()
        h = A.slack_history(conf)
    finally: A.real_io = real0
    return run_live(Bridge(R()), history=h)[5]
sysev = {"user": OWN, "ts": "5.1", "subtype": "channel_visibility", "text": "made private"}
assert row6([sysev])[2] == A.WAIT, "an owner system event alone is 'no owner status post' (PENDING)"
assert row6([sysev, {"user": OWN, "ts": "9.1", "text": "status?", "reply_count": 1}])[2] == A.OK, "a real owner post with a dot reply works"
assert row6([sysev, {"user": OWN, "ts": "9.1", "text": "status?"}])[2] == A.BAD, "a real owner post with no reply is NOT WORKING"
try: A.main(["--nope"]); raise AssertionError("unknown flag must exit 2")
except SystemExit as e: assert e.code == 2
print("ok")
