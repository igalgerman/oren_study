"""#1963 Slack + dot acceptance: the owner's 5 scenarios, one table (scenario, works / NOT WORKING, evidence, reason).
Run: python3 tools/runner/slack_accept.py [--live] [--deliver --as inspector] [--report PATH]      exit 1 on any NOT WORKING
Default = the real wired bridge on fake Slack events with the real event shapes (what CI runs, nothing leaves the machine).
--live (executor, on the PC that runs the bridge) = the factory side against the REAL bridge: queues the real requests and reads the proof from its state and log;
a step only the dot can do live (it must post) is PENDING-LIVE, never works. PENDING = waits for a PR that is not on main (never counted as works).
--deliver --as inspector: the table goes to the owner as a console notice and as a Slack DM (the same short text). Neutral text only: no names, no play data."""
import argparse, json, os, sys, tempfile, time
from pathlib import Path
os.environ.setdefault("OREN_TEST", "1"); os.environ.setdefault("RUNNER_RUNS", tempfile.mkdtemp(prefix="runs-accept-"))
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import slack_bridge as B, slack_e2e as E

REPORT = HERE.parents[1] / "reports" / "slack-accept.md"
ROY, DOT_CH, OWNER, CMAIN = E.ROY, E.DOT_CH, E.OWNER, "CMAIN"
DOT = ROY      # the live setup (#1873, #1899): the dot is ONE account, dot_id = roy_id (the e2e fixture uses two ids)
OK, BAD, WAIT = "works", "NOT WORKING", "PENDING"
TASK = "tools/file.py issue --title 'dot asks: add a task' (neutral demo text)"

class Pending(Exception): pass

def wired(clk):
    """The bridge wired like the live process, with the dot as ONE account (dot_id = roy_id). -> (bridge, hc, slack, flags)"""
    hc, flags, slack = [], [], E.FakeSlack(); slack.clock = clk
    conf = B.Conf("xoxb-fake", "xapp-fake", OWNER, CMAIN, ROY, DOT, E.BOT, DOT_CH)
    flag0 = E.IO._flag; E.IO._flag = flags.append
    br = E.IO.make_bridge(conf, send=lambda role, text: hc.append((role, text)) or 0, msgs=slack, topics=E.FakeTopics(), st={}, names=E.NAMES, home=tempfile.mkdtemp(prefix="accept-"), clock=clk, auth=lambda: {})
    E.IO._flag = flag0; br.flag = flags.append; flags.clear()
    return br, hc, slack, flags

def dot_post(text, ts, **kw): return E.EV(ROY, text, channel=DOT_CH, ts=ts, bot_id="B0ROY", subtype="bot_message", **kw)      # the real shape of the dot's top-level post
def dot_answer(rid, verdict, thread, ts): return E.EV(DOT, f"FACTORY {verdict} {rid}", channel=DOT_CH, ts=ts, thread_ts=thread, bot_id="B0DOTAPP", subtype="bot_message")
def to(hc, role="inspector", needle=""): return [t for r, t in hc if r == role and needle in t]
def threads(slack): return {}.fromkeys([th for _, _, th in slack.posts if th])

def s1():
    """Inspector pings the dot, the dot answers; the dot pings an answer back to each role (inspector, and orchestrator work through the inspector's wake)."""
    clk = E.Clk(); br, hc, slack, flags = wired(clk); t0 = clk.t
    assert br.outbox({"op": "dot", "text": "status of the lanes?", "by": "inspector"}) == "queued"
    E.drive(br, clk, [], [], seconds=4)
    posted = [(c, t, th) for c, t, th in slack.posts if t.startswith("REQ dq-")]
    assert posted and posted[0][0] == DOT_CH and posted[0][2] is None, f"the inspector's request is posted top-level in the dot channel (posts {slack.posts})"
    rid, rts = posted[0][1].split()[1].rstrip(":"), "1.77"
    E.drive(br, clk, [], [(1, dot_answer(rid, "OK", rts, "2.1"))], seconds=12)
    got = to(hc, "inspector", f"request {rid}: OK")
    assert len(got) == 1 and not flags, f"the dot's FACTORY OK reaches the inspector once, no drop flag (got {len(got)}, flags {flags})"
    for who in ("inspector", "orchestrator"):      # a dot task per role: the dot answers each with its own result
        assert br.outbox({"op": "factory_task", "kind": "check", "text": f"look at lane state for {who}", "requester": who, "by": "inspector"}) == "queued"
    tasks = [k for k in br.factory.t]; assert len(tasks) == 2, f"two dot tasks open (got {tasks})"
    for i, k in enumerate(tasks):
        br.handle(E.EV(DOT, f"ROY RESULT {k} done {i}", channel=DOT_CH, ts=f"3.{i}", bot_id="B0ROY", subtype="bot_message"))
    r_ins, r_orc = to(hc, "inspector", "[for inspector]"), to(hc, "inspector", "[for orchestrator]")
    assert len(r_ins) == 1 and len(r_orc) == 1, f"each role gets its own result (inspector {len(r_ins)}, orchestrator {len(r_orc)})"
    return f"request posted, FACTORY OK reached the inspector in {clk.t - t0:.0f} fake s; result per role: inspector 1, orchestrator 1"

def s2():
    """The dot pings the inspector, the inspector answers in the dot's thread."""
    clk = E.Clk(); br, hc, slack, flags = wired(clk)
    E.drive(br, clk, [], [(2, E.ROYEV("acc-2", "is the build green?", "10.1"))], seconds=12)
    assert len(to(hc, "inspector", "id acc-2")) == 1 and not flags, f"the inspector is woken once (flags {flags})"
    E.drive(br, clk, [(1, E.INS(op="answer", id="acc-2", verdict="ok"))], [], seconds=6)
    assert [(c, t, th) for c, t, th in slack.posts] == [(DOT_CH, "FACTORY OK acc-2", "10.1")], f"FACTORY OK in the dot's own thread (posts {slack.posts})"
    return "inspector woken once; FACTORY OK landed in the dot's thread"

def s3():
    """Several roles and the dot at once in one channel: every request gets its own answer in its own thread, nothing mixed up."""
    clk = E.Clk(); br, hc, slack, flags = wired(clk)
    ids = [f"acc-3{c}" for c in "abcd"]
    frames = [(1 + i, E.ROYEV(rid, f"question {c}", f"20.{i}")) for i, (rid, c) in enumerate(zip(ids, "abcd"))]
    assert br.outbox({"op": "dot", "text": "inspector asks the dot", "by": "inspector"}) == "queued"
    for who in ("inspector", "orchestrator"): br.outbox({"op": "factory_task", "kind": "check", "text": f"task for {who}", "requester": who, "by": "inspector"})
    E.drive(br, clk, [], frames, seconds=12)
    assert len(to(hc, "inspector", "id acc-3")) == 4, f"all 4 dot requests reach the inspector (got {len(to(hc, 'inspector', 'id acc-3'))})"
    verdicts = {ids[0]: "ok", ids[1]: "no", ids[2]: "ok", ids[3]: "no"}
    box = [(1 + i, E.INS(op="answer", id=rid, verdict=v, reason=f"reason {rid}")) for i, (rid, v) in enumerate(reversed(list(verdicts.items())))]      # answered in the other order
    E.drive(br, clk, box, [], seconds=12)
    by_thread = {th: t for c, t, th in slack.posts if t.startswith("FACTORY")}
    for i, rid in enumerate(ids):
        want = f"FACTORY OK {rid}" if verdicts[rid] == "ok" else f"FACTORY NO {rid} reason {rid}"
        assert by_thread.get(f"20.{i}") == want, f"request {rid} got '{by_thread.get(f'20.{i}')}', wanted '{want}' (mixed up)"
    rq = next(iter(br.dot.pending)); tasks = list(br.factory.t)
    E.drive(br, clk, [], [(1, dot_answer(rq, "OK", br.dot.pending[rq]["ts"], "30.1"))] + [(2 + i, E.EV(DOT, f"ROY RESULT {k} r{i}", channel=DOT_CH, ts=f"31.{i}", bot_id="B0ROY", subtype="bot_message")) for i, k in enumerate(tasks)], seconds=12)
    assert len(to(hc, "inspector", f"request {rq}: OK")) == 1 and len(to(hc, "inspector", "[for inspector]")) == 1 and len(to(hc, "inspector", "[for orchestrator]")) == 1, "the dot's answer to the inspector and its result for each role arrive once each"
    return "4 dot requests answered out of order, each in its own thread with its own verdict; the inspector's request and one task per role answered once each"

def s4():
    """The dot asks a status question and it needs the owner: owner answers ok (Slack DM here; console card = #1961), the inspector relays it to the dot."""
    clk = E.Clk(); br, hc, slack, flags = wired(clk)
    E.drive(br, clk, [], [(1, E.ROYEV("acc-4", "status of the weekly report?", "40.1"))], seconds=10)
    assert len(to(hc, "inspector", "id acc-4")) == 1, "the status question reaches the inspector"
    assert br.outbox({"op": "dm", "text": "The dot asks for the weekly report status. Reply ok to let me tell it.", "by": "inspector"}) == "posted"
    assert [(c, t) for c, t, th in slack.posts if c == OWNER], "the question is posted to the owner (DM)"
    hc.clear(); br.handle(E.EV(OWNER, "ok", channel="D0OWNERDM", ts="41.1", channel_type="im"))
    own = to(hc, "inspector", "> ok"); assert len(own) == 1, f"the owner's DM reply 'ok' reaches the inspector as quoted data (got {len(own)})"
    assert br.outbox({"op": "reply", "by": "inspector", "channel": DOT_CH, "thread": "40.1", "text": "FACTORY INFO acc-4 owner said ok"}) == "posted"
    assert (DOT_CH, "FACTORY INFO acc-4 owner said ok", "40.1") in slack.posts, "the relay is in the dot's own thread"
    if not (HERE / "dot_request.py").exists(): raise Pending("works over Slack (owner DM, reply, relay); the console owner-question card for a dot request waits for #1961 (PR 1964, not on main)")
    return "status question -> owner DM -> owner reply -> relayed to the dot in its thread; console card by dot_request.py (#1961, test_dot_approve.py)"

def s5():
    """The dot asks the inspector to add a task to the inbox; the inspector adds it and acks the dot; the owner is told too."""
    clk = E.Clk(); br, hc, slack, flags = wired(clk)
    E.drive(br, clk, [], [(1, E.ROYEV("acc-5", "please add a task: make the picker simpler", "50.1"))], seconds=10)
    assert len(to(hc, "inspector", "id acc-5")) == 1, "the add-a-task request reaches the inspector"
    added = "#9999"      # the inspector files it with tools/file.py issue; the number comes back from there (a stand-in in the fake run)
    assert br.outbox({"op": "reply", "by": "inspector", "channel": DOT_CH, "thread": "50.1", "text": f"FACTORY ACK acc-5 added {added} to the inbox"}) == "posted"
    assert (DOT_CH, f"FACTORY ACK acc-5 added {added} to the inbox", "50.1") in slack.posts, "the ack is in the dot's thread"
    assert br.outbox({"op": "dm", "text": f"The dot asked for a new task; added {added}.", "by": "inspector"}) == "posted"
    assert any(c == OWNER and added in t for c, t, th in slack.posts), "the owner is told too (DM)"
    return f"request -> inspector -> ACK with the new task in the dot's thread -> owner DM"

SCENARIOS = [(1, "Inspector pings dot, dot answers (and each role)", s1), (2, "Dot pings inspector, inspector answers", s2),
             (3, "Several roles and dot at once, nothing mixed up", s3), (4, "Dot status question -> owner ok -> relayed to dot", s4),
             (5, "Dot asks inspector to add a task -> ack -> owner told", s5)]

def run(cases=SCENARIOS):
    """-> [(n, name, result, seconds, evidence, reason)]"""
    out = []
    for n, name, fn in cases:
        t0 = time.time()
        try: res, ev, why = OK, fn(), ""
        except Pending as e: res, ev, why = WAIT, "", str(e)
        except AssertionError as e: res, ev, why = BAD, "", str(e)
        except Exception as e: res, ev, why = BAD, "", f"{type(e).__name__}: {e}"
        out.append((n, name, res, round(time.time() - t0, 2), ev, why))
    return out

# ---------- --live: the factory side against the real bridge (state and log are the proof) ----------
def live(runs=None, wait_s=60, sleep=time.sleep, clock=time.time, queue=None):
    """-> rows like run(). Real requests are queued through the bridge's own outbox; the proof is its state file (.runs/slack_state.json) and log.
    A step that needs the dot to post by itself (scenario 2, 3, 5 first half) is PENDING-LIVE unless the log already holds the dot's request id."""
    import slack_io as IO
    runs = Path(runs) if runs else IO.LOG.parent
    queue = queue or (lambda item: IO.queue_as(item, "inspector"))
    def state():
        try: return json.loads((runs / "slack_state.json").read_text(encoding="utf-8"))
        except (OSError, ValueError): return {}
    def log():
        try: return (runs / "slack_bridge.log").read_text(encoding="utf-8")
        except OSError: return ""
    def until(fn):
        end = clock() + wait_s
        while clock() < end:
            v = fn()
            if v: return v
            sleep(2)
        return None
    out = []
    n0 = len(log().splitlines()); queue({"op": "dot", "text": "FACTORY ACTION acc-live status check, answer please"})
    posted = until(lambda: next((l for l in log().splitlines()[n0:] if "out dot posted ts=" in l or "out dot failed" in l), None))
    if not posted: out.append((1, SCENARIOS[0][1], BAD, 0, "", f"no 'out dot posted' or 'out dot failed' line in {wait_s} s: the bridge is not running or not reading the outbox"))
    elif "failed" in posted: out.append((1, SCENARIOS[0][1], BAD, 0, "", "Slack refused the post: " + posted.split(" ", 1)[1]))
    else:
        rid = next(iter(sorted(state().get("dot_pending", {}), key=lambda k: state()["dot_pending"][k]["at"])[-1:]), "")
        ans = until(lambda: rid and rid not in state().get("dot_pending", {}))
        out.append((1, SCENARIOS[0][1], OK if ans else BAD, 0, f"request {rid} posted; answer seen" if ans else f"request {rid} posted", "" if ans else f"the dot did not answer {rid} within {wait_s} s (Slack read path or the dot itself; see slack_flags.log reason words)"))
    for n, name, _ in SCENARIOS[1:]:
        out.append((n, name, WAIT, 0, "", "PENDING-LIVE: needs the dot to post its own request; run the fake scenario for the factory side and watch the log for the dot's REQUEST id"))
    return out

# ---------- the table ----------
def table(res, stamp, mode):
    L = ["# Slack and dot acceptance (#1963)", "", f"Run: {stamp} ({mode}).", "", "| # | scenario | result | evidence | reason if not working |", "|---|---|---|---|---|"]
    L += [f"| {n} | {name} | {r} | {ev} | {why} |" for n, name, r, s, ev, why in res]
    return "\n".join(L) + "\n"

def short(res, stamp):
    """The same table as plain lines for the console card and the Slack DM (under the 1000 character cut)."""
    L = [f"Slack and dot check {stamp}: " + ", ".join(f"{n} {'works' if r == OK else 'NOT WORKING' if r == BAD else 'pending'}" for n, _, r, *_ in res)]
    L += [f"{n}. {name}: {'works' if r == OK else (why or ev)[:110]}" for n, name, r, s, ev, why in res]
    return "\n".join(L)[:990]

def deliver(text, console=None, queue=None):
    """-> (console_ok, slack_queued). Console notice first (the owner's place), then the Slack DM; one failing does not stop the other."""
    import owner_push as OP, slack_io as IO
    c = s = False
    try: c = bool((console or OP.console_notice)(text))
    except Exception: pass
    try: (queue or (lambda item: IO.queue_as(item, "inspector")))({"op": "dm", "text": text}); s = True
    except Exception: pass
    return c, s

def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--live", action="store_true"); ap.add_argument("--deliver", action="store_true"); ap.add_argument("--as", dest="role", default="")
    ap.add_argument("--report", default=str(REPORT)); a = ap.parse_args(argv)
    if a.deliver and a.role != "inspector": print("refused: --deliver is for the inspector (--as inspector)"); return 2
    stamp = os.popen(f"{sys.executable} {HERE / 'israel_time.py'}").read().strip() or "unknown"
    res = live() if a.live else run()
    p = Path(a.report); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(table(res, stamp, "live" if a.live else "fake events, real bridge"), encoding="utf-8", newline="\n")
    print(table(res, stamp, "live" if a.live else "fake events, real bridge"))
    if a.deliver:
        c, s = deliver(short(res, stamp)); print(f"delivered: console {'yes' if c else 'NO'}, Slack DM {'queued' if s else 'NO'}")
        if not (c and s): return 1
    return 1 if any(r[2] == BAD for r in res) else 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
